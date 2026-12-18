"""Local handoff between discovery, employer review, profile editor and worker."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]/".agents/skills/campus-apply"
sys.path.insert(0, str(ROOT/"scripts"))
import campus
import desktop
import discovery
import jobs
import ledger
import onboarding
import runner
import sourcing
import vault
import workflow


LEAD = {"title": "软件研发", "company": "虚构示例公司", "city": "上海",
        "degree": "本科", "major": "计算机、软件、电子等相关专业", "cohort": "2027届",
        "url": "https://jinliqiuzhi.com/jobs/123.html"}
URL = "https://careers.example.org/campus"
TEXT = """虚构示例公司
职位编号 LAB19
软件研发 上海
岗位职责 协助样例测试
任职要求 软件工程专业，本科及以上学历，面向 2027 届毕业生。"""
CHECKED = dict(company=LEAD["company"], title=LEAD["title"], city=LEAD["city"],
               job_code="LAB19", jd=TEXT, requirements={"min_degree": "本科"})


class Local(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = ledger.connect(self.root)
        self.addCleanup(self.db.close)
        self.sample = ledger.read(ROOT/"assets/profile.json")
        self.jobs = ledger.read(ROOT/"assets/jobs.json")

    def cmd(self, *args):
        return campus.dispatch(campus.parser().parse_args(args), self.root, self.db)

    def test_profile_revision_stale_draft_preferences_and_privacy(self):
        with self.assertRaisesRegex(ValueError, "明文"):
            onboarding.stage(self.db, self.sample)
        draft = onboarding.stage(self.db, self.sample, allow_plain=True)
        with patch.object(onboarding, "input_json", return_value={"preferences": {"cities": ["虚构城"]}}):
            updated = self.cmd("stage", "--stdin", "--allow-plain")
        self.assertNotIn(self.sample["email"], json.dumps(self.cmd("review-profile")))
        self.assertNotEqual(updated["draft_id"], draft["draft_id"])
        with self.assertRaises(ValueError):
            self.cmd("accept-profile", draft["draft_id"])
        self.cmd("accept-profile", updated["draft_id"])
        self.assertEqual(self.cmd("profile")["revision"], 1)
        prefs = ledger.current(self.db)[1]["preferences"]
        self.assertEqual(prefs["max_choices"], 2)
        self.assertEqual(prefs["cities"], ["虚构城"])
        replacement = self.root/"update.txt"
        replacement.write_text("姓名：虚构同学\n专业：材料学", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "replace"):
            self.cmd("stage", "--resume", str(replacement), "--allow-plain")
        proposed = self.cmd("stage", "--resume", str(replacement), "--replace", "--allow-plain")
        data = onboarding.editable(self.db)[0]
        self.assertFalse(data["projects"])
        self.assertEqual(data["preferences"], prefs)
        self.cmd("discard-profile", proposed["draft_id"])
        self.assertEqual(self.cmd("profile", "--private")["profile"]["name"], "演示同学")

    def test_third_party_import_requires_own_contacts_in_preview(self):
        path = self.root / "contact.txt"
        path.write_text("姓名：虚构申请者\n紧急联系人姓名：示例他人 | 电话：00000 | 邮箱：other@example.invalid\n"
                        "学历：本科\n专业：计算机科学与技术\n毕业年份：2027\n英语：CET-4", encoding="utf-8")
        draft = workflow.resume.parse(path)
        self.assertFalse(draft["email"] or draft["phone"])
        preview = workflow.prepare(1, draft, self.jobs[0], ledger.read(ROOT/"assets/form.json"), 500)
        self.assertEqual(preview["screening"]["status"], "eligible")
        self.assertCountEqual(preview["plan"]["missing"], ["邮箱", "联系电话"])
        self.assertNotIn("other@example.invalid", json.dumps(preview))

    def test_display_partial_update_and_reimport(self):
        onboarding.stage(self.db, {"name": "虚构同学", "display": {"show_gpa": False}}, allow_plain=True)
        onboarding.stage(self.db, {"display": {"education": "highest"}}, allow_plain=True)
        replacement = self.root/"new.txt"
        replacement.write_text("姓名：示例同学\n绩点：3.8", encoding="utf-8")
        draft = onboarding.stage(self.db, resume_path=replacement, replace=True, allow_plain=True)
        self.assertEqual(draft["display"], dict(show_gpa=False, show_associate=True, education="highest"))
        onboarding.accept(self.db, draft["draft_id"])
        profile = ledger.current(self.db)[1]
        self.assertEqual(profile["display"], draft["display"])
        self.assertEqual(profile["gpa"], "3.8")
        self.assertFalse(workflow.resume.display_profile(profile)["gpa"])

    def _mock_editor(self):
        onboarding.stage(self.db, {"name": "虚构旧草稿"}, allow_plain=True)
        editor = desktop.Editor.__new__(desktop.Editor)
        editor.db, editor.home = self.db, self.root
        self.db._ask = lambda _: "synthetic local test only"
        editor.ui, editor.window = Mock(), Mock()
        editor.ui.box.askokcancel.return_value = editor.ui.review.return_value = True
        editor.show, editor.capture = Mock(), Mock()
        editor.data, editor.base, editor.key = onboarding.editable(self.db)
        editor.data["name"] = "虚构窗口修改"
        return editor

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "optional passphrase protection")
    def test_editor_migrates_draft_and_keeps_unsaved_changes(self):
        editor = self._mock_editor()
        old = editor.key
        editor.secure("passphrase")
        self.assertEqual(vault.mode(self.db), "passphrase")
        self.assertNotEqual(old, editor.key)
        self.assertEqual(editor.key, onboarding.editable(self.db)[2])
        self.assertEqual(onboarding.editable(self.db)[0]["name"], "虚构旧草稿")
        with self.assertRaises(ValueError):
            onboarding.accept(self.db, old)
        editor.commit()
        editor.ui.box.showerror.assert_not_called()
        self.assertEqual(ledger.current(self.db)[1]["name"], "虚构窗口修改")
        self.assertEqual(editor.result["revision"], 1)

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "optional passphrase protection")
    def test_conflict_while_setting_passphrase_cannot_overwrite_external_draft(self):
        editor = self._mock_editor()
        old = editor.key
        other = ledger.connect(self.root)
        self.addCleanup(other.close)
        def ask(_):
            if onboarding.editable(other)[2] == old:
                onboarding.stage(other, {"name": "虚构外部修改"}, allow_plain=True)
            return "synthetic local test only"
        self.db._ask = ask
        editor.secure("passphrase")
        self.assertEqual(vault.mode(self.db), "passphrase")
        editor.ui.box.showerror.assert_called_once()
        self.assertEqual(editor.key, old)
        editor.commit()
        self.assertEqual(editor.ui.box.showerror.call_count, 2)
        self.assertEqual(onboarding.revision(self.db), 0)
        self.assertEqual(onboarding.editable(self.db)[0]["name"], "虚构外部修改")

    def test_changed_revision_cannot_rebind_editor(self):
        editor = self._mock_editor()
        ledger.confirm(self.db, {"name": "虚构外部确认"})
        editor.secure("passphrase")
        self.assertEqual(vault.mode(self.db), "plain")
        editor.ui.box.showerror.assert_called_once()
        self.assertEqual(ledger.current(self.db)[1]["name"], "虚构外部确认")

    def test_plain_file_requires_acknowledgment_and_intro_adapts_to_actual_control(self):
        path = self.root/"synthetic.txt"
        path.write_text("姓名：虚构同学", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "allow-plain"):
            self.cmd("parse", str(path))
        parsed = self.cmd("parse", str(path), "--allow-plain")
        with self.assertRaisesRegex(ValueError, "allow-plain"):
            self.cmd("confirm", parsed["draft"])
        form = ledger.read(ROOT/"assets/form.json")
        form["fields"]["个人介绍"]["max_length"] = 45
        snap = workflow.prepare(1, self.sample, self.jobs[0], form, 500)
        value = snap["plan"]["values"]["个人介绍"]
        self.assertLessEqual(len(value.encode("utf-16-le"))//2, 45)
        self.assertTrue(value)
        self.assertIn(value.splitlines()[0], workflow.resume.tailor(self.sample, self.jobs[0], 500))

    @unittest.skipUnless(os.environ.get("CAMPUS_TEST_DESKTOP"), "optional local Tk")
    def test_desktop_import_navigate_review_and_commit(self):
        path = self.root/"demo.txt"
        path.write_text("姓名：示例申请者\n学历：本科\n专业：软件工程\n"
                        "教育经历\n虚构学院 | 本科 | 软件工程\n"
                        "项目经历\n项目一 | 开发 | 练习\n项目二 | 设计 | 练习\n", encoding="utf-8")
        with desktop.session() as ui:
            ui.root.withdraw()
            editor = desktop.Editor(ui, self.db, self.root, path)
            editor.show(1)
            editor.show(2)
            editor.controls["cities"].insert(0, "示例市、测试市")
            editor.controls["show_gpa"].set("隐藏")
            editor.controls["show_associate"].set("隐藏")
            editor.controls["education"].set("仅最高学历")
            editor.show(3)
            editor.show(0)
            ui.review, ui.box = Mock(return_value=True), Mock()
            ui.box.askyesno.return_value = True
            editor.commit()
            self.assertTrue(editor.result["confirmed"])
            ui.box.showerror.assert_not_called()
        data = ledger.current(self.db)[1]
        self.assertEqual([v["name"] for v in data["projects"]], ["项目一", "项目二"])
        self.assertEqual(data["preferences"]["cities"], ["示例市", "测试市"])
        self.assertEqual(data["display"], dict(show_gpa=False, show_associate=False, education="highest"))

    def test_public_index_local_screening_and_aliases(self):
        with patch.object(discovery, "_browser") as browser, patch.object(jobs, "_read") as fetch:
            q = self.cmd("index-query", "锦鲤", "--keyword", "软件")
            self.assertIn("site:jinliqiuzhi.com", q["query"])
            self.assertFalse(self.cmd("discover", "锦鲤", "--online")["pages"])
            with self.assertRaises(ValueError):
                self.cmd("index-query", "锦鲤", "--keyword", "demo@example.invalid")
            rows = [dict(LEAD, requirements={}, password_hint="ignored"),
                    dict(LEAD, major="材料学"), dict(LEAD, major=""), dict(LEAD, url=URL)]
            with patch.object(onboarding, "input_json", return_value=rows):
                result = self.cmd("leads", "锦鲤", "--major", "软件工程")
                self.assertEqual(tuple(result[k] for k in ("related", "invalid", "filtered", "unknown", "added")),
                                 (1, 1, 1, 1, 1))
                self.assertEqual(self.cmd("leads", "锦鲤", "--major", "软件工程")["duplicates"], 1)
            before = jobs.get(self.db, 1)
            self.assertNotIn("requirements", before)
            self.assertNotIn("password_hint", before)
            self.assertEqual(jobs.screen(self.sample, before)["status"], "review")
            self.assertEqual(self.cmd("index-query", "jinli")["known_count"], 1)
            browser.assert_not_called()
            fetch.assert_not_called()

    def test_preferred_major_and_conflicting_summary_retained_for_review(self):
        def examine(major, jd):
            return sourcing.leads(self.db, "锦鲤", [dict(LEAD, major=major, jd=jd)],
                                  filters={"major": "旅游管理"})
        self.assertEqual(examine("仅限市场营销专业", "限市场营销专业")["filtered"], 1)
        for major, jd in (("市场营销专业优先，其他专业亦可", "专业不限"),
                          ("市场营销优先", "欢迎应届生"), ("仅限市场营销", "专业不限")):
            result = examine(major, jd)
            self.assertEqual(result["filtered"], 0)
            self.assertEqual(jobs.screen(self.sample, jobs.get(self.db, result["ids"][0]))["status"], "review")

    def test_provider_resume_after_network_interruption(self):
        calls = []
        def fetch(page):
            calls.append(page)
            if len(calls) == 2:
                raise TimeoutError()
            return [dict(LEAD, title=f"软件研发{page}", url=f"/jobs/{page}.html")], page == 2
        def run():
            return discovery.collect_authorized(self.db, "jinli", adapter_id="fixture",
                    fetch_page=fetch, filters={"major": "软件工程"}, pages=2)
        with self.assertRaises(TimeoutError):
            run()
        self.assertEqual(len(jobs.all_jobs(self.db)), 1)
        self.assertTrue(run()["exhausted"])
        self.assertEqual(calls, [1, 2, 2])
        self.assertEqual(len(jobs.all_jobs(self.db)), 2)

    def test_review_requires_current_evidence_and_exact_corporate_identity(self):
        sourcing.leads(self.db, "jinli", [LEAD])
        def check(text):
            return sourcing.inspect_text(self.db, 1, URL, text, "user_text", {"job_code": "LAB19"})
        for stale in ("招聘已结束", "人机验证", "登录后查看"):
            with self.assertRaises(ValueError):
                check(TEXT + stale)
        proof = check(TEXT)["evidence"]
        self.assertTrue(proof)
        for value in ("上海", "LAB19", "软件研发", "虚构示例公司"):
            self.assertIsNone(check(TEXT.replace(value, "其他"))["evidence"])
        with self.assertRaises(ValueError):
            sourcing.resolve(self.db, 1, proof, CHECKED)
        proof = check(TEXT)["evidence"]
        with self.assertRaises(ValueError):
            sourcing.resolve(self.db, 1, proof, dict(CHECKED, job_code="OTHER"))
        with patch.object(ledger, "stamp", return_value=ledger.stamp()+86400), self.assertRaises(ValueError):
            sourcing.resolve(self.db, 1, proof, CHECKED)
        self.assertFalse(sourcing.resolve(self.db, 1, proof, CHECKED)["authorized"])
        self.assertEqual(self.cmd("index-query", "jinli")["known_count"], 1)
        self.assertEqual(sourcing.leads(self.db, "jinli", [LEAD])["duplicates"], 1)
        self.assertEqual(jobs.get(self.db, 1)["url"], URL)
        self.assertEqual(self.cmd("grants"), [])

    def test_official_cli_local_file_and_list_only(self):
        with self.db:
            jobs.ingest(self.db, [dict(LEAD, listing_only=True, url=discovery.ENTRY[discovery.OFFER])])
        path = self.root/"role.txt"
        path.write_text(TEXT, encoding="utf-8")
        with patch.object(onboarding, "input_json", side_effect=[dict(job_code="LAB19"), CHECKED]):
            data = self.cmd("official", "1", "--url", URL, "--text", str(path), "--facts-stdin")
            self.assertTrue(all(data["signals"].values()))
            result = self.cmd("review-job", "1", data["evidence"], "--reviewed")
            self.assertEqual(result["source"], "user_text")
        self.assertEqual(jobs.get(self.db, 1)["job_code"], "LAB19")
        self.assertNotIn("listing_only", jobs.get(self.db, 1))

    def test_public_visit_no_cross_host_signatures_or_writes(self):
        target = urlsplit("https://sample.jobs.feishu.cn/campus/position/42/detail")
        path = "https://sample.jobs.feishu.cn/api/42?portal_type=demo&with_recommend=0&_signature=demo"
        request = Mock(resource_type="xhr", url=path, method="GET")
        self.assertFalse(sourcing._resource(request, target).query)
        for bad in [path.replace("42", "51"), path.replace("sample.", "other."),
                    path + "&email=demo", path.replace("/api", "/login") + "&other=1"]:
            request.url = bad
            with self.assertRaises(ValueError):
                sourcing._resource(request, target)
        request.url = path
        request.method = "POST"
        with self.assertRaises(ValueError):
            sourcing._resource(request, target)
        for url in (LEAD["url"], discovery.ENTRY["Offer派"], path, "https://sample.local/"):
            with self.assertRaises(ValueError):
                sourcing.employer_url(url)

    def test_watch_incremental_reopen_stop_and_manual_retry(self):
        ledger.confirm(self.db, self.sample)
        sources = [{"feed": {"pages": [self.jobs[:1], self.jobs[1:]]}, "pages": 1}]
        first = runner.cycle(self.db, self.root, sources)
        self.assertEqual(len(first["previews"]), 1)
        second = runner.cycle(self.db, self.root, sources)
        self.assertFalse(second["previews"] or second["sources"])
        with patch.object(ledger, "stamp", return_value=ledger.stamp()+1900):
            third = runner.cycle(self.db, self.root, sources)
            self.assertEqual(len(third["previews"]), 2)
        with patch.object(runner, "call_source", side_effect=ValueError("invalid")):
            report = runner.cycle(self.db, self.root, sources, force=True)
        self.assertTrue(report["sources"][0]["paused"])
        self.assertEqual(self.cmd("status")["paused_checks"], 1)
        self.assertFalse(runner.cycle(self.db, self.root, sources)["sources"])
        self.assertFalse(runner.cycle(self.db, self.root, sources, force=True)["sources"][0]["paused"])
        with ledger.worker(self.root, self.db):
            self.assertEqual(self.cmd("stop")["grants"], 0)
            self.assertEqual(runner.watch(self.db, self.root, cycles=1)["cycles"], 0)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(self.cmd("watch", "--cycles", "1")["cycles"], 1)
        self.assertEqual(self.cmd("status")["worker"]["state"], "stopped")
        with self.assertRaises(ValueError):
            self.cmd("watch", "--cycles", "1", "--check-receipts")

    def test_source_backoff_independent_resume_and_lock(self):
        ledger.confirm(self.db, self.sample)
        sources = [{"feed": {"pages": [[j]]}, "pages": 1} for j in self.jobs[:2]]
        with ledger.lock(self.root, "source"):
            self.assertTrue(all("error" in r for r in runner.cycle(self.db, self.root, sources)["sources"]))
        with patch.object(runner, "call_source", side_effect=[TimeoutError("private"), {"added": 1}]):
            result = runner.cycle(self.db, self.root, sources, force=True)
        self.assertEqual(result["sources"][1]["added"], 1)
        self.assertNotIn("private", str(result))
        for time, count in [(1300, 1), (1500, 2), (2700, 3)]:
            with patch.object(ledger, "stamp", return_value=time):
                result = runner._record(self.db, ["retry"], lambda: {"error": "TimeoutError"}, 100)
                self.assertEqual(result["attempts"], count)
                self.assertEqual(result["paused"], count == 3)

    def test_unfinished_claim_revoked_on_worker_recovery(self):
        ledger.confirm(self.db, self.sample)
        with self.db:
            jobs.ingest(self.db, self.jobs)
        key = workflow.preview(self.db, 1)["preview"]
        with self.db:
            self.db.execute("INSERT INTO grants VALUES(1,?,?,?,1)", (key, "demo", ledger.stamp()+180))
            self.db.execute("INSERT INTO grant_scopes VALUES(1,'apply')")
        with ledger.worker(self.root, self.db):
            self.assertFalse(self.cmd("grants"))
            self.assertEqual(self.cmd("todos")[0]["state"], "hold_live")
            self.assertEqual([r["job_id"] for r in workflow.run(self.db, self.root)], [2, 3])


if __name__ == "__main__":
    unittest.main()
