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
import runner
import sourcing
import webforms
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

    def fake_grant(self, *, reviewed=True):
        # Mock only the reserved-example-host prohibition in this isolated journal.
        form = contract()
        self.profile.update(name="虚构测试", email="person@example.org", phone="00000",
                            education=[], projects=[], internships=[], awards=[], certificates=[])
        ledger.confirm(self.db, self.profile)
        item = dict(self.items[0], title="隔离演示岗位", company="演示实验室", platform="企业官网",
                    url=HOST+"/demo", job_code=form["code"])
        with self.db:
            self.jid = jobs.ingest(self.db, [item])["ids"][0]
        self.form = form
        self.item = item
        if reviewed:
            details = {k: item[k] for k in ("title", "company", "city", "job_code", "jd",
                                            "requirements", "preferred", "optional")}
            details["open"] = True
            text = " ".join(item[k] for k in ("title", "company", "city", "job_code", "jd"))
            proof = sourcing.inspect_text(self.db, self.jid, item["url"], text, "user_text")
            sourcing.resolve(self.db, self.jid, proof["evidence"], details)
        key = workflow.preview(self.db, self.jid, form)["preview"]
        with self.assertRaisesRegex(ValueError, "Demo" if reviewed else "official"):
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
        if not reviewed:
            return key
        with patch("builtins.input", return_value="AUTHORIZE " + key[:12]):
            workflow.authorize(self.db, self.jid, key, 1)
        return key

    def related(self, **updates):
        entry = dict(self.item, title="虚构岗位甲", job_code="HIST-A", url=HOST + "/past")
        entry.update(updates)
        with self.db:
            return jobs.ingest(self.db, [entry])["ids"][0]

    def test_04_scoped_union_live_plan_and_changed_account(self):
        key = self.fake_grant()
        workflow.protect(self.db, self.related())
        with self.assertRaisesRegex(ValueError, "Repeat preview"):
            workflow.ready(self.db, self.jid, key)
        fresh = workflow.preview(self.db, self.jid, self.form)["preview"]
        plan = workflow.ready(self.db, self.jid, fresh)["plan"]
        self.assertEqual(len(plan["local_choices"]), 1)
        webforms.check_choices(plan, [("hist-a", "虚构岗位甲", "上海")])
        with self.assertRaisesRegex(ValueError, "跨渠道"):
            webforms.check_choices(plan, [("hist-b", "虚构岗位乙", "上海")])
        with self.assertRaisesRegex(ValueError, "冲突"):
            webforms.check_choices(plan, [("hist-a", "虚构岗位乙", "上海")])
        ledger.confirm(self.db, dict(self.profile, phone="00001"))
        with self.assertRaisesRegex(ValueError, "账号"):
            workflow.preview(self.db, self.jid, self.form)

    def test_05_external_company_late_binding_legacy_reopen(self):
        self.profile["preferences"]["max_choices"] = 1
        key = self.fake_grant()
        prior = self.related(company="")
        with self.db:
            self.db.execute("INSERT INTO applications VALUES(?, '', 'external',NULL,?,NULL,NULL)",
                            (prior, ledger.stamp()))
        original = tuple(workflow.one(self.db, prior))
        self.assertEqual(self.related(), prior)
        self.db.close()
        db = ledger.connect(self.root)
        self.addCleanup(db.close)
        self.assertEqual(tuple(workflow.one(db, prior)), original)
        self.assertEqual(workflow.company(db, prior), workflow.company(db, self.jid))
        with self.assertRaisesRegex(ValueError, "limit"):
            workflow.ready(db, self.jid, key)
        self.assertEqual(workflow.preview(db, self.jid, self.form)["state"], "review")
        with db:
            db.execute("UPDATE applications SET company_key='其他单位' WHERE job_id=?", (prior,))
        with self.assertRaisesRegex(ValueError, "归属冲突"):
            workflow.choices(db, self.jid, self.profile)

    def test_06_alt_source_conflict_revoke_preserve_and_review(self):
        key = self.fake_grant()
        changed = dict(self.item, url=HOST+"/other", jd="仅限硕士", open=False,
                       requirements={"min_degree": "硕士"})
        with self.db:
            self.assertEqual(jobs.ingest(self.db, [changed, changed])["duplicates"], 1)
        item = jobs.get(self.db, self.jid)
        self.assertEqual(item["jd"], self.item["jd"])
        self.assertEqual(item["conflicts"][0]["open"], False)
        self.assertEqual(len(item["origins"]), 2)
        self.assertEqual(jobs.screen(self.profile, item)["status"], "review")
        self.assertFalse(workflow.permissions(self.db))
        with self.assertRaises(ValueError):
            workflow.ready(self.db, self.jid, key)
        fields = {k: self.item[k] for k in ("title", "company", "city", "job_code", "jd", "requirements")}
        text = " ".join(v for v in fields.values() if isinstance(v, str))
        proof = sourcing.inspect_text(self.db, self.jid, item["url"], text, "user_text")["evidence"]
        sourcing.resolve(self.db, self.jid, proof, fields)
        saved = jobs.get(self.db, self.jid)
        self.assertTrue(saved["source_history"])
        self.assertNotIn("conflicts", saved)
        self.assertEqual(jobs.screen(self.profile, saved)["status"], "eligible")
        with self.db:
            jobs.ingest(self.db, [dict(self.item, open=False)])
        saved = jobs.get(self.db, self.jid)
        self.assertNotIn("open", saved)
        self.assertEqual(jobs.screen(self.profile, saved)["status"], "review")

    def test_10_watch_transient_recovers_only_failed_preview(self):
        original = workflow.resume.tailor
        attempts = []
        def unstable(*args):
            attempts.append(1)
            if len(attempts) == 1:
                raise TimeoutError()
            return original(*args)
        with patch.object(workflow.resume, "tailor", side_effect=unstable), \
                patch.object(runner.time, "sleep"), patch("builtins.print"), \
                patch.object(workflow, "submit") as live:
            runner.watch(self.db, self.root, cycles=8)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(self.db.execute("SELECT state FROM queue WHERE job_id=1").fetchone()[0], "simulated")
        self.assertFalse(self.db.execute("SELECT 1 FROM preview_retry").fetchone())
        live.assert_not_called()

    def test_10_retry_budget_survives_restart_explicit_preview_releases_hold(self):
        with patch.object(workflow.resume, "tailor", side_effect=TimeoutError()) as fn, \
                patch.object(runner.time, "sleep"), patch("builtins.print"):
            runner.watch(self.db, self.root, cycles=2)
            self.db.close()
            db = ledger.connect(self.root)
            self.addCleanup(db.close)
            runner.watch(db, self.root, cycles=12)
            runner.watch(db, self.root, cycles=3)
            self.assertEqual(fn.call_count, 3)
        self.assertIn("手动", db.execute("SELECT reason FROM queue WHERE job_id=1").fetchone()[0])
        self.assertEqual(workflow.preview(db, 1)["state"], "simulated")
        self.assertFalse(db.execute("SELECT 1 FROM preview_retry").fetchone())

    def test_10_live_timeout_never_retried(self):
        self.fake_grant()
        with patch.object(webforms, "live", side_effect=TimeoutError()) as live, \
                patch.object(runner.time, "sleep"), patch("builtins.print"):
            runner.watch(self.db, self.root, cycles=8, live=True)
        live.assert_called_once()
        self.assertFalse(self.db.execute("SELECT 1 FROM preview_retry").fetchone())
        self.assertEqual(self.db.execute("SELECT state FROM queue WHERE job_id=?", (self.jid,)).fetchone()[0],
                         "hold_live")

    def test_filtered_update_requires_exact_identity_to_revoke(self):
        key = self.fake_grant()
        new = dict(self.item, open=False, jd="已停止招聘", requirements={"min_degree": "硕士"})
        def refresh(update):
            with self.db:
                result = jobs.search(self.db, {"pages": [[update]], "filters": {"degree": "本科"}})
            self.assertEqual((result["filtered"], result["added"], result["ids"]), (1, 0, []))
        for code in ("OTHER", ""):
            refresh(dict(new, job_code=code, url=HOST+"/similar"))
            workflow.ready(self.db, self.jid, key)
            self.assertEqual(len(workflow.permissions(self.db)), 1)
        refresh(dict(new, url=HOST+"/changed"))
        self.assertFalse(workflow.permissions(self.db))
        with self.assertRaises(ValueError):
            workflow.ready(self.db, self.jid, key)
        saved = jobs.get(self.db, self.jid)
        self.assertEqual(saved["jd"], self.item["jd"])
        self.assertEqual(saved["conflicts"][0]["jd"], new["jd"])

    def test_index_and_saved_filters_do_not_hide_stale_evidence(self):
        import discovery
        for mode in ("index", "file"):
            link = "https://jinliqiuzhi.com/jobs/" + ("230" if mode == "index" else "231") + ".html"
            item = dict(self.items[0], job_code=mode, url=link, degree="本科")
            with self.db:
                jid, = jobs.ingest(self.db, [item])["ids"]
            changed = dict(item, degree="硕士", open=False)
            if mode == "index":
                result = sourcing.leads(self.db, "锦鲤", [changed], filters={"degree": "本科"})
            else:
                path = self.root/"leads.json"
                path.write_text(json.dumps([changed]), encoding="utf-8")
                result = discovery.search(self.db, "锦鲤", saved_pages=[path], degree="本科")
            self.assertEqual(result["filtered"], 1)
            self.assertFalse(jobs.get(self.db, jid)["conflicts"][0]["open"])

    def test_explicit_employer_closure_blocks_existing_authority(self):
        self.fake_grant()
        text = " ".join(self.item[k] for k in ("title", "company", "city", "job_code", "jd"))
        with self.assertRaisesRegex(ValueError, "关闭"):
            sourcing.inspect_text(self.db, self.jid, self.item["url"], text+" 招聘已结束", "user_text")
        self.assertFalse(workflow.permissions(self.db))
        self.assertEqual(workflow.preview(self.db, self.jid)["state"], "review")

    def test_upgrade_separated_code_keys_and_history_preservation(self):
        with self.db:
            for code in ("5-12", "51-2"):
                jobs.ingest(self.db, [dict(self.items[0], job_code=code, url=HOST+"/"+code)])
            self.db.execute("UPDATE jobs SET code='512' WHERE id IN (4,5)")
            self.db.execute("DELETE FROM journal_upgrades WHERE version=202")
        workflow.protect(self.db, 4)
        evidence = tuple(workflow.one(self.db, 4))
        self.db.close()
        db = ledger.connect(self.root)
        self.addCleanup(db.close)
        self.assertEqual([r[0] for r in db.execute("SELECT code FROM jobs WHERE id>3 ORDER BY id")],
                         ["5-12", "51-2"])
        self.assertEqual(evidence, tuple(workflow.one(db, 4)))
        self.assertTrue(workflow.preview(db, 4)["protected"])
        self.assertEqual(jobs.screen(self.profile, jobs.get(db, 5))["status"], "review")

    def test_remote_requirement_change_is_evidence_only(self):
        self.fake_grant()
        refresh = dict(self.item, requirements={"min_degree": "硕士"})
        with self.db, patch.object(jobs, "_read", return_value=json.dumps([refresh])):
            jobs.search(self.db, {"url": HOST + "/feed", "filters": {"degree": "本科"}})
        self.assertFalse(workflow.permissions(self.db))
        saved = jobs.get(self.db, self.jid)
        self.assertEqual(saved["requirements"], self.item["requirements"])
        self.assertEqual(saved["conflicts"][0]["requirements"]["min_degree"], "硕士")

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
