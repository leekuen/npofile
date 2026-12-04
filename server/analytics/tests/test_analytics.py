import json
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from analytics import tracking
from analytics.models import PageView
from orgs.models import Organization

CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
GOOGLEBOT = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


class PageViewApiTests(TestCase):
    def setUp(self):
        cache.clear()

    def send(self, path, ua=CHROME, ip="1.2.3.4", referrer="", **extra):
        body = json.dumps({"path": path, "referrer": referrer})
        return self.client.post(
            "/api/pv", body, content_type="text/plain", HTTP_USER_AGENT=ua, HTTP_CF_CONNECTING_IP=ip, **extra
        )

    def test_records_org_view_without_ip(self):
        res = self.send("/orgs/12345678?tab=impact", referrer="https://www.google.com/search?q=x")
        self.assertEqual(res.status_code, 204)
        pv = PageView.objects.get()
        self.assertEqual((pv.path, pv.kind, pv.org_ubn), ("/orgs/12345678", "org", "12345678"))
        self.assertEqual(pv.referrer_host, "google.com")
        self.assertEqual(pv.device, "desktop")
        self.assertEqual(len(pv.visitor), 16)
        field_names = {f.name for f in PageView._meta.get_fields()}
        self.assertFalse({"ip", "user_agent", "ua"} & field_names)
        self.assertNotIn("1.2.3.4", pv.visitor)

    def test_bots_are_ignored(self):
        self.send("/", ua=GOOGLEBOT)
        self.send("/", ua="")
        self.send("/", ua="python-httpx/0.27")
        self.assertEqual(PageView.objects.count(), 0)

    def test_same_page_within_10s_counts_once(self):
        self.send("/")
        self.send("/")
        self.send("/", ip="5.6.7.8")  # 另一位訪客
        self.send("/orgs")
        self.assertEqual(PageView.objects.count(), 3)

    def test_admin_api_and_bad_paths_ignored(self):
        for p in ["/admin/", "/api/orgs", "https://evil.example/", "", None]:
            self.client.post("/api/pv", json.dumps({"path": p}), content_type="text/plain", HTTP_USER_AGENT=CHROME)
        self.client.post("/api/pv", "not json", content_type="text/plain", HTTP_USER_AGENT=CHROME)
        self.assertEqual(PageView.objects.count(), 0)

    def test_get_not_allowed_and_internal_referrer_blank(self):
        self.assertEqual(self.client.get("/api/pv").status_code, 405)
        self.send("/diamond", ua=IPHONE, referrer="http://testserver/orgs")
        pv = PageView.objects.get()
        self.assertEqual((pv.referrer_host, pv.device, pv.kind), ("", "mobile", "search"))

    @override_settings(ALLOWED_HOSTS=["npofile.example.org", "backend", "testserver"])
    def test_own_domain_referrer_blank_behind_proxy(self):
        # 正式機：Django 收到的 Host 是內部名稱 backend，訪客從本站另一頁來
        self.send("/orgs", referrer="https://npofile.example.org/diamond", HTTP_HOST="backend")
        self.send("/donors", referrer="https://www.npofile.example.org/", HTTP_HOST="backend")
        self.send("/", referrer="https://m.facebook.com/", HTTP_HOST="backend")
        self.assertEqual(
            list(PageView.objects.order_by("id").values_list("referrer_host", flat=True)), ["", "", "m.facebook.com"]
        )

    def test_logged_in_user_without_csrf_still_recorded(self):
        user = get_user_model().objects.create_user("u", password="pw-123456")
        self.client = self.client_class(enforce_csrf_checks=True)
        self.client.force_login(user)
        self.assertEqual(self.send("/").status_code, 204)
        self.assertEqual(PageView.objects.count(), 1)

    def test_staff_not_recorded(self):
        staff = get_user_model().objects.create_user("s", password="pw-123456", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.send("/").status_code, 204)
        self.assertEqual(PageView.objects.count(), 0)

    def test_location_from_cloudflare_headers(self):
        self.send("/", HTTP_CF_IPCOUNTRY="tw", HTTP_CF_IPCITY="Taipei")
        self.send("/about", HTTP_CF_IPCOUNTRY="XX", HTTP_CF_IPCITY="Nowhere")
        self.send("/diamond", HTTP_CF_IPCOUNTRY="T1")
        self.send("/for-orgs", HTTP_CF_IPCOUNTRY="<script>")
        self.send("/donors")
        rows = dict(PageView.objects.values_list("path", "country"))
        self.assertEqual(rows, {"/": "TW", "/about": "", "/diamond": "", "/for-orgs": "", "/donors": ""})
        self.assertEqual(PageView.objects.get(path="/").city, "Taipei")
        self.assertEqual(PageView.objects.get(path="/about").city, "")

    def test_hourly_cap(self):
        original = tracking.HOURLY_CAP
        tracking.HOURLY_CAP = 2
        try:
            for i in range(4):
                self.send(f"/orgs/0000000{i}")
        finally:
            tracking.HOURLY_CAP = original
        self.assertEqual(PageView.objects.count(), 2)

    def test_visitor_hash_changes_daily(self):
        today = timezone.localdate()
        a = tracking.visitor_hash("1.2.3.4", CHROME, today)
        self.assertEqual(a, tracking.visitor_hash("1.2.3.4", CHROME, today))
        self.assertNotEqual(a, tracking.visitor_hash("1.2.3.4", CHROME, today - timedelta(days=1)))


class DashboardTests(TestCase):
    def setUp(self):
        Organization.objects.create(ubn="12345678", name="測試基金會")
        for path, ubn, visitor, ref, country, city in [
            ("/orgs/12345678", "12345678", "a", "google.com", "TW", "Taipei"),
            ("/orgs/12345678", "12345678", "b", "", "JP", ""),
            ("/", "", "a", "", "TW", "Taipei"),
        ]:
            PageView.objects.create(
                path=path,
                kind="org" if ubn else "home",
                org_ubn=ubn,
                visitor=visitor,
                referrer_host=ref,
                country=country,
                city=city,
            )
        old = PageView.objects.create(path="/", kind="home", visitor="z")
        PageView.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=401))

    def test_admin_dashboard(self):
        admin = get_user_model().objects.create_superuser("admin", "a@example.com", "pw-123456")
        self.client.force_login(admin)
        res = self.client.get("/admin/analytics/pageview/?days=7")
        self.assertEqual(res.status_code, 200)
        s = res.context["s"]
        self.assertEqual((s["views"], s["visitors"], s["direct"]), (3, 2, 2))
        self.assertEqual(s["top_orgs"][0]["name"], "測試基金會")
        self.assertEqual(s["top_orgs"][0]["n"], 2)
        self.assertContains(res, "測試基金會")
        self.assertContains(res, "google.com")
        self.assertEqual([(r["name"], r["n"], r["v"]) for r in s["countries"]], [("台灣", 2, 1), ("日本", 1, 1)])
        self.assertEqual([(r["city"], r["n"]) for r in s["cities"]], [("Taipei", 2)])
        self.assertContains(res, "訪客地區")
        self.assertContains(res, "notrack=1")
        self.assertEqual(self.client.get("/admin/analytics/pageview/?days=999").context["s"]["days"], 30)
        self.assertEqual(self.client.get("/admin/analytics/pageview/add/").status_code, 403)

    def test_anonymous_and_staff_without_permission_blocked(self):
        self.assertEqual(self.client.get("/admin/analytics/pageview/").status_code, 302)
        staff = get_user_model().objects.create_user("staff", password="pw-123456", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get("/admin/analytics/pageview/").status_code, 403)

    def test_prune(self):
        out = StringIO()
        call_command("prune_pageviews", stdout=out)
        self.assertEqual(PageView.objects.count(), 3)
        self.assertIn("刪掉 1 筆", out.getvalue())


class AiReferralTests(TestCase):
    """LK-148：AI 助理帶來的瀏覽（看來源網域，子網域也算），其他外站不算。"""

    def test_groups_ai_hosts(self):
        from analytics.stats import ai_assistant, ai_referrals

        for ref in ["chatgpt.com", "chatgpt.com", "www.perplexity.ai", "google.com", "notchatgpt.com", ""]:
            PageView.objects.create(path="/", kind="home", visitor="a", referrer_host=ref)
        self.assertEqual(ai_assistant("gemini.google.com"), "Gemini")
        self.assertEqual(ai_assistant("google.com"), "")
        r = ai_referrals(PageView.objects.all())
        self.assertEqual(r["total"], 3)
        self.assertEqual(r["rows"], [{"name": "ChatGPT", "n": 2}, {"name": "Perplexity", "n": 1}])


class BadgeReferralTests(TestCase):
    """LK-180：徽章帶來＝落地網址 utm_source 是 npofile-badge 的瀏覽；AI 助理那一格照舊。"""

    def setUp(self):
        cache.clear()

    def send(self, utm, ip="1.2.3.4", referrer="https://www.example.org/a", ua=CHROME):
        body = json.dumps({"path": "/orgs/12345678", "referrer": referrer, "utm": utm})
        return self.client.post(
            "/api/pv", body, content_type="text/plain", HTTP_USER_AGENT=ua, HTTP_CF_CONNECTING_IP=ip
        )

    def test_records_clean_utm_only(self):
        self.send("npofile-badge", ip="1.1.1.1")
        self.send("  NPOFile-Badge ", ip="1.1.1.2")  # 大小寫與空白整理掉
        self.send("<script>", ip="1.1.1.3")
        self.send("x" * 60, ip="1.1.1.4")
        self.send(None, ip="1.1.1.5")
        self.assertEqual(
            sorted(PageView.objects.values_list("utm_source", flat=True)),
            ["", "", "", "npofile-badge", "npofile-badge"],
        )

    def test_badge_count_and_top_sources(self):
        from analytics.stats import ai_referrals, badge_referrals, summary

        def add(n, host, utm):
            for _ in range(n):
                PageView.objects.create(path="/orgs/12345678", kind="org", visitor="v", referrer_host=host, utm_source=utm)

        add(3, "a.org", "npofile-badge")
        add(1, "b.org", "npofile-badge")
        add(2, "", "npofile-badge")
        add(5, "c.org", "")  # 舊徽章碼沒有 utm：不算
        add(2, "chatgpt.com", "chatgpt.com")  # AI 助理：不算徽章
        for i in range(12):  # 前 10 名
            add(1, f"site{i}.org", "npofile-badge")
        r = badge_referrals(PageView.objects.all())
        self.assertEqual(r["total"], 3 + 1 + 2 + 12)
        self.assertEqual(r["unknown"], 2)
        self.assertEqual(len(r["rows"]), 10)
        self.assertEqual(r["rows"][0], {"referrer_host": "a.org", "n": 3})
        # AI 助理帶來那格不受影響
        self.assertEqual(ai_referrals(PageView.objects.all())["total"], 2)
        s = summary(7)
        self.assertEqual(s["badge"]["total"], 18)
        self.assertEqual(s["ai"]["total"], 2)

    def test_admin_dashboard_shows_badge_box(self):
        PageView.objects.create(path="/orgs/12345678", kind="org", visitor="v", referrer_host="a.org", utm_source="npofile-badge")
        admin = get_user_model().objects.create_superuser("admin", "a@example.com", "pw-123456")
        self.client.force_login(admin)
        res = self.client.get("/admin/analytics/pageview/?days=7")
        self.assertContains(res, "徽章帶來")
        self.assertContains(res, "a.org")
        self.assertEqual(res.context["s"]["badge"]["total"], 1)

    def test_utm_sources_top15_excludes_blank(self):
        """LK-201：utm 來源依值分組、多到少、同數照字母，空白不列，只取前 15。"""
        from datetime import timedelta

        from django.utils import timezone

        from analytics.stats import summary, utm_sources

        def add(n, utm, **kw):
            for _ in range(n):
                PageView.objects.create(path="/", kind="home", visitor="v", utm_source=utm, **kw)

        add(4, "ig-devlog-01")
        add(2, "npofile-badge", referrer_host="a.org")
        add(2, "ig-bio")
        add(7, "")  # 沒帶 utm：不列
        for i in range(20):
            add(1, f"x{i:02d}")
        rows = utm_sources(PageView.objects.all())
        self.assertEqual(len(rows), 15)
        self.assertEqual(rows[0], {"utm_source": "ig-devlog-01", "n": 4})
        self.assertEqual(rows[1], {"utm_source": "ig-bio", "n": 2})
        self.assertEqual(rows[2], {"utm_source": "npofile-badge", "n": 2})
        self.assertNotIn("", [r["utm_source"] for r in rows])
        # 期間篩選：超出期間的不算
        old = PageView.objects.create(path="/", kind="home", visitor="v", utm_source="ig-old")
        PageView.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=40))
        self.assertNotIn("ig-old", [r["utm_source"] for r in summary(30)["utm"]])
        self.assertIn("ig-old", [r["utm_source"] for r in summary(90)["utm"]])

    def test_admin_dashboard_shows_utm_box(self):
        PageView.objects.create(path="/", kind="home", visitor="v", utm_source="ig-devlog-01")
        admin = get_user_model().objects.create_superuser("admin", "a@example.com", "pw-123456")
        self.client.force_login(admin)
        res = self.client.get("/admin/analytics/pageview/?days=7")
        self.assertContains(res, "utm 來源")
        self.assertContains(res, "ig-devlog-01")
        # W1：同頁其他區塊照常出現
        for title in ("從哪裡來", "AI 助理帶來", "徽章帶來", "訪客地區"):
            self.assertContains(res, title)

    def test_staff_and_bots_not_counted(self):
        staff = get_user_model().objects.create_user("staff", password="pw-123456", is_staff=True)
        self.client.force_login(staff)
        self.send("npofile-badge")
        self.client.logout()
        self.send("npofile-badge", ua=GOOGLEBOT)
        self.assertEqual(PageView.objects.count(), 0)
