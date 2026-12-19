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
import vault
import session040
import history041

BASE = Path(__file__).resolve().parents[1]
ASSETS = BASE / "assets"
VERSION = "0.4.2-alpha"


def pack(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(pack(value).encode()).hexdigest()


def local(path):
    if str(path).startswith(("\\\\", "//")):
        raise ValueError("Use a local file, not a network share")
    return Path(path).expanduser()


def read(path, db=None):
    path = local(path)
    if path.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("文件超过 20 MiB，分批导入")
    content = path.read_text(encoding="utf-8-sig")
    if content.startswith(vault.PREFIX):
        if db is None:
            raise ValueError("请使用创建此文件的加密资料库")
        content = vault.open_text(db, "file", content.rstrip("\n"))
    return json.loads(content)


def private_path(path):
    path = local(path).resolve()
    if path.is_relative_to(BASE) or any((p / ".git").exists() for p in (path, *path.parents)):
        raise ValueError("Choose a private path outside Git and the skill")
    return path


def write_new(path, data, db=None):
    path = private_path(path)
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
    if db is not None:
        text = vault.seal(db, "file", text)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return str(path)


def home_path(value=None):
    root = private_path(value or os.environ.get("CAMPUS_APPLY_HOME") or Path.home()/".campus-apply")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not root.is_dir() or any((root / name).is_symlink() or
                                (root / name).resolve().parent != root
                                for name in ("journal.sqlite3", "browser", "worker.lock", "source.lock")):
        raise ValueError("Invalid home")
    return root


UPGRADES = {201, 202, 300, 301, 400, 401, 402}
TABLES = frozenset("""workspace_owner shared_agents journal_upgrades jobs job_links search_cursors
    profiles onboarding drafts queue grants applications external_scope preview_retry centers
    grant_scopes grant_context event_agent source_runs observations events worker worker_control changes""".split())
MAINTENANCE = "资料库版本或结构需要核实，历史未知。请先备份，由原主端执行 maintain。"
BUSY = "资料库正在写入或有未处理的日志，历史未知。请等写入结束再查，不要删除日志或重复申请。"
DAMAGED = "资料库不完整、损坏或不可读，历史未知。请检查权限并核对完整备份，勿新建空库重投。"


def existing(value):
    path = local(value).absolute()
    if not history041._root(path) or not history041._present(path/"journal.sqlite3"):
        raise ValueError("此位置没有已初始化的资料库，历史未知。请核对原路径；首次使用请明确建档。")
    return private_path(path)


def _layout(db):
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "journal_upgrades" not in names:
        raise ValueError(MAINTENANCE)
    versions = {r[0] for r in db.execute("SELECT version FROM journal_upgrades")}
    if versions != UPGRADES:
        raise ValueError(MAINTENANCE)
    if not TABLES <= names:
        raise ValueError(DAMAGED)


@contextlib.contextmanager
def query(root, ask=None, *, agent, environment):
    """Hold one read snapshot. No recovery, enrollment, schema writes or runtime locks."""
    path = root/"journal.sqlite3"
    try:
        if any(os.path.lexists(str(path)+tail) for tail in ("-journal", "-wal", "-shm")):
            raise ValueError(BUSY)
        with history041.readonly(path, factory=vault.Connection) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA temp_store=MEMORY")
            _layout(db)
            session040.attach(db, root, agent, environment, readonly=True)
            vault.attach(db, ask=ask)
            db.readonly = True
            yield db
    except (sqlite3.Error, OSError) as exc:
        busy = getattr(exc, "sqlite_errorcode", 0) in (5, 6) or "locked" in str(exc)
        raise ValueError(BUSY if busy else DAMAGED) from None
    except ValueError as exc:
        if str(exc) == history041.BLOCKED:
            raise ValueError(DAMAGED) from None
        raise


def grant_view(db):
    """List candidates only. Never unlock a profile, claim or authorize while querying."""
    if db.agent != db.owner or db.agent in session040.OFFICE or session040.package_host() in session040.OFFICE:
        return []
    rows = db.execute("""SELECT g.job_id,scope,expires,claimed AS in_progress
        FROM grants g JOIN grant_scopes USING(job_id) JOIN grant_context USING(job_id)
        JOIN queue q USING(job_id) JOIN drafts d ON d.hash=g.draft AND d.job_id=g.job_id
        WHERE binding=? AND g.expires>? AND typeof(g.expires)='integer' AND g.claimed IN (0,1)
        AND g.draft=q.draft AND length(g.nonce)>0
        AND ((scope='apply' AND q.state='simulated') OR (scope='center' AND q.state='center_preview'))
        AND g.job_id NOT IN (SELECT job_id FROM applications)
        AND g.job_id NOT IN (SELECT job_id FROM centers WHERE state='center_verify_only')
        AND NOT EXISTS(SELECT 1 FROM onboarding) ORDER BY expires""", (db.binding, stamp())).fetchall()
    if rows:
        try:
            session040.pin_live_home(db)
        except (OSError, ValueError):
            return []
    return [dict(row, executable=False, note="仅为待复核记录，执行前必须重新检查资格、材料、历史与本人授权")
            for row in rows]


def connect(root, ask=None, *, agent="library", environment="local", maintenance=False):
    if environment != "local":
        raise ValueError("云端或未知环境禁止连接资料库")
    path = root/"journal.sqlite3"
    if path.is_symlink() or path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("资料库不能使用链接")
    db = sqlite3.connect(root/"journal.sqlite3", timeout=8, factory=vault.Connection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA secure_delete=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA synchronous=FULL")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            session040.attach(db, root, agent, environment)
            if maintenance:
                session040.require_owner(db)
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='journal_upgrades'").fetchone():
                known = {r[0] for r in db.execute("SELECT version FROM journal_upgrades")}
                if known - UPGRADES:
                    raise ValueError("资料库版本未知，请使用匹配的原版本核实")
                if 402 in known:
                    # Earlier upgrade markers may be missing in legacy recovery fixtures.
                    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    if not TABLES <= tables:
                        raise ValueError(DAMAGED)
                elif db.agent != db.owner:
                    raise ValueError(MAINTENANCE)
            jobs.init(db)
    except BaseException:
        db.close()
        raise
    db.executescript("""
    BEGIN IMMEDIATE;
    CREATE TABLE IF NOT EXISTS profiles(
        revision INTEGER PRIMARY KEY, created INTEGER NOT NULL, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS onboarding(
        slot INTEGER PRIMARY KEY CHECK(slot=1), body TEXT NOT NULL);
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
    CREATE INDEX IF NOT EXISTS by_employer ON applications(company_key);
    CREATE TABLE IF NOT EXISTS external_scope(
        job_id INTEGER PRIMARY KEY REFERENCES applications(job_id),
        revision INTEGER REFERENCES profiles(revision), original TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS preview_retry(
        job_id INTEGER PRIMARY KEY REFERENCES jobs(id), attempts INTEGER NOT NULL,
        wait_cycles INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS centers(
        draft TEXT PRIMARY KEY REFERENCES drafts(hash), job_id INTEGER REFERENCES jobs(id),
        account TEXT NOT NULL, revision INTEGER NOT NULL, state TEXT NOT NULL,
        started INTEGER NOT NULL, checked INTEGER, proof TEXT);
    CREATE UNIQUE INDEX IF NOT EXISTS unresolved_center ON centers(account)
        WHERE state='center_verify_only';
    CREATE TABLE IF NOT EXISTS grant_scopes(
        job_id INTEGER PRIMARY KEY REFERENCES grants(job_id) ON DELETE CASCADE,
        scope TEXT NOT NULL CHECK(scope IN ('center','apply')));
    CREATE TABLE IF NOT EXISTS grant_context(
        job_id INTEGER PRIMARY KEY REFERENCES grants(job_id) ON DELETE CASCADE,
        binding TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS event_agent(
        seq INTEGER PRIMARY KEY REFERENCES events(seq) ON DELETE CASCADE, agent TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS source_runs(
        source TEXT PRIMARY KEY, successful INTEGER, attempts INTEGER NOT NULL DEFAULT 0,
        next_try INTEGER NOT NULL, result TEXT, paused INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS observations(
        job_id INTEGER PRIMARY KEY REFERENCES jobs(id), evidence TEXT, job_hash TEXT,
        url TEXT, checked INTEGER, source TEXT);
    CREATE TABLE IF NOT EXISTS events(
        seq INTEGER PRIMARY KEY, job_id INTEGER, at INTEGER, action TEXT, draft TEXT);
    CREATE TABLE IF NOT EXISTS worker(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), pid INTEGER, pulse INTEGER, state TEXT);
    CREATE TABLE IF NOT EXISTS worker_control(
        id INTEGER PRIMARY KEY CHECK(id=1), stopping INTEGER NOT NULL);
    INSERT OR IGNORE INTO worker_control VALUES(1,0);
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
    CREATE TRIGGER IF NOT EXISTS choice_added AFTER INSERT ON applications BEGIN
        UPDATE changes SET epoch=epoch+1;
    END;
    CREATE TRIGGER IF NOT EXISTS retry_new_input AFTER UPDATE ON jobs BEGIN
        DELETE FROM preview_retry WHERE job_id=NEW.id;
    END;
    CREATE TRIGGER IF NOT EXISTS retry_clear AFTER INSERT ON queue
    WHEN NEW.state <> 'hold' BEGIN
        DELETE FROM preview_retry WHERE job_id=NEW.job_id;
    END;
    CREATE TRIGGER IF NOT EXISTS preserve_center_pending BEFORE UPDATE ON queue
    WHEN OLD.state='center_verify_only' AND EXISTS(
        SELECT 1 FROM centers WHERE job_id=OLD.job_id AND state='center_verify_only')
    BEGIN
        SELECT RAISE(IGNORE);
    END;
    COMMIT;
    """)
    try:
        vault.attach(db, ask=ask)
        # Old grants have no action scope. Never apply a new version under prior consent.
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS journal_upgrades(version INTEGER PRIMARY KEY)")
            if db.execute("INSERT OR IGNORE INTO journal_upgrades VALUES(201)").rowcount:
                db.execute("DELETE FROM grants")
                # Preserve previous employer reviews even on databases predating the flag.
                ids = db.execute("""SELECT DISTINCT id FROM jobs JOIN events ON jobs.id=events.job_id
                                    WHERE action='employer_reviewed'""").fetchall()
                for (jid,) in ids:
                    job = jobs.get(db, jid)
                    job.pop("id")
                    job["employer_reviewed"] = True
                    db.execute("UPDATE jobs SET body=? WHERE id=?", (pack(job), jid))
            if db.execute("INSERT OR IGNORE INTO journal_upgrades VALUES(202)").rowcount:
                db.execute("DELETE FROM grants")
                jobs.reindex_codes(db)
            db.execute("INSERT OR IGNORE INTO journal_upgrades VALUES(300)")
            if db.execute("INSERT OR IGNORE INTO journal_upgrades VALUES(301)").rowcount:
                # Evidence, contracts and visible approval changed. Keep all historical
                # drafts and pending write intents available for read-only verification.
                db.execute("DELETE FROM grants")
                db.execute("DELETE FROM observations")
                db.execute("""UPDATE queue SET state='review',fingerprint=NULL,
                              reason='版本已升级，请重新核实公告并预演'
                              WHERE state IN ('simulated','center_preview')
                              AND job_id NOT IN (SELECT job_id FROM applications)""")
            if db.execute("INSERT OR IGNORE INTO journal_upgrades VALUES(400)").rowcount:
                db.execute("DELETE FROM grants")
            if db.execute("INSERT OR IGNORE INTO journal_upgrades VALUES(401)").rowcount:
                db.execute("DELETE FROM grants")
            if db.execute("INSERT OR IGNORE INTO journal_upgrades VALUES(402)").rowcount:
                db.execute("DELETE FROM grants")
            _layout(db)
            db.execute("DELETE FROM grants WHERE typeof(expires)<>'integer' OR expires<=?", (stamp(),))
            if db.owner in session040.OFFICE:
                db.execute("DELETE FROM grants")
            db.execute("""DELETE FROM grants WHERE job_id NOT IN (SELECT job_id FROM grant_scopes)
                          OR job_id NOT IN (SELECT job_id FROM grant_context)""")
        history041.remember(db)
    except BaseException:
        db.close()
        raise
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
        # The kernel lock proves there is no other live worker in this data directory.
        # Never reuse an authority claimed by a process that exited abnormally.
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE worker_control SET stopping=0")
            for jid, key in db.execute("SELECT job_id,draft FROM grants WHERE claimed=1").fetchall():
                if not db.execute("SELECT 1 FROM applications WHERE job_id=?", (jid,)).fetchone():
                    mark(db, jid, "hold_live", "执行中断，请核对现场后重新预演和授权", key=key)
            db.execute("DELETE FROM grants WHERE claimed=1 OR expires<=?", (stamp(),))
        stop = threading.Event()
        db._worker_stop = stop

        def pulse(conn, state):
            with conn:
                conn.execute("INSERT OR REPLACE INTO worker VALUES(1,?,?,?)",
                             (os.getpid(), stamp(), state))

        def beat():
            with contextlib.closing(sqlite3.connect(root/"journal.sqlite3", timeout=4)) as conn:
                while not stop.wait(10):
                    with contextlib.suppress(sqlite3.OperationalError):
                        if stopping(conn):
                            stop.set()
                            return
                        pulse(conn, "active")

        pulse(db, "active")
        thread = threading.Thread(target=beat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()
            db._worker_stop = None
            db.rollback()
            pulse(db, "stopped")


def event(db, jid, action, key=None):
    seq = db.execute("INSERT INTO events(job_id,at,action,draft) VALUES(?,?,?,?)",
                     (jid, stamp(), action, key)).lastrowid
    db.execute("INSERT INTO event_agent VALUES(?,?)", (seq, db.agent))


def stopping(db):
    return bool(db.execute("SELECT stopping FROM worker_control WHERE id=1").fetchone()[0])


def request_stop(db):
    with db:
        db.execute("UPDATE worker_control SET stopping=1 WHERE id=1")
        db.execute("DELETE FROM grants")
        event(db, None, "revoked")
    return {"stop_requested": True, "grants": 0}


def confirm(db, profile, *, staged=None):
    errors = resume.validate(profile)
    if errors:
        raise ValueError(" / ".join(errors))
    with db:
        db.execute("BEGIN IMMEDIATE")
        if staged is not None:
            pending = db.execute("SELECT body FROM onboarding WHERE slot=1").fetchone()
            if not pending or digest(pending[0]) != staged:
                raise ValueError("草稿已更新，请重新核对")
        revision = db.execute("SELECT coalesce(max(revision),0)+1 FROM profiles").fetchone()[0]
        body = vault.seal(db, f"profile:{revision}", pack(profile))
        db.execute("INSERT INTO profiles VALUES(?,?,?)", (revision, stamp(), body))
        db.execute("DELETE FROM onboarding")
        db.execute("DELETE FROM preview_retry")
        db.execute("DELETE FROM grants")
        db.execute("""DELETE FROM queue WHERE job_id NOT IN (SELECT job_id FROM applications)
                      AND job_id NOT IN (SELECT job_id FROM centers WHERE state='center_verify_only')""")
        event(db, None, "profile_confirmed")
        return {"revision": revision, "grants": 0}


def current(db):
    row = db.execute("SELECT revision,body FROM profiles ORDER BY revision DESC LIMIT 1").fetchone()
    if not row:
        raise ValueError("No confirmed profile. Run init or parse, review, then confirm.")
    return row[0], json.loads(vault.open_text(db, f"profile:{row[0]}", row[1]))


def save_snapshot(db, data):
    key = digest(data)
    body = vault.seal(db, f"draft:{key}", pack(data))
    db.execute("INSERT OR IGNORE INTO drafts VALUES(?,?,?,?)",
               (key, data["job"]["id"], stamp(), body))
    return key


def draft(db, key):
    row = db.execute("SELECT body FROM drafts WHERE hash=?", (key,)).fetchone()
    data = json.loads(vault.open_text(db, f"draft:{key}", row[0])) if row else None
    if data is None or digest(data) != key:
        raise ValueError("Missing or altered preview")
    return data


def mark(db, jid, state, reason="", fingerprint=None, key=None):
    db.execute("INSERT OR REPLACE INTO queue VALUES(?,?,?,?,?,?)",
               (jid, state, fingerprint, reason, key, stamp()))
    event(db, jid, state, key)


def status(db):
    row = db.execute("SELECT * FROM worker").fetchone()
    pulse = dict(row) if row else {}
    if pulse.get("state") == "active" and stamp() - pulse["pulse"] > 35:
        pulse["state"] = "stale"
    return {"version": VERSION, "worker": pulse, "platform": db.agent, "owner": db.owner,
            "preview_retries": dict(db.execute("""SELECT CASE WHEN attempts<3 THEN 'waiting'
                        ELSE 'paused' END AS phase,count(*) FROM preview_retry GROUP BY phase""")),
            "protection": vault.mode(db),
            "pending_profile": bool(db.execute("SELECT 1 FROM onboarding").fetchone()),
            "centers": dict(db.execute("SELECT state,count(*) FROM centers GROUP BY state")),
            "profile_revision": db.execute("SELECT max(revision) FROM profiles").fetchone()[0],
            "jobs": db.execute("SELECT count(*) FROM jobs").fetchone()[0],
            "queue": dict(db.execute("SELECT state,count(*) FROM queue GROUP BY state")),
            "applications": dict(db.execute("SELECT state,count(*) FROM applications GROUP BY state")),
            "active_grants": (sum(not row["in_progress"] for row in grant_view(db))
                                if getattr(db, "readonly", False) else db.execute("SELECT count(*) FROM grants WHERE claimed=0 AND expires>?",
                                        (stamp(),)).fetchone()[0])}


def history(db, detailed=False):
    rows = db.execute("""SELECT q.job_id,q.state,q.changed,q.reason,q.draft,
                         a.started,a.checked,a.receipt FROM queue q LEFT JOIN applications a
                         ON q.job_id=a.job_id ORDER BY q.changed DESC,q.job_id""")
    report = []
    for row in rows:
        item = dict(row)
        snapshot = draft(db, row["draft"]) if detailed and row["draft"] else None
        job = snapshot["job"] if snapshot else jobs.get(db, row["job_id"])
        item.update({k: job[k] for k in ("company", "city", "title")})
        if detailed:
            item["snapshot"] = snapshot
            if item["receipt"]:
                item["receipt"] = vault.open_text(db, f"receipt:{row['job_id']}", item["receipt"])
        else:
            item["has_receipt"] = bool(item.pop("receipt"))
        report.append(item)
    return report
