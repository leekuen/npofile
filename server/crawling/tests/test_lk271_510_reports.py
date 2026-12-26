"""一起夢想代募款的月報（LK-271）：存成每月一筆、隱藏不被重抓取消、不進公開募款、讀不出的不當 0。"""

from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from crawling import five_ten_targets
from crawling.ingest import ensure_sources, run_source
from crawling.models import CrawlerSource, CrawlRun
from npofile_crawler import five_ten
from npofile_crawler.items import Item
from orgs import agency_reports, period
from orgs.models import AgencyReport, AnnualFundraising, Organization, OrgDocument

UBN = "10965306"


def report(year, month, raised=None, topped_up=None, spent=None, no=None):
    no = no or f"{year}{month:02d}"
    return Item("agency_report", UBN, {"year": year, "month": month, "raised": raised, "topped_up": topped_up, "spent": spent,
                                       "balance": None, "total_balance": None},
                source_url=f"https://510.org.tw/credit-investment/{no}", external_id=no)


class AgencyReportTests(TestCase):
    def setUp(self):
        ensure_sources()
        self.org = Organization.objects.create(ubn=UBN, name="社團法人南投縣三塊厝愛鄉協會")
        self.y = date.today().year - 1

    def run_items(self, *items):
        run = run_source(CrawlerSource.objects.get(key="510_reports"), items=list(items))
        self.assertEqual((run.status, run.failed), (CrawlRun.Status.SUCCESS, 0), run.error)
        return run

    def test_one_row_per_month_and_hidden_survives_recrawl(self):
        self.run_items(report(self.y, 11, 100, 0, 80))
        AgencyReport.objects.update(hidden=True)
        self.run_items(report(self.y, 11, 200, 0, 80))
        row = AgencyReport.objects.get()
        self.assertEqual((row.organization, row.raised, row.hidden, row.source_name), (self.org, 200, True, five_ten.SOURCE_NAME))
        self.assertIsNone(agency_reports.for_org(self.org))

    def test_recent_totals_say_how_many_months_have_data(self):
        months = [(self.y - 1, m) for m in (11, 12)] + [(self.y, m) for m in range(1, 12)]  # 13 份，最舊那份不在最近 12 份
        self.run_items(*[report(y, m, 1000, 500 if m == 3 else None, 700 if y == self.y and m > 9 else None) for y, m in months])
        AgencyReport.objects.filter(year=self.y, month=5).update(raised=None)
        got = agency_reports.for_org(self.org)
        self.assertEqual(len(got["months"]), 13)
        self.assertEqual(got["recent"], {
            "reports": 12, "since": {"year": self.y - 1 - 1911, "month": 12}, "until": {"year": self.y - 1911, "month": 11},
            "raised": {"amount": 11000, "months": 11}, "topped_up": {"amount": 500, "months": 1}, "spent": {"amount": 1400, "months": 2}})
        self.assertIsNone(next(m for m in got["months"] if m["month"] == 5)["raised"])

    def test_hidden_month_is_left_out_of_totals(self):
        self.run_items(report(self.y, 10, 100), report(self.y, 11, 900))
        AgencyReport.objects.filter(month=11).update(hidden=True)
        got = agency_reports.for_org(self.org)
        self.assertEqual((got["recent"]["raised"]["amount"], len(got["months"])), (100, 1))

    def test_reports_before_five_years_are_not_shown(self):
        self.run_items(report(period.since_roc_year() + 1910, 12))
        self.assertIsNone(agency_reports.for_org(self.org))

    def test_api_shows_it_and_public_raised_does_not_change(self):
        AnnualFundraising.objects.create(organization=self.org, year=self.y - 1911, raised=5000)
        self.run_items()
        before = self.client.get(f"/api/orgs/{UBN}").json()
        self.assertIsNone(before["agency_reports"])
        self.run_items(report(self.y, 11, 21500, 64500, 86000))
        after = self.client.get(f"/api/orgs/{UBN}").json()
        self.assertEqual(after["agency_reports"]["months"][0]["topped_up"], 64500)
        self.assertEqual(after["public_raised"], before["public_raised"])
        self.org.refresh_from_db()
        self.assertEqual(self.org.public_raised_5y, before["public_raised"]["total"])

    def test_own_reports_become_work_documents_without_the_block(self):
        own = Organization.objects.create(ubn=five_ten.OWN_UBN, name="社團法人台灣一起夢想公益協會")
        r = five_ten.MonthlyReport(self.y, 11, "支持一起夢想運作", "https://510.org.tw/credit-investment/9")
        self.run_items(five_ten.to_item(r))
        self.run_items(five_ten.to_item(r))
        self.assertEqual(OrgDocument.objects.filter(organization=own, kind="work").count(), 1)
        self.assertIsNone(agency_reports.for_org(own))

    def test_all_site_orgs_are_given_for_name_matching(self):
        self.assertEqual(five_ten_targets.report_options(), {"report_orgs": {UBN: self.org.name}, "unmatched": []})

    def test_admin_can_only_hide(self):
        self.run_items(report(self.y, 11, 100))
        row = AgencyReport.objects.get()
        self.client.force_login(get_user_model().objects.create_superuser("admin271", "a@example.com", "x"))
        with mock.patch("orgs.admin.AgencyReportAdmin.log_change"):
            self.client.post(reverse("admin:orgs_agencyreport_change", args=[row.pk]), {"hidden": "on", "raised": "999"})
        row.refresh_from_db()
        self.assertEqual((row.hidden, row.raised), (True, 100))
        self.assertEqual(self.client.get(reverse("admin:orgs_agencyreport_changelist")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:orgs_agencyreport_add")).status_code, 403)
