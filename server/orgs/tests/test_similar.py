"""組織頁「同樣做 XX 的組織」（LK-205）：比哪個領域、排序、排除自己與非營運中、沒有就 null、快取。"""

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from orgs import similar
from orgs.models import OrgCategory, Organization


class SimilarOrgTests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = APIClient()
        self.n = 0

    def org(self, name, *codes, city="臺北市", level=0, has_data=False, raised=0, status=Organization.Status.ACTIVE):
        self.n += 1
        o = Organization.objects.create(ubn=f"{self.n:08d}", name=name, city=city, status=status)
        # 揭露層級與有沒有資料是重算出來的欄位（editable=False），直接寫進去
        Organization.objects.filter(pk=o.pk).update(disclosure_level=level, has_data=has_data, public_raised_5y=raised)
        for c in codes:
            OrgCategory.objects.create(organization=o, code=c, source=OrgCategory.Source.INFERRED)
        return o

    def get(self, org):
        r = self.api.get(f"/api/orgs/{org.ubn}/similar")
        self.assertEqual(r.status_code, 200)
        return r.json()["similar"]

    def names(self, data):
        return [o["name"] for o in data["orgs"]]

    def test_order_has_data_then_level_then_city_and_excludes_self(self):
        me = self.org("本會", "welfare", city="臺南市", level=4, has_data=True)
        self.org("沒資料但層級高", "welfare", level=4)
        self.org("有資料銅級", "welfare", level=1, has_data=True, raised=999)
        self.org("有資料金級外縣市", "welfare", level=3, has_data=True)
        self.org("有資料金級同縣市", "welfare", city="臺南市", level=3, has_data=True)
        self.org("有資料鑽石", "welfare", level=4, has_data=True)
        data = self.get(me)
        self.assertEqual(data["code"], "welfare")
        self.assertEqual(data["label"], "社會福利")
        self.assertEqual(
            self.names(data), ["有資料鑽石", "有資料金級同縣市", "有資料金級外縣市", "有資料銅級"]
        )
        self.assertNotIn("本會", self.names(data))
        # 卡片欄位跟搜尋結果同一份
        card = data["orgs"][0]
        for key in ("ubn", "name", "city", "disclosure_level", "tags", "latest_revenue", "penalty_count_5y", "logo_url"):
            self.assertIn(key, card)

    def test_skips_inactive_orgs(self):
        me = self.org("本會", "education")
        self.org("已註銷", "education", has_data=True, level=4, status=Organization.Status.CANCELLED)
        self.org("營運中", "education")
        self.assertEqual(self.names(self.get(me)), ["營運中"])

    def test_null_without_category_or_peers(self):
        lonely = self.org("沒分類")
        self.assertIsNone(self.get(lonely))
        alone = self.org("只有我", "animal")
        self.assertIsNone(self.get(alone))

    def test_sub_category_when_enough_peers_else_falls_back_to_field(self):
        me = self.org("本會", "welfare", "welfare.family")
        for i in range(similar.SUB_MIN):
            self.org(f"家庭{i}", "welfare", "welfare.family")
        self.org("老人", "welfare", "welfare.elderly", has_data=True, level=4)
        data = self.get(me)
        self.assertEqual(data["code"], "welfare.family")
        self.assertNotIn("老人", self.names(data))
        # 小類不夠 SUB_MIN 家 → 退回大類，別的小類的也會出現
        other = self.org("兒少本會", "welfare", "welfare.children")
        self.org("兒少1", "welfare", "welfare.children")
        data = self.get(other)
        self.assertEqual(data["code"], "welfare")
        self.assertIn("老人", self.names(data))

    def test_non_public_field_uses_sub_only(self):
        temple = self.org("某某宮", "other", "other.religion")
        self.org("某某寺", "other", "other.religion")
        self.org("某某公會", "other", "other.trade")
        data = self.get(temple)
        self.assertEqual(data["code"], "other.religion")
        self.assertEqual(self.names(data), ["某某寺"])
        # 非公益類又沒有小類：不出
        bare = self.org("只有大類", "other")
        self.assertIsNone(self.get(bare))

    def test_excluded_category_not_used(self):
        me = self.org("本會", "culture")
        OrgCategory.objects.filter(organization=me).update(excluded=True)
        self.org("別家", "culture")
        self.assertIsNone(self.get(me))

    def test_limit_and_cached_per_field_and_city(self):
        me = self.org("本會", "health")
        for i in range(similar.LIMIT + 3):
            self.org(f"醫療{i}", "health")
        self.assertEqual(len(self.get(me)["orgs"]), similar.LIMIT)
        # 同領域同縣市的另一家：領域名單走快取，不再查一次排序
        sibling = Organization.objects.get(name="醫療0")
        with CaptureQueriesContext(connection) as ctx:
            data = self.get(sibling)
        self.assertEqual(len(data["orgs"]), similar.LIMIT)
        self.assertNotIn("醫療0", self.names(data))
        self.assertFalse(any("ORDER BY" in q["sql"] and "has_data" in q["sql"] for q in ctx.captured_queries))

    def test_unknown_ubn_404(self):
        self.assertEqual(self.api.get("/api/orgs/99999999/similar").status_code, 404)
