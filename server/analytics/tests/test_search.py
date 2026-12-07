"""LK-182 搜尋關鍵字與零結果統計。"""

import json
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from analytics import stats, tracking
from analytics.models import ActionEvent, PageView, SearchQuery

from .test_analytics import CHROME, GOOGLEBOT, IPHONE


class SearchApiTests(TestCase):
    def setUp(self):
        cache.clear()

    def send(self, q, count, ua=CHROME, ip="1.2.3.4", raw=None):
        body = raw if raw is not None else json.dumps({"q": q, "count": count})
        return self.client.post(
            "/api/sq", body, content_type="text/plain", HTTP_USER_AGENT=ua, HTTP_CF_CONNECTING_IP=ip
        )

    def test_records_keyword_without_ip(self):
        res = self.send("  家扶   基金會 ", 12, ua=IPHONE)
        self.assertEqual(res.status_code, 204)
        sq = SearchQuery.objects.get()
        self.assertEqual((sq.query, sq.result_count, sq.device), ("家扶 基金會", 12, "mobile"))
        self.assertEqual(sq.day, timezone.localdate())
        self.assertEqual(len(sq.visitor), 16)
        self.assertFalse({"ip", "user_agent", "ua"} & {f.name for f in SearchQuery._meta.get_fields()})
        self.assertEqual(PageView.objects.count(), 0)  # W1：不動瀏覽紀錄

    def test_approximate_and_filtered_flags(self):
        # LK-252：只認 JSON 的 true
        self.send(None, None, raw=json.dumps({"q": "婦女救援基金會", "count": 1, "approximate": True, "filtered": False}))
        self.send(None, None, raw=json.dumps({"q": "家扶", "count": 0, "filtered": True}), ip="5.6.7.8")
        self.send(None, None, raw=json.dumps({"q": "世展", "count": 3, "approximate": "yes", "filtered": 1}))
        rows = {r.query: (r.approximate, r.filtered) for r in SearchQuery.objects.all()}
        self.assertEqual(rows, {"婦女救援基金會": (True, False), "家扶": (False, True), "世展": (False, False)})

    def test_query_truncated_to_100(self):
        self.send("字" * 150, 0)
        self.assertEqual(len(SearchQuery.objects.get().query), 100)

    def test_same_visitor_same_day_same_keyword_once(self):
        self.send("家扶", 12)
        self.send("家扶", 3)  # 換篩選、翻頁：筆數不同也不重複記
        self.send(" 家扶 ", 12)
        self.send("家扶", 12, ip="5.6.7.8")  # 另一位訪客
        self.send("世展", 4)
        self.assertEqual(SearchQuery.objects.count(), 3)
        self.assertEqual(SearchQuery.objects.get(query="家扶", visitor=tracking.visitor_hash("1.2.3.4", CHROME)).result_count, 12)

    def test_next_day_counts_again(self):
        self.send("家扶", 12)
        tomorrow = timezone.localdate() + timedelta(days=1)
        with mock.patch("analytics.tracking.timezone.localdate", return_value=tomorrow):
            self.send("家扶", 12)
        self.assertEqual(SearchQuery.objects.count(), 2)

    def test_bad_input_ignored(self):
        for q, count in [("", 3), ("   ", 3), (None, 3), (123, 3), ("家扶", None), ("家扶", -1),
                         ("家扶", "3"), ("家扶", 1.5), ("家扶", True), ("家扶", 10**9)]:
            self.send(q, count)
        self.send(None, None, raw="not json")
        self.send(None, None, raw="[1, 2]")
        self.send(None, None, raw=json.dumps({"q": "x" * 3000, "count": 1}))  # 超過 2KB
        self.assertEqual(SearchQuery.objects.count(), 0)
        self.assertEqual(self.client.get("/api/sq").status_code, 405)

    def test_bots_and_staff_not_recorded(self):
        self.send("家扶", 1, ua=GOOGLEBOT)
        self.send("家扶", 1, ua="")
        staff = get_user_model().objects.create_user("s", password="pw-123456", is_staff=True)
        self.client.force_login(staff)
        self.send("家扶", 1)
        self.assertEqual(SearchQuery.objects.count(), 0)

    def test_rate_limited_per_ip(self):
        for i in range(35):
            self.send(f"字{i}", 1)
        self.assertEqual(SearchQuery.objects.count(), 30)


    def test_daily_cap(self):
        """LK-203：一天最多記 MAX_SEARCHES_PER_DAY 筆，超過靜默不記。"""
        with mock.patch.object(tracking, "MAX_SEARCHES_PER_DAY", 3):
            for i in range(5):
                self.send(f"字{i}", 1, ip=f"10.0.0.{i}")
        self.assertEqual(SearchQuery.objects.count(), 3)


class SearchDashboardTests(TestCase):
    def setUp(self):
        cache.clear()
        today = timezone.localdate()

        def add(q, n, count, day=today):
            for i in range(n):
                SearchQuery.objects.create(day=day, query=q, result_count=count, visitor=f"{q}{i}"[:16])

        add("家扶", 3, 12)
        SearchQuery.objects.create(day=today, query="家扶", result_count=6, visitor="other")  # 平均 (12*3+6)/4 = 10.5 → 10
        add("世展", 2, 4)
        add("asdfqwer", 2, 0)
        add("沒有這個", 1, 0)
        old = SearchQuery.objects.create(day=today - timedelta(days=40), query="很久以前", result_count=0, visitor="old")
        SearchQuery.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=40))
        PageView.objects.create(path="/", kind="home", visitor="v1")

    def test_terms(self):
        s = stats.search_terms(timezone.localdate() - timedelta(days=29))
        self.assertEqual(
            [(r["query"], r["n"], r["avg"]) for r in s["top"]],
            [("家扶", 4, 10), ("asdfqwer", 2, 0), ("世展", 2, 4), ("沒有這個", 1, 0)],
        )
        self.assertEqual([(r["query"], r["n"]) for r in s["zero"]], [("asdfqwer", 2), ("沒有這個", 1)])
        self.assertEqual((s["total"], s["zero_total"]), (9, 3))
        self.assertEqual(stats.search_terms(timezone.localdate() - timedelta(days=89))["zero_total"], 4)

    def test_zero_filtered_rescued_and_approx(self):
        # LK-252
        today = timezone.localdate()
        SearchQuery.objects.filter(pk=SearchQuery.objects.filter(query="asdfqwer").order_by("pk").first().pk).update(filtered=True)
        ActionEvent.objects.create(day=today, kind="rescue_click", org_ubn="12345678", detail="沒有這個", rank=1, visitor="x")
        ActionEvent.objects.create(day=today, kind="search_click", org_ubn="12345678", detail="asdfqwer", rank=1, visitor="x")
        SearchQuery.objects.create(day=today, query="婦女救援基金會", result_count=1, approximate=True, visitor="a1")
        s = stats.search_terms(today - timedelta(days=29))
        self.assertEqual(
            [(r["query"], r["n"], r["filtered"], r["rescued"]) for r in s["zero"]],
            [("asdfqwer", 2, 1, 0), ("沒有這個", 1, 0, 1)],
        )
        self.assertEqual([(r["query"], r["n"]) for r in s["approx"]], [("婦女救援基金會", 1)])
        self.assertEqual(s["approx_total"], 1)

    def test_admin_dashboard_shows_search_boxes_and_keeps_views(self):
        admin = get_user_model().objects.create_superuser("admin", "a@example.com", "pw-123456")
        self.client.force_login(admin)
        res = self.client.get("/admin/analytics/pageview/")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "熱門搜尋字")
        self.assertContains(res, "搜不到的字")
        self.assertContains(res, "靠相近結果找到的字")
        self.assertContains(res, "asdfqwer")
        self.assertNotContains(res, "很久以前")
        self.assertEqual(res.context["s"]["views"], 1)  # W1：瀏覽數不受搜尋紀錄影響

    def test_empty_state(self):
        SearchQuery.objects.all().delete()
        admin = get_user_model().objects.create_superuser("admin", "a@example.com", "pw-123456")
        self.client.force_login(admin)
        res = self.client.get("/admin/analytics/pageview/")
        self.assertContains(res, "這段期間還沒有人用關鍵字搜尋。")
        self.assertContains(res, "這段期間沒有找不到結果的搜尋。")

    def test_not_exposed_publicly(self):
        self.assertEqual(self.client.get("/admin/analytics/pageview/").status_code, 302)
        for url in ["/api/sq", "/api/v1/stats", "/api/stats"]:
            res = self.client.get(url)
            self.assertNotIn("asdfqwer", res.content.decode("utf-8", "ignore"))

    def test_prune_removes_old_searches(self):
        out = StringIO()
        call_command("prune_pageviews", "--days", "30", stdout=out)
        self.assertIn("搜尋紀錄：刪掉 1 筆", out.getvalue())
        self.assertFalse(SearchQuery.objects.filter(query="很久以前").exists())
