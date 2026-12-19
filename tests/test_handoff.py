"""Offline conversations, public-only readers and installation boundaries."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import test_coordination as t
import setup_skill
import webforms


class Handoff(unittest.TestCase):
    setUp = t.Local.setUp
    cmd = t.Local.cmd

    def test_conversation_to_local_preview_and_readonly_handoff(self):
        self.assertEqual(self.cmd("brief")["jobs"], 0)
        with patch.object(t.onboarding, "input_json", return_value=self.sample):
            draft = self.cmd("stage", "--stdin", "--allow-plain")
        self.assertIn("草稿", self.cmd("brief")["profile"])
        self.cmd("accept-profile", draft["draft_id"])
        with patch.object(t.onboarding, "input_json", return_value=[t.LEAD]):
            self.cmd("leads", "锦鲤")
        text = self.root / "公告 样例.txt"
        notice = self.root / "复用 样例.json"
        body = t.TEXT.replace("软件工程专业", "计算机科学与技术专业")
        text.write_text(body, encoding="utf-8")
        with patch.object(t.onboarding, "input_json", return_value={"job_code": "LAB19"}):
            proof = self.cmd("official", "1", "--url", t.URL, "--text", str(text),
                             "--save-notice", str(notice), "--facts-stdin")
        self.assertTrue(proof["saved"])
        details = dict(t.CHECKED, open=True, requirements=self.jobs[0]["requirements"])
        details.pop("jd")
        details["requirements"] = {k: v for k, v in details["requirements"].items() if k != "english"}
        with patch.object(t.onboarding, "input_json", return_value=details):
            self.cmd("review-job", "1", proof["evidence"], "--reviewed", "--notice", str(notice))
        self.assertEqual(t.jobs.get(self.db, 1)["jd"], body)
        self.assertEqual(self.cmd("run")[0]["state"], "simulated")
        self.assertEqual(self.cmd("run"), [])
        with patch.object(t.ledger, "current", side_effect=AssertionError):
            brief = self.cmd("brief")
        self.assertEqual(brief["items"][0]["state"], "simulated")
        self.assertFalse(brief["writes_requested"] or brief["applications"] or brief["active_grants"])
        for value in (self.sample["email"], self.sample["phone"], body, proof["evidence"]):
            self.assertNotIn(value, json.dumps(brief, ensure_ascii=False))
        with self.assertRaises(ValueError):
            t.sourcing.review_details(self.db, 2, proof["evidence"], details, notice)

    def test_search_cursor_distinct_from_summary_pagination(self):
        source = {"pages": [self.jobs[:2], self.jobs[2:]]}
        with self.db:
            results = t.jobs.search(self.db, source)
        state = self.cmd("brief", "--limit", "1")
        self.assertEqual(state["next_offset"], 1)
        self.assertEqual(state["searches"], [dict(source_id=results["source_id"], next_page=2,
                                                   resume_required=False)])
        with self.db:
            t.jobs.search(self.db, source)
        self.assertFalse(self.cmd("brief")["searches"])

    def test_pending_intent_precedes_new_work_without_disclosing_receipts(self):
        with self.db:
            t.jobs.ingest(self.db, self.jobs)
            self.db.execute("INSERT INTO applications VALUES (3,'','verify_only',NULL,1,NULL,NULL)")
        result = self.cmd("brief", "--limit", "1")
        self.assertEqual(result["next_offset"], 1)
        self.assertEqual(result["items"][0]["state"], "verify_only")
        self.assertEqual(len(self.cmd("brief", "--offset", "1")["items"]), 2)
        self.assertFalse(self.cmd("grants"))

    def test_official_board_never_accepts_arbitrary_links_or_grants_eligibility(self):
        row = {"id": 42, "title": "Software Intern", "location": {"name": "上海"},
               "absolute_url": "https://job-boards.greenhouse.io/sample/jobs/42"}
        raw = {"jobs": [row, dict(row, id=43), dict(row, absolute_url=self.jobs[0]["url"])],
               "meta": {"total": 3}}
        with patch.object(t.jobs, "_read", return_value=json.dumps(raw)) as get:
            result = self.cmd("greenhouse", "sample", "--online", "--keyword", "intern")
            self.assertEqual((result["added"], result["invalid"], result["complete"]), (1, 2, False))
            get.assert_called_once_with("https://boards-api.greenhouse.io/v1/boards/sample/jobs")
            self.assertEqual(self.cmd("greenhouse", "sample", "--online")["duplicates"], 1)
            self.assertEqual(self.cmd("greenhouse", "sample", "--online", "--city", "杭州")["filtered"], 1)
            with self.assertRaises(ValueError):
                self.cmd("greenhouse", "other/path", "--online")
        self.assertEqual(t.jobs.screen(self.sample, self.cmd("jobs", "1"))["status"], "review")
        with self.assertRaises(ValueError):
            webforms._write_target(row["absolute_url"], "https://job-boards.greenhouse.io/apply",
                                   "apply", "42")

    def test_visitor_query_boundaries_and_incomplete_page(self):
        for path, allowed in (("/api/public/job/major/options", True), ("/api/job/city/hot", True),
                              ("/api/public/checkLogin", False), ("/api/public/analytics/collect", False),
                              ("/api/job/cancel", False)):
            req = SimpleNamespace(resource_type="xhr", url="https://www.offerpai.com.cn"+path,
                                  method="GET")
            self.assertEqual(t.discovery._allowed(req), allowed)
        page = Mock()
        page.url = t.discovery.ENTRY[t.discovery.OFFER]
        page.context.pages = [page]
        page.get_by_text.return_value.first.is_visible.return_value = False
        page.on.side_effect = lambda name, callback: callback(SimpleNamespace(
            url="https://www.offerpai.com.cn"+t.discovery._LIST, ok=False, status=500))
        with self.assertRaisesRegex(ValueError, "500"):
            t.discovery._Offer(page).open({})
        page.locator.return_value.first.click.assert_not_called()

    def test_unmodified_install_preserves_local_customizations(self):
        folder = self.root/"测试 空间"/".agents"/"skills"
        setup_skill.install(folder)
        target = folder/"campus-apply"
        path = target/"SKILL.md"
        path.write_text("local edits", encoding="utf-8")
        with self.assertRaises(ValueError):
            setup_skill.install(folder, upgrade=True)
        self.assertEqual(path.read_text(encoding="utf-8"), "local edits")

    def test_platform_detection_is_local(self):
        with patch.object(setup_skill, "os", SimpleNamespace(name="posix")), \
                patch.object(setup_skill.sys, "platform", "linux"), \
                patch.object(setup_skill.shutil, "which", side_effect=lambda n: n.endswith("-stable")):
            self.assertTrue(setup_skill._available("chrome"))
            self.assertTrue(setup_skill._available("msedge"))
            self.assertEqual(setup_skill._binary().parts[-2:], ("bin", "python"))
        with patch.object(setup_skill, "os", SimpleNamespace(name="posix")), \
                patch.object(setup_skill.sys, "platform", "darwin"), \
                patch.object(Path, "is_file", return_value=True):
            self.assertTrue(setup_skill._available("chrome"))
