"""主題落地頁 API（LK-165）：只出內容夠厚的領域×縣市與年度排行。"""

from django.test import TestCase
from rest_framework.test import APIClient

from orgs import period
from orgs.models import AnnualFundraising, OrgCategory, Organization
from orgs.topics_api import RANKING_MIN_ORGS, TOPIC_MIN_ORGS


def make_orgs(prefix: str, n: int, city: str, code: str | None, level: int) -> list[Organization]:
    out = []
    for i in range(n):
        o = Organization.objects.create(ubn=f"{prefix}{i:06d}", name=f"{city}{code}{i}協會", city=city)
        Organization.objects.filter(pk=o.pk).update(disclosure_level=level)
        if code:
            OrgCategory.objects.create(organization=o, code=code, source="official")
        out.append(o)
    return out


class TopicListTests(TestCase):
    def test_only_thick_field_city_pairs(self):
        make_orgs("10", TOPIC_MIN_ORGS, "臺北市", "welfare", 2)  # 剛好到門檻 → 出頁
        make_orgs("11", TOPIC_MIN_ORGS - 1, "新北市", "welfare", 3)  # 差一個 → 不出
        make_orgs("12", TOPIC_MIN_ORGS, "臺中市", "welfare", 1)  # 層級不到 → 不出
        make_orgs("13", TOPIC_MIN_ORGS, "臺北市", "other", 2)  # 非公益類 → 不出
        res = APIClient().get("/api/topics")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res.json()["topics"], [{"field": "welfare", "field_label": "社會福利", "city": "臺北市", "org_count": TOPIC_MIN_ORGS}]
        )


class YearRankingTests(TestCase):
    def setUp(self):
        self.year = period.since_roc_year() + 1
        orgs = make_orgs("20", RANKING_MIN_ORGS, "臺北市", None, 1)
        for i, o in enumerate(orgs):
            AnnualFundraising.objects.create(organization=o, year=self.year, raised=(i + 1) * 1000, source_name="mohw")
        # 同一組織同年兩個來源加總
        AnnualFundraising.objects.create(organization=orgs[0], year=self.year, raised=100000, source_name="other")
        # 只有幾個組織的年度不出
        AnnualFundraising.objects.create(organization=orgs[0], year=self.year + 1, raised=5, source_name="mohw")

    def test_years_need_enough_orgs(self):
        years = APIClient().get("/api/topics").json()["ranking_years"]
        self.assertEqual(years, [{"year": self.year, "org_count": RANKING_MIN_ORGS}])
        self.assertEqual(APIClient().get(f"/api/rankings/{self.year + 1}").status_code, 404)

    def test_ranking_sums_sources_and_sorts(self):
        data = APIClient().get(f"/api/rankings/{self.year}").json()
        self.assertEqual(data["top"][0]["ubn"], "20000000")
        self.assertEqual(data["top"][0]["raised"], 101000)
        self.assertEqual(data["top"][1]["raised"], RANKING_MIN_ORGS * 1000)
        self.assertEqual(data["org_count"], RANKING_MIN_ORGS)
        self.assertEqual(data["years"], [self.year])
