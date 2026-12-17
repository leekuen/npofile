"""年度公益勸募數據報告 API（LK-303）：口徑見 tickets/LK-303〈數字口徑〉。"""

from datetime import date, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from crawling.models import CrawlerSource, CrawlRun
from orgs import period
from orgs.models import AnnualFundraising, Organization, Penalty, Project
from orgs.report_api import MOHW_SOURCE
from orgs.topics_api import RANKING_MIN_ORGS


class YearReportTests(TestCase):
    def setUp(self):
        self.since = period.since_roc_year()
        self.year = self.since + 2  # 年度結束滿一年：出比率
        self.recent = self.since + 3  # 去年：剛結束、未滿一年
        self.current = self.since + period.YEARS - 1  # 今年：申報中
        self.orgs = []
        for i in range(RANKING_MIN_ORGS):
            o = Organization.objects.create(ubn=f"30{i:06d}", name=f"報告測試{i}協會", city="臺北市")
            self.orgs.append(o)
            for y, base in ((self.year - 1, 1000), (self.year, 2000), (self.recent, 1500), (self.current, 500)):
                AnnualFundraising.objects.create(organization=o, year=y, raised=(i + 1) * base, source_name=MOHW_SOURCE)
        today = period.today()
        o = self.orgs[0]
        past, future = today - timedelta(days=10), today + timedelta(days=10)
        # 衛福部 4 案：已到期 3（逾期 1）、未到期 1
        Project.objects.create(organization=o, name="a", start_date=date(self.year + 1911, 3, 1), source_name=MOHW_SOURCE,
                               result_due_on=past, result_late=True)
        Project.objects.create(organization=o, name="b", start_date=date(self.year + 1911, 4, 1), source_name=MOHW_SOURCE,
                               result_due_on=past)
        Project.objects.create(organization=o, name="c", start_date=date(self.year + 1911, 5, 1), source_name=MOHW_SOURCE,
                               result_due_on=past)
        Project.objects.create(organization=o, name="d", start_date=date(self.year + 1911, 6, 1), source_name=MOHW_SOURCE,
                               result_due_on=future, result_late=True)
        # 挖貝、臺北市不算
        Project.objects.create(organization=o, name="e", start_date=date(self.year + 1911, 6, 1), source_name="挖貝 WaBay 群眾集資")
        Project.objects.create(organization=o, name="f", start_date=date(self.year + 1911, 6, 1),
                               source_name="臺北市政府社會局公益勸募許可案件", result_due_on=past, result_late=True)
        # 裁罰：公益勸募 2 件 1 家；勞動 1 件不算；隔年不算
        d = date(self.year + 1911, 7, 1)
        Penalty.objects.create(organization=o, content="x", decided_on=d, category=Penalty.Category.FUNDRAISING)
        Penalty.objects.create(organization=o, content="y", decided_on=d, category=Penalty.Category.FUNDRAISING)
        Penalty.objects.create(organization=self.orgs[1], content="z", decided_on=d, category=Penalty.Category.LABOR)
        Penalty.objects.create(organization=self.orgs[1], content="w", decided_on=date(self.year + 1912, 1, 2),
                               category=Penalty.Category.FUNDRAISING)

    def get(self, year):
        return APIClient().get(f"/api/reports/{year}")

    def test_closed_year_numbers(self):
        r = self.get(self.year).json()
        n = RANKING_MIN_ORGS
        self.assertFalse(r["ongoing"])
        self.assertTrue(r["settled"])
        self.assertEqual(r["total"], 2000 * n * (n + 1) // 2)
        self.assertEqual(r["org_count"], n)
        self.assertEqual(r["prev"], {"year": self.year - 1, "total": 1000 * n * (n + 1) // 2})
        self.assertEqual(r["project_count"], 4)
        self.assertEqual((r["result_due"], r["result_late"]), (3, 1))
        self.assertEqual(r["top_total"], sum((i + 1) * 2000 for i in range(n - 10, n)))
        self.assertEqual(len(r["top"]), 10)
        self.assertEqual((r["penalty_count"], r["penalty_orgs"]), (2, 1))

    def test_ongoing_year_hides_ratios(self):
        r = self.get(self.current).json()
        self.assertTrue(r["ongoing"])
        self.assertFalse(r["settled"])
        self.assertIsNone(r["prev"])
        self.assertIsNone(r["top_total"])
        self.assertIsNone(r["result_due"])
        self.assertIsNone(r["result_late"])

    def test_last_year_not_settled_hides_ratios(self):
        r = self.get(self.recent).json()
        self.assertFalse(r["ongoing"])
        self.assertFalse(r["settled"])
        self.assertIsNone(r["prev"])
        self.assertIsNone(r["top_total"])
        self.assertIsNone(r["result_due"])
        self.assertIsNone(r["result_late"])

    def test_new_year_does_not_settle_previous_current_year(self):
        """跨年那天：原本申報中的年度變成「去年」，仍不出比率（不會拿殘缺資料算增減）。"""
        today = period.today()
        with patch("orgs.period.today", return_value=date(today.year + 1, 1, 2)):
            r = self.get(self.current).json()
        self.assertFalse(r["ongoing"])
        self.assertFalse(r["settled"])
        self.assertIsNone(r["prev"])
        self.assertIsNone(r["top_total"])

    def test_first_year_has_no_prev(self):
        self.assertIsNone(self.get(self.year - 1).json()["prev"])

    def test_out_of_range_404(self):
        self.assertEqual(self.get(self.current + 1).status_code, 404)
        self.assertEqual(self.get(self.since - 1).status_code, 404)

    def test_data_date_is_last_successful_activities_run(self):
        src = CrawlerSource.objects.get_or_create(key="mohw_activities", defaults={"name": "勸募活動"})[0]
        when = timezone.make_aware(timezone.datetime(2026, 3, 4, 20, 0), timezone.get_fixed_timezone(0))
        run = CrawlRun.objects.create(source=src, status=CrawlRun.Status.SUCCESS)
        CrawlRun.objects.filter(pk=run.pk).update(finished_at=when)
        CrawlRun.objects.create(source=src, status=CrawlRun.Status.FAILED, finished_at=when + timedelta(days=5))
        # UTC 3/4 20:00 ＝ 台灣 3/5
        self.assertEqual(self.get(self.year).json()["data_date"], "2026-03-05")
