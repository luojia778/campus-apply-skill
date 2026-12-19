"""Qualification evidence and provisional screening with fictional listings."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1] / ".agents/skills/campus-apply"
sys.path.insert(0, str(ROOT / "scripts"))
import jobs
import ledger
import workflow
import sourcing
import test_webforms


class Announcements(unittest.TestCase):
    def setUp(self):
        self.person = dict(degree="本科", major="旅游管理", graduation_year=2027, english="")
        self.job = dict(company="虚构单位", title="运营", city="重庆", job_code="TEST-1",
                        url="https://example.org/job", open=True,
                        requirements={"min_degree": "本科"}, jd="本科及以上，运营支持")

    def verdict(self, expected, **changes):
        result = jobs.screen(self.person, dict(self.job, **changes))
        self.assertEqual(result["status"], expected, result)
        self.assertEqual(bool(result["reasons"]), expected != "eligible")

    def test_partial_or_conflicting_requirements_need_review(self):
        for text in ("仅招硕士研究生，负责运营支持", "岗位已关闭，不再接受申请",
                     "必须通过大学英语四级", "学历要求为硕士", "面向2028届毕业生",
                     "本科及以上，需通过 CET-6", "不要求四级，但须取得英语六级证书",
                     "申请截止日期：2020年8月1日", "仅限统计学专业", "需取得执业资格证",
                     "岗位状态：已关闭", "只接受博士研究生", "大学英语四级不能低于500分"):
            with self.subTest(text=text):
                self.assertTrue(jobs.notice_checks(self.job, text))
                self.verdict("review", jd=text)
        self.verdict("review", requirements={"min_degree": "硕士"})
        self.verdict("rejected", jd="学历要求为硕士", requirements={"min_degree": "硕士"})
        self.verdict("rejected", open=False)
        self.verdict("review", open="是")

    def test_preferences_exemptions_and_business_language_are_not_barriers(self):
        for text in ("本科及以上，硕士优先", "优先考虑硕士研究生", "不要求四级",
                     "无英语硬门槛", "英语四级证书优先", "无需通过大学英语四级",
                     "负责硕士毕业生就业服务，参与大学英语四级考试辅导",
                     "协助运营部门整理已关闭的工单"):
            with self.subTest(text=text):
                self.assertEqual(jobs.notice_checks(self.job, text), [])
                self.verdict("eligible", jd=text)

    def test_degree_cohort_major_and_english_require_corresponding_facts(self):
        for name, value in [("degree", "硕士研究生"), ("cohort", "2028届"), ("major", "经济学")]:
            self.verdict("review", **{name: value})
        req = dict(self.job["requirements"], graduation_years=[2027, 2028],
                   majors=["旅游管理"], english="CET-4")
        fields = dict(requirements=req, cohort="2027-2028届", degree="本科及以上",
                      major="旅游管理专业", jd="2027至2028届，要求通过大学英语四级")
        self.verdict("review", **fields)
        self.person["english"] = "CET-6"
        self.verdict("eligible", **fields)
        self.verdict("review", **dict(fields, jd="要求通过大学英语四级，CET-4成绩达到500分"))
        self.verdict("review", **dict(fields, cohort="2026届"))
        self.verdict("review", **dict(fields, jd="必须通过大学英语六级"))
        self.person["english"] = "未确认"
        self.verdict("review", requirements={"english": "未确认"}, jd="英语沟通")

    def test_blank_requirements_need_explicit_review_and_no_missing_thresholds(self):
        no_conditions = dict(requirements={}, jd="协助运营")
        self.verdict("review", **no_conditions)
        self.verdict("eligible", employer_reviewed=True, **no_conditions)
        self.verdict("review", employer_reviewed=True, requirements={})

    def test_announcement_change_revokes_approval_before_intent(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = ledger.connect(Path(tmp))
            try:
                person = ledger.read(ledger.ASSETS/"profile.json")
                person.update(self.person, name="虚构学生", email="person@example.org", phone="00000",
                              education=[], projects=[], internships=[], awards=[], certificates=[])
                ledger.confirm(db, person)
                form = test_webforms.contract()
                item = dict(self.job, url=test_webforms.HOST+"/demo", job_code=form["code"])
                with db:
                    jid, = jobs.ingest(db, [item], reviewed=True)["ids"]
                text = " ".join(item[k] for k in ("title", "company", "city", "job_code", "jd"))
                text += "，负责日常客户服务工作。"
                item["jd"] += "，负责日常客户服务工作。"
                proof = sourcing.inspect_text(db, jid, item["url"], text, "user_text")
                sourcing.resolve(db, jid, proof["evidence"], {k: v for k, v in item.items() if k != "url"})
                key = workflow.preview(db, jid, form)["preview"]
                with patch.object(workflow, "urlsplit") as url, patch.object(workflow.webforms, "live") as live:
                    url.return_value.hostname = "fixture.local"
                    workflow.authorize(db, jid, key, 1, ui=Mock(approve=Mock(return_value=True)))
                    self.assertEqual(len(workflow.permissions(db)), 1)
                    with db:
                        jobs.ingest(db, [dict(item, jd="本科及以上，必须通过大学英语四级")])
                    self.assertFalse(workflow.permissions(db))
                    self.assertEqual(workflow.preview(db, jid, form)["state"], "review")
                    with self.assertRaises(ValueError):
                        workflow.submit(db, Path(tmp), jid)
                    live.assert_not_called()
                    self.assertIsNone(workflow.one(db, jid))
            finally:
                db.close()
