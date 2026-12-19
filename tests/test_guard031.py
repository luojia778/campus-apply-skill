"""Exercise the same authorization boundary with and without a frontend."""
import os
from pathlib import Path
import py_compile
import tempfile
import unittest
from unittest.mock import Mock, patch

import test_portals as portal
import test_workflow as journal
from test_workflow import workflow, ledger, jobs
import setup_skill


class Authority(unittest.TestCase):
    setUp = journal.Journal.setUp
    fake_grant = journal.Journal.fake_grant

    def test_no_proof_no_grant_in_core(self):
        key = self.fake_grant(reviewed=False)
        ui = Mock()
        with self.assertRaisesRegex(ValueError, "official"):
            workflow.authorize(self.db, self.jid, key, 1, ui=ui)
        self.assertFalse(workflow.permissions(self.db))
        ui.approve.assert_not_called()

    def test_review_bound_to_every_fact_and_clock(self):
        self.fake_grant()
        job = jobs.get(self.db, self.jid)
        workflow.check_notice(job)
        evidence = job["notice_review"]
        for altered in (None, {}, [], dict(evidence, source=[]), dict(evidence, checked=None),
                        dict(evidence, checked=ledger.stamp()+600),
                        dict(evidence, record_hash=""), dict(evidence, evidence="a"*64)):
            with self.assertRaises(ValueError):
                workflow.check_notice(dict(job, notice_review=altered))
        for fields in (dict(open=None), dict(open=False), dict(id=990), dict(requirements={}),
                       dict(url="https://example.org/other"), dict(company="另一个单位"),
                       dict(jd=job["jd"]+" 新内容"), dict(job_code="NEW")):
            with self.assertRaises(ValueError):
                workflow.check_notice(dict(job, **fields))
        with patch.object(ledger, "stamp", return_value=evidence["checked"]+86400):
            with self.assertRaises(ValueError):
                workflow.permission(self.db, self.jid)

    def test_expiry_at_final_confirmation_prevents_intent(self):
        key = self.fake_grant()
        workflow.revoke(self.db)
        checked = jobs.get(self.db, self.jid)["notice_review"]["checked"]
        ui = Mock()
        ui.approve.return_value = True
        actions = []
        def send(*args, preflight, confirm):
            preflight()
            self.assertTrue(confirm())
            args[4]()
            actions.append("write")
        with patch.object(ledger, "stamp", return_value=checked+86390) as clock, \
                patch.object(workflow.webforms, "live", side_effect=send):
            ui.confirm.side_effect = lambda *_: setattr(clock, "return_value", checked+86400) or True
            grant = workflow.authorize(self.db, self.jid, key, 5, ui=ui)
            self.assertEqual(grant["expires"], checked+86400)
            with self.assertRaises(ValueError):
                workflow.submit(self.db, self.root, self.jid, ui=ui)
        ui.confirm.assert_called_once()
        self.assertFalse(actions or workflow.one(self.db, self.jid) or workflow.permissions(self.db))

    def test_cache_provenance_is_byte_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp)/"scripts"
            scripts.mkdir()
            source = scripts/"jobs.py"
            source.write_text("answer = 1\n", encoding="utf-8")
            cache = Path(py_compile.compile(str(source), doraise=True))
            self.assertTrue(setup_skill._generated(cache.parent, scripts))
            cache.write_bytes(cache.read_bytes() + b"unexpected")
            self.assertFalse(setup_skill._generated(cache.parent, scripts))
            py_compile.compile(str(source), doraise=True)
            (cache.parent/"personal.txt").write_bytes(b"keep")
            self.assertFalse(setup_skill._generated(cache.parent, scripts))


@unittest.skipUnless(os.environ.get("CAMPUS_TEST_BROWSER"), "optional isolated browser")
class FinalNotice(unittest.TestCase):
    setUpClass = classmethod(portal.SyntheticPortals.setUpClass.__func__)
    setUp = portal.SyntheticPortals.setUp
    respond = portal.SyntheticPortals.respond
    open_browser = portal.SyntheticPortals.open_browser
    grant_fixture = portal.SyntheticPortals.grant_fixture

    def test_no_notice_cannot_authorize_profile_save(self):
        self.fictional_account = True
        root = Path(self.temp.name)
        db = ledger.connect(root)
        self.addCleanup(db.close)
        ledger.confirm(db, dict(portal.PROFILE, name="虚构测试", email="person@example.org", phone="00000",
                                education=[], projects=[], internships=[], awards=[], certificates=[]))
        with db:
            jid, = jobs.ingest(db, [dict(portal.JOB, jd="虚构测试，本科及以上", open=True,
                                         requirements={"min_degree": "本科"})])["ids"]
        key = workflow.inspect_site(db, root, jid, mode="center")["preview"]
        ui = Mock()
        with self.assertRaisesRegex(ValueError, "official"):
            workflow.authorize(db, jid, key, 1, action="center", ui=ui)
        ui.approve.assert_not_called()
        self.assertFalse(self.actions or workflow.permissions(db) or workflow.center_pending(db, jid))

    def test_visible_change_at_confirmation_has_zero_posts(self):
        db, root, jid, ui = self.grant_fixture()
        def changed(*args):
            page = self.browser.contexts[-1].pages[-1]
            page.evaluate("() => document.body.insertAdjacentHTML('beforeend','<p>报名通道关闭</p>')")
            return True
        ui.confirm.side_effect = changed
        with self.assertRaisesRegex(ValueError, "职位条件"):
            workflow.submit(db, root, jid, ui=ui)
        ui.confirm.assert_called_once()
        self.assertFalse(self.actions or workflow.one(db, jid) or workflow.permissions(db))
