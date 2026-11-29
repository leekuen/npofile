from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone
from npofile_crawler import news as feeds

from crawling.models import CrawlerSource, CrawlRun
from news import services
from news.models import NewsArticle
from orgs.models import Organization


def entry(title, url, days_ago=1, summary="", media=feeds.CNA):
    return feeds.Entry(title, url, media, timezone.now() - timedelta(days=days_ago), summary)


def org(ubn, name, has_data=True):
    """has_data 由 recompute 算（存檔時會被重設），測試直接改資料庫。"""
    o = Organization.objects.create(ubn=ubn, name=name)
    Organization.objects.filter(pk=o.pk).update(has_data=has_data)
    o.has_data = has_data
    return o


def run(entries, failed=(), **opts):
    out = StringIO()
    with mock.patch.object(feeds, "fetch_entries", return_value=(list(entries), list(failed))):
        call_command("fetch_news", stdout=out, **opts)
    return out.getvalue()


class FetchNewsTest(TestCase):
    def setUp(self):
        self.wv = org("11111111", "財團法人臺灣世界展望會")
        self.nodata = org("22222222", "社團法人台灣沒資料關懷協會", has_data=False)
        self.short = org("33333333", "財團法人和美基金會")

    def test_only_has_data_orgs_with_long_enough_names_get_news(self):
        out = run([
            entry("台灣世界展望會冬季募集", "https://n/1"),
            entry("台灣沒資料關懷協會辦活動", "https://n/2"),
            entry("和美基金會贈書", "https://n/3"),
            entry("無關新聞", "https://n/4", summary="財團法人台灣世界展望會表示"),
        ])
        self.assertEqual(
            sorted(NewsArticle.objects.values_list("organization__ubn", "url")),
            [("11111111", "https://n/1"), ("11111111", "https://n/4")],
        )
        a = NewsArticle.objects.get(url="https://n/1")
        self.assertEqual((a.title, a.media, a.matched_name), ("台灣世界展望會冬季募集", "中央通訊社", "台灣世界展望會"))
        self.assertIn("找新聞 1 個", out)
        self.assertIn("不到 6 個字 1 個", out)
        self.assertIn("新增 2 則", out)

    def test_stores_only_title_media_date_link(self):
        fields = {f.name for f in NewsArticle._meta.get_fields()}
        self.assertEqual(
            fields,
            {"id", "organization", "title", "media", "published_at", "url", "matched_name", "fetched_at", "hidden",
             "hidden_note"},
        )
        run([entry("台灣世界展望會", "https://n/1", summary="前言不該存下來")])
        self.assertFalse(NewsArticle.objects.filter(title__contains="前言").exists())

    def test_refetch_does_not_duplicate_or_unhide(self):
        run([entry("台灣世界展望會", "https://n/1")])
        NewsArticle.objects.update(hidden=True)
        out = run([entry("台灣世界展望會（更新標題）", "https://n/1")])
        self.assertEqual(NewsArticle.objects.count(), 1)
        self.assertTrue(NewsArticle.objects.get().hidden)
        self.assertIn("新增 0 則", out)

    def test_keeps_90_days_and_10_visible_per_org(self):
        run([entry("台灣世界展望會舊聞", "https://old", days_ago=91)])
        self.assertFalse(NewsArticle.objects.exists())
        old = NewsArticle.objects.create(
            organization=self.wv, title="舊", media="x", url="https://o", matched_name="x",
            published_at=timezone.now() - timedelta(days=95),
        )
        hidden = NewsArticle.objects.create(
            organization=self.wv, title="隱藏", media="x", url="https://h", matched_name="x",
            published_at=timezone.now() - timedelta(days=80), hidden=True,
        )
        run([entry(f"台灣世界展望會 {i}", f"https://n/{i}", days_ago=i) for i in range(1, 13)])
        visible = NewsArticle.objects.filter(hidden=False)
        self.assertEqual(visible.count(), 10)
        self.assertFalse(visible.filter(url__in=["https://n/11", "https://n/12"]).exists())
        self.assertFalse(NewsArticle.objects.filter(pk=old.pk).exists())
        self.assertTrue(NewsArticle.objects.filter(pk=hidden.pk).exists())

    def test_dry_run_writes_nothing(self):
        out = run([entry("台灣世界展望會", "https://n/1")], dry_run=True)
        self.assertFalse(NewsArticle.objects.exists())
        self.assertIn("試跑", out)

    def test_skips_while_a_crawl_is_running(self):
        source, _ = CrawlerSource.objects.get_or_create(key="fia", defaults={"name": "財政部"})
        CrawlRun.objects.create(source=source)
        out = run([entry("台灣世界展望會", "https://n/1")])
        self.assertIn("略過", out)
        self.assertFalse(NewsArticle.objects.exists())
        # 12 小時前就開始、一直沒收尾的紀錄不擋
        CrawlRun.objects.update(started_at=timezone.now() - timedelta(hours=13))
        run([entry("台灣世界展望會", "https://n/1")])
        self.assertTrue(NewsArticle.objects.exists())

    def test_all_feeds_failing_is_an_error(self):
        with self.assertRaises(CommandError):
            run([], failed=[f.url for f in feeds.FEEDS])


class NewsApiTest(TestCase):
    def setUp(self):
        self.org = org("11111111", "財團法人臺灣世界展望會")
        now = timezone.now()
        for i, (title, days, hidden) in enumerate(
            [("新的", 1, False), ("隱藏的", 2, True), ("舊的", 3, False), ("太舊", 100, False)]
        ):
            NewsArticle.objects.create(
                organization=self.org, title=title, media="中央通訊社", url=f"https://n/{i}", matched_name="x",
                published_at=now - timedelta(days=days), hidden=hidden,
            )

    def test_org_detail_lists_visible_recent_news(self):
        data = self.client.get("/api/orgs/11111111").json()
        self.assertEqual([n["title"] for n in data["news"]], ["新的", "舊的"])
        self.assertEqual(set(data["news"][0]), {"title", "media", "published_at", "url"})

    def test_admin_hide_takes_effect_immediately(self):
        admin = get_user_model().objects.create_superuser("admin", "a@example.com", "pw")
        self.client.force_login(admin)
        pk = NewsArticle.objects.get(title="新的").pk
        resp = self.client.post(
            "/admin/news/newsarticle/", {"action": "hide", "_selected_action": [pk]}, follow=True
        )
        self.assertEqual(resp.status_code, 200)
        self.client.logout()
        data = self.client.get("/api/orgs/11111111").json()
        self.assertEqual([n["title"] for n in data["news"]], ["舊的"])

    def test_admin_list_and_change_pages_render(self):
        admin = get_user_model().objects.create_superuser("admin", "a@example.com", "pw")
        self.client.force_login(admin)
        self.assertEqual(self.client.get("/admin/news/newsarticle/").status_code, 200)
        pk = NewsArticle.objects.first().pk
        self.assertEqual(self.client.get(f"/admin/news/newsarticle/{pk}/change/").status_code, 200)

    def test_latest_by_org_for_recommendation_cards(self):
        other = org("22222222", "沒新聞的組織")
        got = services.latest_by_org([self.org.pk, other.pk])
        self.assertEqual(list(got), [self.org.pk])
        self.assertEqual(got[self.org.pk]["title"], "新的")
