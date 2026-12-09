"""LK-207 關鍵動作：換分頁、去官網捐款、外連、分享推薦小卡、搜尋結果點擊；漏斗與疑似連結預覽爬蟲。"""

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
from orgs.models import Organization

from .test_analytics import CHROME, GOOGLEBOT, IPHONE

UBN = "12345678"


class ActionApiTests(TestCase):
    def setUp(self):
        cache.clear()

    def send(self, data=None, ua=CHROME, ip="1.2.3.4", raw=None):
        body = raw if raw is not None else json.dumps(data)
        return self.client.post(
            "/api/ev", body, content_type="text/plain", HTTP_USER_AGENT=ua, HTTP_CF_CONNECTING_IP=ip
        )

    def test_tab_recorded_without_ip(self):
        res = self.send({"kind": "tab", "ubn": UBN, "tab": "finance"}, ua=IPHONE)
        self.assertEqual(res.status_code, 204)
        ev = ActionEvent.objects.get()
        self.assertEqual((ev.kind, ev.org_ubn, ev.detail, ev.rank, ev.device), ("tab", UBN, "finance", None, "mobile"))
        self.assertEqual(ev.visitor, tracking.visitor_hash("1.2.3.4", IPHONE))
        self.assertFalse({"ip", "user_agent", "url"} & {f.name for f in ActionEvent._meta.get_fields()})
        self.assertEqual(PageView.objects.count(), 0)  # W6：不動瀏覽紀錄

    def test_donate_keeps_only_host(self):
        self.send({"kind": "donate", "ubn": UBN, "host": "https://WWW.Example.org/donate?id=9&email=a@b.c"})
        self.assertEqual(ActionEvent.objects.get().detail, "example.org")

    def test_outbound_without_org(self):
        self.send({"kind": "outbound", "host": "news.example.com"})
        ev = ActionEvent.objects.get()
        self.assertEqual((ev.kind, ev.org_ubn, ev.detail), ("outbound", "", "news.example.com"))

    def test_share_and_search_click(self):
        self.send({"kind": "share", "ubn": UBN, "method": "copy"})
        self.send({"kind": "search_click", "ubn": UBN, "q": "  家扶   基金會 ", "rank": 22})
        click = ActionEvent.objects.get(kind="search_click")
        self.assertEqual((click.detail, click.rank), ("家扶 基金會", 22))
        self.assertTrue(ActionEvent.objects.filter(kind="share", detail="copy").exists())

    def test_rescue_click(self):
        # LK-252：零結果時點「你可能在找」
        self.send({"kind": "rescue_click", "ubn": UBN, "q": "婦女救援基金會", "rank": 1})
        ev = ActionEvent.objects.get()
        self.assertEqual((ev.kind, ev.detail, ev.rank), ("rescue_click", "婦女救援基金會", 1))

    def test_bad_input_ignored(self):
        bad = [
            {"kind": "tab", "ubn": UBN, "tab": "basic"},  # 不在白名單的分頁
            {"kind": "tab", "ubn": "1234", "tab": "finance"},  # 統編不合格
            {"kind": "donate", "host": "example.org"},  # 捐款一定要有組織
            {"kind": "donate", "ubn": UBN, "host": "localhost"},  # 本站不算外連
            {"kind": "outbound", "host": "javascript:alert(1)"},
            {"kind": "outbound", "host": "不是網域"},
            {"kind": "share", "ubn": UBN, "method": "tweet"},
            {"kind": "search_click", "ubn": UBN, "q": "家扶", "rank": 0},
            {"kind": "search_click", "ubn": UBN, "q": "家扶", "rank": True},
            {"kind": "search_click", "ubn": UBN, "q": "  ", "rank": 1},
            {"kind": "pageview", "ubn": UBN},
            ["tab"],
        ]
        for data in bad:
            self.assertEqual(self.send(data).status_code, 204)
        self.send(raw="not json")
        self.send(raw=json.dumps({"kind": "outbound", "host": "a" * 3000 + ".com"}))  # 太大
        self.assertEqual(ActionEvent.objects.count(), 0)

    def test_dedupe_same_action_30_minutes(self):
        data = {"kind": "tab", "ubn": UBN, "tab": "finance"}
        self.send(data)
        self.send(data)
        self.send({"kind": "tab", "ubn": UBN, "tab": "grants"})
        self.send(data, ip="5.6.7.8")  # 另一位訪客
        self.assertEqual(ActionEvent.objects.count(), 3)

    def test_bot_and_staff_not_recorded(self):
        self.send({"kind": "tab", "ubn": UBN, "tab": "finance"}, ua=GOOGLEBOT)
        admin = get_user_model().objects.create_user("admin", password="x", is_staff=True)
        self.client.force_login(admin)
        self.send({"kind": "donate", "ubn": UBN, "host": "example.org"})
        self.assertEqual(ActionEvent.objects.count(), 0)

    def test_per_visitor_daily_cap(self):
        with mock.patch.object(tracking, "MAX_EVENTS_PER_VISITOR_DAY", 2):
            for host in ("a.com", "b.com", "c.com"):
                self.send({"kind": "outbound", "host": host})
            self.send({"kind": "outbound", "host": "d.com"}, ip="9.9.9.9")
        self.assertEqual(ActionEvent.objects.count(), 3)

    def test_site_daily_cap(self):
        with mock.patch.object(tracking, "MAX_EVENTS_PER_DAY", 2):
            for i, host in enumerate(("a.com", "b.com", "c.com")):
                self.send({"kind": "outbound", "host": host}, ip=f"9.9.9.{i}")
        self.assertEqual(ActionEvent.objects.count(), 2)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get("/api/ev").status_code, 405)


class FunnelAndActionsStatsTests(TestCase):
    def setUp(self):
        Organization.objects.create(ubn=UBN, name="測試基金會")
        self.today = timezone.localdate()

    def pv(self, visitor, path="/", kind=PageView.Kind.HOME, ubn="", at=None, country="TW"):
        p = PageView.objects.create(path=path, kind=kind, org_ubn=ubn, visitor=visitor, country=country)
        if at:
            PageView.objects.filter(pk=p.pk).update(created_at=at)
        return p

    def ev(self, visitor, kind, detail="", ubn=UBN, rank=None):
        return ActionEvent.objects.create(day=self.today, visitor=visitor, kind=kind, detail=detail, org_ubn=ubn, rank=rank)

    def test_funnel_and_tables(self):
        # a：搜尋 → 組織頁 → 換分頁 → 去官網捐款
        self.pv("a")
        self.pv("a", "/orgs", PageView.Kind.SEARCH)
        self.pv("a", f"/orgs/{UBN}", PageView.Kind.ORG, UBN)
        SearchQuery.objects.create(day=self.today, query="家扶", result_count=3, visitor="a")
        self.ev("a", "tab", "finance")
        self.ev("a", "tab", "grants")
        self.ev("a", "donate", "example.org")
        self.ev("a", "search_click", "家扶", rank=2)
        # b：從 Google 直接進組織頁、換分頁（沒搜尋）
        self.pv("b", f"/orgs/{UBN}", PageView.Kind.ORG, UBN)
        self.pv("b", "/about", PageView.Kind.OTHER)
        self.ev("b", "tab", "finance")
        self.ev("b", "share", "copy")
        self.ev("b", "outbound", "news.example.com")
        # c：只看首頁兩頁
        self.pv("c")
        self.pv("c", "/about", PageView.Kind.OTHER)

        s = stats.summary(30)
        self.assertEqual(
            [(r["label"], r["n"], r["pct"]) for r in s["funnel"]],
            [("來訪", 3, 100), ("搜尋", 1, 33), ("看組織頁", 2, 67), ("切換分頁", 2, 67), ("去官網捐款", 1, 33)],
        )
        a = s["actions"]
        tabs = {t["label"]: (t["n"], t["v"]) for t in a["tabs"]}
        self.assertEqual(tabs["財務與年報"], (2, 2))
        self.assertEqual(tabs["政府補助"], (1, 1))
        self.assertEqual(tabs["總覽"], (0, 0))
        self.assertEqual(a["donate_orgs"], [{"org_ubn": UBN, "n": 1, "name": "測試基金會", "v": 1}])
        self.assertEqual(a["outbound"], [{"detail": "news.example.com", "n": 1}])
        self.assertEqual({r["label"]: r["n"] for r in a["share"]}["複製連結"], 1)
        self.assertEqual({r["label"]: r["n"] for r in a["ranks"]}["第 2 筆"], 1)
        self.assertEqual(a["click_terms"][0]["detail"], "家扶")
        self.assertEqual(s["bots"], {"visitors": 0, "views": 0})
        # W1：既有數字不受影響
        self.assertEqual((s["views"], s["visitors"]), (7, 3))

    def test_preview_bots_flagged_but_not_deleted(self):
        at = timezone.localtime().replace(hour=1, minute=0, second=0, microsecond=0)  # 固定在今天，跨午夜跑也不會分到兩天
        # 同一頁、2 秒內、3 位只看一頁的訪客（各國）→ 疑似爬蟲
        for i, country in enumerate(("US", "SE", "IE")):
            self.pv(f"bot{i}", f"/orgs/{UBN}", PageView.Kind.ORG, UBN, at=at + timedelta(seconds=i), country=country)
        # 同一頁同時間，但看了兩頁 → 真人
        self.pv("human", f"/orgs/{UBN}", PageView.Kind.ORG, UBN, at=at)
        self.pv("human", "/about", PageView.Kind.OTHER, at=at + timedelta(seconds=30))
        # 只看一頁但有換分頁 → 真人
        self.pv("tabber", f"/orgs/{UBN}", PageView.Kind.ORG, UBN, at=at + timedelta(seconds=1))
        self.ev("tabber", "tab", "finance")
        # 只看一頁、但 10 秒後才來 → 不在同一群
        self.pv("late", f"/orgs/{UBN}", PageView.Kind.ORG, UBN, at=at + timedelta(seconds=12))
        # 只有 2 位一起 → 不夠
        self.pv("x1", "/about", PageView.Kind.OTHER, at=at)
        self.pv("x2", "/about", PageView.Kind.OTHER, at=at + timedelta(seconds=1))

        s = stats.summary(30)
        self.assertEqual(s["bots"], {"visitors": 3, "views": 3})
        self.assertEqual(s["funnel"][0]["n"], 5)  # human、tabber、late、x1、x2
        self.assertEqual(s["visitors"], 8)  # 不刪、不扣既有訪客數
        self.assertEqual(PageView.objects.count(), 9)

    def test_dashboard_renders_for_staff(self):
        self.pv("a", f"/orgs/{UBN}", PageView.Kind.ORG, UBN)
        self.ev("a", "donate", "example.org")
        admin = get_user_model().objects.create_superuser("admin", password="x")
        self.client.force_login(admin)
        res = self.client.get("/admin/analytics/pageview/")
        self.assertContains(res, "訪客走到哪一步")
        self.assertContains(res, "去官網捐款最多的組織")
        self.assertContains(res, "測試基金會")
        self.assertContains(res, "疑似連結預覽爬蟲")

    def test_empty_dashboard(self):
        admin = get_user_model().objects.create_superuser("admin", password="x")
        self.client.force_login(admin)
        res = self.client.get("/admin/analytics/pageview/?days=7")
        self.assertContains(res, "這段期間還沒有人按「去官網捐款」")


class PruneActionsTests(TestCase):
    def test_prune_old_actions(self):
        old = ActionEvent.objects.create(day=timezone.localdate(), kind="tab", org_ubn=UBN, detail="finance", visitor="a")
        ActionEvent.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=401))
        ActionEvent.objects.create(day=timezone.localdate(), kind="tab", org_ubn=UBN, detail="grants", visitor="a")
        out = StringIO()
        call_command("prune_pageviews", stdout=out)
        self.assertEqual(list(ActionEvent.objects.values_list("detail", flat=True)), ["grants"])
        self.assertIn("關鍵動作：刪掉 1 筆", out.getvalue())


class PageShareTests(TestCase):
    """LK-263：分享視窗的按鈕（組織、捐款企業、領域頁）"""

    def setUp(self):
        cache.clear()
        Organization.objects.create(ubn=UBN, name="測試基金會")

    def send(self, data):
        return self.client.post("/api/ev", json.dumps(data), content_type="text/plain", HTTP_USER_AGENT=CHROME)

    def test_recorded_with_channel_and_page(self):
        self.send({"kind": "page_share", "ubn": "99999999", "channel": "line", "page": f"/orgs/{UBN}"})
        self.send({"kind": "page_share", "channel": "copy", "page": "/donors/68"})
        self.send({"kind": "page_share", "channel": "x", "page": "/categories/welfare.family"})
        rows = set(ActionEvent.objects.values_list("kind", "org_ubn", "detail"))
        self.assertEqual(
            rows,
            {
                ("page_share", UBN, f"line /orgs/{UBN}"),  # 統編從路徑取，不信前台送的
                ("page_share", "", "copy /donors/68"),
                ("page_share", "", "x /categories/welfare.family"),
            },
        )

    def test_one_person_counts_once_per_day(self):
        # 使用者決定：同一人同一頁同一管道一天只算一次（過了 30 分鐘快取也一樣）
        for _ in range(3):
            self.send({"kind": "page_share", "channel": "line", "page": "/donors/68"})
        cache.clear()
        self.send({"kind": "page_share", "channel": "line", "page": "/donors/68"})
        self.send({"kind": "page_share", "channel": "x", "page": "/donors/68"})
        self.assertEqual(ActionEvent.objects.filter(kind="page_share").count(), 2)

    def test_bad_input_ignored(self):
        for data in (
            {"kind": "page_share", "channel": "email", "page": "/donors/68"},
            {"kind": "page_share", "channel": "line", "page": "/"},
            {"kind": "page_share", "channel": "line", "page": "/orgs/123"},
            {"kind": "page_share", "channel": "line", "page": "/donors/68?x=1"},
            {"kind": "page_share", "channel": "line", "page": "https://evil.example/donors/68"},
            {"kind": "page_share", "channel": "line"},
        ):
            self.send(data)
        self.assertEqual(ActionEvent.objects.count(), 0)

    def test_stats_and_dashboard(self):
        from orgs.models import Donor

        donor = Donor.objects.create(name="測試企業股份有限公司")
        today = timezone.localdate()
        for visitor, detail, ubn in (
            ("a", f"line /orgs/{UBN}", UBN),
            ("b", f"facebook /orgs/{UBN}", UBN),
            ("a", f"copy /donors/{donor.id}", ""),
            ("c", "x /categories/welfare.family", ""),
        ):
            ActionEvent.objects.create(day=today, visitor=visitor, kind="page_share", detail=detail, org_ubn=ubn)
        ActionEvent.objects.create(day=today, visitor="d", kind="share", detail="copy", org_ubn=UBN)

        ps = stats.summary(30)["actions"]["page_share"]
        self.assertEqual(ps["total"], 4)
        self.assertEqual({r["label"]: r["n"] for r in ps["channels"]}, {
            "LINE": 1, "Facebook": 1, "Messenger": 0, "Threads": 0, "X": 1, "複製連結": 1,
        })
        self.assertEqual({r["label"]: r["n"] for r in ps["kinds"]}, {"組織頁": 2, "捐款企業頁": 1, "領域頁": 1})
        self.assertEqual(ps["pages"][0], {"page": f"/orgs/{UBN}", "name": "測試基金會", "n": 2})
        names = {r["page"]: r["name"] for r in ps["pages"]}
        self.assertEqual(names[f"/donors/{donor.id}"], "測試企業股份有限公司")
        self.assertNotEqual(names["/categories/welfare.family"], "welfare.family")
        # 推薦小卡的統計不受影響
        self.assertEqual({r["label"]: r["n"] for r in stats.summary(30)["actions"]["share"]}["複製連結"], 1)

        admin = get_user_model().objects.create_superuser("boss", "b@example.com", "pw")
        self.client.force_login(admin)
        res = self.client.get("/admin/analytics/pageview/")
        self.assertContains(res, "分享按鈕（LK-263）")
        self.assertContains(res, "測試企業股份有限公司")
