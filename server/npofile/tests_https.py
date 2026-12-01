from django.test import RequestFactory, TestCase, override_settings

from orgs.models import Organization

# 正式環境的路徑：Cloudflare（https）→ nginx（固定送 X-Forwarded-Proto: https、X-Forwarded-Host: <網域>）
# → Next（/api/* 轉給 Django，Host 換成 backend:8000，x-forwarded-host 帶原本的網域）→ Django
PROD_HEADERS = {"HTTP_HOST": "backend:8000", "HTTP_X_FORWARDED_HOST": "npofile.example", "HTTP_X_FORWARDED_PROTO": "https"}


@override_settings(ALLOWED_HOSTS=["npofile.example", "backend", "testserver"])
class BehindProxyTests(TestCase):
    """LK-153：Django 在 nginx／Next 後面，要認得對外是 https 與正式網域。"""

    def test_forwarded_proto_https_is_secure(self):
        self.assertTrue(RequestFactory().get("/", HTTP_X_FORWARDED_PROTO="https").is_secure())
        # 沒經過 nginx 的站內請求（healthcheck、Next 伺服器端）與本機 dev 照舊是 http
        self.assertFalse(RequestFactory().get("/").is_secure())

    def test_forwarded_host(self):
        request = RequestFactory().get("/", **PROD_HEADERS)
        self.assertEqual(request.build_absolute_uri("/api/orgs"), "https://npofile.example/api/orgs")

    def test_pagination_next_link_uses_public_url(self):
        Organization.objects.bulk_create(
            Organization(ubn=f"{90000000 + i}", name=f"測試協會{i}") for i in range(21)
        )
        res = self.client.get("/api/orgs", **PROD_HEADERS)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["next"], "https://npofile.example/api/orgs?page=2")

    def test_hsts_and_nosniff_on_https(self):
        res = self.client.get("/api/stats", **PROD_HEADERS)
        self.assertEqual(res.headers["Strict-Transport-Security"], "max-age=31536000; includeSubDomains")
        self.assertEqual(res.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(res.headers["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertEqual(res.headers["X-Frame-Options"], "DENY")

    def test_no_hsts_on_plain_http(self):
        # 本機 dev 走 http：不送 HSTS（瀏覽器也會忽略），也不轉址到 https
        res = self.client.get("/api/stats")
        self.assertEqual(res.status_code, 200)
        self.assertNotIn("Strict-Transport-Security", res.headers)

    def test_unknown_forwarded_host_rejected(self):
        # 訪客自帶的 X-Forwarded-Host 會被 nginx 蓋掉；萬一漏網，也要被 ALLOWED_HOSTS 擋下
        with self.assertLogs("django.security.DisallowedHost", "ERROR"):
            res = self.client.get("/api/stats", HTTP_X_FORWARDED_HOST="evil.example", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(res.status_code, 400)
