"""重讀財報細項（LK-215）：影像辨識只讀到合計的年度，用 Claude 重讀補上支出分類。"""

from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from npofile_crawler import financials, orgsite

from crawling import orgsite_targets, reread
from crawling.models import CrawlerSource, CrawlRecord
from crawling.tests.http_fakes import no_rules_client
from orgs import period
from orgs.models import FinancialYear, Organization

UBN = "20081965"
VIEW = "https://drive.google.com/file/d/1UcV-dpF5H6q4ODAFyT5eziAsT97hBOOh/view"
YEAR = period.since_roc_year() + 2
M = FinancialYear.Method


def read_ok(pdf, year, title, org):
    return {"year": year, "audited": True, "total_revenue": 38_375_174, "contributions": 36_608_275,
            "total_expenses": 37_029_761, "surplus": 1_345_413, "personnel_expenses": 17_806_166,
            "office_expenses": 3_135_937, "activity_expenses": 9_166_989, "notes": "第 5 頁", "method": "ai"}


class RereadTests(TestCase):
    def setUp(self):
        self.src = CrawlerSource.objects.get(key="twnpos")  # migration 建好的來源
        CrawlerSource.objects.filter(pk=self.src.pk).update(auto_approve=True)
        self.org = Organization.objects.create(ubn=UBN, name="財團法人民間司法改革基金會")
        self.fy = FinancialYear.objects.create(
            organization=self.org, year=YEAR, contributions=36_608_275, method=M.OCR, document_url=VIEW,
            document_title=f"司改會 {YEAR} 年度財務報告（自律聯盟）", source_name=self.src.name)
        CrawlRecord.objects.create(source=self.src, kind="financial", ubn=UBN, external_id=f"F0001-{YEAR}",
                                   payload={"year": YEAR, "document_url": VIEW, "parser": 2}, content_hash="old",
                                   status="auto")

    def run_reread(self, extractor=read_ok, **kw):
        with mock.patch("crawling.reread.orgsite.download_pdf", return_value=b"%PDF-1.4"):
            return reread.reread(extractor, client=no_rules_client(), out=lambda *_: None, **kw)

    def test_ocr_year_replaced_with_split(self):
        result = self.run_reread()
        self.assertEqual((result["read"], result["found"]), (1, 1))
        self.fy.refresh_from_db()
        self.assertEqual((self.fy.method, self.fy.total_expenses, self.fy.personnel_expenses), ("ai", 37_029_761, 17_806_166))
        rec = CrawlRecord.objects.filter(payload__reread=True).get()
        # 沿用原本的來源編號、標上目前的解析版本：每晚的自律聯盟爬取不會再下載這份
        self.assertEqual((rec.external_id, rec.payload["parser"]), (f"F0001-{YEAR}", reread.twnpos.PARSER_VERSION))
        self.assertEqual(reread.targets(), [])  # 已有分類、也重讀過：不再讀

    def test_skips_locked_manual_official_and_read_once(self):
        for method, locked in ((M.MANUAL, False), (M.OFFICIAL, False), (M.OCR, True)):
            FinancialYear.objects.filter(pk=self.fy.pk).update(method=method, locked=locked)
            self.assertEqual(reread.targets(), [], (method, locked))
        FinancialYear.objects.filter(pk=self.fy.pk).update(method=M.OCR, locked=False)
        self.run_reread(extractor=lambda *a: {**read_ok(*a), "personnel_expenses": None, "office_expenses": None,
                                              "activity_expenses": None})
        self.assertEqual(reread.targets(), [])  # 讀過但沒有分類：同一份不再花一次讀

    def test_other_year_or_unreadable_left_alone(self):
        result = self.run_reread(extractor=lambda pdf, year, title, org: {**read_ok(pdf, year, title, org), "year": year - 1})
        self.assertEqual(result["found"], 0)
        self.fy.refresh_from_db()
        self.assertEqual(self.fy.method, "ocr")

    def test_not_whole_report_left_alone_and_printed(self):
        """LK-323：重讀發現不是整個組織整年的：站上先不動，印出原因讓人看。"""
        asked, printed = [], []

        def ex(pdf, year, title, org):
            asked.append(org)
            ex.last_outcome, ex.last_note = financials.PARTIAL, "單一專案或勸募活動的報告"
            return None
        ex.last_outcome = ex.last_note = ""
        with mock.patch("crawling.reread.orgsite.download_pdf", return_value=b"%PDF-1.4"):
            result = reread.reread(ex, client=no_rules_client(), out=printed.append)
        self.assertEqual((result["read"], result["found"], asked), (1, 0, [self.fy.organization.name]))
        self.assertIn("範圍或期間不合（單一專案或勸募活動的報告），這次先不動", printed[0])
        self.fy.refresh_from_db()
        self.assertEqual((self.fy.method, self.fy.contributions), ("ocr", 36_608_275))

    def test_off_limits_file_is_not_opened(self):
        """LK-329：網站規則檔不准程式打開的不下載、不算份數，印出來請人工看；准的照讀。"""
        FinancialYear.objects.filter(pk=self.fy.pk).update(document_url="https://npo.example.org/files/r.pdf")
        for rules, read, printed_note in (("/files/", 0, True), ("/private/", 1, False)):
            client, printed = mock.MagicMock(), []
            client.get.return_value.text = f"User-agent: *\n\nDisallow: {rules}\n"
            with mock.patch("crawling.reread.orgsite.download_pdf", return_value=b"%PDF-1.4") as download:
                result = reread.reread(read_ok, client=client, out=printed.append)
            self.assertEqual((result["read"], download.call_count), (read, read), rules)
            self.assertEqual(any(orgsite_targets.ROBOTS_NOTE in line for line in printed), printed_note, rules)

    def test_unread_rules_file_waits(self):
        """LK-338：這次讀不到規則檔：不下載，說明不能寫成「規則檔不准」。"""
        FinancialYear.objects.filter(pk=self.fy.pk).update(document_url="https://npo.example.org/files/r.pdf")
        client, printed = mock.MagicMock(), []
        client.get.side_effect = OSError("連不上")
        with mock.patch("crawling.reread.orgsite.download_pdf") as download:
            result = reread.reread(read_ok, client=client, out=printed.append)
        download.assert_not_called()
        self.assertEqual(result["read"], 0)
        self.assertTrue(any(orgsite.ROBOTS_UNREAD in line for line in printed))
        self.assertFalse(any(orgsite_targets.ROBOTS_NOTE in line for line in printed))

    def test_limit(self):
        self.assertEqual(self.run_reread(limit=0)["read"], 0)

    def test_command_dry_run_and_requires_key(self):
        out = StringIO()
        call_command("reread_financials", "--dry-run", stdout=out)
        self.assertIn("要重讀的年度：1 個（1 個組織）", out.getvalue())
        with mock.patch("crawling.orgsite_targets.extractor", return_value=None), self.assertRaises(CommandError):
            call_command("reread_financials", stdout=StringIO())

    def test_orgsite_year_matched_by_record_name(self):
        """官網爬的年度記的來源是「組織官網」（記錄名稱），不是來源名稱「組織官網（年報與財務報告）」。"""
        from crawling.ingest import record_source_name
        site = CrawlerSource.objects.get(key="orgsite")
        CrawlerSource.objects.filter(pk=site.pk).update(auto_approve=True)
        FinancialYear.objects.filter(pk=self.fy.pk).update(method=M.AI, source_name=record_source_name(site))
        self.assertNotEqual(record_source_name(site), site.name)
        self.assertEqual(self.run_reread()["found"], 1)
        self.fy.refresh_from_db()
        self.assertEqual(self.fy.personnel_expenses, 17_806_166)
