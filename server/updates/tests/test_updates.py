"""組織近期動態（LK-69）：組織頁 API 給什麼、crawl_updates 怎麼寫入、後台改了不被覆蓋。"""

from datetime import date, timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from npofile_crawler import orgposts
from rest_framework.test import APIClient

from orgs.models import Organization
from updates.management.commands import crawl_updates as cmd
from updates.models import OrgPost, OrgSocial

CHANNEL = "UCkEzOhpBpum5UxKfVFLTJZA"


def org(ubn, name, website="https://npo.example.org/", has_data=True, level=0):
    """has_data、揭露層級由 recompute 算（存檔時會被重設），測試直接改資料庫。"""
    o = Organization.objects.create(ubn=ubn, name=name, website=website)
    Organization.objects.filter(pk=o.pk).update(has_data=has_data, disclosure_level=level)
    o.refresh_from_db()
    return o


def days_ago(n):
    return timezone.localdate() - timedelta(days=n)


def result(posts=(), **social):
    return orgposts.Result(
        social=social, youtube_channel_id=CHANNEL if "youtube" in social else "",
        posts=[orgposts.Post(t, u, d, s, "https://npo.example.org/news") for t, u, d, s in posts],
    )


class OrgDetailApiTest(TestCase):
    def setUp(self):
        self.org = org("11111111", "財團法人測試基金會")
        self.api = APIClient()

    def get(self):
        resp = self.api.get(f"/api/orgs/{self.org.ubn}")
        self.assertEqual(resp.status_code, 200)
        return resp.json()["updates"]

    def test_nothing_is_null(self):
        self.assertIsNone(self.get())
        # 找過但沒有任何帳號、沒有文章：一樣是 null
        OrgSocial.objects.create(organization=self.org, checked_at=timezone.now())
        self.assertIsNone(self.get())

    def test_social_and_recent_posts(self):
        OrgSocial.objects.create(organization=self.org, facebook_url="https://www.facebook.com/npo",
                                 youtube_url="https://www.youtube.com/@npo", youtube_channel_id=CHANNEL,
                                 checked_at=timezone.now())
        OrgPost.objects.create(organization=self.org, title="年終成果發表", url="https://npo.example.org/n/1",
                               published_on=days_ago(3), summary="感謝大家")
        OrgPost.objects.create(organization=self.org, title="去年的活動", url="https://npo.example.org/n/0",
                               published_on=days_ago(366))
        OrgPost.objects.create(organization=self.org, title="申請移除的", url="https://npo.example.org/n/2",
                               published_on=days_ago(1), hidden=True)
        data = self.get()
        self.assertEqual(data["social"], {"facebook": "https://www.facebook.com/npo", "instagram": "",
                                          "youtube": "https://www.youtube.com/@npo", "youtube_channel_id": CHANNEL})
        self.assertEqual([p["title"] for p in data["posts"]], ["年終成果發表"])
        self.assertEqual(data["posts"][0], {"title": "年終成果發表", "url": "https://npo.example.org/n/1",
                                            "published_on": days_ago(3).isoformat(), "summary": "感謝大家"})
        self.assertEqual(data["checked_on"], timezone.localdate().isoformat())

    def test_at_most_five_newest_first(self):
        for i in range(7):
            OrgPost.objects.create(organization=self.org, title=f"第 {i} 則", url=f"https://npo.example.org/n/{i}",
                                   published_on=days_ago(i * 10))
        data = self.get()
        self.assertIsNone(data["social"])
        self.assertEqual([p["title"] for p in data["posts"]], [f"第 {i} 則" for i in range(5)])

    def test_channel_id_hidden_when_youtube_link_cleared(self):
        OrgSocial.objects.create(organization=self.org, instagram_url="https://www.instagram.com/npo/",
                                 youtube_channel_id=CHANNEL)
        self.assertEqual(self.get()["social"]["youtube_channel_id"], "")


class CrawlUpdatesTest(TestCase):
    def setUp(self):
        self.org = org("11111111", "財團法人測試基金會", level=2)

    def run_cmd(self, results, **opts):
        """results：{官網: Result 或 None}；記下依序找了哪些官網。"""
        self.seen = []

        def fake_collect(client, website, today):
            self.seen.append(website)
            return results.get(website)

        out = StringIO()
        with mock.patch.object(orgposts, "collect", side_effect=fake_collect):
            call_command("crawl_updates", stdout=out, **opts)
        return out.getvalue()

    def test_saves_social_and_posts(self):
        out = self.run_cmd({self.org.website: result(
            [("年終成果發表", "https://npo.example.org/n/1", days_ago(3), "感謝大家")],
            facebook="https://www.facebook.com/npo", youtube="https://www.youtube.com/@npo")})
        s = OrgSocial.objects.get(organization=self.org)
        self.assertEqual((s.facebook_url, s.instagram_url, s.youtube_url, s.youtube_channel_id),
                         ("https://www.facebook.com/npo", "", "https://www.youtube.com/@npo", CHANNEL))
        self.assertIsNotNone(s.checked_at)
        self.assertEqual(list(OrgPost.objects.values_list("title", "summary")), [("年終成果發表", "感謝大家")])
        self.assertIn("新增文章 1 則", out)

    def test_locked_social_not_overwritten_and_hidden_post_stays_hidden(self):
        OrgSocial.objects.create(organization=self.org, facebook_url="https://www.facebook.com/right", locked=True)
        OrgPost.objects.create(organization=self.org, title="申請移除", url="https://npo.example.org/n/1",
                               published_on=days_ago(3), hidden=True)
        self.run_cmd({self.org.website: result(
            [("申請移除", "https://npo.example.org/n/1", days_ago(3), "")], facebook="https://www.facebook.com/wrong")})
        self.assertEqual(OrgSocial.objects.get().facebook_url, "https://www.facebook.com/right")
        self.assertEqual(list(OrgPost.objects.values_list("hidden", flat=True)), [True])

    def test_hidden_post_does_not_take_a_slot(self):
        OrgPost.objects.create(organization=self.org, title="申請移除", url="https://npo.example.org/n/0",
                               published_on=days_ago(1), hidden=True)
        self.run_cmd({self.org.website: result(
            [(f"第 {i} 則", f"https://npo.example.org/n/{i}", days_ago(i), "") for i in range(8)])})
        visible = OrgPost.objects.filter(hidden=False).order_by("-published_on")
        self.assertEqual([p.title for p in visible], [f"第 {i} 則" for i in range(1, 6)])

    def test_posts_gone_from_site_removed_unreachable_site_keeps_old(self):
        OrgSocial.objects.create(organization=self.org, facebook_url="https://www.facebook.com/npo")
        OrgPost.objects.create(organization=self.org, title="下架了", url="https://npo.example.org/old",
                               published_on=days_ago(5))
        self.run_cmd({})  # 官網打不開
        self.assertEqual(OrgSocial.objects.get().facebook_url, "https://www.facebook.com/npo")
        self.assertEqual(OrgPost.objects.count(), 1)
        self.run_cmd({self.org.website: result([("新的", "https://npo.example.org/new", days_ago(1), "")])})
        self.assertEqual(list(OrgPost.objects.values_list("title", flat=True)), ["新的"])
        self.assertEqual(OrgSocial.objects.get().facebook_url, "")  # 官網上已經沒有臉書連結

    def test_targets_order_and_skips(self):
        newer = org("22222222", "乙", website="https://b.example.org/", level=5)
        never = org("33333333", "丙", website="https://c.example.org/", level=0)
        org("44444444", "沒資料", website="https://d.example.org/", has_data=False)
        org("55555555", "沒官網", website="")
        org("66666666", "官網是臉書", website="https://www.facebook.com/x")
        OrgSocial.objects.create(organization=self.org, checked_at=timezone.now() - timedelta(days=14))
        OrgSocial.objects.create(organization=newer, checked_at=timezone.now() - timedelta(days=7))
        self.run_cmd({}, dry_run=True)
        self.assertEqual(self.seen, [never.website, self.org.website, newer.website])
        self.run_cmd({}, limit=1)
        self.assertEqual(self.seen, [never.website])
        self.run_cmd({}, limit=1)
        self.assertEqual(self.seen, [self.org.website])  # 剛找過的排到後面

    def test_old_posts_pruned_and_dry_run_writes_nothing(self):
        OrgPost.objects.create(organization=self.org, title="很久以前", url="https://npo.example.org/x",
                               published_on=days_ago(400), hidden=True)
        out = self.run_cmd({self.org.website: result([("新的", "https://npo.example.org/new", days_ago(1), "")])},
                           dry_run=True)
        self.assertIn("試跑", out)
        self.assertEqual(OrgPost.objects.count(), 1)
        self.assertFalse(OrgSocial.objects.exists())
        self.run_cmd({})
        self.assertFalse(OrgPost.objects.filter(url="https://npo.example.org/x").exists())

    def test_one_org_failing_to_save_does_not_stop_the_run(self):
        other = org("22222222", "乙", website="https://b.example.org/")
        good = result([("年終成果發表", "https://b.example.org/n/1", days_ago(1), "")])
        real_save = cmd.save

        def flaky(o, website, res):
            if o.ubn == self.org.ubn:
                raise ValueError("PostgreSQL text fields cannot contain NUL (0x00) bytes")
            return real_save(o, website, res)

        with mock.patch.object(cmd, "save", side_effect=flaky):
            out = self.run_cmd({self.org.website: good, other.website: good})
        self.assertIn("存不進去 1 個", out)
        self.assertEqual(list(OrgPost.objects.values_list("organization__ubn", flat=True)), [other.ubn])

    def test_single_ubn(self):
        other = org("22222222", "乙", website="https://b.example.org/", has_data=False)
        self.run_cmd({}, ubn=other.ubn)
        self.assertEqual(self.seen, [other.website])


class AdminTest(TestCase):
    def test_editing_social_locks_it(self):
        o = org("11111111", "財團法人測試基金會")
        s = OrgSocial.objects.create(organization=o, facebook_url="https://www.facebook.com/wrong")
        admin = get_user_model().objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(admin)
        resp = self.client.post(f"/admin/updates/orgsocial/{s.pk}/change/", {
            "organization": o.pk, "facebook_url": "https://www.facebook.com/right", "instagram_url": "",
            "youtube_url": "", "youtube_channel_id": "",
        })
        self.assertEqual(resp.status_code, 302)
        s.refresh_from_db()
        self.assertEqual(s.facebook_url, "https://www.facebook.com/right")
        self.assertTrue(s.locked)

    def test_posts_cannot_be_added_by_hand(self):
        admin = get_user_model().objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(admin)
        self.assertEqual(self.client.get("/admin/updates/orgpost/add/").status_code, 403)
