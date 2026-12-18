"""All test data and responses are local and fictional."""
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / ".agents" / "skills" / "campus-apply"
sys.path.insert(0, str(SKILL / "scripts"))
import jobs


class Listings(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        jobs.init(self.db)
        self.rows = json.loads((SKILL / "assets/jobs.json").read_text(encoding="utf-8"))
        self.a, self.b, self.c = self.rows

    def test_same_link_changed_threshold_cannot_reuse_old_requirements(self):
        for n, field in enumerate(("degree", "major", "cohort")):
            a = dict(self.a, job_code=f"DEG-{n}", url=self.a["url"]+str(n))
            updated = dict(a, **{field: "资格有变化"})
            updated.pop("requirements")
            jid, = jobs.ingest(self.db, [a, updated])["ids"]
            job = jobs.get(self.db, jid)
            self.assertEqual(job["conflicts"][0][field], "资格有变化")
            self.assertEqual(jobs.screen({}, job)["status"], "review")

    def test_identifiers_keep_separators_and_case_even_with_identical_titles(self):
        codes = ("12-34", "1-234", "1234", "12_34", "AB-34", "ab-34")
        rows = [dict(self.a, job_code=code, url=self.a["url"]+str(i)) for i, code in enumerate(codes)]
        self.assertEqual(jobs.ingest(self.db, rows)["added"], len(rows))
        self.assertEqual(jobs.ingest(self.db, rows)["duplicates"], len(rows))
        self.assertEqual([r[0] for r in self.db.execute("SELECT code FROM jobs ORDER BY id")], list(codes))
        self.assertEqual(jobs.ingest(self.db, [dict(rows[0], url="https://example.org/alternate")])["ids"], [1])

    def test_hard_preferred_optional_and_unknown(self):
        profile = dict(degree="本科", major="计算机科学与技术", graduation_year=2027, english="CET-4")
        good, rejected, review = [jobs.screen(profile, j) for j in self.rows]
        self.assertEqual((good["status"], rejected["status"], review["status"]),
                         ("eligible", "rejected", "review"))
        self.assertTrue(good["preferences"])
        self.assertTrue(good["optional"])
        self.assertFalse(good["reasons"])
        for key, wrong in (("degree", "专科"), ("graduation_year", 2028), ("major", "历史学")):
            self.assertEqual(jobs.screen(dict(profile, **{key: wrong}), self.a)["status"], "rejected")
        unknown = dict(profile, english="")
        self.assertEqual(jobs.screen(unknown, self.a)["status"], "review")
        self.assertEqual(jobs.screen(profile, dict(self.a, requirements={"unknown": True}))["status"],
                         "review")
        profile["preferences"] = {"exclude": ["数据分析"]}
        self.assertEqual(jobs.screen(profile, self.a)["status"], "rejected")

    def test_same_job_cross_platform_and_different_official_codes(self):
        alt = dict(self.a, platform="Offer派", url="https://www.offerpai.com.cn/jobs/123")
        alt.pop("job_code")
        alt["company"] += "有限公司"
        alt["city"] += "市"
        stats = jobs.ingest(self.db, [self.a, alt, self.a, alt])
        self.assertEqual([1], stats["ids"])
        self.assertEqual(1, stats["added"])
        self.assertEqual(2, stats["duplicates"])
        job = jobs.get(self.db, 1)
        self.assertEqual(job["url"], self.a["url"])
        self.assertEqual(len(job["origins"]), 2)
        self.assertEqual([job], jobs.all_jobs(self.db))
        other = dict(self.a, job_code="OTHER", url=self.a["url"] + "-2")
        self.assertEqual([2], jobs.ingest(self.db, [other])["ids"])
        self.assertEqual(1, jobs.ingest(self.db, [dict(self.a, job_code="OTHER")])["invalid"])
        self.assertEqual(2, len(jobs.all_jobs(self.db)))

    def test_ambiguous_or_contradictory_conditions_and_untrusted_feed(self):
        profile = dict(degree="本科", major="软件工程", graduation_year=2027)
        broad = dict(self.a, requirements={"majors": ["计算机类"]})
        self.assertEqual(jobs.screen(profile, broad)["status"], "review")
        for exclusion in ("不接受软件工程专业", "非2027届", "本科除外"):
            item = dict(self.a, requirements={}, jd=exclusion)
            self.assertEqual(jobs.screen(profile, item)["status"], "review")
        raw = json.dumps([dict(self.a, requirements={}, source_url=self.b["url"])])
        with patch.object(jobs, "_read", return_value=raw):
            result = jobs.search(self.db, {"url": "https://careers.example.org/openings"})
        self.assertEqual(result["added"], 1)
        item = jobs.get(self.db, 1)
        self.assertNotIn("source_url", item)
        self.assertNotIn("requirements", item)
        self.assertEqual(jobs.screen(profile, item)["status"], "review")

    def test_url_tracking_and_updated_jd(self):
        jobs.ingest(self.db, [self.a])
        refreshed = dict(self.a, url=self.a["url"] + "?utm_source=demo", jd="要求已更新")
        refreshed.pop("requirements")
        refreshed.pop("job_code")
        refreshed["title"] += "方向"
        self.assertEqual([1], jobs.ingest(self.db, [refreshed])["ids"])
        self.assertNotIn("requirements", jobs.get(self.db, 1))
        self.assertEqual("要求已更新", jobs.get(self.db, 1)["jd"])

    def test_bind_list_without_city_or_with_city_options(self):
        for n, city in enumerate(("", "杭州市、上海市"), 1):
            employer = dict(self.a, company=f"示例企业{n}", url=self.a["url"]+str(n))
            original = dict(company=employer["company"] + "有限公司", title=self.a["title"],
                            city=city, listing_only=True, url="https://www.offerpai.com.cn/jobs")
            self.assertEqual([n], jobs.ingest(self.db, [original])["ids"])
            result = jobs.resolve_listing(self.db, n, employer)
            self.assertEqual((1, [n]), (result["updated"], result["ids"]))
            self.assertEqual("上海", jobs.get(self.db, n)["city"])
            self.assertNotIn("listing_only", jobs.get(self.db, n))
            self.assertEqual([n], jobs.ingest(self.db, [original])["ids"])
            self.assertEqual(employer["url"], jobs.get(self.db, n)["url"])
            self.assertEqual(1, jobs.resolve_listing(self.db, n, employer)["invalid"])

    def test_binding_does_not_override_conflicts(self):
        card = dict(company=self.a["company"], title=self.a["title"], city="上海、杭州",
                    job_code=self.a["job_code"], listing_only=True,
                    url="https://www.offerpai.com.cn/jobs")
        jobs.ingest(self.db, [card, self.b])
        before = jobs.all_jobs(self.db)
        for field, conflict in (("company", "另一企业"), ("title", "其他职位"),
                                ("job_code", "OTHER"), ("city", "南京"),
                                ("city", "上海、杭州"), ("url", self.b["url"]),
                                ("url", "https://jinliqiuzhi.com/jobs/1.html")):
            with self.subTest(field=field):
                result = jobs.resolve_listing(self.db, 1, dict(self.a, **{field: conflict}))
                self.assertEqual(1, result["invalid"])
                self.assertEqual(before, jobs.all_jobs(self.db))

    def test_bad_rows_and_links_do_not_block_valid_entries(self):
        bad = [dict(self.a, url=url) for url in ("http://example.org", "file:///tmp",
               "https://example.org/apply?access_token=", "https://127.0.0.1/",
               "https://demo@example.org/apply")]
        stats = jobs.ingest(self.db, bad + [None, self.a])
        self.assertEqual(len(bad)+1, stats["invalid"])
        self.assertEqual(1, stats["added"])

    def test_incremental_scan_filters_and_restart(self):
        source = {
            "platform": "公开源",
            "filters": {"city": "上海", "keyword": "分析", "degree": "本科",
                        "graduation_year": 2027, "major": "计算机科学与技术",
                        "company_type": "民营", "published_since": "2026-03-01"},
            "pages": [[dict(self.a, published="2026-04-01")],
                      [self.b, dict(self.c, published="2026-01-01")]],
        }
        self.assertEqual(2, jobs.search(self.db, source)["next_page"])
        self.db.commit()
        result = jobs.search(self.db, source)
        self.assertTrue(result["exhausted"])
        self.assertEqual(2, result["filtered"])
        self.assertEqual(1, jobs.search(self.db, source, pages=2)["duplicates"])
        self.assertEqual(1, len(jobs.all_jobs(self.db)))

    @patch.object(jobs.time, "sleep")
    @patch.object(jobs, "_read")
    def test_page_failure_does_not_lose_previous_progress(self, read, sleep):
        source = {"url": "https://careers.example.org/page/{page}", "items_path": "data.posts",
                  "fields": {"title": "name", "url": "details.link"}}
        response = json.dumps({"data": {"posts": [
            {"name": "示例校招", "details": {"link": self.a["url"]}}]}})
        read.side_effect = [response, TimeoutError(), '{"data":{"posts":[]}}']
        result = jobs.search(self.db, source, pages=2, checkpoint=self.db.commit)
        self.assertEqual(1, result["added"])
        self.assertEqual("TimeoutError", result["error"])
        self.assertEqual(2, result["next_page"])
        self.assertFalse(self.db.in_transaction)
        self.db.rollback()
        self.assertEqual(1, len(jobs.all_jobs(self.db)))
        self.assertTrue(jobs.search(self.db, source)["exhausted"])
        self.assertEqual(read.call_args.args[0], source["url"].replace("{page}", "2"))

    @patch.object(jobs, "_read")
    def test_platform_links_only_and_official_resolution(self, read):
        for name, host, path in (("Offer派", "www.offerpai.com.cn", "/jobs/123"),
                                 ("锦鲤求职", "jinliqiuzhi.com", "/jobs/456.html")):
            read.return_value = (f'<a href="{path}"><span>查看详情</span></a>'
                                 '<a href="https://example.org/jobs/12">广告</a>')
            source = {"url": "https://" + host + "/", "platform": name}
            if name == "锦鲤求职":
                with self.assertRaises(ValueError):
                    jobs.search(self.db, source)
                parser = jobs._Listings(source["url"])
                parser.feed(read.return_value)
                result = jobs.ingest(self.db, parser.items)
            else:
                result = jobs.search(self.db, source)
            self.assertEqual(1, result["added"])
            row = jobs.get(self.db, result["ids"][0])
            self.assertEqual("review", jobs.screen({}, row)["status"])
        jobs.ingest(self.db, [dict(self.a, source_url="https://www.offerpai.com.cn/jobs/123")])
        self.assertEqual(jobs.get(self.db, 1)["url"], self.a["url"])
        read.assert_called_once()

    @patch.object(jobs, "_read")
    def test_public_jobposting_schema_is_a_lead_only(self, read):
        read.return_value = """<script type="application/ld+json">
            {"@type":"JobPosting","hiringOrganization":{"name":"示例企业"},
             "title":"示例校招","description":"<b>示例职责</b>","jobLocation":{
             "address":{"addressLocality":"上海"}}}</script>"""
        source = {"url": self.a["url"]}
        self.assertEqual(1, jobs.search(self.db, source)["added"])
        item = jobs.get(self.db, 1)
        self.assertEqual("示例企业", item["company"])
        self.assertEqual("review", jobs.screen({}, item)["status"])

    def test_aggregators_never_pass_as_issuer(self):
        for domain in ("jinliqiuzhi.com", "app.jinliqiuzhi.com", "www.offerpai.com.cn",
                       "offerpai.com.cn"):
            job = dict(self.a, url="https://" + domain + "/jobs/demo", requirements={})
            self.assertEqual("review", jobs.screen({}, job)["status"])

    @patch.object(jobs.time, "sleep")
    @patch.object(jobs, "_read")
    def test_repeated_pages_and_refresh_of_resolved_leads(self, read, sleep):
        source = {"url": "https://www.offerpai.com.cn/jobs?p={page}"}
        read.return_value = '<a href="/jobs/12">查看详情</a>'
        result = jobs.search(self.db, source, pages=5)
        self.assertTrue(result["exhausted"])
        self.assertEqual(2, read.call_count)
        resolved = dict(self.a, source_url="https://www.offerpai.com.cn/jobs/12")
        jobs.ingest(self.db, [resolved])
        read.return_value += '<a href="/jobs/13">查看详情</a>'
        result = jobs.search(self.db, source)
        self.assertEqual((1, 1), (result["added"], result["duplicates"]))
        self.assertEqual(self.a["url"], jobs.get(self.db, 1)["url"])
        self.assertEqual(2, len(jobs.all_jobs(self.db)))
