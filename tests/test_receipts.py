"""Offline announcement binding and current receipt regressions."""
import os
from pathlib import Path
import tempfile
import unittest

import test_portals
from test_portals import HOST, JOB, PROFILE, jobs, ledger, portals, sourcing, web, workflow


class Evidence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = ledger.connect(Path(temp.name))
        self.addCleanup(self.db.close)
        self.item = dict(JOB, job_code="AbC-10", requirements={"min_degree": "本科"}, open=True)
        with self.db:
            self.jid, = jobs.ingest(self.db, [self.item])["ids"]

    def notice(self, field):
        return f"虚构样例招聘单位 研发实习 上海 {field}。本科及以上学历，协助软件开发和系统测试，面向应届毕业生。"

    def inspect(self, text):
        return sourcing.inspect_text(self.db, self.jid, self.item["url"], text, "user_text")["evidence"]

    def test_only_a_current_exact_job_id_can_bind_the_notice(self):
        canonical = self.notice("职位编号：AbC-10")
        proof = self.inspect(canonical)
        self.assertTrue(proof)
        for field in ("职位编号：abc-10", "备注：职位编号：AbC-10", "回执编号：AbC-10",
                      "其他岗位编号：AbC-10", "职位编号：AbC-10A", "职位编号：AbC-10.2",
                      "职位编号：Z-95。推荐职位编号：AbC-10", "职位编号：AbC-10。岗位编号：OTHER"):
            with self.subTest(field=field):
                self.assertIsNone(self.inspect(self.notice(field)))
        self.assertEqual(jobs.get(self.db, self.jid)["job_code"], "AbC-10")
        self.assertTrue(jobs.get(self.db, self.jid)["conflicts"])
        with self.assertRaises(ValueError):
            sourcing.resolve(self.db, self.jid, proof, dict(self.item, jd=canonical))

    def test_complete_notice_is_required_and_changed_notice_revokes_review(self):
        text = self.notice("职位编号：AbC-10")
        details = {k: v for k, v in self.item.items() if k != "url"}
        proof = self.inspect(text)
        for changed in (dict(jd=text, job_code="abc-10"), dict(jd="本科及以上学历")):
            with self.assertRaises(ValueError):
                sourcing.resolve(self.db, self.jid, proof, dict(details, **changed))
        sourcing.resolve(self.db, self.jid, proof, dict(details, jd=text))
        workflow.check_notice(jobs.get(self.db, self.jid))
        self.inspect(text)
        workflow.check_notice(jobs.get(self.db, self.jid))
        other = text + "必须通过大学英语六级。"
        proof = self.inspect(other)
        with self.assertRaises(ValueError):
            workflow.check_notice(jobs.get(self.db, self.jid))
        with self.assertRaises(ValueError):
            sourcing.resolve(self.db, self.jid, proof, dict(details, jd=text))
        self.assertEqual(jobs.get(self.db, self.jid)["jd"], text)

    def test_ambiguous_state_never_confirms_an_old_submission(self):
        parts = ["实习", "上海", "职位编号：ROLE", "已投递", "回执编号：ACK000"]
        self.assertTrue(portals._current_submission(parts))
        for state in ("未投递", "未提交", "投递未成功", "当前状态：待确认", "当前节点：未完成"):
            self.assertFalse(portals._current_submission(parts + [state]))


@unittest.skipUnless(os.environ.get("CAMPUS_TEST_BROWSER"), "optional isolated browser")
class CurrentReceipt(test_portals.SyntheticPortals):
    def test_current_status_conflict_and_read_only_recovery(self):
        db, root, jid, ui = self.grant_fixture()
        def receipt(status, previous="已投递"):
            return f"""<h2>我的投递（1）</h2><article class=delivery-item>
                <span>研发实习</span><span>上海</span><span>职位编号：LAB42</span>
                <div class=timeline><span>{previous}</span></div>
                <span class=current-status>{status}</span>
                <b>回执编号：ACK-5500</b>
                <div class=remark>另一岗位未提交，附件上传失败，已取消。</div>
                </article>"""
        self.post_history = receipt("未提交")
        self.assertEqual(workflow.submit(db, root, jid, ui=ui)["state"], "verify_only")
        self.assertIsNone(workflow.one(db, jid)["receipt"])
        self.assertEqual(ledger.status(db)["applications"], {"verify_only": 1})
        self.assertFalse(workflow.permissions(db))
        self.assertFalse(workflow.run(db, root, live=True, ui=ui))
        self.post_history = receipt("提交中")
        self.assertEqual(workflow.verify(db, root, jid)["state"], "verify_only")
        self.post_history = receipt("已投递", "未提交")
        self.assertEqual(workflow.verify(db, root, jid)["state"], "verified")
        self.assertEqual(workflow.one(db, jid)["receipt"], "ACK-5500")
        self.assertEqual(ledger.status(db)["applications"], {"verified": 1})
        with self.assertRaises(ValueError):
            workflow.verify(db, root, jid)
        self.assertEqual(len(self.actions), 1)

    def test_generic_selector_must_not_confirm_an_old_milestone(self):
        form = dict(company="header i", account="header b", code="LAB42",
                    history=dict(url=HOST+"/records", row="article", count=".count", loaded="#loaded",
                                 title=".title", city=".city", job_code=".code",
                                 status=".state", reference=".reference"))
        with self.open_browser(HOST) as (ctx, _):
            page = ctx.new_page()
            def read(current, selector):
                form["history"]["status"] = selector
                self.history_html = f"""<b id=loaded>已加载</b><span class=count>1</span>
                  <article><i class=title>研发实习</i><i class=city>上海</i>
                  <b class=code>LAB42</b><section class=timeline><i class=state>已投递</i></section>
                  <i class=current-status>{current}</i><b class=reference>ACK-3000</b></article>"""
                return web._records(page, JOB, form, dict(account=PROFILE["email"]), False)
            with self.assertRaises(ValueError):
                read("未投递", ".state")
            self.assertTrue(read("已提交", ".current-status")["verified"])
        self.assertFalse(self.actions)


def load_tests(loader, suite, pattern):
    # Run the new scenarios only, sharing the original in-memory transport.
    return unittest.TestSuite([loader.loadTestsFromTestCase(Evidence)] +
                              [CurrentReceipt(name) for name in CurrentReceipt.__dict__ if name.startswith("test_")])
