"""讀財報先確認範圍與期間（LK-323）：單一據點、單一勸募、期中、預算的報表，不當成整個組織整年的財報。

這裡測伺服器端：程式讀的數字跟站上已有的資料比、留待審核、後台顯示。組織與數字都是虛構的。
"""

from io import StringIO
from unittest import mock
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from npofile_crawler import financials
from npofile_crawler.items import Item

from crawling import orgsite_targets
from crawling.financial_checks import batch_problems
from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRecord, ReportReadAttempt
from orgs.models import AnnualFundraising, FinancialYear, OrgDocument, Organization, Project

UBN = "31000001"
THIS_YEAR = timezone.localdate().year - 1911
YEAR = THIS_YEAR - 1  # 去年：整年已經結束
SITE = "https://npo.example.org/"


def payload(**over):
    p = {"year": YEAR, "total_revenue": 4_000_000, "total_expenses": 3_900_000, "surplus": 100_000, "method": "ai",
         "document_url": SITE + "a.pdf", "document_title": f"{YEAR}年度財務報告", "notes": ""}
    p.update(over)
    return p


def item(ubn=UBN, **over):
    p = payload(**over)
    return Item("financial", ubn, p, source_url=p["document_url"], external_id=str(p["year"]))


class CompareWithSiteTests(TestCase):
    """第二道檢查：跟同一年的勸募金額、同一年已有的數字比。"""

    def setUp(self):
        self.org = Organization.objects.create(ubn=UBN, name="財團法人甲乙基金會")

    def problems(self, **over):
        return batch_problems([CrawlRecord(kind="financial", ubn=UBN, payload=payload(**over))])[0]

    def raised(self, amount, year=YEAR, source="衛福部"):
        AnnualFundraising.objects.create(organization=self.org, year=year, raised=amount, source_name=source)

    def test_nothing_to_compare_passes(self):
        self.assertEqual(self.problems(), [])

    def test_fundraising_above_total_revenue(self):
        self.raised(16_000_000)
        self.assertEqual(len(self.problems()), 1)
        self.assertIn("同一年公益勸募實收 16,000,000，比這份報告的總收入 4,000,000 還多", self.problems()[0])
        self.assertEqual(self.problems(total_revenue=16_000_000, total_expenses=1, surplus=15_999_999, total_assets=1), [])

    def test_fundraising_tolerance(self):
        """差 5% 加 1 萬以內不算：入帳時間、手續費造成的小差距。"""
        self.raised(4_210_000)
        self.assertEqual(self.problems(), [])
        AnnualFundraising.objects.update(raised=4_210_001)
        self.assertEqual(len(self.problems()), 1)

    def test_fundraising_of_other_years_not_compared(self):
        self.raised(16_000_000, year=YEAR - 1)
        self.assertEqual(self.problems(), [])

    def test_two_fundraising_sources_take_the_larger(self):
        self.raised(16_000_000)
        self.raised(1_000, source="某市社會局")
        self.assertEqual(len(self.problems()), 1)

    def test_revenue_equal_to_one_activity_without_assets(self):
        Project.objects.create(organization=self.org, name="某勸募活動", raised=4_000_000, channel="permit")
        self.assertIn("幾乎等於勸募活動募到的 4,000,000", self.problems()[0])
        self.assertEqual(self.problems(total_assets=9_000_000), [])  # 有資產＝看得到整個組織的資產負債表
        self.assertEqual(self.problems(total_revenue=4_010_000, surplus=110_000), [])  # 差超過千分之一
        Project.objects.update(channel="crowdfunding")
        self.assertEqual(self.problems(), [])

    def test_year_not_over_yet(self):
        self.assertIn(f"民國 {THIS_YEAR} 年還沒結束", self.problems(year=THIS_YEAR)[0])

    def test_unclear_coverage(self):
        self.assertIn("看不出報告涵蓋的期間", self.problems(coverage_note="看不出報告涵蓋的期間")[0])

    def test_only_numbers_read_by_program_are_checked(self):
        self.raised(16_000_000)
        FinancialYear.objects.create(organization=self.org, year=YEAR, total_revenue=90_000_000, method="ai", document_url=SITE + "b.pdf")
        for method in ("manual", "official", None):
            with self.subTest(method=method):
                self.assertEqual(self.problems(method=method, year=YEAR), [])
        for method in ("ai", "text"):
            with self.subTest(method=method):
                self.assertEqual(len(self.problems(method=method)), 2)
        self.assertEqual(len(self.problems(method="ocr")), 1)  # 影像辨識本來就不蓋過 AI 讀的，不用比

    def test_other_numbers_for_the_same_year(self):
        fy = FinancialYear.objects.create(organization=self.org, year=YEAR, total_revenue=90_000_000, total_expenses=80_000_000,
                                          method="ai", document_url=SITE + "b.pdf")
        self.assertIn("這一年已有另一份報告的數字，總收入 90,000,000，這份是 4,000,000", self.problems()[0])
        for change in ({"document_url": SITE + "a.pdf"}, {"locked": True}, {"method": "official"}, {"method": "ocr"},
                       {"total_revenue": 4_100_000, "total_expenses": 3_950_000}, {"year": YEAR - 1},
                       {"total_revenue": None, "total_expenses": None}):
            with self.subTest(change=change):
                FinancialYear.objects.filter(pk=fy.pk).update(**{
                    "year": YEAR, "total_revenue": 90_000_000, "total_expenses": 80_000_000, "method": "ai", "locked": False,
                    "document_url": SITE + "b.pdf", **change})
                self.assertEqual(self.problems(), [])

    def test_same_drive_file_in_two_forms_is_one_report(self):
        file_id = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"
        FinancialYear.objects.create(organization=self.org, year=YEAR, total_revenue=90_000_000, method="ai",
                                     document_url=f"https://drive.google.com/open?id={file_id}")
        self.assertEqual(self.problems(document_url=f"https://drive.google.com/file/d/{file_id}/view"), [])

    def test_no_numbers_at_all_is_left_to_the_old_rule(self):
        """只有報告連結的年度（LK-280）照舊上架，不套新的檢查。"""
        self.raised(16_000_000)
        got = batch_problems([CrawlRecord(kind="financial", ubn=UBN, payload={
            "year": THIS_YEAR, "document_url": SITE + "a.pdf", "method": "ocr", "coverage_note": "看不出報告涵蓋的期間"})])
        self.assertEqual(got, [["報告裡沒有讀到任何數字"]])


class HoldTests(TestCase):
    """從頭到尾：命中的留待審核、站上不動；其他照常上架。"""

    def setUp(self):
        self.org = Organization.objects.create(ubn=UBN, name="財團法人甲乙基金會")
        self.source = CrawlerSource.objects.get(key="orgsite")

    def on_site(self):
        return list(FinancialYear.objects.order_by("year").values_list("year", "total_revenue"))

    def test_held_with_reason_and_not_published(self):
        AnnualFundraising.objects.create(organization=self.org, year=YEAR, raised=16_000_000)
        run = run_source(self.source, items=[item()])
        rec = CrawlRecord.objects.get()
        self.assertEqual((run.applied, run.pending, rec.status), (0, 1, "pending"))
        self.assertIn("可能是單一據點或專案的報告", rec.review_note)
        self.assertEqual(self.on_site(), [])

    def test_later_report_does_not_replace_the_right_numbers(self):
        run_source(self.source, items=[item(total_revenue=156_000_000, total_expenses=141_000_000, surplus=15_000_000)])
        run_source(self.source, items=[item(document_url=SITE + "unit.pdf", total_revenue=19_950_000, total_expenses=19_000_000,
                                            surplus=950_000)])
        self.assertEqual(self.on_site(), [(YEAR, 156_000_000)])
        self.assertIn("這一年已有另一份報告的數字", CrawlRecord.objects.get(status="pending").review_note)

    def test_same_batch_compared_too(self):
        run_source(self.source, items=[item(), item(document_url=SITE + "b.pdf", total_revenue=90_000_000,
                                                    total_expenses=80_000_000, surplus=10_000_000)])
        self.assertEqual(self.on_site(), [(YEAR, 4_000_000)])
        self.assertEqual(CrawlRecord.objects.filter(status="pending").count(), 1)

    def test_held_one_does_not_block_the_next(self):
        """同一批第一份被留下來了，就不能拿它來擋第二份。"""
        AnnualFundraising.objects.create(organization=self.org, year=YEAR, raised=16_000_000)
        run_source(self.source, items=[item(), item(document_url=SITE + "b.pdf", total_revenue=90_000_000,
                                                    total_expenses=80_000_000, surplus=10_000_000)])
        self.assertEqual(self.on_site(), [(YEAR, 90_000_000)])

    def test_publish_pending_keeps_holding_and_dry_run_agrees(self):
        run_source(self.source, items=[item(coverage_note="看不出報告涵蓋的期間"), item(year=YEAR - 1)])
        self.assertEqual(self.on_site(), [(YEAR - 1, 4_000_000)])
        out = StringIO()
        call_command("publish_pending", "--dry-run", stdout=out)
        self.assertIn("待審核 1 筆，對得到組織 1 筆，自動檢查沒過 1 筆", out.getvalue())
        call_command("publish_pending", stdout=StringIO())
        self.assertEqual(self.on_site(), [(YEAR - 1, 4_000_000)])


class CrawlTests(TestCase):
    """官網爬蟲：不是整個組織整年的報告記下原因、不寫進年度財務；報告文件照樣列在組織頁。"""

    def test_partial_report_recorded_and_not_published(self):
        org = Organization.objects.create(ubn=UBN, name="財團法人甲乙基金會", website=SITE)
        OrgDocument.objects.create(organization=org, year=YEAR, kind="financial", title=f"{YEAR}年度日照中心財務報表", url=SITE + "unit.pdf")
        asked = []

        def ex(pdf, year, title, name):
            asked.append(name)
            ex.last_outcome, ex.last_note = financials.PARTIAL, "附設機構或據點的報告：丙丁日照中心"
            return None
        ex.last_outcome = ex.last_note = ""
        client = mock.Mock()
        client.get.return_value = mock.Mock(content=b"%PDF-1", headers={}, url=SITE + "unit.pdf", text="")
        source = CrawlerSource.objects.get(key="orgsite")
        with mock.patch.object(orgsite_targets, "extractor", return_value=ex), \
                mock.patch.object(orgsite_targets, "targets", side_effect=lambda only: iter(())):
            run = run_source(source, client=client)
            again = run_source(source, client=client)
        self.assertEqual(asked, ["財團法人甲乙基金會"])  # 帶組織名稱；第二次不再讀
        self.assertIn("讀報告數字 1 份：讀出 0、沒讀出數字 0、範圍或期間不合 1", run.note)
        self.assertNotIn("讀報告數字", again.note)
        self.assertEqual(list(ReportReadAttempt.objects.values_list("ubn", "url", "result", "note")),
                         [(UBN, SITE + "unit.pdf", "partial", "附設機構或據點的報告：丙丁日照中心")])
        self.assertFalse(FinancialYear.objects.exists())
        self.assertFalse(CrawlRecord.objects.filter(kind="financial").exists())


class AdminTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin", "a@example.org", "pw-for-test-only"))
        self.source = CrawlerSource.objects.get(key="orgsite")

    def page(self, p):
        rec = CrawlRecord.objects.create(source=self.source, kind="financial", ubn=UBN, payload=p, content_hash="h")
        return self.client.get(reverse("admin:crawling_crawlrecord_change", args=[rec.pk])).content.decode()

    def test_review_page_shows_scope_and_period(self):
        html = self.page(payload(entity="甲乙基金會<b>", scope="unclear", period_start=f"{YEAR + 1911}-01-01", period_end=f"{YEAR + 1911}-12-31"))
        for text in ("報表抬頭", "甲乙基金會&lt;b&gt;", "涵蓋範圍", "看不出來", "涵蓋期間", f"{YEAR + 1911}-01-01～{YEAR + 1911}-12-31"):
            self.assertIn(text, html)

    def test_old_records_without_scope_still_open(self):
        html = self.page(payload())
        self.assertRegex(html, "涵蓋範圍</th><td>—</td>")
        self.assertRegex(html, "涵蓋期間</th><td>—</td>")

    def test_not_accepted_list_shows_reason(self):
        orgsite_targets.record_read(UBN, SITE + "unit.pdf", "partial", "不滿一年（2025-01-01～2025-07-31）")
        orgsite_targets.record_read(UBN, SITE + "photo.pdf", "empty")
        url = reverse("admin:crawling_reportreadattempt_changelist")
        self.assertIn("不滿一年（2025-01-01～2025-07-31）", self.client.get(url).content.decode())
        only = self.client.get(url + "?result__exact=partial").content.decode()
        self.assertIn("unit.pdf", only)
        self.assertNotIn("photo.pdf", only)

    def test_long_urls_do_not_push_the_reason_off_screen(self):
        """中文檔名編碼後上百字，照原樣放會把原因擠出畫面：清單上解碼、截短，連結仍是完整的，點了打開原檔。"""
        url = SITE + quote("114年度財務報告" * 10) + ".pdf"
        orgsite_targets.record_read(UBN, url, "partial", "不滿一年")
        html = self.client.get(reverse("admin:crawling_reportreadattempt_changelist")).content.decode()
        self.assertIn(f'<a href="{url}"', html)
        self.assertIn("114年度財務報告114年度財務報告", html)
        self.assertNotIn(f"{url}<", html)
        self.assertNotIn("114年度財務報告" * 10, html)
