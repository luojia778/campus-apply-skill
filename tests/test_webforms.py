"""Synthetic data only. All optional browser routes are fulfilled in memory."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1] / ".agents/skills/campus-apply"
sys.path.insert(0, str(ROOT / "scripts"))
import webforms


def asset(name):
    return json.loads((ROOT / "assets" / (name + ".json")).read_text(encoding="utf-8"))


HOST = "https://careers.example.invalid"
JOB = dict(company="示例研究所", city="上海", title="数据分析", url=HOST + "/role")


def contract():
    return dict(code="DEMO", company=".company", account=".account", city=".city",
                title=".title", job_code=".code", form="form", submit="button",
                action=HOST + "/apply",
                fields={"姓名": dict(selector="#name", name="name", required=True),
                        "学历": dict(selector="select", name="degree", options=["本科"])},
                history=dict(url=HOST + "/history", loaded="#complete", count=".total",
                             row="article", title=".title", city=".city", job_code=".code",
                             status=".status", reference=".reference"))


class FormsTest(unittest.TestCase):
    def setUp(self):
        self.profile = asset("profile")
        self.form = contract()
        self.plan = webforms.plan(self.profile, JOB, "", self.form)

    def test_hidden_fields_and_unknown_ownership_never_fall_back(self):
        profile = dict(self.profile, display=dict(show_gpa=False, show_associate=False),
                       education=[dict(school="示例专科学校", degree="专科"), *self.profile["education"]])
        fields = {"学校": dict(source="education.0.school"), "绩点": dict(source="gpa", required=True),
                  "紧急联系人电话": dict(source="phone"), "邮件": dict(source="email", selector="#refereeEmail"),
                  "电话": dict(source="phone"), "备用": dict(source="name", name="emergencyName")}
        data = webforms.plan(profile, JOB, "", dict(fields=fields))
        self.assertEqual(data["values"], {"学校": self.profile["education"][0]["school"],
                                         "电话": self.profile["phone"]})
        self.assertEqual(set(data["missing"]), {"紧急联系人电话", "邮件", "绩点", "备用"})
        self.assertTrue(data["partial_education"])
        self.assertTrue(profile["gpa"])

    def test_generic_history_union_requires_complete_detail(self):
        page = Mock()
        page.locator.return_value.count.return_value = 1
        page.locator.return_value.is_visible.return_value = True
        page.locator.return_value.inner_text.return_value = "历史已加载"
        page.evaluate.return_value = True
        plan = dict(self.plan, local_choices=[dict(code="p1", city="上海", title="岗位甲", scoped=True)])
        values = {".total": "1", ".city": "上海", ".title": "岗位乙", ".code": "P2"}
        def records():
            with patch.object(webforms, "_open"), patch.object(webforms, "_identity"), \
                    patch.object(webforms, "_text", side_effect=lambda scope, key: values[key]):
                webforms._records(page, JOB, self.form, plan, before=True)
        with self.assertRaisesRegex(ValueError, "跨渠道"):
            records()
        values.update({".title": "岗位甲", ".code": "P1"})
        records()
        values[".total"] = "2"
        with self.assertRaisesRegex(ValueError, "完整加载"):
            records()

    def test_named_education_and_final_display_filter(self):
        profile = dict(self.profile, education=[dict(school="示例甲校", degree="专科"),
                                                dict(school="示例乙校", degree="本科")])
        fields = {"专科院校": dict(source="education.0.school"), "first": dict(source="education.0.school"),
                  "本科院校": dict(source="education.1.school"), "简介": dict(source="tailored")}
        def plan():
            return webforms.plan(profile, JOB, "Ｇ ｐ Ａ 3.92", dict(fields=fields))
        self.assertEqual(plan()["values"]["专科院校"], "示例甲校")
        profile["display"] = dict(show_gpa=False, show_associate=False, education="highest")
        self.assertEqual(plan()["values"], {"first": "示例乙校", "本科院校": "示例乙校"})
        self.assertEqual(set(plan()["missing"]), {"专科院校", "简介"})
        profile["education"].append(dict(school="同级第二段", degree="本科"))
        self.assertIn("本科院校", plan()["missing"])

    def test_history_wording_and_negative_controls(self):
        for prompt in ("请填写完整的教育经历", "请从高中起填写教育经历", "教育经历须全部填写",
                       "教育经历请从高中填起", "请完整填写教育经历", "请填写所有学历",
                       "Full education history"):
            self.assertTrue(webforms.complete_education_required(prompt), prompt)
        for prompt in ("只需最高学历", "请填写最高学历", "不要求完整教育经历", "教育经历（选填）"):
            self.assertFalse(webforms.complete_education_required(prompt), prompt)

    def test_generic_receipt_placeholders_and_wrong_code(self):
        page = Mock()
        page.locator.return_value.count.return_value = 1
        page.locator.return_value.is_visible.return_value = True
        page.locator.return_value.inner_text.return_value = "已加载"
        values = {".total": "1", ".city": JOB["city"], ".title": JOB["title"],
                  ".code": "DEMO", ".status": "已提交", ".reference": "ACK-155"}
        # The DOM binding now returns the complete current row for the shared parser.
        page.evaluate.side_effect = lambda script, arg: (
            [values[k] for k in (".title", ".city", ".code", ".status", ".reference")]
            if isinstance(arg, dict) else True)
        def read():
            with patch.object(webforms, "_open"), patch.object(webforms, "_identity"), \
                    patch.object(webforms, "_text", side_effect=lambda scope, key: values[key]):
                return webforms._records(page, JOB, self.form, self.plan, before=False)
        self.assertEqual(read()["receipt"], "ACK-155")
        for value in ("NULL", "undefined", "DEMO", "----", "0000", "Pending"):
            values[".reference"] = value
            with self.assertRaisesRegex(ValueError, "回执编号"):
                read()
        values[".code"] = "OTHER"
        with self.assertRaisesRegex(ValueError, "信息不一致"):
            read()

    def test_raw_identifiers_cannot_collapse_case_or_separator(self):
        record = dict(code="abc-01", raw_code="ABC-01", title="演示", city="南京", scoped=True)
        plan = dict(max_choices=2, local_choices=[record])
        webforms.check_choices(plan, [("ABC-01", "演示", "南京")], raw=True)
        for code in ("abc-01", "A-BC01", "ABC01"):
            with self.assertRaises(ValueError):
                webforms.check_choices(plan, [(code, "演示", "南京")], raw=True)

    def test_sample(self):
        form = asset("form")
        result = webforms.plan(self.profile, JOB, "项目概述", form)
        self.assertFalse(result["missing"])
        self.assertEqual(result["values"]["个人介绍"], "项目概述")
        self.assertEqual(result["values"]["毕业年份"], "2027")
        with self.assertRaises(ValueError):
            webforms.validate_live(JOB, form, result)

    def test_unavailable_fields(self):
        fields = self.form["fields"]
        fields["姓名"]["max_length"] = 1
        fields["学历"]["options"] = ["硕士"]
        fields["经历"] = dict(source="projects.1.name", required=True)
        fields["教育"] = dict(source="education.9.school", required=True)
        result = webforms.plan(self.profile, JOB, "", self.form)
        self.assertEqual(result["missing"], ["姓名", "学历", "教育"])
        self.assertEqual(result["values"]["经历"], self.profile["projects"][1]["name"])

    def test_attachments(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "demo.pdf"
            raw = b"%PDF-1.4\n%%EOF"
            path.write_bytes(raw)
            self.form["files"] = {"resume": dict(path=str(path), selector="#cv",
                                                  sha256=hashlib.sha256(raw).hexdigest())}
            result = webforms.plan(self.profile, JOB, "", self.form)
            self.assertEqual(result["files"]["resume"]["size"], len(raw))
            self.assertNotIn(str(path), json.dumps(result))
            path.write_bytes(raw + b"changed")
            self.assertEqual(webforms.plan(self.profile, JOB, "", self.form)["missing"], ["resume"])

    def test_hosts(self):
        for url in ["https://user@example.invalid", "http://careers.example.invalid",
                    "https://127.0.0.1", HOST + ".other.invalid", HOST + "\\@other.invalid"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                webforms.validate_live(JOB, dict(self.form, action=url), self.plan)
        for host, label in [("demo.zhiye.com", "beisen"), ("app.mokahr.com", "moka"),
                            ("demo.jobs.feishu.cn", "feishu"), ("fakemokahr.com", "generic")]:
            self.assertEqual(webforms._platform("https://" + host), label)

    def test_gate_before_browser(self):
        with patch.object(webforms, "_browser") as browser, self.assertRaises(ValueError):
            webforms.live(JOB, self.form, self.plan, None, Mock(), preflight=lambda: False)
        browser.assert_not_called()

    def test_mapping_rejects_credentials_and_unbound_controls(self):
        for extra in ({"password": "x"}, {"action": HOST + "/apply?token=x"}):
            with self.assertRaises(ValueError):
                webforms.plan(self.profile, JOB, "", dict(self.form, **extra))
        self.form["fields"]["姓名"].pop("name")
        with self.assertRaises(ValueError):
            webforms.validate_live(JOB, self.form, self.plan)

    def test_policy(self):
        policy = webforms._Policy(JOB["url"])
        for url, method, allowed in [(HOST, "GET", True), ("https://else.invalid", "GET", False),
                                     (self.form["action"], "POST", False)]:
            route = Mock()
            route.request.url = url
            route.request.method = method
            route.fetch.return_value.status = 200
            policy(route)
            self.assertEqual(route.fulfill.called, allowed)
            self.assertEqual(route.abort.called, not allowed)
        page, history = Mock(), Mock()
        policy.seal(page, history, self.form["history"]["url"])
        route.request.frame = page.main_frame
        route.request.is_navigation_request.return_value = True
        route.request.method = "GET"
        policy(route)
        route.fetch.assert_not_called()
        route.request.method = "POST"
        route.request.headers = {"content-type": "application/x-www-form-urlencoded"}
        route.request.post_data_buffer = b"name=demo"
        policy.payload = {"name": "demo"}
        policy.post = self.form["action"]
        policy(route)
        self.assertIsNone(policy.post)
        policy(route)
        route.fetch.assert_called_once_with(max_redirects=0, timeout=15000)
        route.fulfill.assert_called_once()
        self.assertEqual(route.abort.call_count, 3)

    def test_login_endpoint(self):
        with self.assertRaises(ValueError):
            webforms.login(HOST, None, action="https://other.example.invalid/login")
        policy = webforms._Policy(HOST, HOST + "/login")
        route = Mock()
        route.request.method = "POST"
        route.fetch.return_value.status = 200
        route.request.url = self.form["action"]
        policy(route)
        route.fetch.assert_not_called()
        route.request.url = HOST + "/login"
        policy(route)
        policy(route)
        route.fetch.assert_called_once()
        self.assertEqual(route.abort.call_count, 2)

    def test_unexpected_payload(self):
        request = Mock(headers={"content-type": "application/x-www-form-urlencoded"})
        for raw in (b"name=new", b"name=demo&extra=1", b"name=demo&name=demo"):
            request.post_data_buffer = raw
            with self.assertRaises(ValueError):
                webforms._match_payload(request, {"name": "demo"})

    @patch("builtins.input", return_value="APPLY")
    @patch.object(webforms, "_identity")
    @patch.object(webforms, "_button")
    @patch.object(webforms, "_fill")
    @patch.object(webforms, "_open")
    @patch.object(webforms, "_records")
    @patch.object(webforms, "_browser")
    def test_guard_rejection(self, browser, records, open_page, fill, button, identity, confirm):
        browser.return_value.__enter__.return_value = (Mock(), Mock())
        guard = Mock(return_value=False)
        with self.assertRaises(ValueError):
            webforms.live(JOB, self.form, self.plan, None, guard, lambda: True)
        guard.assert_called_once()
        button.return_value.click.assert_called_once_with(trial=True)

    @unittest.skipUnless(os.environ.get("CAMPUS_TEST_BROWSER"), "optional isolated browser")
    def test_synthetic_site(self):
        from playwright.sync_api import sync_playwright

        page_header = ('<meta charset=utf-8><div class=account>demo@example.invalid</div>'
                       '<div class=company>示例研究所</div>')
        role = '<b class=title>数据分析</b><b class=city>上海</b><b class=code>DEMO</b>'
        fixture = (page_header + role + '<form method=post action=/apply enctype="multipart/form-data">'
                   '<input required id=name name=name><select name=degree required>'
                   '<option></option><option>本科</option></select>'
                   '<input type=file name=cv id=cv required><button>提交申请</button></form>')
        sent, guards = [], []

        def respond(route):
            url = route.request.url
            if url == JOB["url"]:
                body = fixture
            elif url == self.form["action"] and route.request.method == "POST":
                sent.append(route.request.post_data_buffer)
                body = page_header
            elif url == HOST + "/history":
                body = page_header + f'<b id=complete>已加载</b><b class=total>{len(sent)}</b>'
                if sent:
                    body += (f'<article>{role}<b class=status>已投递</b>'
                             '<b class=reference>TEST_ONLY</b></article>')
            else:
                return route.abort()
            route.fulfill(status=200, content_type="text/html", body=body)

        @contextmanager
        def browser(*args):
            with sync_playwright() as engine:
                instance = engine.chromium.launch(
                    channel=os.environ["CAMPUS_TEST_BROWSER"], headless=True,
                    args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])
                ctx = instance.new_context(service_workers="block")
                policy = webforms._Policy(JOB["url"])

                def intercept(route):
                    # Exercise the real request policy with a memory-only transport.
                    fake = Mock(request=route.request, abort=route.abort)
                    fake.fetch.return_value.status = 200
                    fake.fulfill.side_effect = lambda **kw: respond(route)
                    policy(fake)

                ctx.route("**/*", intercept)
                ctx.route_web_socket("**/*", lambda socket: socket.close())
                ctx.set_default_timeout(2500)
                try:
                    yield ctx, policy
                finally:
                    instance.close()

        with tempfile.TemporaryDirectory() as folder, patch.object(webforms, "_browser", browser):
            path = Path(folder) / "example.pdf"
            path.write_bytes(b"%PDF-1.4\n%%EOF")
            self.form["files"] = {"cv": dict(path=str(path), selector="#cv", name="cv",
                                              sha256=hashlib.sha256(path.read_bytes()).hexdigest())}
            preview = webforms.plan(self.profile, JOB, "", self.form)
            args = JOB, self.form, preview, None
            with patch("builtins.input", return_value="APPLY"):
                result = webforms.live(*args, lambda: guards.append(len(sent)), lambda: True)
            self.assertEqual(guards, [0])
            self.assertEqual(sent[0].count(path.read_bytes()), 1)
            self.assertIn(self.profile["name"].encode(), sent[0])
            self.assertEqual(result, dict(verified=True, receipt="TEST_ONLY"))
            self.assertEqual(webforms.verify(*args), result)
            with self.assertRaisesRegex(ValueError, "已有相似投递"):
                webforms.live(*args, Mock(), lambda: True)
            self.assertEqual(len(sent), 1)


if __name__ == "__main__":
    unittest.main()
