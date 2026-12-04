"""免登入表單的真人驗證（LK-152）：資料回報、組織提交報告網址、捐贈資料提供。

不連網：向 Cloudflare 確認的那一步換成假的（community.turnstile._post）。
"""

from unittest import mock

import httpx
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from community.models import DataReport, DonationSubmission, OrgSubmission
from orgs import period
from orgs.models import Organization

KEYS = {"TURNSTILE_SITE_KEY": "site-key", "TURNSTILE_SECRET_KEY": "secret-key"}


def cf(success: bool):
    return mock.patch("community.turnstile._post", return_value={"success": success, "error-codes": []})


class TurnstileFormsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(ubn="12345678", name="測試基金會")
        self.c = APIClient(enforce_csrf_checks=True)
        self.c.get("/api/auth/csrf")
        self.token = self.c.cookies["csrftoken"].value
        self.year = period.today().year - 1911 - 1

    def _post(self, path, body):
        return self.c.post(path, body, format="json", HTTP_X_CSRFTOKEN=self.token, REMOTE_ADDR="203.0.113.9")

    def report(self, **extra):
        return self._post("/api/reports", {"ubn": "12345678", "message": "總收入多了一個零", **extra})

    def org_submission(self, **extra):
        return self._post("/api/orgs/12345678/submissions",
                          {"url": "https://example.org/report.pdf", "kind": "financial", "year": self.year, **extra})

    def donation(self, **extra):
        return self._post("/api/donation-submissions", {
            "role": "donor", "donor_name": "好棒棒股份有限公司", "recipient_name": "測試基金會", "year": self.year,
            "amount": 500000, "form": "cash", "evidence_url": "https://example.com/esg.pdf",
            "contact": "csr@example.com", "consent": True, **extra})

    FORMS = (("report", DataReport), ("org_submission", OrgSubmission), ("donation", DonationSubmission))

    def test_without_keys_nothing_changes(self):
        with mock.patch("community.turnstile._post") as post:
            for name, model in self.FORMS:
                with self.subTest(name):
                    self.assertEqual(getattr(self, name)().status_code, 201)
                    self.assertEqual(model.objects.count(), 1)
            post.assert_not_called()

    @override_settings(TURNSTILE_SITE_KEY="site-key", TURNSTILE_SECRET_KEY="")
    def test_only_one_key_set_still_skips(self):
        self.assertEqual(self.report().status_code, 201)

    @override_settings(**KEYS)
    def test_missing_token_rejected_and_not_saved(self):
        with mock.patch("community.turnstile._post") as post:
            for name, model in self.FORMS:
                with self.subTest(name):
                    r = getattr(self, name)()
                    self.assertEqual(r.status_code, 400)
                    self.assertEqual(r.json()["error"]["code"], "turnstile")
                    self.assertEqual(r.json()["error"]["message"], "請再按一次驗證")
                    self.assertEqual(model.objects.count(), 0)
            post.assert_not_called()

    @override_settings(**KEYS)
    def test_failed_token_rejected(self):
        with cf(False):
            for name, model in self.FORMS:
                with self.subTest(name):
                    self.assertEqual(getattr(self, name)(turnstile="bad").status_code, 400)
                    self.assertEqual(model.objects.count(), 0)

    @override_settings(**KEYS)
    def test_passed_token_saved_and_sent_to_cloudflare(self):
        with cf(True) as post:
            for name, model in self.FORMS:
                with self.subTest(name):
                    self.assertEqual(getattr(self, name)(turnstile="ok-token").status_code, 201)
                    self.assertEqual(model.objects.count(), 1)
        post.assert_called_with({"secret": "secret-key", "response": "ok-token", "remoteip": "203.0.113.9"})

    @override_settings(**KEYS)
    def test_field_errors_come_first_without_using_token(self):
        with cf(True) as post:
            r = self.report(message="短", turnstile="ok-token")
        self.assertEqual(r.status_code, 400)
        self.assertIn("message", r.json()["error"]["fields"])
        post.assert_not_called()

    @override_settings(**KEYS)
    def test_honeypot_still_silently_dropped(self):
        with cf(True) as post:
            self.assertEqual(self.report(website="http://spam").status_code, 201)
        self.assertEqual(DataReport.objects.count(), 0)
        post.assert_not_called()

    @override_settings(**KEYS)
    def test_cloudflare_unreachable_is_503_not_saved(self):
        with mock.patch("community.turnstile._post", side_effect=httpx.ConnectError("down")):
            r = self.report(turnstile="ok-token")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(DataReport.objects.count(), 0)

    @override_settings(**KEYS)
    def test_oversized_or_non_string_token_rejected_without_calling(self):
        with mock.patch("community.turnstile._post") as post:
            self.assertEqual(self.report(turnstile="x" * 3000).status_code, 400)
            self.assertEqual(self.report(turnstile=["a"]).status_code, 400)
        post.assert_not_called()
