"""Optional local authenticated encryption. No secrets are accepted from CLI arguments."""
import base64
import getpass
import os
import sqlite3
import sys
import warnings

PREFIX = "CAMPUS-AE1:"
_VERSION = 0x43415631
_CELLS = (
    ("profiles", "revision", "body", "profile"),
    ("drafts", "hash", "body", "draft"),
    ("applications", "job_id", "receipt", "receipt"),
    ("onboarding", "slot", "body", "onboarding"),
)
_DAMAGED = "加密配置不完整或已变化，已停止读写。请重新打开或恢复完整备份。"
_FAILED = "无法解密，请核对口令、系统用户、原始资料库和文件完整性。"


class Connection(sqlite3.Connection):
    """Keep the unlocked cipher scoped to the current connection."""

    def close(self):
        self._cipher = self._ask = None
        super().close()


def _crypto():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    except (ImportError, OSError):
        raise ValueError("资料加密需要 cryptography。请经本人同意后在独立环境用 --prepare --feature encryption 安装，勿在全局环境执行 pip install。") from None
    return AESGCM, Scrypt


def _prompt(prompt):
    if not sys.stdin or not sys.stdin.isatty() or not sys.stderr or not sys.stderr.isatty():
        raise ValueError("请在本人交互终端或本地界面输入口令")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt)


def _derive(ask, salt, creating):
    _, scrypt = _crypto()
    try:
        secret = ask("设置资料库口令（至少 12 个字符） > " if creating else "输入资料库口令 > ")
        repeat = ask("再次输入资料库口令 > ") if creating and secret else secret
    except Exception:
        raise ValueError("无法安全读取口令，请使用本人交互终端或本地界面") from None
    if not isinstance(secret, str) or len(secret.strip()) < 12 or secret != repeat:
        raise ValueError("口令为空、少于 12 个字符或两次输入不一致")
    try:
        return scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(secret.encode("utf-8"))
    except Exception:
        raise ValueError("scrypt 密钥派生失败，请检查本机加密库和可用内存") from None


def _dpapi(data, protect):
    """Only a random per-database key reaches the current user's Windows DPAPI."""
    if os.name != "nt":
        raise ValueError("DPAPI 仅适用于原 Windows 用户。跨平台请新建口令保护库。")
    import ctypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("ptr", ctypes.c_void_p)]

    # LOAD_LIBRARY_SEARCH_SYSTEM32. Do not resolve a DLL in an untrusted working directory.
    crypt = ctypes.WinDLL("crypt32.dll", winmode=0x800)
    free = ctypes.WinDLL("kernel32.dll", winmode=0x800).LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    ptr = ctypes.POINTER(Blob)
    fn.argtypes = [ptr, ctypes.c_void_p, ptr, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ptr]
    fn.restype = ctypes.c_int
    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buf))
    output = Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN, without CRYPTPROTECT_LOCAL_MACHINE.
        if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
            raise ValueError("当前 Windows 用户无法保护或读取本库密钥")
        return ctypes.string_at(output.ptr, output.size)
    finally:
        ctypes.memset(source.ptr, 0, source.size)
        if output.ptr:
            ctypes.memset(output.ptr, 0, output.size)
            free(output.ptr)


def _seal(cipher, label, text):
    nonce = os.urandom(12)
    encrypted = cipher.encrypt(nonce, text.encode("utf-8"), (PREFIX + label).encode("utf-8"))
    return PREFIX + base64.b64encode(nonce + encrypted).decode("ascii")


def _open(cipher, label, text):
    try:
        if not text.startswith(PREFIX):
            raise ValueError
        raw = base64.b64decode(text[len(PREFIX):], validate=True)
        return cipher.decrypt(raw[:12], raw[12:], (PREFIX + label).encode("utf-8")).decode("utf-8")
    except Exception:
        raise ValueError(_FAILED) from None


def _metadata(db, scan=False):
    """A marker plus write guards survive accidental deletion of the key table."""
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name GLOB 'campus_vault*'").fetchone():
            raise ValueError(_DAMAGED)
        if scan:
            for table, _, column, _ in _CELLS:
                if db.execute(f"SELECT 1 FROM {table} WHERE {column} GLOB ? LIMIT 1",
                              (PREFIX + "*",)).fetchone():
                    raise ValueError(_DAMAGED)
        return None
    if version != _VERSION:
        raise ValueError(_DAMAGED)
    try:
        row = db.execute("SELECT method,material,verifier FROM campus_vault WHERE id=1").fetchone()
        guards = db.execute("""SELECT count(*) FROM sqlite_master WHERE type='trigger'
                               AND name GLOB 'campus_vault_*'""").fetchone()[0]
    except sqlite3.Error:
        raise ValueError(_DAMAGED) from None
    if (guards != 2 * len(_CELLS) or not row or row[0] not in ("passphrase", "dpapi")
            or not isinstance(row[1], bytes) or not row[1] or not isinstance(row[2], str)
            or not row[2].startswith(PREFIX) or (row[0] == "passphrase" and len(row[1]) != 16)):
        raise ValueError(_DAMAGED)
    return tuple(row)


def attach(db, ask=None):
    if not isinstance(db, Connection):
        raise ValueError("资料库需要使用 vault.Connection")
    db._metadata = _metadata(db, scan=True)
    db._ask = ask if ask is not None else _prompt
    db._cipher = None


def mode(db):
    meta = _metadata(db)
    if not hasattr(db, "_metadata") or db._metadata != meta:
        raise ValueError(_DAMAGED)
    return meta[0] if meta else "plain"


def _unlock(db):
    if db._cipher is None:
        aes, _ = _crypto()
        method, material, verifier = db._metadata
        key = _derive(db._ask, material, False) if method == "passphrase" else _dpapi(material, False)
        if len(key) != 32:
            raise ValueError(_FAILED)
        cipher = aes(key)
        if _open(cipher, "verify:" + method, verifier) != "campus-apply":
            raise ValueError(_FAILED)
        db._cipher = cipher
    return db._cipher


def seal(db, label, text):
    if mode(db) == "plain":
        if text.startswith(PREFIX):
            raise ValueError(_FAILED)
        return text
    return _seal(_unlock(db), label, text)


def open_text(db, label, text):
    if mode(db) == "plain":
        if text.startswith(PREFIX):
            raise ValueError(_FAILED)
        return text
    return _open(_unlock(db), label, text)


def _migrate(db, cipher):
    counts = {}
    for table, pk, column, label in _CELLS:
        rows = db.execute(f"SELECT {pk} FROM {table} WHERE {column} IS NOT NULL").fetchall()
        for (row_id,) in rows:
            text = db.execute(f"SELECT {column} FROM {table} WHERE {pk}=?", (row_id,)).fetchone()[0]
            if not isinstance(text, str) or text.startswith(PREFIX):
                raise ValueError(_DAMAGED)
            context = f"{label}:{row_id}"
            encoded = _seal(cipher, context, text)
            if _open(cipher, context, encoded) != text:
                raise ValueError(_FAILED)
            db.execute(f"UPDATE {table} SET {column}=? WHERE {pk}=?", (encoded, row_id))
        counts[table] = len(rows)
        # Refuse accidental plaintext writes from an older client or stale worker.
        for operation in ("INSERT", "UPDATE"):
            db.execute(f"""CREATE TRIGGER campus_vault_{table}_{operation} BEFORE {operation} ON {table}
                WHEN NEW.{column} IS NOT NULL AND NEW.{column} NOT GLOB '{PREFIX}*'
                BEGIN SELECT RAISE(ABORT,'protected column'); END""")
    return counts


def enable(db, mode, *, confirmed=False):
    """One-way, explicitly confirmed migration. Caller holds the worker lock."""
    if confirmed is not True or mode not in ("dpapi", "passphrase"):
        raise ValueError("启用资料保护需要本人明确确认和指定模式")
    if db.in_transaction or not hasattr(db, "_metadata") or db._metadata is not None:
        raise ValueError("请使用空闲、未启用加密的资料库")
    aes, _ = _crypto()
    if mode == "passphrase":
        material = os.urandom(16)
        key = _derive(db._ask, material, True)
    else:
        key = os.urandom(32)
        material = _dpapi(key, True)
        if _dpapi(material, False) != key:
            raise ValueError(_FAILED)
    cipher = aes(key)
    verifier = _seal(cipher, "verify:" + mode, "campus-apply")
    journal = db.execute("PRAGMA journal_mode").fetchone()[0]
    on_disk = bool(db.execute("PRAGMA database_list").fetchone()[2])
    if on_disk and journal not in ("delete", "truncate"):
        raise ValueError("请在默认 SQLite 回滚日志模式中迁移")
    if db.execute("PRAGMA secure_delete=ON").fetchone()[0] != 1:
        raise ValueError("当前 SQLite 不支持 secure_delete")
    with db:
        db.execute("BEGIN EXCLUSIVE")
        if _metadata(db, scan=True):
            raise ValueError(_DAMAGED)
        db.execute("""CREATE TABLE campus_vault(
            id INTEGER PRIMARY KEY CHECK(id=1), method TEXT NOT NULL,
            material BLOB NOT NULL, verifier TEXT NOT NULL)""")
        db.execute("INSERT INTO campus_vault VALUES(1,?,?,?)", (mode, material, verifier))
        counts = _migrate(db, cipher)
        revoked = db.execute("DELETE FROM grants").rowcount
        db.execute(f"PRAGMA user_version={_VERSION}")
        metadata = _metadata(db)
    db._metadata, db._cipher = metadata, cipher
    return {"protection": mode, "migrated": counts, "revoked": revoked}
