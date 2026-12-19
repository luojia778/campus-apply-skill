"""Write scopes and late page changes, with in-memory routes only."""
import os
import unittest
from unittest.mock import Mock, patch

import test_portals as site
from test_webforms import HOST, JOB, asset, contract, webforms as web


class Contracts(unittest.TestCase):
    def test_application_and_resume_routes_are_not_interchangeable(self):
        for path in ("/resume/delete", "/application/withdraw", "/auth/login", "/apply/cancel",
                     "/apply?operation=remove", "/apply#cancel", "/apply/../submit", "/%61pply",
                     "/apply%252Fdelete", "/application//submit", "/api/apply;method=DELETE",
                     "/jobs/demo/apply", "/resume/save", "/candidate", "/unknown"):
            with self.subTest(path=path), patch.object(web, "_browser") as browser:
                form = dict(contract(), action=HOST + path)
                with self.assertRaises(ValueError):
                    preview = web.plan(asset("profile"), JOB, "", form)
                    web.live(JOB, form, preview, None, Mock(), lambda: True, lambda: True)
                browser.assert_not_called()
        for path in ("/apply", "/api/v1/application/submit", "/jobs/DEMO/apply"):
            form = dict(contract(), action=HOST + path)
            preview = web.plan(asset("profile"), JOB, "", form)
            web.validate_live(JOB, form, preview)
            with self.assertRaises(ValueError):
                web._write_target(JOB["url"], form["action"], "center", "DEMO")

    def test_disallow_tenant_swap_or_lost_prefix(self):
        company = HOST + "/campus-recruitment/sample"
        source = company + "/jobs/DEMO"
        web._write_target(source, company + "/apply", "apply", "DEMO")
        web._write_target(source, company + "/resume/save", "center", "DEMO")
        for bad in (HOST + "/apply", HOST + "/campus-recruitment/other/apply",
                    company + "/apply?tenantId=new"):
            with self.assertRaises(ValueError):
                web._write_target(source, bad, "apply", "DEMO")

    def test_preview_rejects_drift_even_between_allowed_endpoints(self):
        form = contract()
        preview = web.plan(asset("profile"), JOB, "", form)
        for item, config, submitted in (
            (dict(JOB, company="另一虚构单位"), form, preview),
            (JOB, dict(form, action=HOST + "/application/submit"), preview),
            (JOB, form, dict(preview, values={"姓名": "虚构学生"})),
        ):
            with self.assertRaisesRegex(ValueError, "预演"):
                web.validate_live(item, config, submitted)
        form["fields"]["姓名"]["name"] = "_method"
        with self.assertRaises(ValueError):
            web.validate_live(JOB, form, web.plan(asset("profile"), JOB, "", form))

    def test_routed_post_rechecks_business_and_headers(self):
        allowed = []
        policy = web._Policy(JOB["url"])
        policy.seal(Mock(), Mock(), HOST + "/records")
        policy.payload = {"name": "fixture"}
        for path, headers in (("/resume/delete", {}), ("/application/withdraw", {}),
                              ("/auth/login", {}), ("/resume/save", {}),
                              ("/apply", {"x-http-method-override": "DELETE"}), ("/apply", {})):
            route = Mock()
            route.fetch.return_value.status = 200
            req = route.request
            req.method, req.frame, req.url = "POST", policy.form_frame, HOST + path
            req.is_navigation_request.return_value = True
            req.headers = {"content-type": "application/x-www-form-urlencoded", **headers}
            req.post_data_buffer = b"name=fixture"
            policy.post = req.url
            policy(route)
            if route.fetch.called:
                allowed.append((path, headers))
            self.assertIsNone(policy.post)
        self.assertEqual(allowed, [("/apply", {})])

    def test_education_clauses(self):
        for text in ("无需提供全部证明，但必须完整填写教育经历", "请从高中至今逐条填写教育经历",
                     "自中专阶段起逐项填写", "教育背景请逐条填写", "请完整填写履历",
                     "教育经历，请无遗漏地填写", "无需上传学历证书，请填写所有学习经历"):
            self.assertTrue(web.complete_education_required(text), text)
        for text in ("仅最高学历", "不要求完整教育经历", "只填最高学历，其他教育经历选填",
                     "教育经历无需全部填写", "无需从高中开始填写教育经历", "须提交全部学历证明"):
            self.assertFalse(web.complete_education_required(text), text)


@unittest.skipUnless(os.environ.get("CAMPUS_TEST_BROWSER"), "optional isolated browser")
class DynamicContract(unittest.TestCase):
    # Reuse the in-memory harness without inheriting its entire suite.
    setUpClass = classmethod(site.SyntheticPortals.setUpClass.__func__)
    setUp = site.SyntheticPortals.setUp
    respond = site.SyntheticPortals.respond
    open_browser = site.SyntheticPortals.open_browser
    prepare = site.SyntheticPortals.prepare

    def test_discovery_step_and_confirmation_recheck_education(self):
        hidden = dict(site.PROFILE, display={"show_associate": False},
                      education=[*site.PROFILE["education"], dict(school="示例学院", degree="专科")])
        notice = "<p>无需提供全部证明，但必须完整填写教育经历</p>"
        self.page = site.BEISEN + notice
        with self.assertRaisesRegex(ValueError, "完整教育"):
            web.discover(site.JOB, hidden, None, attachment=self.pdf)
        self.page = site.BEISEN.replace('id=last hidden class=phoenix-step-content>',
                                        'id=last hidden class=phoenix-step-content>' + notice)
        form = web.discover(site.JOB, hidden, None, attachment=self.pdf)
        preview = web.plan(hidden, site.JOB, "", form)
        guard, confirm = Mock(return_value=True), Mock(return_value=True)
        with self.assertRaisesRegex(ValueError, "完整教育"):
            web.live(site.JOB, form, preview, None, guard, lambda: True, confirm)
        confirm.assert_not_called()
        self.page = site.BEISEN

        def change():
            page = self.browser.contexts[-1].pages[-1]
            page.evaluate("html => document.body.insertAdjacentHTML('beforeend', html)",
                          "<p>请从高中至今逐条填写教育经历</p>")
            return True

        with self.assertRaisesRegex(ValueError, "完整教育"):
            web.live(site.JOB, form, preview, None, guard, lambda: True, change)
        guard.assert_not_called()
        self.assertFalse(self.actions)
        self.assertEqual(len(hidden["education"]), 3)
        self.page += "<p>不要求完整教育经历</p>"
        self.assertTrue(web.live(site.JOB, form, preview, None, guard, lambda: True, confirm)["verified"])
        self.assertEqual(len(self.actions), 1)
        guard.assert_called_once()

    def test_final_operation_and_notice_change_before_intent(self):
        args = self.prepare(attachment=self.pdf)
        guard = Mock(return_value=True)
        for script in ("document.querySelector('form').action='/application/withdraw'",
                       "document.querySelector('form').removeAttribute('action')",
                       "document.body.insertAdjacentHTML('beforeend','<p>岗位已关闭，不再接受申请</p>')"):
            def change():
                self.browser.contexts[-1].pages[-1].evaluate(script)
                return True
            with self.assertRaises(ValueError):
                web.live(*args, guard, lambda: True, change)
            guard.assert_not_called()
            self.assertFalse(self.actions)
        self.assertTrue(web.live(*args, guard, lambda: True, lambda: True)["verified"])
        self.assertEqual(len(self.actions), 1)
