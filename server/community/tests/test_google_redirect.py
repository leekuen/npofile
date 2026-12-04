"""LK-210：手機用的 Google 登入 redirect 模式（POST /api/auth/google/redirect，Google 的 form_post）。"""

from urllib.parse import parse_qs, quote, urlsplit

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from .google_tokens import CLIENT_ID, google_keys, make_token

URL = "/api/auth/google/redirect"


class GoogleRedirectLoginTests(TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        for ctx in (self.settings(GOOGLE_CLIENT_ID=CLIENT_ID), google_keys()):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__, None, None, None)
        # 跟正式環境一樣：一般端點要 CSRF；這個端點要自己驗 g_csrf_token
        self.client = Client(enforce_csrf_checks=True)

    def post(self, *, cookie="tok123", body="tok123", token=None, next_path="/orgs/12345678?tab=comments"):
        if cookie is not None:
            self.client.cookies["g_csrf_token"] = cookie
        if next_path is not None:
            self.client.cookies["npofile_login_next"] = quote(next_path, safe="")
        data = {"credential": token or make_token()}
        if body is not None:
            data["g_csrf_token"] = body
        return self.client.post(URL, data)

    def me(self):
        return self.client.get("/api/auth/me").json()["user"]

    def assert_error(self, r, code, next_path="/orgs/12345678?tab=comments"):
        self.assertEqual(r.status_code, 302)
        loc = urlsplit(r["Location"])
        self.assertEqual(loc.path, "/login")
        q = parse_qs(loc.query)
        self.assertEqual(q["google_error"], [code])
        self.assertEqual(q["next"], [next_path])
        self.assertIsNone(self.me())

    def test_success_logs_in_and_redirects_back(self):
        r = self.post()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r["Location"], "/orgs/12345678?tab=comments")
        user = self.me()
        self.assertEqual(user["email"], "donor@example.com")
        self.assertTrue(user["needs_display_name"])
        self.assertEqual(user["suggested_name"], "王小明")
        self.assertTrue(get_user_model().objects.get(username="donor@example.com").google_account)
        # 回跳 cookie 用完就清掉
        self.assertEqual(r.cookies["npofile_login_next"].value, "")

    def test_missing_csrf_cookie(self):
        self.assert_error(self.post(cookie=None), "csrf")

    def test_missing_csrf_body(self):
        self.assert_error(self.post(body=None), "csrf")

    def test_csrf_mismatch(self):
        self.assert_error(self.post(cookie="aaa", body="bbb"), "csrf")

    def test_invalid_token(self):
        self.assert_error(self.post(token=make_token(forged=True)), "invalid_token")
        self.assert_error(self.post(token="not-a-jwt"), "invalid_token")

    def test_staff_rejected(self):
        get_user_model().objects.create_user(username="donor@example.com", email="donor@example.com", is_staff=True)
        self.assert_error(self.post(), "staff_account")

    def test_offsite_next_falls_back_to_home(self):
        for bad in ("https://evil.example/x", "//evil.example/x", "/\evil.example", "javascript:alert(1)", "/\x00x"):
            with self.subTest(bad=bad):
                self.client.logout()
                r = self.post(next_path=bad)
                self.assertEqual(r.status_code, 302)
                self.assertEqual(r["Location"], "/")

    def test_no_next_cookie_goes_home(self):
        r = self.post(next_path=None)
        self.assertEqual(r["Location"], "/")

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(URL).status_code, 405)

    @override_settings(GOOGLE_CLIENT_ID="")
    def test_not_configured(self):
        self.assert_error(self.post(), "google_disabled")

    def test_other_endpoints_still_require_csrf(self):
        """豁免只給這一個端點：同一個 client 打 JSON 版登入仍要 CSRF。"""
        r = self.client.post("/api/auth/google", {"credential": make_token()}, content_type="application/json")
        self.assertEqual(r.status_code, 403)
