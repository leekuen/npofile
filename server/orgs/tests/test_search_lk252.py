"""LK-252：查資料庫零結果、只打關鍵字時，「你可能在找」裡明確的幾筆直接當相近結果列出。"""

from django.core.cache import cache
from django.test import TestCase

from orgs import search_suggest
from orgs.models import OrgAlias, Organization


def make_org(ubn, name, **kw):
    org = Organization.objects.create(ubn=ubn, name=name)
    if kw:
        Organization.objects.filter(pk=org.pk).update(**kw)
    return org


class ApproximateResultTests(TestCase):
    def setUp(self):
        cache.clear()
        self.rescue = make_org("00969916", "財團法人台北市婦女救援社會福利事業基金會")
        self.bird = make_org("99736030", "社團法人高雄市野鳥學會")
        self.books = make_org("40927478", "財團法人孩子的書屋文教基金會")
        self.ccf = make_org("52628812", "財團法人台灣兒童暨家庭扶助基金會", city="臺北市")
        OrgAlias.objects.create(organization=self.ccf, name="家扶", source="curated")
        make_org("19339621", "財團法人中華開發文教基金會")

    def get(self, **params):
        return self.client.get("/api/orgs", params).json()

    def test_core_word_rescued(self):
        data = self.get(q="婦女救援基金會")
        self.assertTrue(data["approximate"])
        self.assertEqual([o["ubn"] for o in data["results"]], ["00969916"])
        self.assertEqual(data["count"], 1)

    def test_city_suffix_and_missing_char(self):
        self.assertEqual([o["ubn"] for o in self.get(q="高雄野鳥學會")["results"]], ["99736030"])
        self.assertEqual([o["ubn"] for o in self.get(q="孩子書屋")["results"]], ["40927478"])

    def test_ubn_one_digit_off(self):
        data = self.get(q="52628816")
        self.assertTrue(data["approximate"])
        self.assertEqual([o["ubn"] for o in data["results"]], ["52628812"])

    def test_exact_match_unchanged(self):
        data = self.get(q="婦女救援")
        self.assertNotIn("approximate", data)
        self.assertEqual(data["count"], 1)

    def test_fragment_only_not_rescued(self):
        # 只靠片段對到、字也沒齊：留在「你可能在找」，不當結果（字序不同但字都在的，LK-274 起會列，見 test_search_lk274）
        make_org("11111118", "外籍漁工人權組織")
        data = self.get(q="國際人權組織")
        self.assertEqual(data["count"], 0)
        self.assertNotIn("approximate", data)
        self.assertEqual([o.ubn for o in search_suggest.suggest("國際人權組織")], ["11111118"])

    def test_filters_or_later_page_not_rescued(self):
        for extra in ({"city": "臺北市"}, {"field": "welfare"}, {"level_min": "1"}, {"penalty": "any"}, {"page": "2"}):
            data = self.client.get("/api/orgs", {"q": "婦女救援基金會", **extra})
            body = data.json() if data.status_code == 200 else {"count": 0}
            self.assertNotIn("approximate", body, extra)

    def test_three_char_typo_not_rescued(self):
        make_org("00741330", "社團法人韌性台灣氣候夥伴聯盟")
        self.assertEqual(search_suggest.confident_ids("伴侶盟"), [])

    def test_four_digit_ubn_not_confident(self):
        self.assertEqual(search_suggest.confident_ids("2862"), [])

    def test_alias_shown_on_approximate_card(self):
        data = self.get(q="台灣兒童家扶基金會")
        self.assertTrue(data["approximate"])
        self.assertEqual(data["results"][0]["ubn"], "52628812")
