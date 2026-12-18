"""Offline tests. Synthetic browser traffic is fulfilled in memory."""
from contextlib import nullcontext
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]/".agents"/"skills"/"campus-apply"
sys.path.insert(0, str(BASE/"scripts"))
import discovery as d
import jobs


class FakeOffer:
    """Synthetic public cards with stable detail URLs and adjustable ordering."""
    applied = {}
    notes = ()

    def __init__(self, *descriptions):
        self.cards = [dict(title=f"运营{i}", company="示例企业", city="上海",
                           updated_label="12-01更新") for i in range(len(descriptions))]
        self.descriptions = dict(zip((c["title"] for c in self.cards), descriptions))
        self.opened = []

    def open(self, remote):
        self.remote = remote

    def read(self, n):
        return self.cards, True

    def detail(self, index, item):
        assert self.cards[index] == item
        title = item["title"]
        self.opened.append(title)
        return dict(url=f"/jobs/{100 + list(self.descriptions).index(title)}",
                    jd=self.descriptions[title])


class Discovery(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        jobs.init(self.db)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def save(self, name, data):
        path = self.home/name
        path.write_text(data, encoding="utf-8")
        return str(path)

    @patch.object(d, "_browser", side_effect=AssertionError)
    def test_saved_pages_resume_incremental_and_filter(self, unused):
        first = self.save("jobs.html", """
            <article><a href="/jobs/101.html">测试开发</a>
              <span class="jl-city">上海</span><span>本科</span>
              <a href="/companies/demo/">示例平台有限公司</a>
              <span class="jl-degree">本科及以上</span><span>专业：软件工程</span>
              <p class="jl-summary">面向2027届毕业生</p><span>时间 2026-10-01</span>
              <script>throw new Error('must not be evaluated')</script>
            </article>""")
        second = self.save("jobs.csv", """公司,职位,地点,学历,专业,届别,发布日期
示例平台,测试开发,上海市,本科,软件工程,2027,2026-10-01
示例乙,嵌入式开发,上海,硕士,软件工程,2027,2026-10-02
示例丙,数据开发,上海,本科,金融学,2027,2026-10-01
示例丁,工具开发,上海,本科,不限,2027,2026-10-01
示例戊,数据开发,上海,本科,,2027,2026-10-01""")
        args = dict(saved_pages=[first, second], degree="本科", city="上海", keyword="开发",
                    major="软件工程", published_since="2026-09-01", graduation_year=2027,
                    checkpoint=self.db.commit)
        result = d.search(self.db, "锦鲤求职", **args)
        self.assertEqual(1, result["added"])
        self.assertEqual(2, result["next_page"])
        self.assertNotIn("throw", str(jobs.get(self.db, 1)))
        self.db.rollback()
        result = d.search(self.db, "锦鲤求职", **args)
        self.assertTrue(result["exhausted"])
        self.assertEqual((1, 2, 1), (result["added"], result["filtered"], result["unknown"]))
        self.assertEqual(2, len(jobs.all_jobs(self.db)))
        self.assertEqual(0, d.search(self.db, "锦鲤", pages=2, reset=True, **args)["added"])
        self.assertEqual(1, d.search(self.db, "锦鲤", saved_pages=[first])["duplicates"])

    @patch.object(d, "_browser", side_effect=AssertionError)
    def test_saved_text_deduplicated_across_platforms(self, unused):
        a = self.save("a.txt", "公司：示例软件\n职位：软件测试\n地点：上海\n链接：https://jinliqiuzhi.com/jobs/10.html")
        b = self.save("b.txt", "公司\t职位\t城市\t岗位链接\n示例软件\t软件测试\t上海市\thttps://www.offerpai.com.cn/jobs/12")
        d.search(self.db, "锦鲤", saved_pages=[a])
        d.search(self.db, "offer派", saved_pages=[b])
        job, = jobs.all_jobs(self.db)
        self.assertEqual(2, len(job["origins"]))
        self.assertEqual("review", jobs.screen({}, job)["status"])

    def test_user_pasted_visible_cards(self):
        first = self.save("a.txt", """软件实现
时间 2026-10-01
上海
本科及以上
2027 届
校招
专业：软件工程
示
示例甲
民营企业
AI一键网申
详情 →""")
        second = self.save("b.txt", """软件实现
上海市
校招
本科
待匹配
示例甲
民营企业
10-01更新
问Nova
去投递""")
        result = d.search(self.db, "锦鲤", saved_pages=[first], major="软件工程",
                          degree="本科", graduation_year=2027, company_type="民营")
        self.assertEqual(1, result["added"])
        result = d.search(self.db, "Offer派", saved_pages=[second], city="上海", degree="本科")
        self.assertEqual([1], result["ids"])
        self.assertTrue(jobs.get(self.db, 1)["listing_only"])

    def test_explicit_exclusions_ranges_and_ambiguous_compounds(self):
        base = dict(title="研发", city="上海", jd="")
        for name, wanted, texts in (
            ("major", "软件工程", ("软件工程除外", "不接受软件工程专业", "仅限非软件工程",
                                   "不招软件工程，仅招材料学", "专业不限（软件工程除外）")),
            ("city", "上海", ("非上海", "全国（上海除外）", "上海以外", "不包括上海市")),
            ("degree", "本科", ("学历不限（本科除外）", "不接受本科")),
            ("graduation_year", 2027, ("2027届除外", "非2027届", "2027年毕业生不接受")),
        ):
            for text in texts:
                field = "cohort" if name == "graduation_year" else name
                with self.subTest(text=text):
                    for remote in ({}, {name: wanted}):
                        self.assertIs(d._match({**base, field: text}, {name: wanted}, remote), False)
        for text in ["2026-2028届", "2026至2028届", "2026届及以后", "2028届及以前", "2027、2028届"]:
            self.assertTrue(d._cohort_match(dict(base, cohort=text), 2027))
            self.assertTrue(d._cohort_match(dict(base, title=text), 2027))
        self.assertFalse(d._cohort_match(dict(base, title="2028届及以后"), 2027))
        for major in ("软件工程技术", "软件工程师"):
            self.assertIsNone(d._major_match(dict(base, major=major), "软件工程"))
        self.assertTrue(d._related_major("计算机相关专业", "软件工程"))
        self.assertTrue(d._related_major("计算机类", "软件工程"))
        self.assertFalse(d._related_major("非计算机类", "软件工程"))

    @patch.object(d, "_browser", side_effect=AssertionError)
    def test_no_jinli_network_or_sensitive_terms(self, unused):
        self.assertEqual(d.ENTRY[d.JINLI], d.search(self.db, "锦鲤")["entry"])
        for term in ("a@" + "example.invalid", "12345678", "12-34 567", "https://example.org"):
            with self.assertRaises(ValueError):
                d.search(self.db, "Offer派", keyword=term, remote_filters=True)
        with self.assertRaises(ValueError):
            d.search(self.db, "未知来源")
        with self.assertRaises(ValueError):
            d.search(self.db, "锦鲤", saved_pages=["//example.invalid/share/page.html"])

    def test_shared_list_url_is_not_a_job_id(self):
        a = d._entry(dict(company="示例", title="一"), d.OFFER)
        b = d._entry(dict(company="示例", title="二"), d.OFFER)
        self.assertEqual(2, jobs.ingest(self.db, [a, b])["added"])
        detail = d._entry(dict(company="示例", title="一", url="/jobs/101", jd="示例职责"), d.OFFER)
        self.assertEqual([1], jobs.ingest(self.db, [detail])["ids"])
        jobs.ingest(self.db, [a])
        self.assertEqual(detail["url"], jobs.get(self.db, 1)["url"])
        self.assertNotIn("listing_only", jobs.get(self.db, 1))
        self.assertEqual("示例职责", jobs.get(self.db, 1)["jd"])

    def test_no_cross_site_or_mutations(self):
        for method, url, kind in [
            ("POST", "https://example.org"+d._LIST, "xhr"),
            ("POST", d.ENTRY[d.OFFER]+"/submit", "xhr"),
            ("GET", d.ENTRY[d.OFFER]+"/submit", "document"),
            ("GET", d.ENTRY[d.OFFER]+"/login", "fetch"),
            ("PUT", d.ENTRY[d.OFFER], "xhr"),
        ]:
            self.assertFalse(d._allowed(SimpleNamespace(method=method, url=url, resource_type=kind)))

    def search(self, reader, **filters):
        with patch.object(d, "_browser", return_value=nullcontext(reader)):
            return d.search(self.db, d.OFFER, checkpoint=self.db.commit, **filters)

    def test_weak_cards_are_page_scoped_and_identical_lists_do_not_end_search(self):
        class Reader(FakeOffer):
            def read(inner, n):
                inner.number = n
                return inner.cards, n == 3

            def detail(inner, index, card):
                inner.opened.append(inner.number)
                return dict(url=f"/jobs/{300 + inner.number}", jd="财务" if inner.number == 1 else "采购")

        reader = Reader("运营")
        first = self.search(reader, keyword="采购", pages=3, details=1)
        self.assertEqual((first["next_page"], first["pending"], first["filtered"]), (2, 1, 1))
        rest = self.search(reader, keyword="采购", pages=3, details=3)
        self.assertTrue(rest["exhausted"])
        self.assertEqual(reader.opened, [1, 2, 3])
        self.assertEqual({jobs.get(self.db, i)["url"].split("/")[-1] for i in rest["ids"]}, {"302", "303"})
        self.assertEqual(self.search(reader, keyword="采购", pages=3, details=0)["cache_hits"], 3)
        fresh = self.search(reader, keyword="采购", pages=3, details=3, reset=True)
        self.assertEqual((fresh["duplicates"], fresh["details"], fresh["cache_hits"]), (2, 3, 0))

    def test_provider_repeating_without_end_marker_respects_page_budget(self):
        calls = []
        def fetch(n):
            calls.append(n)
            return [dict(company="示例", city="合肥", title="助理", url="/jobs/444")], False
        result = d.collect_authorized(self.db, d.OFFER, adapter_id="local", fetch_page=fetch, pages=3)
        self.assertEqual(calls, [1, 2, 3])
        self.assertEqual((result["added"], result["duplicates"], result["next_page"]), (1, 2, 4))
        self.assertFalse(result["exhausted"])

    def test_07_update_marker_changes_and_reset_refresh(self):
        reader = FakeOffer("要求本科")
        self.assertEqual(1, self.search(reader)["added"])
        self.assertEqual("12-01更新", jobs.get(self.db, 1)["updated_label"])
        second = self.search(reader)
        self.assertEqual((1, 0), (second["cache_hits"], second["details"]))
        reader.cards[0]["updated_label"] = "12-02更新"
        reader.descriptions["运营0"] = "要求硕士"
        pending = self.search(reader, details=0)
        self.assertEqual((1, []), (pending["pending"], pending["ids"]))
        self.assertEqual(1, self.search(reader)["updated"])
        job = jobs.get(self.db, 1)
        self.assertEqual(("12-02更新", "要求硕士"), (job["updated_label"], job["jd"]))
        reader.descriptions["运营0"] = "要求博士"
        self.assertEqual(1, self.search(reader, reset=True)["details"])
        self.assertEqual("要求博士", jobs.get(self.db, 1)["jd"])
        reader.descriptions["运营0"] = ""
        self.assertEqual(1, self.search(reader, reset=True)["unknown"])
        reader.descriptions["运营0"] = "要求本科"
        self.assertEqual(1, self.search(reader)["details"])
        self.assertEqual("要求本科", jobs.get(self.db, 1)["jd"])

    def test_07_legacy_missing_label_and_expiry(self):
        reader = FakeOffer("要求本科")
        card = reader.cards[0]
        del card["updated_label"]
        old = d._entry(dict(card, url="/jobs/100", jd="旧详情"), d.OFFER)
        jobs.ingest(self.db, [old])
        with patch.object(d.time, "time", return_value=10000):
            self.assertEqual(1, self.search(reader)["details"])
            self.assertEqual(1, self.search(reader)["unmarked_hits"])
        reader.descriptions["运营0"] = "要求硕士"
        with patch.object(d.time, "time", return_value=10000 + d._UNMARKED_TTL):
            self.assertEqual(1, self.search(reader)["details"])
            self.assertEqual("要求硕士", jobs.get(self.db, 1)["jd"])
        with patch.object(d.time, "time", return_value=9000):
            self.assertEqual(1, self.search(reader)["details"])

    def test_08_only_detail_contains_keyword_and_major(self):
        reader = FakeOffer("负责采购。任职要求 软件工程专业", "负责销售。任职要求 软件工程专业",
                           "负责采购。任职要求 软件工程专业")
        reader.cards[2]["city"] = "北京"
        filters = dict(keyword="采购", major="软件工程", city="上海")
        stats = self.search(reader, **filters)
        self.assertEqual({}, reader.remote)
        self.assertEqual(["运营0", "运营1"], reader.opened)
        self.assertEqual((1, 2, 0), (stats["added"], stats["filtered"], stats["unknown"]))
        self.assertEqual("运营0", jobs.get(self.db, 1)["title"])
        # A previously negative JD can match a new local query without network.
        stats = self.search(reader, keyword="销售", city="上海", details=0)
        self.assertEqual((1, 2, 0), (stats["added"], stats["cache_hits"], stats["details"]))

    def test_08_progress_survives_restart_reordering_and_changed_card(self):
        reader = FakeOffer("销售", "采购", "采购")
        db_path = self.home/"progress.db"
        with sqlite3.connect(db_path) as self.db:
            jobs.init(self.db)
            empty = self.search(reader, keyword="采购", details=0)
            self.assertEqual((3, 3, 0), (empty["pending"], empty["unknown"], empty["filtered"]))
            stats = self.search(reader, keyword="采购", details=1, pages=3)
            self.assertEqual((2, 1, 1), (stats["pending"], stats["filtered"], stats["next_page"]))
            self.assertFalse(stats["exhausted"])
        self.db.close()
        self.db = sqlite3.connect(db_path)
        self.addCleanup(self.db.close)
        reader.cards.reverse()
        stats = self.search(reader, keyword="采购", details=1)
        self.assertEqual((1, 1), (stats["pending"], stats["added"]))
        reader.cards[2]["updated_label"] = "12-02更新"
        reader.descriptions["运营0"] = "采购"
        stats = self.search(reader, keyword="采购", details=2)
        self.assertEqual((0, 2), (stats["pending"], stats["added"]))
        self.assertTrue(stats["exhausted"])
        self.assertEqual(["运营0", "运营2", "运营1", "运营0"], reader.opened)
        self.assertEqual(3, len(jobs.all_jobs(self.db)))

    def test_08_detail_priority_incomplete_evidence_and_remote_filter(self):
        reader = FakeOffer("销售", "采购")
        reader.cards[0]["company"] = "示例采购公司"
        stats = self.search(reader, keyword="采购", details=1)
        self.assertEqual(["运营1"], reader.opened)
        self.assertEqual(2, stats["added"])
        reader = FakeOffer("")
        stats = self.search(reader, keyword="其他", reset=True)
        self.assertEqual((0, 1), (stats["filtered"], stats["unknown"]))
        reader.applied = {"keyword": "其他"}
        stats = self.search(reader, keyword="其他", remote_filters=True, details=0)
        self.assertEqual({"keyword": "其他"}, reader.remote)
        self.assertEqual((0, 0), (stats["filtered"], stats["pending"]))

    def test_08_local_files_with_missing_jd_do_not_claim_mismatch(self):
        data = self.save("offer.csv", "公司,职位,更新标签\n示例,运营,12-03更新\n")
        stats = d.search(self.db, d.OFFER, saved_pages=[data], keyword="采购")
        self.assertEqual((1, 0, 0), (stats["unknown"], stats["filtered"], stats["pending"]))
        summary = self.save("summary.html", '<article><a href="/jobs/101.html">运营</a>'
                            '<p class="jl-summary">岗位摘要</p></article>')
        stats = d.search(self.db, d.JINLI, saved_pages=[summary], keyword="采购")
        self.assertEqual((1, 0), (stats["unknown"], stats["filtered"]))
        self.assertFalse(d._match(dict(title="采购", company="运营", jd="示例"),
                                  {"keyword": "购运"}, {}))

    def test_partial_details_and_unavailable_fields_are_not_negative_evidence(self):
        reader = FakeOffer("采购")
        with patch.object(reader, "detail", return_value=dict(
                jd="销售", url="/jobs/100", truncated=True)):
            stats = self.search(reader, keyword="采购")
            self.assertEqual((1, 0), (stats["unknown"], stats["filtered"]))
        self.assertEqual(1, self.search(reader, keyword="采购")["details"])
        reader.cards[0]["updated_label"] = "今天更新"
        stats = self.search(reader, published_since="2026-01-01", keyword="采购")
        self.assertEqual((0, 1, 0), (stats["details"], stats["unknown"], stats["pending"]))
        self.assertEqual(1, self.search(reader)["details"])
        self.assertEqual(1, self.search(reader)["unmarked_hits"])

    def test_same_page_budget_and_following_page_interruption(self):
        reader = FakeOffer("采购", "采购", "采购")
        pages = [reader.cards[:2], reader.cards[2:]]

        def read(n):
            reader.cards = pages[n-1]
            return reader.cards, n == len(pages)

        with patch.object(reader, "read", side_effect=read):
            config = dict(keyword="采购", pages=2, details=1)
            self.assertEqual(1, self.search(reader, **config)["next_page"])
            stats = self.search(reader, **config)
            self.assertEqual((2, 1), (stats["next_page"], stats["pending"]))
            with patch.object(reader, "detail", side_effect=TimeoutError):
                with self.assertRaises(TimeoutError):
                    self.search(reader, **config)
            self.db.rollback()
            stats = self.search(reader, **config)
        self.assertEqual((1, 1, True), (stats["added"], stats["next_page"], stats["exhausted"]))
        self.assertEqual(["运营0", "运营1", "运营2"], reader.opened)

    def test_committed_page_survives_interruption_and_filters_stay_local(self):
        class Reader:
            applied = {}
            notes = []
            def open(inner, remote):
                self.assertEqual({}, remote)

            def read(inner, n):
                if n == 2:
                    raise TimeoutError()
                return [dict(company="示例", title="开发", city="上海", major="软件工程")], False

        with patch.object(d, "_browser", return_value=nullcontext(Reader())):
            with self.assertRaises(TimeoutError):
                d.search(self.db, d.OFFER, keyword="开发", major="软件工程",
                         pages=2, details=0, checkpoint=self.db.commit)
        self.db.rollback()
        self.assertEqual(2, self.db.execute("SELECT page FROM search_cursors").fetchone()[0])
        self.assertEqual(1, len(jobs.all_jobs(self.db)))

    @unittest.skipUnless(os.environ.get("CAMPUS_TEST_BROWSER"), "optional isolated browser")
    def test_browser_local_keyword_in_detail_only(self):
        html = (PAGE.replace("岗位职责 开发示例", "专业要求 软件工程专业 采购方向")
                .replace("软件开发", "运营")
                .replace("add(1);add(2);", "add(1);")
                .replace('示例企业</span>', '示例企业</span>'
                         '<span class="jobs-page__card-publish-time">12-02更新</span>'))

        def offline(route):
            if route.request.url == d.ENTRY[d.OFFER]:
                route.fulfill(content_type="text/html; charset=utf-8", body=html)
            elif route.request.url.endswith(d._LIST):
                route.fulfill(content_type="application/json", body="[]")
            else:
                route.abort()

        with patch.object(d, "_guard", offline):
            stats = d.search(self.db, d.OFFER, keyword="采购", major="软件工程",
                             channel=os.environ["CAMPUS_TEST_BROWSER"], details=1)
        self.assertEqual((1, 1, []), (stats["details"], stats["added"], stats["remote_fields"]))
        self.assertEqual("12-02更新", jobs.get(self.db, 1)["updated_label"])

    @unittest.skipUnless(os.environ.get("CAMPUS_TEST_BROWSER"), "optional isolated browser")
    def test_full_browser_select_scroll_detail_return(self):
        def offline(route):
            request = route.request
            if d._allowed(request) and request.url == d.ENTRY[d.OFFER]:
                route.fulfill(status=200, content_type="text/html; charset=utf-8", body=PAGE)
            elif d._allowed(request) and request.url.endswith(d._LIST):
                route.fulfill(status=200, content_type="application/json", body="[]")
            else:
                route.abort()

        with patch.object(d, "_guard", offline):
            stats = d.search(self.db, d.OFFER, channel=os.environ["CAMPUS_TEST_BROWSER"],
                             keyword="软件", city="上海", major="软件工程", degree="本科",
                             remote_filters=True, pages=2, details=1, checkpoint=self.db.commit)
        self.assertEqual(2, stats["pages"])
        self.assertEqual(3, stats["added"])
        self.assertEqual(1, stats["details"])
        self.assertEqual(4, len(stats["remote_fields"]))
        self.assertIn("开发示例", jobs.get(self.db, 1)["jd"])
        self.assertEqual("review", jobs.screen({}, jobs.get(self.db, 1))["status"])


PAGE = """
<body><div id="list">
<span>招聘分类</span><span class="list-filter-panel__filter-dropdown-item" onclick="load()">校招</span>
<span class="list-filter-panel__filter-chip" onclick="load()">上海市</span>
<span>学历要求</span><span class="list-filter-panel__filter-dropdown-item" onclick="load()">本科</span>
<span>不限专业</span><input placeholder="搜索专业">
<button class="job-category-selector__search-item">工学 → 计算机类 → 软件工程</button>
<button onclick="load()">确认</button><span class="list-filter-panel__major-label">软件工程</span>
<input class="jobs-page__search-input" onkeydown="if(event.key==='Enter')load()">
<div class="jobs-page__list" style="overflow-y:auto;height:135px"></div></div>
<div id="detail" style="display:none">
<h1 class="job-detail__job-title"></h1><div class="job-detail__section">岗位职责 开发示例</div>
<button onclick="backList()">返回</button></div>
<script>
const area=document.querySelector('.jobs-page__list');
function load(){
    const xhr = new XMLHttpRequest();
    xhr.open("POST","/api/public/job/list");
    xhr.send();
}
function add(i){
    area.insertAdjacentHTML('beforeend','<div class="jobs-page__job-card" style="height:90px">' +
        '<div class="jobs-page__card-title" onclick="show(this)">软件开发'+i+'</div>'+
        '<span class="jobs-page__card-tag">校招</span><span class="jobs-page__card-tag">本科</span>'+
        '<span class="jobs-page__card-tag">上海市</span><span class="jobs-page__card-company-name">示例企业</span></div>');
}
function show(e){
    document.querySelector('h1').innerText=e.innerText;
    history.pushState({},'', '/jobs/11');
    list.style.display='none'; detail.style.display='block';
}
function backList(){
    history.pushState({},'', '/jobs');
    list.style.display='block'; detail.style.display='none';
}
add(1);add(2);
area.addEventListener('scroll',()=>{
    if (area.scrollTop>0 && area.children.length===2) { load();add(3); }
});
</script></body>"""
