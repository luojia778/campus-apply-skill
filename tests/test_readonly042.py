"""CLI integration tests for read-only snapshots and office guidance."""
from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_workflow import ledger, jobs, workflow
import setup_skill
import vault


def snapshot(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).digest() if p.is_file() else None
            for p in folder.rglob("*")}


class ReadOnly(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.user = Path(tmp.name).resolve()
        self.root = self.user/"虚构 库"
        self.path = self.root/"journal.sqlite3"
        env = patch.dict(os.environ, HOME=str(self.user), USERPROFILE=str(self.user))
        env.start()
        self.addCleanup(env.stop)

    def call(self, *args, host="doubao", ok=True):
        result = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8",
                                 str(ledger.BASE/"scripts/campus.py"), "--platform", host,
                                 "--environment", "local", "--home", self.root, *args],
                                cwd=self.user, capture_output=True, encoding="utf8", timeout=45)
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
        return json.loads(result.stdout if ok else result.stderr)

    def seed(self, host="doubao"):
        self.root.mkdir()
        with closing(ledger.connect(self.root, agent=host)) as db:
            ledger.confirm(db, ledger.read(ledger.ASSETS/"profile.json"))
            with db:
                jobs.ingest(db, ledger.read(ledger.ASSETS/"jobs.json"))
            workflow.run(db, self.root)

    def test_missing_old_incomplete_and_corrupt_not_empty_history(self):
        self.assertIn("历史未知", self.call("status", ok=False)["error"])
        self.assertFalse(self.root.exists())
        self.seed()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM journal_upgrades WHERE version=402")
        before = snapshot(self.user)
        self.assertIn("maintain", self.call("brief", ok=False)["error"])
        self.assertEqual(before, snapshot(self.user))
        self.call("maintain")
        self.assertEqual(self.call("brief")["jobs"], 3)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE events")
        before = snapshot(self.user)
        self.assertIn("历史未知", self.call("history", ok=False)["error"])
        self.assertEqual(before, snapshot(self.user))
        self.path.write_bytes(b"broken fixture")
        before = snapshot(self.user)
        self.assertIn("历史未知", self.call("status", ok=False)["error"])
        self.assertEqual(before, snapshot(self.user))

    def test_official_resume_and_all_read_paths_preserve_stale_grant(self):
        self.seed()
        with closing(ledger.connect(self.root, agent="doubao")) as db, db:
            key = db.execute("SELECT draft FROM queue WHERE job_id=1").fetchone()[0]
            db.execute("INSERT INTO grants VALUES(?,?,?,?,0)", (1, key, "fixture", ledger.stamp()+300))
            db.execute("INSERT INTO grant_scopes VALUES(1,'apply')")
            db.execute("INSERT INTO grant_context VALUES(1,?)", (db.binding,))
        before = snapshot(self.user)
        with ledger.query(self.root, agent="doubao", environment="local") as db:
            self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM grants")
        self.assertEqual(self.call("grants"), [])
        status = self.call("status")
        self.assertIn("维护提示", status)
        self.assertEqual(status["active_grants"], 0)
        self.assertEqual(self.call("todos")[0]["job_id"], 3)
        brief = self.call("ask", "查看进度")
        self.assertEqual(brief["items"][0]["job_id"], 3)
        self.assertEqual(brief["items"][0]["状态"], "待核实")
        for args in (("brief",), ("history",), ("events",), ("jobs",), ("screen",),
                     ("ask", "筛选岗位"), ("profile",), ("show", "1")):
            self.call(*args)
        self.assertEqual(before, snapshot(self.user))
        history = self.call("history")
        self.call("maintain")
        self.assertEqual(history, self.call("history"))
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro", uri=True)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM grants").fetchone()[0], 0)

    def test_uncommitted_writer_and_sidecars_are_left_alone(self):
        self.seed()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE queue SET state='hold'")
            before = snapshot(self.user)
            self.assertIn("写入", self.call("status", ok=False)["error"])
            self.assertTrue(db.in_transaction)
            self.assertEqual(before, snapshot(self.user))
            db.rollback()
        self.assertEqual(self.call("brief")["queue"]["simulated"], 1)
        for suffix in ("-wal", "-shm"):
            other = Path(str(self.path)+suffix)
            other.write_bytes(b"sidecar")
            before = snapshot(self.user)
            self.call("jobs", ok=False)
            self.assertEqual(before, snapshot(self.user))
            other.unlink()

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "optional encryption")
    def test_encrypted_query_preserves_vault_and_access(self):
        self.seed()
        ask = lambda _: "synthetic-local-passphrase"
        with closing(ledger.connect(self.root, agent="doubao", ask=ask)) as db:
            vault.enable(db, "passphrase", confirmed=True)
        before = snapshot(self.user)
        self.assertEqual(self.call("status")["protection"], "passphrase")
        self.assertEqual(self.call("brief")["jobs"], 3)
        self.call("screen", ok=False)
        self.call("status", host="qwen", ok=False)
        with ledger.query(self.root, ask=ask, agent="doubao", environment="local") as db:
            self.assertEqual(ledger.current(db)[0], 1)
        self.assertEqual(before, snapshot(self.user))

    def test_office_offline_capabilities_without_optional_modules(self):
        for host in ("doubao", "workbuddy"):
            data = self.call("doctor", host=host)
            self.assertIn("可用", data["功能检查"]["基础离线"])
            self.assertIn("不支持", data["功能检查"]["浏览器"])
            self.assertFalse(data["runtime_ready"])
            self.assertFalse(data["optional_modules"]["pypdf"])
            self.assertIn("不能解锁", self.call("ask", "允许授权提交", host=host)["next"])
            for feature in ("pdf", "browser"):
                with self.assertRaises(ValueError):
                    setup_skill.prepare(feature=feature, agent=host)
        self.assertFalse(self.root.exists())
