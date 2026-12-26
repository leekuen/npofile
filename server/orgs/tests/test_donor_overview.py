"""捐款企業頁的捐款概況（LK-38）：同類排名、持續支持年度、年度趨勢、受捐組織的支持年度與裁罰筆數。"""

from datetime import date, timedelta

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from orgs import period
from orgs.models import Donation, Donor, Organization, Penalty


def roc_now():
    return period.today().year - 1911


# 預設 1 月 1 日：「今年」的捐款不能落在未來（未來日期不畫進年度趨勢），不然每年年初會紅（LK-326）
def on(roc, month=1, day=1):
    return date(roc + 1911, month, day)


class DonorOverviewTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.a = Organization.objects.create(ubn="11111111", name="甲協會")
        self.b = Organization.objects.create(ubn="22222222", name="乙基金會")
        # 跟組織頁頁首同口徑（LK-57）：重大不限年份、一般只算近 5 年
        Penalty.objects.create(organization=self.b, content="本部依法將勸募許可函予以廢止", decided_on=date(2001, 1, 1))
        Penalty.objects.create(organization=self.b, content="未依限公開徵信", decided_on=date.today())
        Penalty.objects.create(organization=self.b, content="未依限公開徵信", decided_on=date(2001, 1, 1))  # 很舊的一般不算
        Penalty.objects.create(organization=self.b, category=Penalty.Category.LABOR,
                               content="加徵滯納金：勞工退休金條例第19條第1項；雇主未按時繳納勞工退休金致加徵滯納金。",
                               decided_on=date.today())  # 輕微不算
        y = roc_now()
        self.big = self.donor("大公司", Donor.Kind.COMPANY)
        self.give(self.big, self.a, 300, on(y - 2))
        self.give(self.big, self.a, 200, on(y - 2, 6))
        self.give(self.big, self.b, 500, on(y))
        self.tie = self.donor("並列公司", Donor.Kind.COMPANY)
        self.give(self.tie, self.a, 1000, on(y - 1))
        self.small = self.donor("小公司", Donor.Kind.COMPANY)
        self.give(self.small, self.a, 10, on(y - 1))
        self.group = self.donor("某扶輪社", Donor.Kind.GROUP)
        self.give(self.group, self.a, 5, on(y - 1))
        hidden = self.donor("隱藏公司", Donor.Kind.COMPANY, hidden=True)
        self.give(hidden, self.a, 99999, on(y - 1))

    def donor(self, name, kind, **kw):
        return Donor.objects.create(name=name, kind=kind, **kw)

    def give(self, donor, org, amount, on_date):
        return Donation.objects.create(organization=org, donor=donor, donor_name=donor.name, amount=amount, donated_on=on_date)

    def detail(self, donor):
        r = self.api.get(f"/api/donors/{donor.pk}")
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_rank_within_same_kind_with_ties_and_hidden_excluded(self):
        big, tie, small = (self.detail(d)["overview"] for d in (self.big, self.tie, self.small))
        self.assertEqual((big["rank"], big["rank_of"]), (1, 3))  # 隱藏的不佔名次、團體不跟企業比
        self.assertEqual(tie["rank"], 1)  # 同額並列
        self.assertEqual(small["rank"], 3)
        g = self.detail(self.group)["overview"]
        self.assertEqual((g["rank"], g["rank_of"]), (1, 1))

    def test_yearly_fills_missing_years_with_zero(self):
        ov = self.detail(self.big)["overview"]
        y = roc_now()
        self.assertEqual([r["year"] for r in ov["yearly"]], list(range(y - 4, y + 1)))
        by_year = {r["year"]: r for r in ov["yearly"]}
        self.assertEqual(by_year[y - 2], {"year": y - 2, "total": 500, "org_count": 1, "count": 2})
        self.assertEqual(by_year[y - 1]["total"], 0)
        self.assertEqual(ov["active_years"], [y - 2, y])
        self.assertEqual(ov["max_donation"], 500)
        self.assertEqual(ov["first_donated_on"], on(y - 2).isoformat())

    def test_future_dates_count_in_total_but_not_in_trend_or_last(self):
        future = period.today() + timedelta(days=400)
        self.give(self.small, self.a, 7, future)
        d = self.detail(self.small)
        self.assertEqual(d["total"], 17)  # 總額照算
        ov = d["overview"]
        self.assertEqual(sum(r["total"] for r in ov["yearly"]), 10)
        self.assertEqual(ov["last_donated_on"], on(roc_now() - 1).isoformat())
        self.assertEqual(ov["active_years"], [roc_now() - 1])

    def test_organizations_have_years_and_penalty_count(self):
        orgs = {o["ubn"]: o for o in self.detail(self.big)["organizations"]}
        y = roc_now()
        self.assertEqual(orgs["11111111"]["years"], [y - 2])
        self.assertEqual(orgs["11111111"]["penalty_count"], 0)
        self.assertEqual(orgs["22222222"]["penalty_count"], 2)  # 很舊的重大＋近期的一般
        self.assertEqual(orgs["11111111"]["penalty_major_count"], 0)
        self.assertEqual(orgs["22222222"]["penalty_major_count"], 1)  # LK-284

    def test_list_has_year_count_and_last_date_without_n_plus_1(self):
        with CaptureQueriesContext(connection) as ctx:
            rows = {r["name"]: r for r in self.api.get("/api/donors").json()["results"]}
        self.assertLessEqual(len(ctx.captured_queries), 3)
        self.assertEqual(rows["大公司"]["active_year_count"], 2)
        self.assertEqual(rows["大公司"]["last_donated_on"], on(roc_now()).isoformat())
        self.assertNotIn("隱藏公司", rows)
        # 總額跟改之前一樣（多一個 annotate 不能讓 join 重複算）
        self.assertEqual(rows["大公司"]["total"], 1000)
        self.assertEqual(rows["大公司"]["donation_count"], 3)


class DonorTaiVariantSearchTests(TestCase):
    """捐款企業搜尋也把「台」「臺」當同一個字（LK-136）：名稱與登記名稱都算。"""

    def setUp(self):
        self.api = APIClient()
        org = Organization.objects.create(ubn="10000001", name="測試基金會")
        recent = period.today() - timedelta(days=30)
        for name, registered in [("台積電", "台灣積體電路製造股份有限公司"), ("臺灣電力股份有限公司", "")]:
            donor = Donor.objects.create(name=name, registered_name=registered, kind=Donor.Kind.COMPANY)
            Donation.objects.create(organization=org, donor=donor, donor_name=name, amount=1_000_000, donated_on=recent)

    def names(self, q):
        return sorted(d["name"] for d in self.api.get("/api/donors", {"q": q}).json()["results"])

    def test_name_either_form(self):
        self.assertEqual(self.names("台灣電力"), ["臺灣電力股份有限公司"])

    def test_registered_name_either_form(self):
        self.assertEqual(self.names("臺灣積體"), ["台積電"])
        self.assertEqual(self.names("台灣積體電路"), ["台積電"])
