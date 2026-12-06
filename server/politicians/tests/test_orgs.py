"""跟著政治人物一起捐（LK-235）：政治人物捐過、本站有資料、營運中的組織，各附捐過的政治人物。"""

from django.test import TestCase
from django.utils import timezone

from news.models import NewsGift
from orgs.models import Organization
from politicians import funds
from politicians.models import FundGift, Politician

from .test_funds import DS, gift, org, politician

URL = "/api/politicians/orgs"


class PoliticianOrgsTest(TestCase):
    def setUp(self):
        self.a = org("14545566", "財團法人賑災基金會")
        self.b = org("00969129", "財團法人創世社會福利基金會")
        self.empty = org("11111111", "沒資料協會")
        self.closed = org("22222222", "已註銷基金會")
        Organization.objects.filter(pk__in=[self.a.pk, self.b.pk, self.closed.pk]).update(has_data=True, disclosure_level=1)
        self.thin = org("33333333", "資料不足協會")  # 有資料但揭露層級 0：不列
        Organization.objects.filter(pk=self.thin.pk).update(has_data=True)
        Organization.objects.filter(pk=self.closed.pk).update(status=Organization.Status.CANCELLED)
        Organization.objects.filter(pk=self.b.pk).update(disclosure_level=4)
        self.wang, self.lin, self.chen = politician("王小明"), politician("林大華"), politician("陳一二")
        funds.store(DS, self.gifts(), 1)
        NewsGift.objects.create(organization=self.b, recipient_name=self.b.name, donor_name="林大華", politician=self.lin,
                                published_at=timezone.now(), url="https://example.com/n1", media="某報")

    @staticmethod
    def gifts(*extra):
        return [
            gift("王小明"), gift("王小明", amount=5000), gift("林大華"),  # 賑災：2 位（王小明兩筆只算一位）
            gift("陳一二", "財團法人創世社會福利基金會", "00969129"),  # 創世：政治獻金 1 位＋下面新聞 1 位
            gift("王小明", "沒資料協會", "11111111"), gift("林大華", "已註銷基金會", "22222222"),
            gift("陳一二", "資料不足協會", "33333333"), gift("林大華", "資料不足協會", "33333333"), *extra,
        ]

    def test_ranks_by_distinct_politicians_and_skips_orgs_without_data_or_closed(self):
        rows = self.client.get(URL).json()["results"]
        # 都是 2 位（創世：政治獻金 1 位＋新聞 1 位；賑災：王小明兩筆只算一位）→ 揭露層級高的創世在前
        self.assertEqual([(r["ubn"], len(r["politicians"])) for r in rows], [("00969129", 2), ("14545566", 2)])

    def test_more_politicians_beats_higher_level(self):
        funds.store(DS, self.gifts(gift("陳一二")), 1)  # 賑災變 3 位
        rows = self.client.get(URL).json()["results"]
        self.assertEqual([(r["ubn"], len(r["politicians"])) for r in rows], [("14545566", 3), ("00969129", 2)])

    def test_news_gifts_count_and_hidden_people_drop_out(self):
        Politician.objects.filter(pk=self.lin.pk).update(hidden=True)
        rows = self.client.get(URL).json()["results"]
        self.assertEqual([(r["ubn"], [p["name"] for p in r["politicians"]]) for r in rows],
                         [("00969129", ["陳一二"]), ("14545566", ["王小明"])])
        self.assertEqual(rows[0]["politicians"][0]["party"], "某黨")

    def test_same_name_in_two_elections_counts_once(self):
        # 王小明另有一筆申報建檔的參選人紀錄，其中一筆捐款連到它：賑災仍是 2 位，王小明用名冊上那筆（排序在前）
        stub = Politician.objects.create(name="王小明", role=Politician.Role.MAYOR, area="臺北市", term="107",
                                         party="某黨", source_url="https://data.gov.tw/", from_funds=True,
                                         last_seen=timezone.now())
        one = FundGift.objects.filter(declarant="王小明", organization=self.a).first()
        FundGift.objects.filter(pk=one.pk).update(politician=stub)
        row = next(r for r in self.client.get(URL).json()["results"] if r["ubn"] == "14545566")
        self.assertEqual(sorted(p["name"] for p in row["politicians"]), ["林大華", "王小明"])
        self.assertEqual(next(p for p in row["politicians"] if p["name"] == "王小明")["id"], self.wang.pk)
