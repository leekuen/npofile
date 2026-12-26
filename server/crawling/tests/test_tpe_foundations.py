"""LK-236 臺北市社會局基金會平台：整條路走一次（假平台＋假讀數字），名冊、報告文件、財務數字、年度清冊都寫得進去；
人工指定過組織的名冊不被改、管理員鎖定的財務年度與政府決算不被蓋、收過的不再下載。"""

from datetime import date
from pathlib import Path
from unittest import mock

import pypdfium2 as pdfium
from django.test import TestCase
from npofile_crawler import financials
from npofile_crawler import tpe_foundations as tpe

from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRun, ReportReadAttempt
from orgs import period
from orgs.models import AnnualDonorList, FinancialYear, OrgDocument, Organization, RegistryEntry

FX = Path(tpe.__file__).resolve().parents[1] / "tests" / "fixtures"
LIST_PDF = (FX / "moe_receive_scsb_113.pdf").read_bytes()
STATEMENT_PDF = (FX / "moe_pay_lingtung_113.pdf").read_bytes()

UBN = "88888888"
NAME = "財團法人臺北市測試慈善基金會"


def report(fid, year, code, title):
    return {"FileName": f"{fid}_{year}_{code}_G.pdf", "Report": f"{year}年度_{title}"}


class FakePlatform:
    def __init__(self, year):
        self.downloads = []
        self.details = {
            "N20001": {"FoundationID": "N20001", "FoundationName": NAME, "RegisteredNo": "北市社三字第1號",
                       "RegisteredDate": "100/01/02", "RegisteredFoundation": 100, "RegisteredAssets": 200,
                       "FoundationReport": [report("N20001", year, "RT03", "工作報告"),
                                            report("N20001", year, "RT04", "資產負債表"),
                                            report("N20001", year, "RT05", "收支餘絀表"),
                                            report("N20001", year, "RT09", "會計師稽核報告"),
                                            report("N20001", year, "RT10", "接受補助捐贈名單清冊"),
                                            report("N20001", year, "RT01", "工作計畫")]},
            "N20164": {"FoundationID": "N20164", "FoundationName": "財團法人臺北市站上名稱不同基金會",
                       "RegisteredNo": "北市社團字第2號", "RegisteredDate": "111/11/02", "RegisteredAssets": 10000000,
                       "FoundationReport": []},
        }

    def get(self, url, params=None, max_bytes=None, **_):
        class Resp:
            def __init__(self, json=None, content=b""):
                self._json, self.content, self.headers = json, content, {"content-type": "application/octet-stream"}

            def json(self):
                return self._json

        if url == tpe.LIST_API:
            return Resp({"Data": [{"FoundationID": k} for k in self.details]})
        if url == tpe.DETAIL_API:
            return Resp({"Data": self.details[params["FoundationID"]]})
        self.downloads.append(url)
        return Resp(content=LIST_PDF if "RT10" in url else STATEMENT_PDF)

    def close(self):
        pass


class FakeExtractor:
    def __init__(self, year):
        self.year, self.calls = year, 0

    def __call__(self, pdf, year, title, org):
        self.calls += 1
        assert len(pdfium.PdfDocument(pdf)) == 2 * len(pdfium.PdfDocument(STATEMENT_PDF))
        return {"year": self.year, "audited": None, "total_revenue": 1000, "total_expenses": 800, "notes": "p1",
                "method": "ai"}


class TaipeiFoundationTests(TestCase):
    def setUp(self):
        # 清冊測試檔固定是 113 年度，平台標的年度（self.year）跟著今天走；兩者差超過 2 年，程式就改用平台標的年度。
        # 所以固定「近 5 年」用的今天（self.year 固定是 114），不然 2028 年起 test_full_run 會紅（LK-326）。
        today = mock.patch.object(period, "today", return_value=date(2026, 12, 6))
        today.start()
        self.addCleanup(today.stop)
        self.source = CrawlerSource.objects.get(key="tpe_foundations")
        self.org = Organization.objects.create(ubn=UBN, name=NAME)
        self.year = period.since_roc_year() + 3
        self.platform = FakePlatform(self.year)
        self.extractor = FakeExtractor(self.year)

    def crawl(self):
        with mock.patch("crawling.orgsite_targets.extractor", return_value=self.extractor):
            return run_source(self.source, client=self.platform)

    def test_full_run(self):
        run = self.crawl()
        self.assertEqual(run.status, CrawlRun.Status.SUCCESS, run.error)
        self.assertEqual(run.pending, 0)
        self.assertEqual(run.listed_cards, 2)
        self.assertIn("讀報告數字 1 份：讀出 1", run.note)
        docs = {d.kind: d for d in OrgDocument.objects.filter(organization=self.org)}
        self.assertEqual(set(docs), {OrgDocument.Kind.WORK, OrgDocument.Kind.FINANCIAL})
        self.assertEqual(docs[OrgDocument.Kind.WORK].source_name, tpe.SOURCE_NAME)
        self.assertIn("RT05", docs[OrgDocument.Kind.FINANCIAL].url)
        fy = FinancialYear.objects.get(organization=self.org, year=self.year)
        self.assertEqual((fy.total_revenue, fy.total_expenses, fy.audited, fy.method), (1000, 800, True, "ai"))
        self.assertIn("RT05", fy.document_url)
        # 年度看檔案內容（測試檔是 113 年度的清冊），平台標的年度記在 platform_year
        self.assertEqual(list(AnnualDonorList.objects.filter(organization=self.org).values_list("year", flat=True)), [113])
        entries = {e.external_id: e for e in RegistryEntry.objects.filter(source_name=tpe.SOURCE_NAME)}
        self.assertEqual(entries["N20001"].organization, self.org)
        self.assertEqual((entries["N20001"].permit_no, str(entries["N20001"].founded_on)), ("北市社三字第1號", "2011-01-02"))
        self.assertIsNone(entries["N20164"].organization)  # 對不到：照存、不掛組織

    def test_second_run_downloads_nothing(self):
        self.crawl()
        self.platform.downloads.clear()
        self.crawl()
        self.assertEqual(self.platform.downloads, [])
        self.assertEqual(self.extractor.calls, 1)
        self.assertEqual(OrgDocument.objects.count(), 2)

    def test_manual_registry_entry_keeps_its_org(self):
        # 眾望 N20164 是 2026-12-06 人工建的，管理員指定了組織：重新匯入更新欄位、不改組織
        other = Organization.objects.create(ubn="87654321", name="財團法人臺北市台灣眾望關懷基金會")
        RegistryEntry.objects.create(source_name=tpe.SOURCE_NAME, external_id="N20164", organization=other,
                                     org_manual=True, authority="臺北市政府社會局", registry_name="舊")
        self.crawl()
        e = RegistryEntry.objects.get(source_name=tpe.SOURCE_NAME, external_id="N20164")
        self.assertEqual((e.organization, e.permit_no), (other, "北市社團字第2號"))
        self.assertEqual(RegistryEntry.objects.filter(external_id="N20164").count(), 1)

    def test_locked_year_not_overwritten(self):
        FinancialYear.objects.create(organization=self.org, year=self.year, total_revenue=5, locked=True, method="manual")
        self.crawl()
        self.assertEqual(FinancialYear.objects.get(organization=self.org, year=self.year).total_revenue, 5)

    def test_official_settlement_not_overwritten(self):
        # 同一年已有社家署決算（政府公開決算）：AI 讀的不蓋過，一年只一列
        FinancialYear.objects.create(organization=self.org, year=self.year, total_revenue=5, method="official")
        self.crawl()
        self.assertEqual(list(FinancialYear.objects.filter(organization=self.org).values_list("total_revenue", flat=True)), [5])

    def test_empty_read_recorded(self):
        self.extractor.year = self.year + 1  # 讀出比平台標的還晚的年度：多半讀錯，不收、記成讀過沒讀出
        self.crawl()
        self.assertFalse(FinancialYear.objects.exists())
        self.assertTrue(ReportReadAttempt.objects.filter(ubn=UBN, url__contains="RT05").exists())

    def test_not_whole_foundation_recorded_and_not_downloaded_again(self):
        """LK-323：期中或附設機構的報表：不收數字、記下原因，下次不再下載。"""
        def ex(pdf, year, title, org):
            ex.last_outcome, ex.last_note = financials.PARTIAL, f"不滿一年：{org}"
            return None
        ex.last_outcome = ex.last_note = ""
        self.extractor = ex
        run = self.crawl()
        self.assertIn("範圍或期間不合 1", run.note)
        self.assertFalse(FinancialYear.objects.exists())
        got = ReportReadAttempt.objects.get()
        self.assertEqual((got.ubn, got.result, got.note), (UBN, "partial", f"不滿一年：{NAME}"))
        self.platform.downloads.clear()
        self.crawl()
        self.assertEqual(self.platform.downloads, [])

    def test_no_extractor_notes_skipped(self):
        with mock.patch("crawling.orgsite_targets.extractor", return_value=None):
            run = run_source(self.source, client=self.platform)
        self.assertIn("跳過 1 份財報未讀數字", run.note)
        self.assertFalse(FinancialYear.objects.exists())
