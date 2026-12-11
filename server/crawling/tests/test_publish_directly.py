"""LK-61：抓到就直接上架；程式／AI 讀的數字自己對帳，對不上的才留給管理員。"""

from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from crawling.checks import financial_problems, mission_problems
from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs.models import FinancialYear, OrgDocument, Organization

from .test_orgsite import UBN, doc, fin


def good(**over):
    p = fin(113).payload()
    p.update(over)
    return p


class FinancialCheckTests(TestCase):
    def test_consistent_report_passes(self):
        self.assertEqual(financial_problems(good()), [])

    def test_partial_numbers_pass(self):
        self.assertEqual(financial_problems({"year": 112, "contributions": 1234, "total_revenue": None}), [])

    def test_obvious_misreads_are_held(self):
        cases = {
            "餘絀": good(surplus=9_999_999),
            "淨資產": good(net_assets=1),
            "負數": good(contributions=-5),
            "比合計": good(contributions=99_000_000),
            "1000 億": good(total_assets=300_000_000_000, total_liabilities=1, net_assets=299_999_999_999),
            "年度": good(year=150),
            "沒有讀到": {"year": 112},
        }
        for word, payload in cases.items():
            with self.subTest(word):
                self.assertTrue(any(word in p for p in financial_problems(payload)), financial_problems(payload))

    def test_mission(self):
        self.assertEqual(mission_problems({"text": "陪伴自閉症者與家庭，推動融合教育。", "summary": "陪伴自閉症者"}), [])
        self.assertTrue(mission_problems({"text": "短", "summary": ""}))


class NatureLinesCheckTests(TestCase):
    def test_nature_lines_over_total_flagged(self):
        """LK-215：人事、辦公、活動業務加起來比總支出多＝讀錯了，留審核。"""
        p = {"year": 112, "total_expenses": 1_000_000, "personnel_expenses": 900_000, "office_expenses": 500_000}
        self.assertTrue(any("人事、辦公、活動業務" in x for x in financial_problems(p)))
        p["office_expenses"] = 50_000
        self.assertEqual(financial_problems(p), [])


class DirectPublishTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn=UBN, name="自閉症基金會", website="https://npo.example.org/")
        self.source = CrawlerSource.objects.get(key="orgsite")

    def test_every_source_publishes_directly(self):
        # LK-173 監察院案件例外：一律待審核（always_review），其餘來源都直接上架
        self.assertEqual(list(CrawlerSource.objects.filter(auto_approve=False).values_list("key", flat=True)), ["control_yuan"])

    def test_good_numbers_and_documents_go_live(self):
        run = run_source(self.source, items=[fin(113), doc(113)])
        self.assertEqual((run.applied, run.pending), (2, 0))
        self.assertEqual(FinancialYear.objects.get(organization=self.org).total_revenue, 36914991)
        self.assertTrue(OrgDocument.objects.filter(organization=self.org).exists())

    def test_misread_numbers_wait_with_reason(self):
        run = run_source(self.source, items=[fin(113, revenue=999)])
        self.assertEqual((run.applied, run.pending), (0, 1))
        rec = CrawlRecord.objects.get()
        self.assertEqual(rec.status, CrawlRecord.Status.PENDING)
        self.assertIn("自動檢查沒過", rec.review_note)
        self.assertFalse(FinancialYear.objects.exists())


    def test_nothing_read_keeps_the_report_link(self):
        """LK-280：一個數字都沒讀到、但有報告檔：上架成只有連結的年度，算有公開財報（LK-71）。"""
        empty = fin(113)
        empty.data = {"year": 113, "document_url": "https://npo.example.org/r.pdf", "method": "ocr"}
        run = run_source(self.source, items=[empty])
        self.assertEqual(CrawlRecord.objects.get().status, CrawlRecord.Status.AUTO)
        self.assertEqual(run.applied, 1)
        fy = FinancialYear.objects.get(organization=self.org)
        self.assertEqual((fy.year, fy.document_url, fy.total_revenue), (113, "https://npo.example.org/r.pdf", None))

    def test_nothing_read_without_a_file_is_skipped(self):
        empty = fin(113)
        empty.data = {"year": 113, "method": "ocr"}
        run = run_source(self.source, items=[empty])
        rec = CrawlRecord.objects.get()
        self.assertEqual((rec.status, rec.review_note), (CrawlRecord.Status.REJECTED, "自動略過：報告裡沒有讀到任何數字"))
        self.assertEqual(run.applied, 0)

    def test_link_only_year_does_not_replace_numbers(self):
        run_source(self.source, items=[fin(113)])
        empty = fin(113)
        empty.data = {"year": 113, "document_url": "https://npo.example.org/other.pdf", "method": "ocr"}
        run_source(self.source, items=[empty])
        self.assertEqual(FinancialYear.objects.get(organization=self.org).total_revenue, 36914991)

    def test_review_list_defaults_to_records_with_an_org(self):
        CrawlRecord.objects.create(source=self.source, kind="penalty", ubn="", payload={"org_name": "某公司"},
                                   content_hash="u")
        run_source(self.source, items=[fin(113, revenue=999)])
        user = get_user_model().objects.create_superuser("admin", "a@example.org", "pw-for-test-only")
        self.client.force_login(user)
        page = self.client.get("/admin/crawling/crawlrecord/").content.decode()
        self.assertIn("自動檢查沒過", page)
        self.assertNotIn("某公司", page)
        self.assertIn("某公司", self.client.get("/admin/crawling/crawlrecord/?match=unmatched").content.decode())


class PublishPendingCommandTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn=UBN, name="自閉症基金會")
        self.source = CrawlerSource.objects.get(key="orgsite")
        self.source.auto_approve = False
        self.source.save()
        run_source(self.source, items=[fin(113), fin(112, revenue=999), doc(113)])
        CrawlRecord.objects.create(source=self.source, kind="penalty", ubn="", payload={"org_name": "對不上"},
                                   content_hash="x")

    def test_dry_run_writes_nothing(self):
        out = StringIO()
        call_command("publish_pending", "--dry-run", stdout=out)
        self.assertIn("待審核 4 筆，對得到組織 3 筆，自動檢查沒過 1 筆", out.getvalue())
        self.assertEqual(CrawlRecord.objects.filter(status="pending").count(), 4)

    def test_publishes_matched_and_keeps_the_rest(self):
        call_command("publish_pending", stdout=StringIO())
        self.assertEqual(list(FinancialYear.objects.values_list("year", flat=True)), [113])
        left = CrawlRecord.objects.filter(status="pending")
        self.assertEqual(sorted(left.values_list("ubn", flat=True)), ["", UBN])
        self.assertIn("自動檢查沒過", left.get(ubn=UBN).review_note)


class BulkApproveTests(TestCase):
    """後台整批核准好幾千筆不能塞成一條 UPDATE（prod 上曾跑 7 分鐘逾時）：要分批、而且全部核准到。"""

    def test_many_records_all_approved(self):
        Organization.objects.create(ubn=UBN, name="自閉症基金會")
        source = CrawlerSource.objects.get(key="orgsite")
        source.auto_approve = False
        source.save()
        run_source(source, items=[doc(100 + i % 15, url=f"https://npo.example.org/r{i}.pdf") for i in range(1200)])
        self.assertEqual(CrawlRecord.objects.filter(status="pending").count(), 1200)
        user = get_user_model().objects.create_superuser("admin", "a@example.org", "pw-for-test-only")
        self.client.force_login(user)
        # 後台「全選所有 N 筆」送的是 select_across（勾選的 id 只有第一頁）
        ids = [str(i) for i in CrawlRecord.objects.values_list("pk", flat=True)[:100]]
        r = self.client.post("/admin/crawling/crawlrecord/", {"action": "approve", "select_across": "1", "index": "0",
                                                              "_selected_action": ids})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(CrawlRecord.objects.filter(status="approved").count(), 1200)


class NulCharTests(TestCase):
    """網頁文字夾帶 \u0000 時，PostgreSQL 整批存不進去（prod 官網宗旨 2026-11-29）：存之前拿掉。"""

    def test_nul_removed_before_store(self):
        from .test_mission import item

        Organization.objects.create(ubn="12345678", name="測試基金會", website="https://npo.example.org/")
        source = CrawlerSource.objects.get(key="orgsite_mission")
        run = run_source(source, items=[item(text="陪伴自閉症者\x00與家庭，推動融合教育。", ubn="12345678")])
        self.assertEqual(run.created, 1)
        self.assertNotIn("\x00", CrawlRecord.objects.get().payload["text"])
