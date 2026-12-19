"""Single-post evidence and invalidation, with local synthetic jobs only."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import test_workflow
from test_workflow import jobs, ledger, sourcing, workflow


class SinglePosting(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.db = ledger.connect(Path(root.name))
        self.addCleanup(self.db.close)
        self.url = "https://careers.example.org/job/qa"
        self.details = dict(company="示例甲方", title="运营", city="重庆", job_code="LAB-Z",
                            open=True, requirements={"min_degree": "本科"})
        self.heading = "示例甲方\n运营 重庆\n职位编号：LAB-Z"
        self.body = "\n本科及以上学历，面向应届生，负责客户服务和团队日常运营支持工作。"
        with self.db:
            self.jid, = jobs.ingest(self.db, [dict(self.details, url=self.url)])["ids"]

    def inspect(self, header, url=None, facts=None):
        return sourcing.inspect_text(self.db, self.jid, url or self.url, header + self.body,
                                     "user_text", facts)["evidence"]

    def test_no_identity_from_substrings_negation_or_a_second_role(self):
        for altered in ("并非示例甲方", "示例甲方乙", "示例甲方分公司"):
            self.assertIsNone(self.inspect(self.heading.replace("示例甲方", altered)))
        for altered in ("运营主管", "高级运营", "运营（主管）", "运营岗", "运营、主管"):
            self.assertIsNone(self.inspect(self.heading.replace("运营", altered)))
        self.assertIsNone(self.inspect(self.heading.replace("重庆", "重庆周边")))
        self.assertIsNone(self.inspect(self.heading + "\n职位名称：产品主管"))
        self.assertIsNone(self.inspect(self.heading + "\n本岗位雇主并非示例甲方"))
        self.assertIsNone(self.inspect(self.heading + "\n职位编号：LAB-Y"))
        self.assertIsNone(self.inspect("示例甲方\n运营主管 重庆\n职位编号：LAB-Z\n备注：运营 重庆"))
        self.assertTrue(self.inspect(self.heading))

    def test_scoped_variants_preserve_the_reviewed_body_and_bound_company(self):
        header = "招聘单位：示例甲方有限公司\n岗位名称：运营（别名：营运）\n工作地点：重庆市\n岗位代码：LAB-Z"
        full = dict(company="示例甲方有限公司")
        proof = self.inspect(header, facts=full)
        self.assertTrue(proof)
        with self.assertRaises(ValueError):
            sourcing.resolve(self.db, self.jid, proof, dict(self.details, jd=header + self.body))
        sourcing.resolve(self.db, self.jid, proof, dict(self.details, **full, jd=header + self.body))
        job = jobs.get(self.db, self.jid)
        workflow.check_notice(job)
        self.assertEqual(job["jd"], header + self.body)
        self.assertTrue(self.inspect(self.heading))
        self.assertIsNone(self.inspect(self.heading.replace("示例甲方", "示例甲方股份有限公司")))
        with self.assertRaises(ValueError):
            self.inspect(self.heading, facts={"company": "示例甲方"})

    def test_same_code_cannot_change_the_official_endpoint(self):
        self.assertIsNone(self.inspect(self.heading, "https://other.example.org/role"))
        proof = self.inspect(self.heading)
        sourcing.resolve(self.db, self.jid, proof, dict(self.details, jd=self.heading + self.body))
        for other in ("https://other.example.org/role", self.url + "/different"):
            self.assertIsNone(self.inspect(self.heading, other))
        current = jobs.get(self.db, self.jid)
        self.assertEqual(current["url"], self.url)
        workflow.check_notice(current)

    def test_resolution_rechecks_closure_even_with_consistent_observation(self):
        # Simulate a stale detector feeding the second, independent gate.
        for label in ("报名通道关闭", "招聘名额已满", "暂停接受申请", "停止接受申请"):
            with self.subTest(label=label):
                header = self.heading + "\n" + label
                with patch.object(jobs, "notice_closed", return_value=False):
                    stale = self.inspect(header)
                self.assertTrue(stale)
                with self.assertRaisesRegex(ValueError, "关闭"):
                    sourcing.resolve(self.db, self.jid, stale, dict(self.details, jd=header + self.body))
                self.assertNotIn("notice_review", jobs.get(self.db, self.jid))
        self.assertTrue(self.inspect(self.heading + "\n上一批次报名通道关闭，本轮招聘开放。"))


class ClosedRefresh(unittest.TestCase):
    setUp = test_workflow.Journal.setUp
    fake_grant = test_workflow.Journal.fake_grant

    def test_closed_channel_cannot_reapprove(self):
        self.assert_frozen("报名通道关闭")

    def test_quota_full_cannot_reapprove(self):
        self.assert_frozen("招聘名额已满")

    def assert_frozen(self, closure):
        key = self.fake_grant()
        self.assertTrue(workflow.permissions(self.db))
        text = " ".join(self.item[k] for k in ("title", "company", "city", "job_code", "jd"))
        with self.assertRaisesRegex(ValueError, "关闭"):
            sourcing.inspect_text(self.db, self.jid, self.item["url"], text + "\n" + closure, "user_text")
        self.assertFalse(self.db.execute("SELECT 1 FROM observations WHERE job_id=?", (self.jid,)).fetchone())
        self.assertFalse(workflow.permissions(self.db))
        self.assertEqual(workflow.preview(self.db, self.jid, self.form)["state"], "review")
        ui = Mock()
        with self.assertRaises(ValueError):
            workflow.authorize(self.db, self.jid, key, 1, ui=ui)
        ui.approve.assert_not_called()
        self.assertFalse(workflow.permissions(self.db))
        self.assertIsNone(workflow.one(self.db, self.jid))
