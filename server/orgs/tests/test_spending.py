"""經費怎麼花（LK-53）：三類分類、財報優先、每 100 元的算法。"""

from django.test import TestCase
from rest_framework.test import APIClient

from orgs import period, spending
from orgs.models import FinancialYear, Organization, Project

M = FinancialYear.Method


def make_org(ubn="12345678"):
    return Organization.objects.create(ubn=ubn, name=f"測試基金會{ubn}")


def year(offset=0):
    return period.since_roc_year() + 4 - offset


def activity(org, ext, y, total, service, necessary):
    return Project.objects.create(
        organization=org, external_id=ext, name=f"{y}年勸募{ext}", source_name="衛生福利部公益勸募管理系統",
        source_url=f"https://sasw.mohw.gov.tw/app39/fundactivity/fundactivityDetails/{ext}",
        start_date=None, expense_total=total, expense_service=service, expense_necessary=necessary,
    )


class Per100Tests(TestCase):
    def test_sums_to_100(self):
        s = spending.YearSpending(year=113, source="financial", source_label="財報", total=3,
                                  amounts={"service": 1, "admin": 1, "fundraising": 1, "other": 0})
        self.assertEqual(sum(s.per100().values()), 100)

    def test_line(self):
        s = spending.YearSpending(year=112, source="financial", source_label="財報", total=1000,
                                  amounts={"service": 780, "admin": 150, "fundraising": 70, "other": 0})
        self.assertEqual(s.line(), "每 100 元：服務 78／行政 15／募款 7（112 年財報）")


class ClassificationTests(TestCase):
    def setUp(self):
        self.org = make_org()

    def test_official_settlement_has_no_fundraising_line(self):
        """衛福部決算表只分業務、行政管理，剩下的（附屬作業組織、銷售成本…）算其他；募款標未分列。"""
        FinancialYear.objects.create(organization=self.org, year=year(), method=M.OFFICIAL,
                                     total_expenses=1000, program_expenses=600, admin_expenses=100)
        [s] = spending.by_year(self.org)
        d = s.as_dict()
        self.assertEqual(d["source_label"], "決算")
        self.assertEqual({p["key"]: p["per100"] for p in d["parts"]}, {"service": 60, "admin": 10, "other": 30})
        self.assertEqual(d["unlisted"], ["募款成本"])
        self.assertFalse(d["machine_read"])

    def test_fundraising_activities_sum_per_year(self):
        y = year(1)
        activity(self.org, "1", y, 1000, 950, 50)
        activity(self.org, "2", y, 1000, 1000, 0)
        [s] = spending.by_year(self.org)
        self.assertEqual((s.year, s.total, s.project_count), (y, 2000, 2))
        self.assertEqual(s.per100(), {"service": 98, "fundraising": 2})
        self.assertEqual(s.as_dict()["unlisted"], ["行政管理"])
        self.assertEqual(s.line(), f"勸募所得每 100 元：服務 98／募款 2（{y} 年勸募活動）")

    def test_financial_report_wins_same_year(self):
        y = year()
        activity(self.org, "1", y, 1000, 950, 50)
        FinancialYear.objects.create(organization=self.org, year=y, method=M.AI, total_expenses=100,
                                     program_expenses=80, admin_expenses=15, fundraising_expenses=5)
        [s] = spending.by_year(self.org)
        self.assertEqual(s.source, "financial")
        self.assertTrue(s.machine_read)

    def test_each_year_its_own_source(self):
        activity(self.org, "1", year(1), 1000, 950, 50)
        FinancialYear.objects.create(organization=self.org, year=year(), method=M.OFFICIAL,
                                     total_expenses=100, program_expenses=90, admin_expenses=10)
        self.assertEqual([(s.year, s.source) for s in spending.by_year(self.org)],
                         [(year(), "financial"), (year(1), "fundraising")])

    def test_missing_numbers_hide_the_year(self):
        FinancialYear.objects.create(organization=self.org, year=year(), total_expenses=None, program_expenses=5)
        FinancialYear.objects.create(organization=self.org, year=year(1), total_expenses=100, program_expenses=None)
        FinancialYear.objects.create(organization=self.org, year=year(2), total_expenses=0, program_expenses=0)
        # 分類加起來比總支出多：數字對不起來
        FinancialYear.objects.create(organization=self.org, year=year(3), total_expenses=100, program_expenses=90,
                                     admin_expenses=20)
        activity(self.org, "1", year(4), 0, 0, 0)
        self.assertEqual(spending.by_year(self.org), [])
        self.assertIsNone(spending.card_line(self.org))

    def test_older_than_window_not_shown(self):
        FinancialYear.objects.create(organization=self.org, year=period.since_roc_year() - 1,
                                     total_expenses=100, program_expenses=90, admin_expenses=10)
        self.assertEqual(spending.by_year(self.org), [])

    def test_card_line_uses_latest_year(self):
        FinancialYear.objects.create(organization=self.org, year=year(1), method=M.OFFICIAL,
                                     total_expenses=100, program_expenses=90, admin_expenses=10)
        FinancialYear.objects.create(organization=self.org, year=year(), method=M.OFFICIAL,
                                     total_expenses=100, program_expenses=80, admin_expenses=20)
        self.assertEqual(spending.card_line(self.org), f"每 100 元：服務 80／行政 20（{year()} 年決算）")


class ApiTests(TestCase):
    def test_org_detail_has_spending(self):
        org = make_org()
        FinancialYear.objects.create(organization=org, year=year(), method=M.OFFICIAL, total_expenses=200,
                                     program_expenses=150, admin_expenses=50, document_url="https://example.org/a.pdf")
        data = APIClient().get(f"/api/orgs/{org.ubn}").json()
        [s] = data["spending"]
        self.assertEqual(s["year"], year())
        self.assertEqual(s["document_url"], "https://example.org/a.pdf")
        self.assertEqual([p["per100"] for p in s["parts"]], [75, 25])


class NatureTests(TestCase):
    """LK-215：沒有用途分類時照報告科目性質畫（司改會 20081965 114 年度收支營運決算表）。"""

    def setUp(self):
        self.org = make_org()

    def fy(self, **kw):
        values = dict(organization=self.org, year=year(), total_expenses=32_122_819, method=M.MANUAL)
        values.update(kw)
        return FinancialYear.objects.create(**values)

    def test_nature_breakdown_when_no_purpose_split(self):
        self.fy(personnel_expenses=18_417_877, office_expenses=5_666_370, activity_expenses=5_530_826)
        [s] = spending.by_year(self.org)
        d = s.as_dict()
        self.assertEqual(d["basis"], "nature")
        self.assertEqual([p["key"] for p in d["parts"]], ["personnel", "office", "activity", "other"])
        self.assertEqual(d["parts"][3]["amount"], 32_122_819 - 18_417_877 - 5_666_370 - 5_530_826)
        self.assertEqual(sum(p["per100"] for p in d["parts"]), 100)
        self.assertEqual(d["unlisted"], [])
        self.assertTrue(s.line().startswith("每 100 元（照報告科目）：人事 57／辦公行政 18／活動與業務 17／其他 8"))

    def test_purpose_split_wins_over_nature(self):
        self.fy(program_expenses=20_000_000, admin_expenses=10_000_000, personnel_expenses=18_417_877,
                office_expenses=5_666_370)
        [s] = spending.by_year(self.org)
        self.assertEqual(s.basis, "purpose")

    def test_needs_two_nature_lines_and_not_over_total(self):
        self.fy(personnel_expenses=18_417_877)
        self.assertEqual(spending.by_year(self.org), [])
        FinancialYear.objects.all().delete()
        self.fy(personnel_expenses=30_000_000, office_expenses=5_000_000)  # 加起來比總支出多：讀錯了
        self.assertEqual(spending.by_year(self.org), [])
