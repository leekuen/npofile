"""政治人物名冊與新聞提到的公益捐款（LK-227）：不連網、不叫 claude（reader 用 fixture）。"""

from django.test import TestCase
from django.urls import reverse
from npofile_crawler import news_gifts as ng
from npofile_crawler import politicians as pc

from news import gifts
from news.models import NewsGift
from news.tests.test_gifts import FakeReader, item, org, pending
from orgs.models import Donation
from politicians import services
from politicians.models import Politician

TITLE = "議員捐款家扶"
SUMMARY = "臺北市議員王小明今天捐贈新台幣10萬元給台灣兒童暨家庭扶助基金會。"


def person(name="王小明", role=pc.COUNCILOR, area="臺北市", term="115"):
    return pc.Person(name, role, area, "某黨", term, pc.CEC_PAGE)


class StoreTest(TestCase):
    def test_create_update_and_left(self):
        stats = services.store([person(), person("李大華", pc.LEGISLATOR, "臺南市第6選舉區", "11")])
        self.assertEqual((stats["created"], stats["councilor"], stats["legislator"]), (2, 1, 1))
        stats = services.store([person()])  # 李大華這次沒抓到 → 不在名冊上（不刪）
        self.assertEqual((stats["updated"], stats["left"]), (1, 1))
        self.assertEqual(Politician.objects.count(), 2)
        self.assertFalse(Politician.objects.get(name="李大華").in_office)
        self.assertEqual(set(services.roster()), {"王小明"})

    def test_empty_fetch_changes_nothing(self):
        services.store([person()])
        stats = services.store([])
        self.assertEqual(stats["skipped_empty"], 1)
        self.assertTrue(Politician.objects.get().in_office)

    def test_title(self):
        services.store([person(), person("張三", pc.MAYOR, "新竹縣"), person("李四", pc.LEGISLATOR, "全國不分區", "11")])
        titles = {p.name: p.title for p in Politician.objects.all()}
        self.assertEqual(titles, {"王小明": "臺北市議員", "張三": "新竹縣長", "李四": "立委"})


class NewsGiftTest(TestCase):
    def setUp(self):
        self.ccf = org("11111111", "財團法人台灣兒童暨家庭扶助基金會")
        services.store([person()])
        self.pol = Politician.objects.get()

    def run_once(self, title=TITLE, summary=SUMMARY, donor_type=ng.INDIVIDUAL, url="https://n/p1"):
        pending(title=title, summary=summary, url=url)
        return gifts.process(FakeReader({title: {"gifts": [item(donor="王小明", amount_text="新台幣10萬元",
                                                                   donor_type=donor_type)]}}))

    def test_politician_with_role_word_is_saved(self):
        stats = self.run_once()
        self.assertEqual(stats["saved"], 1)
        g = NewsGift.objects.get()
        self.assertEqual((g.politician_id, g.donor_id, g.donor_org_id, g.amount), (self.pol.id, None, None, 100_000))

    def test_without_role_word_is_dropped(self):
        stats = self.run_once(title="善心捐款", summary="王小明今天捐贈新台幣10萬元給台灣兒童暨家庭扶助基金會。")
        self.assertEqual(stats[gifts.DROP_POLITICIAN], 1)
        self.assertFalse(NewsGift.objects.exists())

    def test_same_name_not_distinguishable_is_dropped(self):
        services.store([person(), person(area="高雄市")])
        stats = self.run_once(summary="議員王小明今天捐贈新台幣10萬元給台灣兒童暨家庭扶助基金會。")
        self.assertEqual(stats[gifts.DROP_POLITICIAN], 1)

    def test_not_on_roster_individual_still_dropped(self):
        pending(title="t2", summary="議員陳某某今天捐贈新台幣10萬元給台灣兒童暨家庭扶助基金會。", url="https://n/p2")
        stats = gifts.process(FakeReader({"t2": {"gifts": [item(donor="陳某某", amount_text="新台幣10萬元",
                                                                donor_type=ng.INDIVIDUAL)]}}))
        self.assertEqual(stats[ng.DROP_INDIVIDUAL], 1)
        self.assertFalse(NewsGift.objects.exists())

    def test_org_page_links_politician_and_amount_not_counted(self):
        self.run_once()
        data = self.client.get(f"/api/orgs/{self.ccf.ubn}").json()
        row = data["news_gifts"][0]
        self.assertEqual(row["politician"]["id"], self.pol.id)
        self.assertEqual(row["politician"]["title"], "臺北市議員")
        self.assertFalse(Donation.objects.exists())


class ApiTest(TestCase):
    def setUp(self):
        self.ccf = org("11111111", "財團法人台灣兒童暨家庭扶助基金會")
        services.store([person(), person("李大華", pc.LEGISLATOR, "臺南市第6選舉區", "11")])
        self.pol = Politician.objects.get(name="王小明")
        self.other = Politician.objects.get(name="李大華")
        pending(title=TITLE, summary=SUMMARY, url="https://n/p1")
        gifts.process(FakeReader({TITLE: {"gifts": [item(donor="王小明", amount_text="新台幣10萬元",
                                                          donor_type=ng.INDIVIDUAL)]}}))

    def test_detail_and_list_only_with_records(self):
        r = self.client.get(reverse("politician-detail", args=[self.pol.id]))
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual((body["title"], body["news_gifts"][0]["recipient_ubn"]), ("臺北市議員", "11111111"))
        self.assertTrue(body["news_gifts"][0]["ai"])
        self.assertNotIn("birth", str(body))
        self.assertEqual(self.client.get(reverse("politician-detail", args=[self.other.id])).status_code, 404)
        ids = [x["id"] for x in self.client.get(reverse("politician-list")).json()["results"]]
        self.assertEqual(ids, [self.pol.id])
        sitemap = self.client.get(reverse("sitemap-politicians")).json()["results"]
        self.assertEqual(sitemap, [{"id": self.pol.id}])

    def test_list_filters_by_name(self):
        # LK-229：?q= 名字包含、?name= 完整姓名相符（組織搜尋結果頁用）
        url = reverse("politician-list")
        self.assertEqual([x["id"] for x in self.client.get(url, {"q": "小明"}).json()["results"]], [self.pol.id])
        self.assertEqual([x["id"] for x in self.client.get(url, {"name": "王小明"}).json()["results"]], [self.pol.id])
        self.assertEqual(self.client.get(url, {"name": "王"}).json()["results"], [])
        self.assertEqual(self.client.get(url, {"q": "李大華"}).json()["results"], [])  # 沒有紀錄的不列
        row = self.client.get(url).json()["results"][0]
        self.assertEqual((row["news_count"], row["fund_count"]), (1, 0))
        self.assertNotIn("amount", row)

    def test_list_order_roster_before_stubs(self):
        stub = Politician.objects.create(name="陳參選", role=Politician.Role.LEGISLATOR, area="新北市", term="113",
                                         from_funds=True, in_office=False, last_seen=self.pol.last_seen)
        pending(title="t3", summary="x", url="https://n/p3")
        NewsGift.objects.create(organization=self.ccf, recipient_name="家扶", donor_name="陳參選", politician=stub,
                                amount=1, amount_text="1元", published_at=self.pol.last_seen, url="https://n/p3", media="m")
        ids = [x["id"] for x in self.client.get(reverse("politician-list")).json()["results"]]
        self.assertEqual(ids, [self.pol.id, stub.id])

    def test_hidden_politician_disappears_everywhere(self):
        Politician.objects.filter(pk=self.pol.pk).update(hidden=True)
        self.assertEqual(self.client.get(reverse("politician-detail", args=[self.pol.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse("politician-list")).json()["results"], [])
        self.assertEqual(self.client.get(f"/api/orgs/{self.ccf.ubn}").json()["news_gifts"], [])

    def test_hidden_gift_disappears(self):
        NewsGift.objects.update(hidden=True)
        self.assertEqual(self.client.get(reverse("politician-detail", args=[self.pol.id])).status_code, 404)
