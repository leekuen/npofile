"""新聞提到的捐贈（LK-116）：Claude 的讀法用假的 reader 注入（fixture），不連網、不叫 claude。"""

from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from npofile_crawler import news as feeds
from npofile_crawler import news_gifts as ng

from news import gifts
from news.models import NewsArticle, NewsGift, NewsGiftPending
from orgs.models import Donation, Donor, Organization

TITLE = "國泰人壽捐贈100萬元 助家扶弱勢兒童"
SUMMARY = "（中央社記者台北30日電）國泰人壽今天捐贈新台幣100萬元給台灣兒童暨家庭扶助基金會，並捐贈救護車1輛給創世社會福利基金會。"


def org(ubn, name, has_data=True):
    o = Organization.objects.create(ubn=ubn, name=name)
    Organization.objects.filter(pk=o.pk).update(has_data=has_data)
    return o


def pending(title=TITLE, summary=SUMMARY, url="https://n/1"):
    return NewsGiftPending.objects.create(url=url, title=title, summary=summary, media=feeds.CNA,
                                          published_at=timezone.now() - timedelta(hours=3))


def item(donor="國泰人壽", recipient="台灣兒童暨家庭扶助基金會", amount_text="新台幣100萬元", goods="", donor_type=ng.LEGAL):
    return {"donor": donor, "donor_type": donor_type, "recipient": recipient, "amount_text": amount_text,
            "goods": goods, "date": ""}


class FakeReader:
    """fixture：依標題回固定的 Claude 回覆；None＝讀失敗。"""

    def __init__(self, replies):
        self.replies = replies
        self.calls = []

    def __call__(self, title, summary, published):
        self.calls.append((title, summary, published))
        return self.replies.get(title)


class ProcessTest(TestCase):
    def setUp(self):
        self.ccf = org("11111111", "財團法人台灣兒童暨家庭扶助基金會")
        self.genesis = org("22222222", "財團法人創世社會福利基金會")
        self.cathay = Donor.objects.create(name="國泰人壽", kind=Donor.Kind.COMPANY)

    def test_saves_fact_link_and_media_only(self):
        pending()
        reader = FakeReader({TITLE: {"gifts": [item(), item(recipient="創世社會福利基金會", amount_text="", goods="救護車1輛")]}})
        stats = gifts.process(reader)
        self.assertEqual((stats["read"], stats["gifts"], stats["saved"]), (1, 2, 2))
        g = NewsGift.objects.get(organization=self.ccf)
        self.assertEqual((g.donor_id, g.donor_org_id, g.amount, g.amount_text, g.media, g.url),
                         (self.cathay.id, None, 1_000_000, "新台幣100萬元", feeds.CNA, "https://n/1"))
        self.assertEqual(NewsGift.objects.get(organization=self.genesis).goods, "救護車1輛")
        # 前言讀完就刪；NewsGift 沒有存標題或內文的欄位
        self.assertFalse(NewsGiftPending.objects.exists())
        self.assertFalse({"title", "summary", "content"} & {f.name for f in NewsGift._meta.get_fields()})

    def test_individual_donor_creates_nothing(self):
        title = "王大明捐100萬元給家扶"
        pending(title=title, summary="善心人士王大明今天捐贈新台幣100萬元給台灣兒童暨家庭扶助基金會。")
        Donor.objects.create(name="王大明", kind=Donor.Kind.INDIVIDUAL)
        # Claude 標成個人 → check 丟掉；就算標錯成法人，個人捐款人也不在企業名冊裡 → 對不到也丟掉
        for donor_type in (ng.INDIVIDUAL, ng.LEGAL):
            NewsGiftPending.objects.all().delete()
            pending(title=title, summary="善心人士王大明今天捐贈新台幣100萬元給台灣兒童暨家庭扶助基金會。")
            stats = gifts.process(FakeReader({title: {"gifts": [item(donor="王大明", donor_type=donor_type)]}}))
            self.assertEqual(stats["gifts"], 0)
        self.assertFalse(NewsGift.objects.exists())

    def test_both_sides_must_be_in_roster(self):
        pending(summary=SUMMARY + "另有大同公司捐贈新台幣50萬元給台灣沒名冊協會。")
        reader = FakeReader({TITLE: {"gifts": [
            item(recipient="家扶"),  # 逐字有，但不是站上組織的名稱
            item(donor="大同公司", recipient="創世社會福利基金會", amount_text="新台幣50萬元"),  # 捐款方對不到
        ]}})
        stats = gifts.process(reader)
        self.assertEqual((stats[gifts.DROP_RECIPIENT_ROSTER], stats[gifts.DROP_DONOR_ROSTER], stats["gifts"]), (1, 1, 0))

    def test_donor_can_be_an_org_on_site(self):
        foundation = org("33333333", "財團法人國泰慈善基金會")
        title = "國泰慈善基金會捐50萬元"
        pending(title=title, summary="國泰慈善基金會捐贈新台幣50萬元給創世社會福利基金會。")
        gifts.process(FakeReader({title: {"gifts": [item(donor="國泰慈善基金會", recipient="創世社會福利基金會",
                                                          amount_text="新台幣50萬元")]}}))
        g = NewsGift.objects.get()
        self.assertEqual((g.donor_id, g.donor_org_id, g.organization_id), (None, foundation.id, self.genesis.id))

    def test_failed_read_retries_then_gives_up(self):
        pending()
        for _ in range(NewsGiftPending.MAX_ATTEMPTS - 1):
            self.assertEqual(gifts.process(FakeReader({}))["failed"], 1)
            self.assertTrue(NewsGiftPending.objects.exists())
        gifts.process(FakeReader({}))
        self.assertFalse(NewsGiftPending.objects.exists())

    def test_dry_run_writes_nothing(self):
        pending()
        stats = gifts.process(FakeReader({TITLE: {"gifts": [item()]}}), dry_run=True)
        self.assertEqual(stats["gifts"], 1)
        self.assertFalse(NewsGift.objects.exists())
        self.assertTrue(NewsGiftPending.objects.exists())

    def test_hidden_gift_stays_hidden_when_read_again(self):
        pending()
        gifts.process(FakeReader({TITLE: {"gifts": [item()]}}))
        NewsGift.objects.update(hidden=True)
        pending()
        gifts.process(FakeReader({TITLE: {"gifts": [item()]}}))
        self.assertEqual(NewsGift.objects.count(), 1)
        self.assertEqual(gifts.for_org(self.ccf), [])

    def test_api_org_and_donor_pages(self):
        pending()
        gifts.process(FakeReader({TITLE: {"gifts": [item()]}}))
        # 企業頁只開給有捐款紀錄的捐款人：還沒有時組織頁不給連結代號
        self.assertIsNone(gifts.for_org(self.ccf)[0]["donor_id"])
        other = org("44444444", "財團法人另一個測試基金會")
        Donation.objects.create(organization=other, donor=self.cathay, donor_name="國泰人壽", amount=100,
                                donated_on=timezone.localdate())
        org_page = self.client.get(f"/api/orgs/{self.ccf.ubn}").json()["news_gifts"]
        self.assertEqual(len(org_page), 1)
        self.assertEqual({k: org_page[0][k] for k in ("donor_name", "donor_id", "amount", "media", "url", "ai")},
                         {"donor_name": "國泰人壽", "donor_id": self.cathay.id, "amount": 1_000_000, "media": feeds.CNA,
                          "url": "https://n/1", "ai": True})
        donor_page = self.client.get(f"/api/donors/{self.cathay.id}").json()["news_gifts"]
        self.assertEqual([(g["recipient_ubn"], g["media"], g["url"]) for g in donor_page],
                         [(self.ccf.ubn, feeds.CNA, "https://n/1")])
        # 不併進捐款金額：組織的捐款明細與企業頁的捐款總額不變
        self.assertFalse(self.ccf.donations.exists())
        self.assertEqual(self.client.get(f"/api/donors/{self.cathay.id}").json()["total"], 100)
        Donor.objects.filter(pk=self.cathay.pk).update(hidden=True)
        self.assertEqual(self.client.get(f"/api/orgs/{self.ccf.ubn}").json()["news_gifts"], [])


class EnqueueTest(TestCase):
    def setUp(self):
        org("11111111", "財團法人臺灣世界展望會")

    def run_fetch(self, entries):
        out = StringIO()
        with mock.patch.object(feeds, "fetch_entries", return_value=(entries, [])):
            call_command("fetch_news", stdout=out)
        return out.getvalue()

    def test_fetch_news_queues_keyword_hits_only(self):
        now = timezone.now() - timedelta(hours=1)
        out = self.run_fetch([
            feeds.Entry("台灣世界展望會冬季募集", "https://n/1", feeds.CNA, now, "企業捐贈毛毯2000條給台灣世界展望會"),
            feeds.Entry("台灣世界展望會呼籲捐血", "https://n/2", feeds.CNA, now, ""),
            feeds.Entry("無關新聞捐贈", "https://n/3", feeds.CNA, now, ""),  # 沒比到組織
        ])
        self.assertEqual(list(NewsGiftPending.objects.values_list("url", flat=True)), ["https://n/1"])
        self.assertEqual(NewsArticle.objects.count(), 2)  # 近期新聞照舊
        self.assertIn("待整理捐贈 1 則", out)


    def test_queues_orgs_without_data_and_politicians_with_role(self):
        """LK-232：沒資料的組織、名冊上帶身分字的政治人物也排隊；沒身分字的同名者、沒捐贈字的不排。"""
        from politicians.models import Politician

        org("22222222", "社團法人台灣沒資料關懷協會", has_data=False)
        Politician.objects.create(name="王小明", role=Politician.Role.COUNCILOR, area="臺中市第1選舉區", term="115",
                                  party="某黨", source_url="https://x", last_seen=timezone.now())
        now = timezone.now() - timedelta(hours=1)
        out = self.run_fetch([
            feeds.Entry("企業捐贈物資", "https://n/1", feeds.LTN, now, "某公司捐贈台灣沒資料關懷協會白米"),
            feeds.Entry("議員王小明捐出薪水", "https://n/2", feeds.LTN, now, "臺中市議員王小明捐款給弱勢團體"),
            feeds.Entry("王小明捐出薪水", "https://n/3", feeds.LTN, now, "居民王小明捐款"),  # 沒身分字
            feeds.Entry("議員王小明質詢", "https://n/4", feeds.LTN, now, "臺中市議員王小明質詢市府"),  # 沒捐贈字
        ])
        self.assertEqual(sorted(NewsGiftPending.objects.values_list("url", flat=True)), ["https://n/1", "https://n/2"])
        self.assertEqual(NewsArticle.objects.count(), 0)  # 沒資料的組織照舊不列近期新聞
        self.assertIn("待整理捐贈 2 則（提到組織 1、政治人物 1）", out)


class CommandTest(TestCase):
    def test_without_claude_only_reports(self):
        org("11111111", "財團法人臺灣世界展望會")
        NewsArticle.objects.create(organization=Organization.objects.get(), title="企業捐贈台灣世界展望會物資",
                                   media=feeds.LTN, published_at=timezone.now(), url="https://n/1", matched_name="x")
        NewsArticle.objects.create(organization=Organization.objects.get(), title="台灣世界展望會辦活動",
                                   media=feeds.LTN, published_at=timezone.now(), url="https://n/2", matched_name="x")
        out = StringIO()
        with override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN=""):
            call_command("extract_news_gifts", "--from-articles", stdout=out)
        self.assertIn("已收新聞 2 則（不同網址），標題有捐贈關鍵字 1 則", out.getvalue())
        self.assertIn("這次不讀", out.getvalue())
        self.assertEqual(NewsGiftPending.objects.count(), 1)

    def test_with_reader(self):
        o = org("11111111", "財團法人臺灣世界展望會")
        Donor.objects.create(name="中華電信", kind=Donor.Kind.COMPANY)
        NewsGiftPending.objects.create(url="https://n/1", title="中華電信捐贈台灣世界展望會300萬元", summary="",
                                       media=feeds.LTN, published_at=timezone.now())
        reader = FakeReader({"中華電信捐贈台灣世界展望會300萬元": {"gifts": [
            item(donor="中華電信", recipient="台灣世界展望會", amount_text="300萬元")]}})
        out = StringIO()
        with mock.patch.object(gifts, "reader_from_settings", return_value=reader):
            call_command("extract_news_gifts", stdout=out)
        self.assertIn("留下 1 筆、新存 1 筆", out.getvalue())
        self.assertEqual(NewsGift.objects.get().organization, o)
