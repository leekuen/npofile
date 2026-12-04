"""LK-202 CSP 違規回報收集。"""

import json
from datetime import timedelta
from io import StringIO

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from analytics import csp
from analytics.models import CspReport, PageView

SITE = "https://npofile.example"


def legacy(document=f"{SITE}/orgs/00968923?tab=impact", directive="script-src-elem", blocked="https://evil.example/x.js?token=abc"):
    return {"csp-report": {"document-uri": document, "effective-directive": directive, "blocked-uri": blocked}}


@override_settings(ALLOWED_HOSTS=["npofile.example", "testserver"])
class CspReportApiTests(TestCase):
    def setUp(self):
        cache.clear()

    def send(self, data, ip="1.2.3.4", content_type="application/csp-report", raw=None):
        body = raw if raw is not None else json.dumps(data)
        return self.client.post("/api/csp-report", body, content_type=content_type, HTTP_CF_CONNECTING_IP=ip)

    def test_legacy_format_stored_without_query_or_ip(self):
        res = self.send(legacy())
        self.assertEqual(res.status_code, 204)
        r = CspReport.objects.get()
        self.assertEqual((r.directive, r.blocked, r.page, r.count), ("script-src-elem", "https://evil.example", "/orgs/:n", 1))
        self.assertEqual(r.day, timezone.localdate())
        self.assertFalse({"ip", "user_agent", "url"} & {f.name for f in CspReport._meta.get_fields()})
        self.assertEqual(PageView.objects.count(), 0)

    def test_reporting_api_format(self):
        data = [
            {"type": "csp-violation", "url": f"{SITE}/", "body": {"documentURL": f"{SITE}/", "effectiveDirective": "frame-src", "blockedURL": "https://www.youtube.com/embed/x"}},
            {"type": "deprecation", "body": {}},
        ]
        self.send(data, content_type="application/reports+json")
        r = CspReport.objects.get()
        self.assertEqual((r.directive, r.blocked, r.page), ("frame-src", "https://www.youtube.com", "/"))

    def test_same_violation_same_day_counts_up(self):
        for _ in range(3):
            self.send(legacy())
        self.assertEqual(CspReport.objects.get().count, 3)

    def test_inline_and_keywords(self):
        self.send(legacy(blocked="inline", directive="script-src-elem"))
        self.send(legacy(blocked="", directive="style-src-attr"))
        self.send(legacy(blocked="data:image/png;base64,AAAA", directive="img-src"))
        self.assertEqual(set(CspReport.objects.values_list("blocked", flat=True)), {"inline", "data"})

    def test_old_violated_directive_takes_name_only(self):
        data = {"csp-report": {"document-uri": f"{SITE}/", "violated-directive": "img-src 'self' data: blob:", "blocked-uri": "https://cdn.example/a.png"}}
        self.send(data)
        self.assertEqual(CspReport.objects.get().directive, "img-src")

    def test_extensions_and_foreign_pages_ignored(self):
        self.send(legacy(blocked="chrome-extension://abcdef/inject.js"))
        self.send(legacy(document="https://someone-else.example/page"))
        self.send(legacy(directive="<script>"))
        self.assertEqual(CspReport.objects.count(), 0)

    def test_garbage_body_ok(self):
        for raw in ["", "not json", "[]", "{}", json.dumps([1, "x", None]), json.dumps({"csp-report": "x"})]:
            self.assertEqual(self.send(None, raw=raw).status_code, 204)
        self.assertEqual(CspReport.objects.count(), 0)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get("/api/csp-report").status_code, 405)

    def test_body_too_large_ignored(self):
        big = legacy()
        big["csp-report"]["padding"] = "x" * (csp.MAX_BODY + 1)
        self.assertEqual(self.send(big).status_code, 204)
        self.assertEqual(CspReport.objects.count(), 0)

    def test_rate_limited_per_ip(self):
        for i in range(35):
            self.send(legacy(blocked=f"https://h{i}.example/a.js"), ip="5.6.7.8")
        self.assertEqual(CspReport.objects.count(), 30)
        self.send(legacy(blocked="https://other.example/a.js"), ip="9.9.9.9")
        self.assertEqual(CspReport.objects.count(), 31)

    def test_daily_row_cap_only_counts_existing(self):
        self.send(legacy())
        old = csp.MAX_ROWS_PER_DAY
        csp.MAX_ROWS_PER_DAY = 1
        try:
            self.send(legacy(blocked="https://new.example/a.js"), ip="2.2.2.2")
            self.send(legacy(), ip="3.3.3.3")
        finally:
            csp.MAX_ROWS_PER_DAY = old
        self.assertEqual(CspReport.objects.count(), 1)
        self.assertEqual(CspReport.objects.get().count, 2)

    def test_long_values_truncated(self):
        self.send(legacy(document=f"{SITE}/" + "a" * 500, blocked="https://" + "b" * 300 + ".example/x"))
        r = CspReport.objects.get()
        self.assertLessEqual(len(r.page), 200)
        self.assertLessEqual(len(r.blocked), 200)


class CspReportPruneTests(TestCase):
    def test_prune_keeps_90_days(self):
        today = timezone.localdate()
        CspReport.objects.create(day=today - timedelta(days=91), directive="img-src", blocked="data", page="/")
        CspReport.objects.create(day=today - timedelta(days=10), directive="img-src", blocked="data", page="/")
        call_command("prune_pageviews", stdout=StringIO())
        self.assertEqual(list(CspReport.objects.values_list("day", flat=True)), [today - timedelta(days=10)])


class CspReportAdminTests(TestCase):
    def test_staff_can_view_list(self):
        from django.contrib.auth import get_user_model

        admin = get_user_model().objects.create_superuser("a", "a@example.com", "pw-unused-123")
        self.client.force_login(admin)
        CspReport.objects.create(day=timezone.localdate(), directive="frame-src", blocked="https://x.example", page="/")
        res = self.client.get("/admin/analytics/cspreport/")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "https://x.example")
