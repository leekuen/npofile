"""LK-287 一起夢想每月工作報告：入庫帶系列與月份、可重跑不重複、一般報告不清掉系列、揭露層級出處取最新月份、組織頁 API 帶出系列。"""

from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from npofile_crawler import five_ten

from crawling.ingest import _apply_document
from orgs import scoring
from orgs.models import OrgDocument, Organization

UBN = five_ten.OWN_UBN


def report(year: int, month: int, series="支持一起夢想運作", n=0) -> five_ten.MonthlyReport:
    return five_ten.MonthlyReport(year, month, series, f"https://510.org.tw/credit-investment/{n or year * 100 + month}")


class FakeClient:
    def close(self):
        pass


class ImportCommandTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn=UBN, name="社團法人台灣一起夢想公益協會")
        self.reports = [report(2026, m) for m in (10, 9, 2, 1)] + [report(2026, 10, "支持全台微型社福", 1)]

    def run_import(self):
        with mock.patch("crawling.management.commands.import_510_own_reports.PoliteClient", return_value=FakeClient()), \
             mock.patch.object(five_ten, "fetch_own_reports", return_value=iter(self.reports)):
            call_command("import_510_own_reports", stdout=mock.MagicMock())

    def test_import_writes_work_documents_with_series_and_month_and_is_rerunnable(self):
        self.run_import()
        self.run_import()
        docs = OrgDocument.objects.filter(organization=self.org)
        self.assertEqual(docs.count(), 5)
        d = docs.get(url="https://510.org.tw/credit-investment/202610")
        self.assertEqual((d.year, d.kind, d.series, d.month), (115, "work", "支持一起夢想運作", 10))
        self.assertEqual(d.title, "2026 年 10 月 款項使用與工作報告（支持一起夢想運作）")
        self.assertEqual(d.source_name, "台灣一起夢想公益協會")
        self.assertTrue(d.found_on.startswith("https://510.org.tw/credit-investment?agencyName="))

    def test_report_check_source_is_newest_month(self):
        self.run_import()
        lv = scoring.levels(self.org)
        check = next(c for layer in lv["layers"] for c in layer["checks"] if c["key"] == "report")
        self.assertTrue(check["met"])
        self.assertEqual(check["year"], 115)
        self.assertEqual(check["source_name"], "台灣一起夢想公益協會")
        self.assertIn(check["source_url"], ("https://510.org.tw/credit-investment/202610", "https://510.org.tw/credit-investment/1"))

    def test_org_api_exposes_series_and_month(self):
        self.run_import()
        res = self.client.get(f"/api/orgs/{UBN}")
        self.assertEqual(res.status_code, 200)
        docs = res.json()["documents"]
        self.assertEqual(len(docs), 5)
        self.assertEqual({(d["series"], d["month"]) for d in docs if d["url"].endswith("/202602")}, {("支持一起夢想運作", 2)})


class ApplyDocumentSeriesTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn="12345678", name="測試協會")

    def test_plain_document_has_no_series_and_does_not_clear_existing(self):
        url = "https://example.org/report.pdf"
        _apply_document({"year": 114, "doc_kind": "work", "title": "成果報告", "url": url,
                         "series": "每月報告", "month": 3}, self.org, "官網")
        _apply_document({"year": 114, "doc_kind": "work", "title": "成果報告", "url": url}, self.org, "官網")
        d = OrgDocument.objects.get(organization=self.org)
        self.assertEqual((d.series, d.month), ("每月報告", 3))

        _apply_document({"year": 113, "doc_kind": "annual", "title": "年報", "url": "https://example.org/a.pdf"}, self.org, "官網")
        plain = OrgDocument.objects.get(organization=self.org, year=113)
        self.assertEqual((plain.series, plain.month), ("", None))
