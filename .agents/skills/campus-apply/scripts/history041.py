"""A bounded, read-only history check for local live enrollment. No directory crawl."""
from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path
import sqlite3
import stat

from platforms040 import PLATFORMS

BLOCKED = "其他已知资料库不可安全读取或归属不明。暂停授权，请恢复原库并由本人核实历史。"
CONFLICT = "另一资料库有已投、待核验或未完成授权。请优先使用原库，核实官网与志愿记录。禁止换库重投。"


def _present(path, folder=False):
    try:
        item = path.lstat()
    except FileNotFoundError:
        return False
    if (getattr(item, "st_file_attributes", 0) & 1024 or
            not (stat.S_ISDIR(item.st_mode) if folder else stat.S_ISREG(item.st_mode) and item.st_nlink == 1)):
        raise ValueError(BLOCKED)
    return True


def _root(path):
    if not path.is_absolute() or str(path).startswith(("\\\\", "//")) or ".." in path.parts:
        raise ValueError(BLOCKED)
    for parent in (*reversed(path.parents), path):
        if not _present(parent, folder=True):
            return False
    if path.resolve() != path:
        raise ValueError(BLOCKED)
    return True


def _defaults():
    yield Path.home()/".campus-apply"
    for name in PLATFORMS:
        if name != "codex":
            yield Path.home()/(".campus-apply-" + name)


def _index():
    return Path.home()/".campus-apply-journals-v1"


def _key(root):
    return hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()


def remember(db):
    """Record only custom CLI roots with protected history, never profile or job data."""
    if db.agent == "library" or db.agent != db.owner or db.root in _defaults():
        return
    if not db.execute("""SELECT EXISTS(SELECT 1 FROM applications)
                       OR EXISTS(SELECT 1 FROM centers WHERE state='center_verify_only')""").fetchone()[0]:
        return
    index = _index()
    index.mkdir(mode=0o700, exist_ok=True)
    if not _root(index):
        raise ValueError(BLOCKED)
    entry = index/_key(db.root)
    raw = str(db.root).encode("utf-8")
    try:
        fd = os.open(entry, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        if not _present(entry) or entry.stat().st_size != len(raw) or entry.read_bytes() != raw:
            raise ValueError(BLOCKED)
    else:
        with os.fdopen(fd, "wb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())


def candidates():
    for root in _defaults():
        yield root, False
    configured = os.environ.get("CAMPUS_APPLY_HOME")
    if configured:
        yield Path(configured).expanduser(), False
    index = _index()
    if _root(index):
        for entry in index.iterdir():
            if not _present(entry) or entry.stat().st_size > 32768:
                raise ValueError(BLOCKED)
            root = Path(entry.read_text(encoding="utf-8"))
            if _key(root) != entry.name:
                raise ValueError(BLOCKED)
            yield root, True


@contextmanager
def readonly(path, *, factory=sqlite3.Connection):
    # A read-only SQLite connection can still create WAL sidecars. Require a
    # quiescent rollback journal, and never try recovery on a different ledger.
    for suffix in ("-wal", "-shm", "-journal"):
        if _present(Path(str(path)+suffix)):
            raise ValueError(BLOCKED)
    with path.open("rb") as file:
        header = file.read(20)
        if header[:16] != b"SQLite format 3\x00" or header[18:] != b"\x01\x01":
            raise ValueError(BLOCKED)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=0.5, factory=factory)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("BEGIN")
        yield conn


def browser_owner(root):
    path = root/"journal.sqlite3"
    if not _present(path):
        return None
    with readonly(path) as conn:
        row = conn.execute("SELECT agent FROM workspace_owner WHERE id=1").fetchone()
        if not row:
            raise ValueError(BLOCKED)
        return row[0]


def _inspect(path):
    with readonly(path) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"applications", "jobs"} <= tables:
            raise ValueError(BLOCKED)
        if conn.execute("SELECT 1 FROM applications LIMIT 1").fetchone():
            raise ValueError(CONFLICT)
        for table, where in (("centers", "state='center_verify_only'"),
                             ("queue", "state IN ('center_verify_only','verify_only','hold_live')"),
                             ("grants", "claimed=1 OR expires>strftime('%s','now')")):
            if table in tables and conn.execute(f"SELECT 1 FROM {table} WHERE {where} LIMIT 1").fetchone():
                raise ValueError(CONFLICT)


def verify_other_journals(db):
    """Called before requesting consent, inside enrollment and again at consumption."""
    try:
        seen = {db.root}
        for root, required in candidates():
            if root in seen:
                continue
            path = root/"journal.sqlite3"
            if not _root(root) or not _present(path):
                if required:
                    raise ValueError(BLOCKED)
                continue
            _inspect(path)
            seen.add(root)
    except (OSError, sqlite3.Error, UnicodeError) as exc:
        raise ValueError(BLOCKED) from exc
