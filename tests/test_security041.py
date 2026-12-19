"""Regression cases for capability checks and live-journal enrollment."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, ExitStack
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from test_workflow import ledger, jobs, workflow, sourcing
from test_webforms import HOST, contract
import campus
import discovery
import runner
import session040
import webforms


def reviewed(db):
    profile = ledger.read(ledger.ASSETS/"profile.json")
    profile.update(name="虚构同学", email="sample@example.org", phone="00000",
                   education=[], projects=[], internships=[], awards=[], certificates=[])
    ledger.confirm(db, profile)
    form = contract()
    item = dict(ledger.read(ledger.ASSETS/"jobs.json")[0], company="示例机构", title="演示岗位",
                job_code=form["code"], url=HOST+"/position", open=True)
    item["jd"] = (f"示例机构\n演示岗位 {item['city']}\n职位编号：{form['code']}\n"
                  "本科及以上学历，负责行政协调、客户服务与日常运营支持。")
    with db:
        jid, = jobs.ingest(db, [item])["ids"]
    proof = sourcing.inspect_text(db, jid, item["url"], item["jd"], "user_text")
    facts = {k: item[k] for k in ("company", "title", "city", "job_code", "jd", "requirements",
                                  "preferred", "optional", "open")}
    sourcing.resolve(db, jid, proof["evidence"], facts)
    return jid, workflow.preview(db, jid, form)["preview"]


class Boundaries(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.home = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        stack.enter_context(patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home)))
        os.environ.pop("CAMPUS_APPLY_HOME", None)
        stack.enter_context(patch.object(workflow, "urlsplit")).return_value.hostname = "fixture.local"
        self.ui = Mock()
        self.ui.approve.return_value = True

    def journal(self, host, root=None):
        path = root or session040.data_dir(host, None)
        path.mkdir(exist_ok=True)
        return ledger.connect(path, agent=host)

    def test_office_blocks_grant_claim_apply_and_center_at_all_layers(self):
        for host in ("doubao", "workbuddy"):
            with self.subTest(host=host), closing(self.journal(host)) as db, ExitStack() as stack:
                jid, key = reviewed(db)
                calls = [stack.enter_context(patch.object(webforms, fn))
                         for fn in ("live", "save_center", "verify", "verify_center", "discover", "_browser")]
                for action in ("apply", "center"):
                    args = ["--platform", host, "--environment", "local", "authorize", str(jid), key]
                    if action == "center":
                        args.append("--center")
                    cmd = campus.parser().parse_args(args)
                    with self.assertRaisesRegex(ValueError, "办公端"):
                        session040.select(cmd)
                    with self.assertRaisesRegex(ValueError, "办公端"):
                        campus.dispatch(cmd, db.root, db, self.ui)
                    with self.assertRaisesRegex(ValueError, "办公端"):
                        workflow.authorize(db, jid, key, 1, action=action, ui=self.ui)
                    self.assertEqual(workflow.permissions(db), [])
                    # Simulate a stale pre-fix grant. It must never reach the browser.
                    with db:
                        db.execute("INSERT INTO grants VALUES(?,?,?, ?,0)", (jid, key, "fixture", ledger.stamp()+60))
                        db.execute("INSERT INTO grant_scopes VALUES(?,?)", (jid, action))
                        db.execute("INSERT INTO grant_context VALUES(?,?)", (jid, db.binding))
                    for operation in (lambda: workflow.permission(db, jid, action=action),
                                      lambda: workflow.submit(db, db.root, jid, action=action, ui=self.ui),
                                      lambda: workflow.verify(db, db.root, jid, action=action),
                                      lambda: workflow.inspect_site(db, db.root, jid),
                                      lambda: workflow.run(db, db.root, True),
                                      lambda: runner.reconcile(db, db.root),
                                      lambda: runner.cycle(db, db.root, live=True)):
                        with self.assertRaisesRegex(ValueError, "办公端"):
                            operation()
                    self.assertFalse(workflow.permissions(db)[0]["in_progress"])
                    workflow.revoke(db)
                for mock in calls:
                    mock.assert_not_called()
                self.ui.approve.assert_not_called()
                self.assertFalse(workflow.one(db, jid))
                self.assertFalse((db.root/"browser").exists())

    def test_office_no_io_on_online_discovery_or_login(self):
        for host in ("doubao", "workbuddy"):
            with self.subTest(host=host), closing(self.journal(host)) as db, ExitStack() as stack:
                spies = [stack.enter_context(patch.object(mod, name)) for mod, name in
                         ((jobs, "_read"), (webforms, "_browser"), (sourcing, "read_public"),
                          (discovery, "_browser"))]
                fetch = Mock()
                feed = {"url": HOST+"/jobs"}
                for options in (["login", "1", "--online"], ["greenhouse", "board", "--online"],
                                ["watch", "--check-receipts", "--online"], ["submit", "1", "--live"]):
                    cmd = campus.parser().parse_args(options)
                    with self.assertRaisesRegex(ValueError, "办公端"):
                        campus.dispatch(cmd, db.root, db, self.ui)
                for operation in (lambda: discovery.search(db, "Offer派"),
                                  lambda: discovery.greenhouse(db, "board"),
                                  lambda: discovery.collect_authorized(db, "锦鲤求职", adapter_id="a", fetch_page=fetch),
                                  lambda: jobs.search(db, feed),
                                  lambda: sourcing.examine(db, 1, HOST, online=True),
                                  lambda: runner.cycle(db, db.root, [{"feed": feed, "pages": 1}]),
                                  lambda: webforms.manual_login(HOST, db.root/"browser"),
                                  lambda: webforms.login(HOST, db.root/"browser", action=HOST)):
                    with self.assertRaisesRegex(ValueError, "办公端"):
                        operation()
                for spy in spies + [fetch]:
                    spy.assert_not_called()
                with db:
                    self.assertEqual(jobs.search(db, {"pages": [ledger.read(ledger.ASSETS/"jobs.json")]})["added"], 3)

    def test_unknown_cloud_and_platform_substitution(self):
        with self.assertRaises(ValueError):
            session040.select(campus.parser().parse_args(["status"]))
        with closing(self.journal("codex")) as db:
            for args in (["--environment", "cloud"], ["--environment", "unknown"], ["--platform", "qwen"]):
                with self.assertRaises(ValueError):
                    campus.dispatch(campus.parser().parse_args(args+["status"]), db.root, db)
            self.assertTrue(campus.dispatch(campus.parser().parse_args(["status"]), db.root, db))

    def test_other_default_and_registered_custom_history_blocks_empty_journal(self):
        for custom in (False, True):
            with self.subTest(custom=custom):
                primary = self.home/"自选 目录" if custom else self.home/".campus-apply"
                with closing(self.journal("codex", primary)) as old:
                    jid, _ = reviewed(old)
                    workflow.protect(old, jid)
                    before = ledger.history(old)
                with closing(self.journal("qwen")) as db:
                    jid, key = reviewed(db)
                    with self.assertRaisesRegex(ValueError, "另一资料库"):
                        workflow.authorize(db, jid, key, 1, ui=self.ui)
                    self.assertFalse(workflow.permissions(db))
                    self.ui.approve.assert_not_called()
                    self.assertFalse((self.home/".campus-apply-live-v1").exists())
                with closing(self.journal("codex", primary)) as old:
                    self.assertEqual(ledger.history(old), before)
                    self.assertTrue(workflow.preview(old, 1)["protected"])
                if not custom:
                    primary.rename(self.home/"旧版 离线备份")

    def test_unknown_or_corrupt_legacy_preserves_offline(self):
        with closing(self.journal("qwen")) as db:
            jid, key = reviewed(db)
            old = self.home/".campus-apply"
            old.mkdir()
            path = old/"journal.sqlite3"
            path.write_bytes(b"unreadable")
            with self.assertRaisesRegex(ValueError, "不可安全读取"):
                workflow.authorize(db, jid, key, 1, ui=self.ui)
            self.assertEqual(path.read_bytes(), b"unreadable")
            self.assertEqual(workflow.preview(db, jid)["state"], "simulated")
            self.ui.approve.assert_not_called()

    def test_verified_unresolved_and_pending_center_are_read_only(self):
        with closing(self.journal("qwen")) as db, closing(self.journal("codex")) as old:
            jid, key = reviewed(db)
            prior, draft = reviewed(old)
            for state in ("verified", "verify_only", "center_verify_only"):
                with old:
                    old.execute("DELETE FROM applications")
                    if state == "center_verify_only":
                        old.execute("INSERT INTO centers VALUES(?,?,?,?,?,1,NULL,NULL)",
                                    (draft, prior, "test", 1, state))
                    else:
                        old.execute("INSERT INTO applications VALUES(?,?,?,?,1,NULL,NULL)",
                                    (prior, "test", state, draft))
                with self.assertRaisesRegex(ValueError, "另一资料库"):
                    workflow.authorize(db, jid, key, 1, ui=self.ui)
                tab = "centers" if state.startswith("center") else "applications"
                self.assertEqual(old.execute("SELECT state FROM " + tab).fetchone()[0], state)

    def test_recheck_history_appearing_after_approval(self):
        with closing(self.journal("codex")) as db, closing(self.journal("qwen")) as other:
            jid, key = reviewed(db)
            workflow.authorize(db, jid, key, 1, ui=self.ui)
            self.assertEqual(workflow.permission(db, jid)[0]["scope"], "apply")
            workflow.protect(other, reviewed(other)[0])
            with patch.object(webforms, "live") as live, self.assertRaisesRegex(ValueError, "另一资料库"):
                workflow.submit(db, db.root, jid, ui=self.ui)
            live.assert_not_called()

    def test_two_platforms_race_to_authorize_first(self):
        barrier = threading.Barrier(2, timeout=20)
        def candidate(host):
            with closing(self.journal(host)) as db:
                jid, key = reviewed(db)
                barrier.wait()
                try:
                    workflow.authorize(db, jid, key, 1, ui=self.ui)
                except ValueError:
                    self.assertFalse(workflow.permissions(db))
                    return False
                return bool(workflow.permissions(db))
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(candidate, ("qwen", "codex"))), 1)
        self.assertTrue((self.home/".campus-apply-live-v1").is_file())
