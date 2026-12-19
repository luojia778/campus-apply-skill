"""Fictional public notices, a temporary ledger and an in-memory feed only."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

import test_webforms as fixture
import jobs
import ledger
import sourcing
import workflow


class Notices(unittest.TestCase):
    person = dict(degree="本科", major="旅游管理", graduation_year=2027, english="")
    job = dict(company="虚构企业", title="运营", city="重庆", job_code="DEMO",
               url=fixture.HOST + "/demo", open=True, requirements={"min_degree": "本科"})

    def verdict(self, text, expected, **requirements):
        item = dict(self.job, jd="本科及以上，" + text,
                    requirements=dict(self.job["requirements"], **requirements))
        result = jobs.screen(self.person, item)
        self.assertEqual(result["status"], expected, (text, result))

    def test_education_form_completeness_is_separate_from_qualification(self):
        self.assertFalse(jobs.notice_checks(self.job, "须完整填写教育背景"))
        self.assertTrue(jobs.notice_checks(self.job, "须完整填写教育背景并持有会计资格证"))
        self.assertTrue(jobs.notice_checks(self.job, "必须完整填写教育经历，须能常驻海外"))

    def test_unverified_conditions_and_explicit_mismatch(self):
        for clause in ("须为中共党员", "限计算机类专业", "专业须为计算机科学与技术", "30岁以下",
                       "具备两年以上相关工作经验", "必须持有驾驶证", "三个月以上实习经历",
                       "党员优先且须具有外语沟通能力", "硕士优先但须持有会计资格证",
                       "专业不限，须能长期驻外", "政治面貌：共青团员", "要求掌握第二外语"):
            with self.subTest(clause=clause):
                self.verdict(clause, "review")
        self.verdict("限国际旅游管理专业", "review", majors=["旅游管理"])
        self.verdict("限旅游管理专业", "eligible", majors=["旅游管理"])
        self.verdict("专业须为计算机科学与技术", "rejected", majors=["计算机科学与技术"])
        self.verdict("专业须为旅游管理", "eligible", majors=["旅游管理"])
        self.verdict("岗位说明", "review", certificate=True)

    def test_preferences_service_description_and_user_exclusion(self):
        for clause in ("相关专业优先", "专业不限", "党员优先", "无经验也可", "无需具备工作经验",
                       "年龄不限", "驾驶证持有者优先", "政治面貌不限", "有两年工作经验者优先",
                       "负责为30岁以下人员提供招聘服务", "协助党员就业培训", "服务对象为中共党员",
                       "无实习经验也可", "无需取得执业资格证", "年龄30岁以下者优先"):
            with self.subTest(clause=clause):
                self.verdict(clause, "eligible")
        item = dict(self.job, jd="入职考核包含线下笔试")
        self.assertEqual(jobs.screen(self.person, item)["status"], "eligible")
        opted_out = dict(self.person, preferences={"exclude": ["线下笔试"]})
        self.assertEqual(jobs.screen(opted_out, item)["status"], "rejected")

    def test_prior_listing_cannot_mask_closure_on_a_later_refresh(self):
        previous = dict(self.job, url="https://example.org/old-lead", jd="报名通道关闭")
        previous.pop("open")
        previous.pop("requirements")
        old = dict(self.job, source_history=[previous])
        self.assertFalse(jobs._previous_lead(old, previous))

    def test_explicit_and_ambiguous_closures(self):
        for clause in ("报名通道关闭", "招聘名额已满", "岗位已关闭", "已停止接受申请",
                       "暂停受理报名", "已暂停接收简历", "名额已用尽", "网申入口暂时关闭",
                       "岗位甲开放，岗位乙报名通道关闭", "去年招聘已结束，本次暂停接受申请"):
            with self.subTest(clause=clause):
                self.assertTrue(jobs.notice_closed(clause))
                self.verdict(clause, "review")
        for clause in ("报名通道尚未关闭", "招聘名额未满", "未停止接受申请", "报名通道正常开放",
                       "去年招聘已结束，本次开放", "其他岗位已关闭，本岗位正常开放",
                       "统计已关闭的工单", "报名截止时间另行通知", "报名通道关闭后无法修改",
                       "本岗位满足申请条件即可报名"):
            with self.subTest(clause=clause):
                self.assertFalse(jobs.notice_closed(clause))

    def test_from_notice_through_final_simulated_write(self):
        for clause, allowed in (("须持有驾驶证", False), ("限旅游管理专业", True)):
            with self.subTest(clause=clause), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                db = ledger.connect(root)
                try:
                    profile = ledger.read(ledger.ASSETS / "profile.json")
                    profile.update(self.person, name="虚构测试", email="person@example.org",
                                   phone="00000", education=[], projects=[], internships=[],
                                   awards=[], certificates=[])
                    ledger.confirm(db, profile)
                    item = dict(self.job, requirements=dict(min_degree="本科", majors=["旅游管理"]),
                                jd="虚构企业\n运营 重庆\n职位编号：DEMO\n本科及以上学历，"
                                   "负责客户服务和行政协调工作。" + clause)
                    with db:
                        jid, = jobs.ingest(db, [item])["ids"]
                    proof = sourcing.inspect_text(db, jid, item["url"], item["jd"], "user_text")
                    self.assertTrue(proof["evidence"])
                    sourcing.resolve(db, jid, proof["evidence"], {k: v for k, v in item.items() if k != "url"})
                    preview = workflow.preview(db, jid, fixture.contract())
                    self.assertEqual(preview["state"], "simulated" if allowed else "review")
                    ui = Mock(approve=Mock(return_value=True), confirm=Mock(return_value=True))
                    writes = []

                    def simulated(job, form, plan, browser, guard, *, preflight, confirm):
                        preflight()
                        self.assertTrue(confirm())
                        guard()
                        writes.append(job["job_code"])
                        return dict(verified=False, receipt="")

                    with patch.object(workflow, "urlsplit") as url, patch.object(
                            workflow.webforms, "live", side_effect=simulated) as live:
                        url.return_value.hostname = "fixture.local"
                        if allowed:
                            workflow.authorize(db, jid, preview["preview"], 1, ui=ui)
                            workflow.submit(db, root, jid, ui=ui)
                            self.assertEqual(writes, [item["job_code"]])
                            self.assertEqual(workflow.one(db, jid)["state"], "verify_only")
                        else:
                            with self.assertRaises(ValueError):
                                workflow.authorize(db, jid, preview["preview"], 1, ui=ui)
                            with self.assertRaises(ValueError):
                                workflow.submit(db, root, jid, ui=ui)
                            self.assertFalse(writes or workflow.permissions(db) or workflow.one(db, jid))
                            live.assert_not_called()
                finally:
                    db.close()


class FeedCoverage(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        jobs.init(self.db)
        self.source = dict(url="https://example.org/feed?page={page}", items_path="jobs")
        self.good = dict(Notices.job, jd="本科及以上")

    def test_invalid_row_remembered_across_resumption_then_reset(self):
        bad = dict(self.good, url="invalid")
        pages = [dict(jobs=[self.good, bad], has_more=True), dict(jobs=[], has_more=False),
                 dict(jobs=[self.good], has_more=False)]
        with patch.object(jobs, "_read", side_effect=list(map(json.dumps, pages))):
            first = jobs.search(self.db, self.source, checkpoint=self.db.commit)
            self.assertFalse(first["complete"] or first["pagination_end"])
            self.assertEqual((first["invalid"], first["added"]), (1, 1))
            last = jobs.search(self.db, self.source)
            self.assertTrue(last["pagination_end"] and last["exhausted"])
            self.assertFalse(last["complete"])
            self.assertEqual(last["coverage"]["parse_ratio"], .5)
            self.assertEqual(last["coverage"]["issues"][0]["row"], 2)
            self.assertTrue(jobs.search(self.db, self.source)["complete"])
        self.assertEqual(len(jobs.all_jobs(self.db)), 1)

    def test_partial_mapping_invalid_row_and_valid_empty_feed(self):
        src = dict(self.source, fields={"url": "ref.link", "city": "place"}, filters={"city": "成都"})
        feed = dict(jobs=[{"ref": {}}, {"ref": {"link": self.good["url"]}, "place": "重庆"}],
                    has_more=False)
        with patch.object(jobs, "_read", side_effect=[json.dumps(feed), '{"jobs":[],"has_more":false}']):
            result = jobs.search(self.db, src)
            self.assertEqual((result["invalid"], result["filtered"], result["complete"]), (1, 1, False))
            self.assertTrue(result["pagination_end"])
            self.assertEqual(result["coverage"]["valid"], 1)
            self.assertEqual(jobs.all_jobs(self.db), [])
            empty = jobs.search(self.db, src)
            self.assertTrue(empty["pagination_end"] and empty["complete"])
            self.assertIsNone(empty["coverage"]["parse_ratio"])
