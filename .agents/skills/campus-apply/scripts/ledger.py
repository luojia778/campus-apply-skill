"""Local journal. No connections to a browser or network in this module."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading
import time

import jobs
import resume

BASE = Path(__file__).resolve().parents[1]
ASSETS = BASE / "assets"
VERSION = "0.1.0"


def pack(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(pack(value).encode()).hexdigest()


def local(path):
    if str(path).startswith(("\\\\", "//")):
        raise ValueError("Use a local file, not a network share")
    return Path(path).expanduser()


def read(path):
    path = local(path)
    if Path(path).stat().st_size > 12 * 1024 * 1024:
        raise ValueError("JSON exceeds 12 MiB")
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def private_path(path):
    path = local(path).resolve()
    if path.is_relative_to(BASE) or any((p / ".git").exists() for p in (path, *path.parents)):
        raise ValueError("Choose a private path outside Git and the skill")
    return path


def write_new(path, data):
    path = private_path(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")
    return str(path)


def home_path(value=None):
    root = private_path(value or os.environ.get("CAMPUS_APPLY_HOME") or Path.home()/".campus-apply")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not root.is_dir() or any((root / name).is_symlink() or
                                (root / name).resolve().parent != root
                                for name in ("journal.sqlite3", "browser", "worker.lock")):
        raise ValueError("Invalid home")
    return root


def connect(root):
    db = sqlite3.connect(root/"journal.sqlite3", timeout=8)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA synchronous=FULL")
    jobs.init(db)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS profiles(
        revision INTEGER PRIMARY KEY, created INTEGER NOT NULL, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS drafts(
        hash TEXT PRIMARY KEY, job_id INTEGER REFERENCES jobs(id), created INTEGER, body TEXT);
    CREATE TABLE IF NOT EXISTS queue(
        job_id INTEGER PRIMARY KEY REFERENCES jobs(id), state TEXT NOT NULL,
        fingerprint TEXT, reason TEXT, draft TEXT REFERENCES drafts(hash), changed INTEGER);
    CREATE TABLE IF NOT EXISTS grants(
        job_id INTEGER PRIMARY KEY REFERENCES jobs(id), draft TEXT REFERENCES drafts(hash),
        nonce TEXT, expires INTEGER, claimed INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS applications(
        job_id INTEGER PRIMARY KEY REFERENCES jobs(id), company_key TEXT NOT NULL,
        state TEXT NOT NULL, draft TEXT REFERENCES drafts(hash),
        started INTEGER, checked INTEGER, receipt TEXT);
    CREATE TABLE IF NOT EXISTS events(
        seq INTEGER PRIMARY KEY, job_id INTEGER, at INTEGER, action TEXT, draft TEXT);
    CREATE TABLE IF NOT EXISTS worker(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), pid INTEGER, pulse INTEGER, state TEXT);
    CREATE TABLE IF NOT EXISTS changes(
        id INTEGER PRIMARY KEY CHECK(id=1), epoch INTEGER);
    INSERT OR IGNORE INTO changes VALUES(1,0);
    CREATE TRIGGER IF NOT EXISTS new_listing AFTER INSERT ON jobs BEGIN
        UPDATE changes SET epoch=epoch+1;
    END;
    CREATE TRIGGER IF NOT EXISTS changed_listing AFTER UPDATE ON jobs BEGIN
        UPDATE changes SET epoch=epoch+1;
        DELETE FROM grants WHERE job_id=NEW.id;
        UPDATE queue SET state='review',reason='岗位变化，请重新预演',fingerprint=NULL
            WHERE job_id=NEW.id AND job_id NOT IN (SELECT job_id FROM applications);
    END;
    CREATE TRIGGER IF NOT EXISTS new_profile AFTER INSERT ON profiles BEGIN
        UPDATE changes SET epoch=epoch+1;
    END;
    """)
    return db


@contextlib.contextmanager
def lock(root, name="worker"):
    """Kernel releases the lock on process death. Never steal by PID or age."""
    with (root / (name + ".lock")).open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Another worker holds the lock") from exc
        yield


def stamp():
    return int(time.time())


@contextlib.contextmanager
def worker(root, db):
    with lock(root):
        stop = threading.Event()

        def pulse(conn, state):
            with conn:
                conn.execute("INSERT OR REPLACE INTO worker VALUES(1,?,?,?)",
                             (os.getpid(), stamp(), state))

        def beat():
            with contextlib.closing(sqlite3.connect(root/"journal.sqlite3", timeout=4)) as conn:
                while not stop.wait(10):
                    with contextlib.suppress(sqlite3.OperationalError):
                        pulse(conn, "active")

        pulse(db, "active")
        thread = threading.Thread(target=beat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()
            db.rollback()
            pulse(db, "stopped")


def event(db, jid, action, key=None):
    db.execute("INSERT INTO events(job_id,at,action,draft) VALUES(?,?,?,?)",
               (jid, stamp(), action, key))


def confirm(db, profile):
    errors = resume.validate(profile)
    if errors:
        raise ValueError(" / ".join(errors))
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("INSERT INTO profiles(created,body) VALUES(?,?)",
                         (stamp(), pack(profile)))
        db.execute("DELETE FROM grants")
        db.execute("DELETE FROM queue WHERE job_id NOT IN (SELECT job_id FROM applications)")
        event(db, None, "profile_confirmed")
        return {"revision": row.lastrowid, "grants": 0}


def current(db):
    row = db.execute("SELECT revision,body FROM profiles ORDER BY revision DESC LIMIT 1").fetchone()
    if not row:
        raise ValueError("No confirmed profile. Run init or parse, review, then confirm.")
    return row[0], json.loads(row[1])


def draft(db, key):
    row = db.execute("SELECT body FROM drafts WHERE hash=?", (key,)).fetchone()
    if not row or digest(json.loads(row[0])) != key:
        raise ValueError("Missing or altered preview")
    return json.loads(row[0])


def mark(db, jid, state, reason="", fingerprint=None, key=None):
    db.execute("INSERT OR REPLACE INTO queue VALUES(?,?,?,?,?,?)",
               (jid, state, fingerprint, reason, key, stamp()))
    event(db, jid, state, key)


def status(db):
    row = db.execute("SELECT * FROM worker").fetchone()
    pulse = dict(row) if row else {}
    if pulse.get("state") == "active" and stamp() - pulse["pulse"] > 35:
        pulse["state"] = "stale"
    return {"version": VERSION, "worker": pulse,
            "profile_revision": db.execute("SELECT max(revision) FROM profiles").fetchone()[0],
            "jobs": db.execute("SELECT count(*) FROM jobs").fetchone()[0],
            "queue": dict(db.execute("SELECT state,count(*) FROM queue GROUP BY state")),
            "applications": dict(db.execute("SELECT state,count(*) FROM applications GROUP BY state")),
            "active_grants": db.execute("SELECT count(*) FROM grants WHERE claimed=0 AND expires>?",
                                        (stamp(),)).fetchone()[0]}


def history(db, detailed=False):
    rows = db.execute("""SELECT q.job_id,q.state,q.changed,q.reason,q.draft,
                         a.started,a.checked,a.receipt FROM queue q LEFT JOIN applications a
                         ON q.job_id=a.job_id ORDER BY q.changed DESC,q.job_id""")
    report = []
    for row in rows:
        item = dict(row)
        snapshot = draft(db, row["draft"]) if row["draft"] else None
        job = snapshot["job"] if snapshot else jobs.get(db, row["job_id"])
        item.update({k: job[k] for k in ("company", "city", "title")})
        if detailed:
            item["snapshot"] = snapshot
        else:
            item["has_receipt"] = bool(item.pop("receipt"))
        report.append(item)
    return report
