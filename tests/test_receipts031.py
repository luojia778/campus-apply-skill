"""Only fictional in-memory portal pages. No external site or account."""
import unittest

import test_portals
from test_portals import HOST, JOB, PROFILE, ledger, portals, web, workflow


class RecordSemantics(unittest.TestCase):
    def test_only_one_current_status_and_no_unattributed_fields(self):
        row = ["研发实习", "上海", "职位编号：LAB42", "当前状态：已投递", "回执编号：MOCK-139"]
        self.assertTrue(portals._current_submission(row))
        for other in ("申请失败", "申请已撤回", "申请已取消", "已失效", "Current status: Submitted",
                      "已提交", "正在重新分配", "状态：未知", "未知列", "2024-05-02", "回执编号：MOCK-140"):
            with self.subTest(other=other):
                self.assertFalse(portals._current_submission(row + [other]))
        self.assertTrue(portals._current_submission(row + ["历史状态：申请失败", "初筛结果：未通过"]))
        self.assertFalse(portals._current_submission(row[:3] + ["历史状态：已投递", row[4]]))

    def test_compact_row_and_explicit_current_are_bound_to_the_same_job(self):
        row = ["研发实习", "上海", "LAB42", "已投递", "投递编号：MOCK-168"]
        self.assertTrue(web._current_submission(row, ("研发实习", "上海", "LAB42")))
        self.assertFalse(web._current_submission(row, ("研发实习", "上海", "LAB43")))
        self.assertFalse(web._current_submission(row, ("运营", "上海", "LAB42")))
        self.assertFalse(web._current_submission(row + ["已失效"], ("研发实习", "上海", "LAB42")))
        self.assertFalse(web._current_submission(row[:2] + [row[3], row[2], row[4]],
                                                 ("研发实习", "上海", "LAB42")))


class ReceiptFlow(test_portals.SyntheticPortals):
    def test_conflicting_visible_cell_keeps_intent_until_read_only_confirmation(self):
        db, root, jid, ui = self.grant_fixture()

        def history(extra):
            return f"""<h2>我的投递（1）</h2><article class=delivery-item>
                <span>研发实习</span><span>上海</span><span>职位编号：LAB42</span>
                <span class=current-status>已投递</span><b>回执编号：MOCK-851</b>
                <div class=timeline>历史进度 <span>申请已撤回</span></div>
                <div class=remark>另一岗位申请失败</div>
                <span>面试结果：未通过</span>{extra}</article>"""

        self.assertEqual(len(workflow.permissions(db)), 1)
        self.post_history = history("<span>申请已撤回</span>")
        self.assertEqual(workflow.submit(db, root, jid, ui=ui)["state"], "verify_only")
        self.assertEqual([path for path, _ in self.actions], ["/apply"])
        self.assertFalse(workflow.permissions(db))
        self.assertIsNone(workflow.one(db, jid)["receipt"])
        self.assertEqual(ledger.status(db)["applications"], {"verify_only": 1})
        self.assertFalse(workflow.run(db, root, live=True, ui=ui))
        with self.assertRaises(ValueError):
            workflow.submit(db, root, jid, ui=ui)
        self.post_history = history("<span>申请已取消</span>")
        self.assertEqual(workflow.verify(db, root, jid)["state"], "verify_only")
        self.assertIsNone(workflow.one(db, jid)["receipt"])
        self.post_history = history("")
        self.assertEqual(workflow.verify(db, root, jid)["state"], "verified")
        self.assertEqual(workflow.one(db, jid)["receipt"], "MOCK-851")
        self.assertEqual(ledger.status(db)["applications"], {"verified": 1})
        self.assertEqual([path for path, _ in self.actions], ["/apply"])
        ui.confirm.assert_called_once()

    def test_generic_current_and_historical_columns_share_the_same_rule(self):
        form = dict(company="header i", account="header b", code="LAB42",
                    history=dict(url=HOST+"/records", row="article", count=".count", loaded="#loaded",
                                 title=".title", city=".city", job_code=".code",
                                 status=".current-status", reference=".reference"))
        with self.open_browser(HOST) as (ctx, _):
            page = ctx.new_page()

            def read(extra):
                self.history_html = f"""<b id=loaded>已加载</b><span class=count>1</span>
                  <article><i class=title>研发实习</i><i class=city>上海</i>
                  <b class=code>LAB42</b><i class=current-status>已提交</i>
                  <b class=reference>MOCK-852</b>{extra}</article>"""
                return web._records(page, JOB, form, dict(account=PROFILE["email"]), False)

            for extra in ("<span>申请失败</span>", "<b>已失效</b>",
                          "<span class=timeline><b data-current=true>申请已取消</b></span>"):
                with self.subTest(extra=extra), self.assertRaises(ValueError):
                    read(extra)
            result = read("<div class=timeline>已失效</div><div class=note>附件上传失败</div>")
            self.assertEqual(result, dict(verified=True, receipt="MOCK-852"))
        self.assertFalse(self.actions)


def load_tests(loader, suite, pattern):
    # Reuse the intercepted transport without re-running its inherited cases.
    return unittest.TestSuite([loader.loadTestsFromTestCase(RecordSemantics)] +
                              [ReceiptFlow(name) for name in ReceiptFlow.__dict__ if name.startswith("test_")])
