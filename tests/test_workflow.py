"""Exercise local transactions and CLI behavior without contacting any service."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT/".agents"/"skills"/"campus-apply"
SCRIPTS = SKILL/"scripts"
sys.path.insert(0, str(SCRIPTS))

import campus
import jobs
import ledger
import workflow
from test_webforms import contract, HOST


class Journal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = ledger.connect(self.root)
        self.addCleanup(self.db.close)
        self.profile = ledger.read(SKILL/"assets/profile.json")
        ledger.confirm(self.db, self.profile)
        self.items = ledger.read(SKILL/"assets/jobs.json")
        with self.db:
            jobs.ingest(self.db, self.items)

    def test_queue_isolation_and_progress(self):
        with patch.object(workflow.resume, "tailor", side_effect=ValueError("unavailable")):
            results = workflow.run(self.db, self.root)
        self.assertEqual([r["state"] for r in results], ["hold", "rejected", "review"])
        again = workflow.run(self.db, self.root)
        self.assertEqual([i["job_id"] for i in again], [1])
        self.assertEqual(again[0]["state"], "simulated")
        self.assertEqual(workflow.run(self.db, self.root), [])
        self.assertEqual(ledger.status(self.db)["applications"], {})

    def test_protect_cross_platform_and_reopen(self):
        workflow.protect(self.db, 1)
        with self.db:
            jobs.ingest(self.db, [dict(self.items[0], url="https://example.org/other")])
        with self.assertRaises(ValueError):
            workflow.protect(self.db, 1)
        self.db.close()
        conn = ledger.connect(self.root)
        self.addCleanup(conn.close)
        self.assertTrue(workflow.preview(conn, 1)["protected"])
        self.assertEqual(ledger.status(conn)["applications"], {"external": 1})

    def test_no_authorization_no_browser(self):
        with patch.object(workflow.webforms, "live") as live:
            with self.assertRaisesRegex(ValueError, "grant"):
                workflow.submit(self.db, self.root, 1)
            self.assertEqual(workflow.run(self.db, self.root, True), [])
            key = workflow.preview(self.db, 1)["preview"]
            with self.assertRaises(ValueError):
                workflow.authorize(self.db, 1, key, 1)
            live.assert_not_called()

    def fake_grant(self):
        # Mock only the reserved-example-host prohibition in this isolated journal.
        form = contract()
        self.profile.update(name="虚构测试", email="person@example.org", phone="00000",
                            education=[], projects=[], internships=[], awards=[], certificates=[])
        ledger.confirm(self.db, self.profile)
        item = dict(self.items[0], title="隔离演示岗位", company="演示实验室",
                    url=HOST+"/demo", job_code=form["code"])
        with self.db:
            self.jid = jobs.ingest(self.db, [item])["ids"][0]
        self.form = form
        self.item = item
        key = workflow.preview(self.db, self.jid, form)["preview"]
        with self.assertRaisesRegex(ValueError, "Demo"):
            workflow.ready(self.db, self.jid, key)
        for name in ("stdin", "stdout"):
            # Replace stream objects as some test runners wrap their methods.
            ctx = patch.object(sys, name, io.StringIO())
            stream = ctx.start()
            self.addCleanup(ctx.stop)
            stream.isatty = lambda: True
        substitute = patch.object(workflow, "urlsplit")
        substitute.start().return_value.hostname = "fixture.local"
        self.addCleanup(substitute.stop)
        with patch("builtins.input", return_value="AUTHORIZE " + key[:12]):
            workflow.authorize(self.db, self.jid, key, 1)
        return key

    def test_preflight_revocation_uses_fresh_connection(self):
        self.fake_grant()

        def cancel(*args, preflight):
            preflight()
            other = ledger.connect(self.root)
            try:
                workflow.revoke(other)
            finally:
                other.close()
            preflight()
            self.fail("revoked permission accepted")

        with patch.object(workflow.webforms, "live", side_effect=cancel):
            with self.assertRaisesRegex(ValueError, "revoked"):
                workflow.submit(self.db, self.root, self.jid)
        self.assertFalse(workflow.one(self.db, self.jid))

    def test_expiry_and_claim(self):
        self.fake_grant()
        with patch.object(ledger, "stamp", return_value=ledger.stamp()+61):
            with self.assertRaisesRegex(ValueError, "expired"):
                workflow.permission(self.db, self.jid)
        with self.db:
            self.db.execute("UPDATE grants SET claimed=1")
        with self.assertRaises(ValueError):
            workflow.permission(self.db, self.jid)
        self.assertEqual(workflow.run(self.db, self.root, live=True), [])

    def test_job_updates_invalidate_permission(self):
        self.fake_grant()
        with self.db:
            jobs.ingest(self.db, [dict(self.item, jd="岗位发生变化")])
        self.assertEqual(ledger.status(self.db)["active_grants"], 0)
        self.assertEqual(ledger.history(self.db)[0]["state"], "review")

    def test_profile_change_and_limit(self):
        key = self.fake_grant()
        with self.db:
            for n in ("a", "b"):
                other = dict(self.item, job_code=n, title="其他示例" + n, url=HOST + "/" + n)
                jobs.ingest(self.db, [other])
        workflow.protect(self.db, self.jid + 1)
        workflow.protect(self.db, self.jid + 2)
        with self.assertRaisesRegex(ValueError, "limit"):
            workflow.ready(self.db, self.jid, key)
        ledger.confirm(self.db, self.profile)
        self.assertEqual(ledger.status(self.db)["active_grants"], 0)

    def test_crash_after_guard_then_verify_without_second_click(self):
        self.fake_grant()

        def interrupted(job, form, plan, user_dir, guard, preflight):
            preflight()
            guard()
            other = ledger.connect(self.root)
            try:
                self.assertEqual(workflow.one(other, self.jid)["state"], "verify_only")
                self.assertEqual(ledger.status(other)["active_grants"], 0)
            finally:
                other.close()
            raise KeyboardInterrupt

        with patch.object(workflow.webforms, "live", side_effect=interrupted) as browser:
            with self.assertRaises(KeyboardInterrupt):
                workflow.submit(self.db, self.root, self.jid)
            with self.assertRaises(ValueError):
                workflow.submit(self.db, self.root, self.jid)
            self.assertEqual(browser.call_count, 1)
        with patch.object(workflow.webforms, "verify", side_effect=[
                {"verified": False, "receipt": ""}, {"verified": True, "receipt": "DEMO-123"}]):
            self.assertEqual(workflow.verify(self.db, self.root, self.jid)["state"], "verify_only")
            self.assertEqual(workflow.verify(self.db, self.root, self.jid)["state"], "verified")
        self.assertNotIn("DEMO-123", str(ledger.history(self.db)))
        self.assertIn("DEMO-123", str(ledger.history(self.db, True)))

    def test_kernel_lock_crash_recovery_and_sql_rollback(self):
        code = """
import ledger, os, sys
from pathlib import Path
root = Path(sys.argv[1])
with ledger.lock(root):
    db = ledger.connect(root)
    db.execute("INSERT INTO events(at,action) VALUES(0,'uncommitted')")
    os._exit(23)
"""
        cmd = [sys.executable, "-B", "-c", code, str(self.root)]
        with ledger.lock(self.root):
            busy = subprocess.run(cmd, cwd=SCRIPTS, capture_output=True)
            self.assertIn(b"Another worker", busy.stderr)
        self.assertEqual(subprocess.run(cmd, cwd=SCRIPTS).returncode, 23)
        with ledger.worker(self.root, self.db):
            self.assertIsNone(self.db.execute("SELECT 1 FROM events WHERE action='uncommitted'").fetchone())
            self.assertEqual(ledger.status(self.db)["worker"]["state"], "active")
        self.assertEqual(ledger.status(self.db)["worker"]["state"], "stopped")

    def test_idle_backoff_ignores_heartbeat(self):
        with patch.object(workflow, "run", return_value=[]) as run, \
                patch.object(workflow.time, "sleep", side_effect=[None, None, KeyboardInterrupt]) as wait:
            with self.assertRaises(KeyboardInterrupt):
                workflow.watch(self.db, self.root, 10)
        self.assertEqual([c.args[0] for c in wait.call_args_list], [10, 20, 40])
        run.assert_called_once()

    def test_private_paths(self):
        with self.assertRaises(ValueError):
            ledger.private_path(SKILL/"assets"/"unsafe.json")
        with self.assertRaises(ValueError):
            ledger.read("//example.invalid/share/fixture")
        path = self.root/"result.json"
        ledger.write_new(path, [])
        with self.assertRaises(FileExistsError):
            ledger.write_new(path, [1])
        self.assertEqual(ledger.read(path), [])


class Cli(unittest.TestCase):
    def test_demo_does_not_touch_selected_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root/"results.json"
            with patch("socket.socket.connect", side_effect=AssertionError("network")), \
                    patch.object(ledger, "home_path", side_effect=AssertionError("user database")):
                result = campus.demo(output)
            self.assertEqual(len(ledger.read(output)), 3)
            self.assertEqual(len(result["todos"]), 1)
            self.assertEqual(result["summary"]["applications"], {})
            self.assertNotIn("@", output.read_text(encoding="utf-8"))

    def test_cli_defaults_redact_profile_and_require_online_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cmd = [sys.executable, "-X", "utf8", "-B", str(SCRIPTS/"campus.py"), "--home", tmp]

            def execute(*args, ok=True):
                result = subprocess.run(cmd + list(args), cwd=root, capture_output=True, encoding="utf-8")
                self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
                return json.loads(result.stdout if ok else result.stderr)
            execute("init", "--sample")
            execute("confirm", root/"draft.json")
            execute("import-jobs", SKILL/"assets/jobs.json")
            self.assertNotIn("demo@", str(execute("profile")))
            self.assertNotIn("demo@", str(execute("preview", "1")))
            self.assertIn("demo@", str(execute("preview", "1", "--private")))
            execute("run")
            self.assertEqual(len(execute("todos")), 1)
            execute("submit", "1", "--live", ok=False)
            ledger.write_new(root/"online.json", {"url": "https://example.invalid/list"})
            execute("search", root/"online.json", ok=False)
            self.assertEqual(execute("status")["active_grants"], 0)
