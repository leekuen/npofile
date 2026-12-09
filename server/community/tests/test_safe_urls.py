"""網址只收安全的（LK-154）：回報的「在哪一頁」只收站內路徑；組織官網、資料來源只收 http/https。"""

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from community.models import DataReport
from community.page_path import safe_page_path
from orgs.fields import is_http_url
from orgs.models import AnnualFundraising, Organization


class SafePagePathTests(SimpleTestCase):
    def test_outside_paths_become_blank(self):
        for bad in ["@evil.example/x", "//evil", "https://evil", r"/\evil.com", r"\evil.com",
                    "/\t/evil.com", "javascript:alert(1)", "orgs/1", ""]:
            with self.subTest(bad=bad):
                self.assertEqual(safe_page_path(bad), "")

    def test_site_paths_kept(self):
        self.assertEqual(safe_page_path("/orgs/1?x=1"), "/orgs/1?x=1")
        self.assertEqual(safe_page_path(" /about "), "/about")
        self.assertEqual(safe_page_path("/orgs/1#comments"), "/orgs/1")  # 錨點不留


class ReportPageUrlTests(TestCase):
    def setUp(self):
        cache.clear()
        Organization.objects.create(ubn="12345678", name="測試基金會")
        self.c = APIClient(enforce_csrf_checks=True)
        self.c.get("/api/auth/csrf")
        self.token = self.c.cookies["csrftoken"].value

    def post(self, page_url):
        body = {"ubn": "12345678", "page_url": page_url, "kind": "ai", "message": "財報的總收入多了一個零"}
        return self.c.post("/api/reports", body, format="json", HTTP_X_CSRFTOKEN=self.token)

    def test_outside_page_url_saved_blank_report_kept(self):
        for bad in ["@evil.example/x", "//evil", "https://evil"]:
            with self.subTest(bad=bad):
                self.assertEqual(self.post(bad).status_code, 201)
                self.assertEqual(DataReport.objects.latest("id").page_url, "")
        self.assertEqual(DataReport.objects.count(), 3)

    def test_site_path_kept(self):
        self.assertEqual(self.post("/orgs/1?x=1").status_code, 201)
        self.assertEqual(DataReport.objects.get().page_url, "/orgs/1?x=1")

    @override_settings(EMAIL_HOST="smtp.example.org", REPORT_NOTIFY_EMAIL=["admin@example.org"],
                       SITE_URL="https://npofile.test")
    def test_email_rechecks_old_rows(self):
        from community.notify import report_email

        old = DataReport.objects.create(page_url="@evil.example/login", kind="ai", message="舊資料的網址")
        body = report_email(old).body
        self.assertNotIn("evil.example", body)
        self.assertIn("在哪一頁：（沒帶）", body)


class HttpOnlyUrlTests(TestCase):
    def test_is_http_url(self):
        self.assertTrue(is_http_url("https://example.org/a?b=1"))
        self.assertTrue(is_http_url("HTTP://Example.org"))
        for bad in ["javascript:alert(1)", "data:text/html,x", "ftp://example.org", "//example.org", "/orgs/1",
                    "https://", "https://exa\nmple.org", ""]:
            with self.subTest(bad=bad):
                self.assertFalse(is_http_url(bad))

    def test_javascript_website_not_saved(self):
        org = Organization.objects.create(ubn="12345678", name="測試基金會", website="javascript:alert(1)")
        org.refresh_from_db()
        self.assertEqual(org.website, "")
        org.website = "https://example.org"
        org.save()
        org.refresh_from_db()
        self.assertEqual(org.website, "https://example.org")

    def test_donate_url_http_only_and_in_org_api(self):
        """LK-268：捐款頁同樣只收 http/https，組織詳情 API 會回傳（前台「去官網捐款」優先連它）。"""
        org = Organization.objects.create(
            ubn="12345678", name="測試基金會", website="https://example.org", donate_url="javascript:alert(1)"
        )
        org.refresh_from_db()
        self.assertEqual(org.donate_url, "")
        org.donate_url = "https://example.org/donate/?a=1"
        org.save()
        res = APIClient().get("/api/orgs/12345678/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["donate_url"], "https://example.org/donate/?a=1")
        self.assertEqual(res.json()["website"], "https://example.org")

    def test_bare_domain_gets_https_not_blank(self):
        """舊資料寫成 www.example.org（沒寫協定）存檔時補 https://，不被清掉。"""
        org = Organization.objects.create(ubn="12345678", name="測試基金會", website="www.example.org/about")
        org.refresh_from_db()
        self.assertEqual(org.website, "https://www.example.org/about")
        for bad in ["javascript:alert(1)", "/orgs/1", "localhost", "mailto:a@example.org"]:
            with self.subTest(bad=bad):
                org.website = bad
                org.save()
                org.refresh_from_db()
                self.assertEqual(org.website, "")

    def test_source_url_cleared_on_save_and_bulk_create(self):
        org = Organization.objects.create(ubn="12345678", name="測試基金會")
        AnnualFundraising.objects.bulk_create([
            AnnualFundraising(organization=org, year=113, source_url="javascript:alert(1)"),
            AnnualFundraising(organization=org, year=112, source_url="https://mohw.example/x"),
        ])
        self.assertEqual(sorted(AnnualFundraising.objects.values_list("source_url", flat=True)),
                         ["", "https://mohw.example/x"])

    def test_admin_validation_rejects_other_schemes(self):
        org = Organization(ubn="12345678", name="測試基金會", website="ftp://example.org")
        with self.assertRaises(ValidationError) as ctx:
            org.full_clean()
        self.assertIn("website", ctx.exception.message_dict)
