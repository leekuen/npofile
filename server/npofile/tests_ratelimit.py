"""LK-151：限次認真實訪客 IP、登入鎖帳號、限次計數不被大量快取擠掉、站內 SSR 不被限次。"""

from unittest import mock

from django.conf import settings
from django.core.cache import caches
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from analytics.models import PageView
from npofile.ratelimit import PageViewThrottle, PublicApiThrottle
from orgs import name_search
from orgs.models import Organization

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"


def clear_caches():
    for alias in settings.CACHES:
        caches[alias].clear()


class Base(TestCase):
    def setUp(self):
        clear_caches()

    def csrf_client(self):
        c = APIClient(enforce_csrf_checks=True)
        c.get("/api/auth/csrf")
        return c, c.cookies["csrftoken"].value


class ReportByRealIPTests(Base):
    def setUp(self):
        super().setUp()
        Organization.objects.create(ubn="12345678", name="測試基金會")
        self.c, self.token = self.csrf_client()

    def post(self, n, **headers):
        body = {"ubn": "12345678", "page_url": "/orgs/12345678", "kind": "ai", "message": "財報的總收入多了一個零"}
        return self.c.post("/api/reports", body, format="json", HTTP_X_CSRFTOKEN=self.token, **headers).status_code

    def test_fake_forwarded_for_does_not_reset_limit(self):
        codes = [self.post(i, HTTP_CF_CONNECTING_IP="203.0.113.9", HTTP_X_FORWARDED_FOR=f"10.0.0.{i}") for i in range(11)]
        self.assertEqual(codes[:10], [201] * 10)
        self.assertEqual(codes[10], 429)

    def test_other_real_ip_counts_separately(self):
        for i in range(10):
            self.post(i, HTTP_CF_CONNECTING_IP="203.0.113.9")
        self.assertEqual(self.post(10, HTTP_CF_CONNECTING_IP="203.0.113.9"), 429)
        self.assertEqual(self.post(11, HTTP_CF_CONNECTING_IP="198.51.100.7"), 201)


class GoogleLoginThrottleTests(Base):
    """LK-163：前台只剩 Google 登入，照真實 IP 每分鐘 10 次（AuthThrottle）；密碼登入的帳號鎖定隨之拿掉。"""

    def setUp(self):
        super().setUp()
        self.c, self.token = self.csrf_client()

    def attempt(self, ip, xff=""):
        return self.c.post(
            "/api/auth/google", {"credential": "bad"}, format="json",
            HTTP_X_CSRFTOKEN=self.token, HTTP_CF_CONNECTING_IP=ip, HTTP_X_FORWARDED_FOR=xff,
        ).status_code

    @override_settings(GOOGLE_CLIENT_ID="x.apps.googleusercontent.com")
    def test_eleventh_attempt_from_same_ip_in_a_minute(self):
        codes = [self.attempt("203.0.113.1", f"10.0.0.{i}") for i in range(11)]
        self.assertEqual(codes[:10], [400] * 10)
        self.assertEqual(codes[10], 429)
        # 換真實 IP 不受影響
        self.assertEqual(self.attempt("198.51.100.2"), 400)

    def test_cache_capacity(self):
        for alias in ("ratelimit", "pageviews"):
            self.assertGreaterEqual(settings.CACHES[alias]["OPTIONS"]["MAX_ENTRIES"], 100000)


@mock.patch.object(PublicApiThrottle, "THROTTLE_RATES", {"api": "3/min"})
class PublicApiTests(Base):
    def get(self, **headers):
        return self.client.get("/api/stats", **headers).status_code

    def test_visitor_limited_by_real_ip(self):
        codes = [self.get(HTTP_CF_CONNECTING_IP="203.0.113.5", HTTP_X_FORWARDED_FOR=f"10.0.0.{i}") for i in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])
        self.assertEqual(self.get(HTTP_CF_CONNECTING_IP="198.51.100.6"), 200)

    def test_server_side_rendering_without_token_setting_not_limited(self):
        # 沒設 INTERNAL_API_TOKEN：沒有 CF-Connecting-IP 的就是站內
        self.assertEqual([self.get() for _ in range(10)], [200] * 10)

    @override_settings(INTERNAL_API_TOKEN="s3cret")
    def test_with_token_only_correct_token_exempt(self):
        self.assertEqual([self.get(HTTP_X_INTERNAL_TOKEN="s3cret") for _ in range(10)], [200] * 10)
        codes = [self.get(HTTP_X_INTERNAL_TOKEN="guess") for _ in range(4)]
        self.assertEqual(codes[3], 429)


class PageViewLimitTests(Base):
    def send(self, i):
        return self.client.post(
            "/api/pv", data=f'{{"path": "/orgs/{10000000 + i}"}}', content_type="text/plain",
            HTTP_USER_AGENT=CHROME, HTTP_CF_CONNECTING_IP="203.0.113.8",
        ).status_code

    @mock.patch.object(PageViewThrottle, "THROTTLE_RATES", {"pv": "5/min"})
    def test_over_limit_silently_dropped(self):
        codes = [self.send(i) for i in range(7)]
        self.assertEqual(codes, [204] * 7)
        self.assertEqual(PageView.objects.count(), 5)


class SearchQueryTests(TestCase):
    def test_truncated_to_100(self):
        self.assertEqual(len(name_search.query_of({"q": "  " + "家" * 150 + " "})), 100)
        self.assertEqual(name_search.query_of({"q": " 家扶 "}), "家扶")

    def test_long_query_still_finds(self):
        Organization.objects.create(ubn="12345678", name="家" * 100 + "基金會")
        r = self.client.get("/api/orgs", {"q": "家" * 150})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["count"], 1)
