"""Entirely fictional portal pages. Optional browser transport runs in memory."""
from contextlib import contextmanager
from html import escape
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parents[1] / ".agents/skills/campus-apply"
sys.path.insert(0, str(ROOT / "scripts"))
import portals
import webforms as web
import jobs
import ledger
import onboarding
import runner
import sourcing
import vault
import workflow


HOST = "https://apply.example.invalid"
JOB = dict(company="虚构样例招聘单位", city="上海", title="研发实习", job_code="LAB42",
           url=HOST + "/position")
PROFILE = json.loads((ROOT / "assets/profile.json").read_text(encoding="utf-8"))
PROFILE["education"].append(dict(PROFILE["education"][0], school="第二示例学院"))
HEADER = """<meta charset=utf-8><header><i>虚构样例招聘单位</i><b>demo@example.invalid</b>
        <span>研发实习</span><span>上海</span><span>职位编号：LAB42</span></header>"""
DETAIL = HEADER + """<a href=/form>立即申请</a><a href=/resume>我的简历</a>
        <a href=/records>投递记录</a>"""
BEISEN = HEADER + """
<form method=post action=/apply enctype="multipart/form-data">
<div class=phoenix-step-content>
 <div class=form-item--phoenix><span class=form-item__text>姓名*</span><input name=username></div>
 <div class="form-item--phoenix phoenix-select">
    <span class=form-item__text>学历</span>
    <input name=degree readonly onclick="document.querySelector('.phoenix-select-option').hidden=false">
    <div hidden class=phoenix-select-option
      onclick="document.querySelector('[name=degree]').value='本科';this.hidden=true">本科</div>
 </div>
 <button type=button onclick="this.parentNode.hidden=true;document.getElementById('last').hidden=false">
 下一步</button>
</div>
<div id=last hidden class=phoenix-step-content>
 <div class=form-item--phoenix><span class=form-item__text>简历附件</span>
   <input type=file name=resume required></div>
 <button>确认投递</button>
</div></form>"""
MOKA = """<meta charset=utf-8><header><span>虚构样例招聘单位</span></header>
<h1>我的简历</h1><form method=post action=/resume/save>
 <input placeholder=手机号码 name=phone disabled value="00000000000">
 <fieldset><legend>教育背景</legend>
 <div class=apply-fields-a><input name=school0 placeholder=学校名称 value="{school0}">
 <div class=sd-Select><input name=degree0 placeholder=学历 readonly value="{degree0}"
 onclick="document.querySelector('.sd-Menu-content-item-xyz').hidden=false">
 <div class=sd-Menu-content-item-xyz hidden
 onclick="document.querySelector('[name=degree0]').value='本科';this.hidden=true">本科</div>
 </div></div>
 <div class=apply-fields-b><input name=school1 placeholder=学校名称 value="{school1}"></div>
 </fieldset>
 <fieldset><legend>项目经历</legend>
 <div class=apply-fields-x><input name=project0 placeholder=项目名称 value="{project0}"></div>
 <div class=apply-fields-y><input name=project1 placeholder=项目名称 value="{project1}"></div>
 </fieldset><button>保存</button>
</form>"""
FEISHU = HEADER + """
<div role=form>
<div class=semi-tabs-pane>
 <div class=semi-form-field><div class=semi-form-field-label>邮箱</div><input name=email required></div>
 <button type=button onclick="this.parentNode.hidden=true;document.querySelector('#second').hidden=false">
 下一步</button></div>
<div id=second class=semi-tabs-pane hidden>
 <div class="semi-form-field semi-select"><span class=semi-form-field-label>学历</span>
 <input name=degree readonly onclick="document.querySelector('.semi-select-option').hidden=false">
 <div class=semi-select-option hidden onclick="document.querySelector('[name=degree]').value='本科';
 this.hidden=true">本科</div></div>
 <button type=button onclick="fetch('/submit',{method:'POST',
 headers:{'content-type':'application/json'},
 body:JSON.stringify({email:document.querySelector('[name=email]').value,
 degree:document.querySelector('[name=degree]').value})})">提交申请</button>
</div></div>"""


class Authority(unittest.TestCase):
    def test_external_script_is_anonymous_pinned_and_blocked_after_entry(self):
        portal = "https://sample.zhiye.com"
        rule = web._Policy(portal)
        rule.requests = Mock()
        rule.restrict([portal], discover=True)
        route = Mock()
        req = route.request
        req.url = "https://acdn.bstatics.com/layout.js"
        req.method, req.resource_type = "GET", "script"
        req.is_navigation_request.return_value = False
        client = rule.requests.new_context.return_value
        response = client.get.return_value
        response.status, response.headers = 200, {"content-type": "text/javascript"}
        response.body.return_value = b"demo"
        rule(route)
        self.assertEqual(len(rule.assets), 2)
        client.get.assert_called_once_with(req.url, max_redirects=0, timeout=15000)
        client.dispose.assert_called_once()
        rule.restrict([portal], assets=rule.assets)
        response.body.return_value = b"different"
        rule(route)
        req.url += "?email=demo"
        rule(route)
        req.url = "https://acdn.bstatics.com/layout.js"
        rule.seal(Mock(), Mock(), portal)
        rule(route)
        self.assertEqual(client.get.call_count, 2)
        self.assertEqual(route.fulfill.call_count, 1)
        self.assertEqual(route.abort.call_count, 3)

    def test_same_origin_other_moka_tenant(self):
        with self.assertRaisesRegex(ValueError, "租户"):
            portals._same(dict(JOB, url=HOST + "/campus-recruitment/tenant-a/123"),
                          HOST + "/campus-recruitment/tenant-b/123")

    def test_third_party_and_unknown_pages(self):
        for url in [HOST, "https://app.mokahr.com"]:
            with self.assertRaises(ValueError), patch.object(web, "_browser") as open_browser:
                web.discover(dict(JOB, url=url), PROFILE, None, url="https://else.example.invalid")
            open_browser.assert_not_called()

    def test_gui_confirmation_must_be_true(self):
        for answer in (None, False, 1, "yes"):
            with self.assertRaises(ValueError):
                web._confirm(lambda: answer)

    def test_manual_login_limited_routes(self):
        with self.assertRaisesRegex(ValueError, "登录请求"):
            web._Policy(HOST, HOST + "/submit")
        rule = web._Policy(HOST)
        rule.manual = True
        rule.restrict([HOST])
        route = Mock()
        route.fetch.return_value.status = 200
        route.request.method = "POST"
        for path in ("/apply", "/login?post=apply", "/user/apply/login", "/auth/logout"):
            route.request.url = HOST + path
            rule(route)
        route.fetch.assert_not_called()
        route.request.url = HOST + "/api/auth/login"
        rule(route)
        rule(route)
        route.fetch.assert_called_once()
        self.assertEqual(route.abort.call_count, 5)

    def test_api_rejects_duplicate_nested_and_hidden_values(self):
        req = Mock(headers={"content-type": "application/json"})
        for data in (b'{"k":"a","k":"a"}', b'{"k":{"value":"a"}}', b'{"k":"a","other":"yes"}'):
            req.post_data_buffer = data
            with self.assertRaises(ValueError):
                web._match_payload(req, {"k": "a"})


@unittest.skipUnless(os.environ.get("CAMPUS_TEST_BROWSER"), "optional isolated browser")
class SyntheticPortals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        cls.engine = sync_playwright().start()
        cls.addClassCleanup(cls.engine.stop)
        cls.browser = cls.engine.chromium.launch(channel=os.environ["CAMPUS_TEST_BROWSER"],
            headless=True, args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.site = "beisen"
        self.page = BEISEN
        self.actions = []
        self.saved = {}
        self.bad_save = False
        self.bad_receipt = False
        self.dynamic = False
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.pdf = Path(self.temp.name) / "example.pdf"
        self.pdf.write_bytes(b"%PDF-1.4\n%%EOF")
        for item in (patch.object(web, "_browser", self.open_browser),
                     patch.object(web, "_platform", lambda url: self.site)):
            item.start()
            self.addCleanup(item.stop)

    def respond(self, route):
        req = route.request
        path = req.url.removeprefix(HOST)
        if path == "/position":
            html = DETAIL
        elif path == "/form":
            html = self.page
        elif path == "/resume":
            values = {} if self.bad_save else self.saved
            html = MOKA.format(**{k: escape(values.get(k, "")) for k in
                        ["school0", "school1", "degree0", "project0", "project1"]})
            if self.dynamic and not values:
                line = '<div class=apply-fields-b><input name=school1 placeholder=学校名称 value=""></div>'
                html = html.replace(line, """<button type=button
                  onclick="this.insertAdjacentHTML('beforebegin','<div class=apply-fields-b><input name=school1 placeholder=学校名称></div>');
                  this.remove()">添加</button>""")
        elif path == "/records":
            if not any(path in {"/apply", "/submit"} for path, _ in self.actions):
                html = HEADER + getattr(self, "history_html", "<p>暂无投递记录</p>")
            else:
                css = {"beisen": "delivery-item", "feishu": "application-item",
                       "moka": "application-card"}[self.site]
                state = "草稿" if self.bad_receipt else "已投递"
                html = HEADER + f"""<h2>我的投递（1）</h2><article class={css}>
                    <span>研发实习</span><span>上海</span><span>LAB42</span>
                    <span>{state}</span><b>回执编号：TEST_ONLY</b></article>"""
                if hasattr(self, "post_history"):
                    html = HEADER + self.post_history
        elif path in ("/apply", "/submit", "/resume/save") and req.method == "POST":
            self.actions.append((path, req.post_data_buffer))
            if path == "/resume/save":
                self.saved = {k: v[0] for k, v in parse_qs(req.post_data_buffer.decode()).items()}
            html = "OK"
        else:
            return route.abort()
        if getattr(self, "fictional_account", False):
            html = html.replace("demo@example.invalid", "person@example.org").replace("00000000000", "00000")
        route.fulfill(status=200, content_type="text/html", body=html)

    @contextmanager
    def open_browser(self, url, *args, **kwargs):
        ctx = self.browser.new_context(service_workers="block")
        ctx.set_default_timeout(2500)
        policy = web._Policy(url)

        def intercept(route):
            fake = Mock(request=route.request, abort=route.abort)
            fake.fetch.return_value.status = 200
            fake.fulfill.side_effect = lambda **kwargs: self.respond(route)
            policy(fake)

        ctx.route("**/*", intercept)
        ctx.route_web_socket("**/*", lambda socket: socket.close())
        try:
            yield ctx, policy
        finally:
            ctx.close()

    def prepare(self, **kwargs):
        form = web.discover(JOB, PROFILE, None, **kwargs)
        return JOB, form, web.plan(PROFILE, JOB, "虚构简介", form), None

    @staticmethod
    def history_row(title="测试岗位", city="上海", code="ROLE-A"):
        return f"""<h2>我的投递（1）</h2><article class=delivery-item>
            <span class=job-title>{title}</span><span class=job-city>{city}</span>
            <span class=job-code>{code}</span><span>已投递</span></article>"""

    def grant_fixture(self):
        self.fictional_account = True
        root = Path(self.temp.name)
        db = ledger.connect(root)
        self.addCleanup(db.close)
        ledger.confirm(db, dict(PROFILE, name="虚构测试", email="person@example.org", phone="00000",
                               education=[], projects=[], internships=[], awards=[], certificates=[]))
        details = dict(JOB, jd="虚构岗位描述，协助完成研发工作与日常测试，专业不限。", requirements={}, open=True)
        with db:
            jid, = jobs.ingest(db, [details])["ids"]
        text = " ".join(details[k] for k in ("title", "company", "city", "job_code", "jd"))
        proof = sourcing.inspect_text(db, jid, details.pop("url"), text, "user_text")
        sourcing.resolve(db, jid, proof["evidence"], details)
        preview = workflow.inspect_site(db, root, jid, attachment=self.pdf)
        ui = Mock()
        ui.approve.return_value = ui.confirm.return_value = True
        # Only the reserved domain guard is mocked. All browser traffic remains in memory.
        domain = patch.object(workflow, "urlsplit")
        domain.start().return_value.hostname = "fixture.local"
        self.addCleanup(domain.stop)
        workflow.authorize(db, jid, preview["preview"], 5, ui=ui)
        return db, root, jid, ui

    def test_filtered_closure_during_final_review_invalidates_grant(self):
        db, root, jid, ui = self.grant_fixture()
        self.assertEqual(len(workflow.permissions(db)), 1)
        def changed(*args):
            with db:
                update = dict(JOB, open=False, jd="已停止招聘", requirements={"min_degree": "博士"})
                result = jobs.search(db, {"pages": [[update]], "filters": {"degree": "本科"}})
            self.assertEqual(result["filtered"], 1)
            return True
        ui.confirm.side_effect = changed
        with self.assertRaisesRegex(ValueError, "grant"):
            workflow.submit(db, root, jid, ui=ui)
        ui.confirm.assert_called_once()
        self.assertFalse(workflow.permissions(db))
        self.assertFalse(self.actions)
        self.assertFalse(workflow.one(db, jid))
        entry = jobs.get(db, jid)
        self.assertTrue(entry["open"])
        self.assertFalse(entry["conflicts"][0]["open"])
        self.assertEqual(workflow.preview(db, jid)["state"], "review")

    def test_misplaced_code_and_placeholder_stay_pending_then_verify_once(self):
        db, root, jid, ui = self.grant_fixture()
        def receipt(code, ref, extra=""):
            return f"""<h2>我的投递（1）</h2><article class=delivery-item>
                <span>研发实习</span><span>上海</span><span>职位编号：{code}</span>
                <span>已投递</span><b>回执编号：{ref}</b>{extra}</article>"""
        self.post_history = receipt("OTHER-9", "ACK-200", "<p>原志愿编号：LAB42</p>")
        self.assertEqual(workflow.submit(db, root, jid, ui=ui)["state"], "verify_only")
        self.assertFalse(workflow.permissions(db))
        for page in (receipt("OTHER-9", JOB["job_code"]), receipt("LAB42", "null"),
                     receipt("LAB42", "undefined"), receipt("LAB42", "ACK-200", "<b>岗位编号：OTHER</b>"),
                     receipt("LAB42", "ACK-200", "<b>申请编号：ACK-201</b>")):
            self.post_history = page
            self.assertEqual(workflow.verify(db, root, jid)["state"], "verify_only")
            self.assertIsNone(workflow.one(db, jid)["receipt"])
        self.assertFalse(workflow.run(db, root, live=True, ui=ui))
        self.post_history = receipt("LAB42", "ACK-200")
        self.assertEqual(workflow.verify(db, root, jid)["state"], "verified")
        with self.assertRaises(ValueError):
            workflow.verify(db, root, jid)
        self.assertEqual(workflow.one(db, jid)["receipt"], "ACK-200")
        self.assertEqual(ledger.status(db)["applications"], {"verified": 1})
        self.assertEqual(len(self.actions), 1)

    def test_history_marker_must_belong_to_history_not_navigation(self):
        args = self.prepare(attachment=self.pdf)
        guard = Mock()
        for marker in ("data-loaded=false", "data-history-loaded=false", ""):
            self.history_html = f"""<nav aria-busy=false>我的申请</nav>
                <main {marker}>我的投递（0）暂无投递记录</main>
                <script>setTimeout(()=>document.querySelector('main').innerHTML='更新中',5000)</script>"""
            with self.assertRaisesRegex(ValueError, "加载完成"):
                web.live(*args, guard, lambda: True, lambda: True)
        guard.assert_not_called()
        self.assertFalse(self.actions)

    def test_nested_counsellor_group_does_not_borrow_applicant_data(self):
        self.page = HEADER + """<form method=post action=/apply>
            <fieldset><legend>本人基本信息</legend><label>手机号<input name=mine required></label></fieldset>
            <section><h2>辅导员联系方式</h2><fieldset><legend>基本信息</legend>
              <label>手机号<input name=other required></label></fieldset></section>
            <label>邮箱<input name=supervisorEmail></label><button>确认投递</button></form>"""
        args = self.prepare()
        self.assertEqual(args[2]["values"], {"mine": PROFILE["phone"]})
        self.assertEqual(set(args[2]["missing"]), {"other", "supervisorEmail"})
        with self.assertRaises(ValueError):
            web.live(*args, Mock(), lambda: True, lambda: True)
        self.assertFalse(self.actions)

    def test_school_level_binding_and_full_history_notice(self):
        self.page = HEADER + """<form method=post action=/apply>
            <label>专科院校<input name=lower required></label>
            <label>本科院校<input name=upper required></label><button>确认投递</button></form>"""
        full = dict(PROFILE, education=[dict(school="乙学院", degree="本科"),
                                        dict(school="甲学院", degree="专科")])
        hidden = dict(full, display=dict(show_associate=False, education="highest"))
        form = web.discover(JOB, hidden, None)
        limited = web.plan(hidden, JOB, "", form)
        self.assertEqual(limited["values"], {"upper": "乙学院"})
        self.assertEqual(limited["missing"], ["lower"])
        self.page += "<p>请从高中起填写教育经历</p>"
        with self.assertRaisesRegex(ValueError, "完整教育"):
            web.discover(JOB, hidden, None)
        self.assertFalse(self.actions)
        self.page = self.page.split("<p>请从")[0]
        plan = web.plan(full, JOB, "", form)
        self.assertTrue(web.live(JOB, form, plan, None, lambda: True, lambda: True, lambda: True)["verified"])
        self.assertEqual(parse_qs(self.actions[0][1].decode()), {"lower": ["甲学院"], "upper": ["乙学院"]})
        self.assertEqual(len(self.actions), 1)

    def test_02_owner_blocks_beside_applicant(self):
        self.page = HEADER + """<form method=post action=/apply>
        <fieldset><legend>本人信息</legend>
        <label>姓名<input name=applicant required></label>
        <label>手机号<input name=mobile required></label></fieldset>
        <fieldset><legend>紧急联系人</legend><label>姓名<input name=person required></label>
        <label>手机号<input name=number required></label></fieldset>
        <label>邮箱<input name=referenceEmail></label><button>确认投递</button></form>"""
        args = self.prepare()
        self.assertEqual(args[2]["values"], dict(applicant=PROFILE["name"], mobile=PROFILE["phone"]))
        self.assertEqual(set(args[2]["missing"]), {"person", "number", "referenceEmail"})
        with self.assertRaisesRegex(ValueError, "补齐"):
            web.live(*args, Mock(), lambda: True, lambda: True)
        self.assertFalse(self.actions)

    def test_03_async_empty_then_same_role_no_post(self):
        args = self.prepare(attachment=self.pdf)
        existing = self.history_row(JOB["title"], JOB["city"], JOB["job_code"])
        self.history_html = """<main>我的投递（0）正在加载 暂无投递记录</main>
        <script>setTimeout(()=>{document.querySelector('main').innerHTML=%s},150)</script>""" % json.dumps(existing)
        guard = Mock()
        with self.assertRaisesRegex(ValueError, "相似记录"):
            web.live(*args, guard, lambda: True, lambda: True)
        self.history_html = """<main>我的投递（0）暂无投递记录</main>
        <script>setTimeout(()=>{document.querySelector('main').innerHTML=%s},6000)</script>""" % json.dumps(existing)
        with self.assertRaisesRegex(ValueError, "加载完成"):
            web.live(*args, guard, lambda: True, lambda: True)
        guard.assert_not_called()
        self.assertFalse(self.actions)

    def test_03_final_check_rejects_loading_partial_and_contradiction(self):
        args = self.prepare(attachment=self.pdf)
        guard = Mock()
        def confirm():
            self.history_html = "我的投递（0）正在加载 暂无投递记录"
            return True
        with self.assertRaisesRegex(ValueError, "加载"):
            web.live(*args, guard, lambda: True, confirm)
        for body in ("我的投递（0）", "我的投递（1）", "暂无投递记录 下一页",
                     "暂无投递记录 加载失败", self.history_row()+"暂无投递记录",
                     "<p aria-busy=true>暂无投递记录</p>"):
            self.history_html = body
            with self.subTest(body=body), self.assertRaises(ValueError):
                web.live(*args, guard, lambda: True, lambda: True)
        guard.assert_not_called()
        self.assertFalse(self.actions)

    def test_04_distinct_choices_full_and_exact_overlap_can_apply(self):
        args = self.prepare(attachment=self.pdf)
        args[2]["local_choices"] = [dict(code="role-a", title="测试岗位", city="上海", scoped=True)]
        guard = Mock(return_value=True)
        self.history_html = self.history_row("另一岗", code="ROLE-B")
        with self.assertRaisesRegex(ValueError, "跨渠道"):
            web.live(*args, guard, lambda: True, lambda: True)
        self.history_html = self.history_row(city="杭州")
        with self.assertRaisesRegex(ValueError, "冲突"):
            web.live(*args, guard, lambda: True, lambda: True)
        guard.assert_not_called()
        self.assertFalse(self.actions)
        self.history_html = self.history_row()
        self.assertTrue(web.live(*args, guard, lambda: True, lambda: True)["verified"])
        guard.assert_called_once()
        self.assertEqual(len(self.actions), 1)

    def test_03_loaded_empty_dynamic_history_and_remaining_quota(self):
        self.history_html = """<section data-history-loaded=false>我的投递（0）暂无投递记录</section>
            <script>setTimeout(()=>document.querySelector('section').dataset.historyLoaded='true',120)</script>"""
        args = self.prepare(attachment=self.pdf)
        self.history_html = self.history_row()
        self.assertTrue(web.live(*args, lambda: True, lambda: True, lambda: True)["verified"])
        self.assertEqual(len(self.actions), 1)

    def test_full_education_notice_requires_review_if_filtered(self):
        self.page = BEISEN.replace("<form", "<p>请填写完整教育经历</p><form")
        hidden = dict(PROFILE, display={"show_associate": False},
                      education=[*PROFILE["education"], dict(school="虚构学院", degree="大专")])
        with self.assertRaisesRegex(ValueError, "完整教育"):
            web.discover(JOB, hidden, None, attachment=self.pdf)
        self.assertEqual(len(hidden["education"]), 3)
        self.assertFalse(self.actions)

    def test_beisen_phoenix_multipart_and_receipt(self):
        args = self.prepare(attachment=self.pdf)
        self.assertEqual(args[1]["steps"], 2)
        self.assertEqual(args[1]["history"]["url"], HOST + "/records")
        self.assertFalse(self.actions)
        with self.assertRaises(ValueError):
            web.save_center(*args, Mock(), lambda: True, lambda: True)
        guard = Mock(return_value=True)
        result = web.live(*args, guard, lambda: True, lambda: True)
        guard.assert_called_once()
        self.assertEqual(result, dict(verified=True, receipt="TEST_ONLY"))
        self.assertIn(self.pdf.read_bytes(), self.actions[0][1])
        self.assertEqual(web.verify(*args), result)
        with self.assertRaisesRegex(ValueError, "相似记录"):
            web.live(*args, guard, lambda: True, lambda: True)
        self.assertEqual(len(self.actions), 1)

    def test_select_codes_match_labels_and_block_code_drift(self):
        self.page = HEADER + """<form method=post action=/apply>
        <label>学历<select name=degree><option value=""></option>
            <option value="B1">本科</option><option value="M2">硕士</option>
        </select></label><button>确认投递</button></form>"""
        args = self.prepare()
        self.assertEqual(args[2]["values"]["degree"], "本科")
        self.assertEqual(args[1]["fields"]["degree"]["codes"]["本科"], "B1")
        self.page = self.page.replace("B1", "B2")
        guard = Mock(return_value=True)
        with self.assertRaises(ValueError):
            web.live(*args, guard, lambda: True, lambda: True)
        guard.assert_not_called()
        self.page = self.page.replace("B2", "B1")
        self.assertTrue(web.live(*args, guard, lambda: True, lambda: True)["verified"])
        self.assertEqual(self.actions[0][1], b"degree=B1")

    def test_moka_repeated_fields_and_independent_center(self):
        self.site = "moka"
        self.dynamic = True
        args = self.prepare(mode="center")
        self.assertEqual(args[2]["values"]["school1"], "第二示例学院")
        self.assertEqual(args[2]["values"]["project1"], PROFILE["projects"][1]["name"])
        with self.assertRaises(ValueError):
            web.live(*args, Mock(), lambda: True, lambda: True)
        guard = Mock(return_value=True)
        result = web.save_center(*args, guard, lambda: True, lambda: True)
        self.assertTrue(result["verified"])
        guard.assert_called_once()
        self.assertEqual(web.verify_center(*args), result)
        self.bad_save = True
        self.assertFalse(web.verify_center(*args)["verified"])
        self.assertEqual(len(self.actions), 1)

    def test_feishu_semi_json_and_uncertain_result(self):
        self.site, self.page = "feishu", FEISHU
        args = self.prepare(action=HOST + "/submit")
        self.bad_receipt = True
        result = web.live(*args, lambda: True, lambda: True, lambda: True)
        self.assertFalse(result["verified"])
        self.assertEqual(json.loads(self.actions[0][1]), {"email": PROFILE["email"], "degree": "本科"})
        self.bad_receipt = False
        self.assertTrue(web.verify(*args)["verified"])
        self.assertEqual(len(self.actions), 1)

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "optional encrypted workflow")
    def test_encrypted_offline_journey_with_reopen_and_reconciliation(self):
        """Synthetic HTTP only. The browser cannot resolve any hostname."""
        self.site, self.fictional_account = "moka", True
        self.page = (BEISEN.replace("phoenix-step-content", "apply-step-content")
                     .replace("form-item--phoenix", "apply-field-mock")
                     .replace("form-item__text", "label").replace("phoenix-select-option",
                                                                   "sd-Menu-content-item-demo"))
        root = Path(self.temp.name)
        path = root / "fiction.txt"
        path.write_text("姓名：虚构测试\n邮箱：person@example.org\n电话：00000\n毕业年份：2027\n"
                        "教育经历\n模拟甲学院 | 本科 | 软件工程\n模拟乙学院 | 本科 | 软件工程\n"
                        "项目经历\n示例项目甲 | 开发 | 练习\n示例项目乙 | 测试 | 练习\n", encoding="utf-8")
        def connect():
            db = ledger.connect(root, ask=lambda prompt: "synthetic demo only")
            self.addCleanup(db.close)
            return db

        db = connect()
        vault.enable(db, "passphrase", confirmed=True)
        draft = onboarding.stage(db, {"degree": "本科", "major": "软件工程", "phone": "00000",
                                      "preferences": {"cities": ["上海"]}}, path)
        onboarding.accept(db, draft["draft_id"])
        item = {k: JOB[k] for k in ("title", "company", "city")}
        source = "https://www.offerpai.com.cn/jobs/42"
        jid, = sourcing.leads(db, "Offer派", [dict(item, url=source)])["ids"]
        self.assertEqual(workflow.preview(db, jid)["state"], "review")
        text = "虚构样例招聘单位\n研发实习\n上海\n职位编号 LAB42\n任职要求 本科及以上学历，负责示例模块的开发和测试工作。"
        evidence = sourcing.inspect_text(db, jid, JOB["url"], text, "user_text", {"job_code": "LAB42"})
        sourcing.resolve(db, jid, evidence["evidence"], dict(item, job_code="LAB42", jd=text, open=True,
                                                           requirements={"min_degree": "本科"}))
        self.assertEqual(jobs.get(db, jid)["url"], JOB["url"])
        ui = Mock()
        ui.approve.return_value = ui.confirm.return_value = True
        with ledger.worker(root, db):
            center = workflow.inspect_site(db, root, jid, mode="center")
            self.assertEqual(center["state"], "center_preview")
            with self.assertRaisesRegex(ValueError, "Demo"):
                workflow.ready(db, jid, center["preview"], "center")
        # Suppress only the guard against reserved domains in this test. There
        # is no code path in the installed skill to override this check.
        with patch.object(workflow, "urlsplit") as split, ledger.worker(root, db):
            split.return_value.hostname = "fixture.local"
            workflow.authorize(db, jid, center["preview"], 5, action="center", ui=ui)
            with self.assertRaisesRegex(ValueError, "grant"):
                workflow.submit(db, root, jid, ui=ui)
            self.assertFalse(self.actions)
            saved = workflow.submit(db, root, jid, action="center", ui=ui)
            self.assertEqual(saved["state"], "center_verified")
            self.assertEqual(self.saved["school1"], "模拟乙学院")
            preview = workflow.inspect_site(db, root, jid, attachment=self.pdf)
            self.assertEqual(preview["state"], "simulated")
            workflow.authorize(db, jid, preview["preview"], 5, ui=ui)
            self.assertEqual(workflow.revoke(db)["revoked"], 1)
            self.assertFalse(workflow.run(db, root, live=True, ui=ui))
            workflow.authorize(db, jid, preview["preview"], 5, ui=ui)
            self.bad_receipt = True
            result = runner.cycle(db, root, live=True, ui=ui)
            self.assertEqual(result["applications"][0]["state"], "verify_only")
            self.assertFalse(workflow.permissions(db))
        db.close()
        db = connect()
        self.bad_receipt = False
        with ledger.worker(root, db):
            result = runner.cycle(db, root, check_receipts=True, live=True, ui=ui)
            self.assertEqual(result["checks"][0]["state"], "verified")
            self.assertFalse(result["applications"])
            self.assertTrue(workflow.preview(db, jid)["protected"])
            self.assertEqual(ledger.history(db, True)[0]["receipt"], "TEST_ONLY")
        self.assertEqual([action for action, _ in self.actions], ["/resume/save", "/apply"])
        self.assertIn(self.pdf.read_bytes(), self.actions[1][1])
        self.assertEqual(ui.confirm.call_count, 2)
        db.close()
        raw = (root/"journal.sqlite3").read_bytes()
        for needle in ["虚构测试", "person@example.org", "TEST_ONLY", "模拟乙学院"]:
            self.assertNotIn(needle.encode(), raw)

    def test_identity_challenge_contract_and_cancellation(self):
        args = self.prepare(attachment=self.pdf)
        guard = Mock(return_value=True)
        for page in (BEISEN.replace("虚构样例招聘单位", "错误单位"),
                     BEISEN.replace('name=username', 'name=other'), BEISEN+"<p>滑块验证</p>",
                     BEISEN.replace("demo@example.invalid", "other@example.invalid"),
                     BEISEN.replace("LAB42", "LAB44")):
            self.page = page
            with self.assertRaises(ValueError):
                web.live(*args, guard, lambda: True, lambda: True)
        self.page = BEISEN
        with self.assertRaisesRegex(ValueError, "未确认"):
            web.live(*args, guard, lambda: True, lambda: False)
        guard.assert_not_called()
        self.assertFalse(self.actions)

    def test_recheck_identity_and_grant_after_final_confirmation(self):
        args = self.prepare(attachment=self.pdf)
        guard = Mock(return_value=True)
        authorized = True

        def mutate():
            page = self.browser.contexts[-1].pages[-1]
            page.locator("header span").last.evaluate("n=>n.innerText='职位编号：LAB99'")
            return True

        def revoke():
            nonlocal authorized
            authorized = False
            return True

        with self.assertRaisesRegex(ValueError, "职位编号"):
            web.live(*args, guard, lambda: authorized, mutate)
        with self.assertRaisesRegex(ValueError, "授权检查"):
            web.live(*args, guard, lambda: authorized, revoke)
        guard.assert_not_called()
        self.assertFalse(self.actions)


if __name__ == "__main__":
    unittest.main()
