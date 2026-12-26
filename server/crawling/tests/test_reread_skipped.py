"""重讀被「讀不到任何數字」略過的財報（LK-280）。"""

from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from npofile_crawler import drive, financials, orgsite

from crawling import reread_skipped
from crawling.models import CrawlerSource, CrawlRecord, CrawlRun, ReportReadAttempt
from crawling.tests.http_fakes import no_rules_client
from orgs import period
from orgs.models import FinancialYear, Organization

UBN = "18486737"
VIEW = "https://drive.google.com/file/d/1cYM7_1ejxft2obyaBbjE3FERw9m8nuTn/view"
YEAR = period.since_roc_year() + 2
OCR_OK = {"donation": 18_632_832, "income_total": 19_745_769, "expense_total": 16_849_371, "method": "影像辨識"}
EMPTY = {"donation": None, "income_total": None, "expense_total": None, "method": ""}


def skipped(src, ubn=UBN, ext=f"F0366-{YEAR}", url=VIEW, year=YEAR, hash_="h1"):
    return CrawlRecord.objects.create(
        source=src, kind="financial", ubn=ubn, external_id=ext, content_hash=hash_, status="rejected",
        review_note=reread_skipped.SKIPPED_NOTE,
        payload={"year": year, "document_url": url, "document_title": f"喜願 {year} 年度財務報告（自律聯盟）",
                 "contributions": None, "total_revenue": None, "total_expenses": None, "method": "text", "parser": 3})


class RereadSkippedTests(TestCase):
    def setUp(self):
        self.src = CrawlerSource.objects.get(key="twnpos")
        self.org = Organization.objects.create(ubn=UBN, name="社團法人中華民國喜願協會")

    def run_it(self, parsed=OCR_OK, extractor=None, **kw):
        with mock.patch("crawling.reread_skipped.orgsite.download_pdf", return_value=b"%PDF-1.4"), \
                mock.patch("crawling.reread_skipped.twnpos.parse_report", return_value=parsed):
            return reread_skipped.reread(extractor=extractor, client=no_rules_client(), out=lambda *_: None, **kw)

    def test_new_rule_reads_the_numbers(self):
        skipped(self.src)
        result = self.run_it()
        self.assertEqual((result["ocr"], result["link"]), (1, 0))
        fy = FinancialYear.objects.get(organization=self.org, year=YEAR)
        self.assertEqual((fy.contributions, fy.total_revenue, fy.method, fy.document_url),
                         (18_632_832, 19_745_769, "ocr", VIEW))
        rec = CrawlRecord.objects.exclude(status="rejected").get()
        self.assertEqual(rec.external_id, f"F0366-{YEAR}")  # 沿用來源編號：每晚的自律聯盟抓取不會再下載
        self.assertEqual(reread_skipped.targets(), [])  # 處理過就不再是對象

    def test_still_unreadable_keeps_the_link(self):
        skipped(self.src)
        result = self.run_it(parsed=EMPTY)
        self.assertEqual(result["link"], 1)
        fy = FinancialYear.objects.get(organization=self.org, year=YEAR)
        self.assertEqual((fy.document_url, fy.total_revenue), (VIEW, None))

    def test_drive_not_available_now_is_picked_again(self):
        """LK-337：雲端硬碟暫時下載不到的不算重讀過，下次還會挑到。"""
        rec = skipped(self.src)
        client = no_rules_client()
        drive.usage(client).later.add(orgsite.drive_id(VIEW))
        with mock.patch("crawling.reread_skipped.orgsite.download_pdf", return_value=None):
            result = reread_skipped.reread(client=client, out=lambda *_: None)
        self.assertEqual((result["later"], result["link"]), (1, 0))
        self.assertEqual([r.pk for r in reread_skipped.targets()], [rec.pk])
        self.assertFalse(FinancialYear.objects.exists())

    def test_later_does_not_use_up_the_limit(self):
        """LK-337：有份數上限時，暫時下載不到的不佔名額，不然每次都卡在同幾份。"""
        skipped(self.src)
        skipped(self.src, url="https://drive.google.com/file/d/1SecondFile_abcdefghijk/view", hash_="h2")
        first, second = [r.payload["document_url"] for r in reread_skipped.targets()]
        client, tried = no_rules_client(), []
        drive.usage(client).later.add(orgsite.drive_id(first))
        with mock.patch("crawling.reread_skipped.orgsite.download_pdf", side_effect=lambda c, u: tried.append(u)):
            result = reread_skipped.reread(limit=1, client=client, out=lambda *_: None)
        self.assertEqual(tried, [first, second])
        self.assertEqual((result["later"], result["done"]), (1, 1))

    def test_off_limits_report_only_keeps_the_link(self):
        """LK-329：網站規則檔不准程式打開的不下載，只留報告連結。"""
        url = "https://npo.example.org/files/r.pdf"
        skipped(self.src, url=url)
        client = mock.MagicMock()
        client.get.return_value.text = "User-agent: *\n\nDisallow: /files/\n"
        with mock.patch("crawling.reread_skipped.orgsite.download_pdf") as download:
            result = reread_skipped.reread(extractor=mock.Mock(), client=client, out=lambda *_: None)
        download.assert_not_called()
        self.assertEqual((result["done"], result["link"]), (1, 1))
        fy = FinancialYear.objects.get(organization=self.org, year=YEAR)
        self.assertEqual((fy.document_url, fy.total_revenue), (url, None))

    def test_unread_rules_file_is_tried_again_next_time(self):
        """LK-338：這次讀不到規則檔：不標成處理過、不佔份數，後面的照讀，下次再來。"""
        url = "https://npo.example.org/files/r.pdf"
        skipped(self.src)
        skipped(self.src, url=url, year=YEAR - 1, ext=f"F0366-{YEAR - 1}", hash_="h2")
        client = mock.MagicMock()

        def get(u, **_):
            if "npo.example.org" in u:
                raise OSError("連不上")
            return mock.Mock(text="")
        client.get.side_effect = get
        with mock.patch("crawling.reread_skipped.orgsite.download_pdf", return_value=b"%PDF-1.4") as download, \
                mock.patch("crawling.reread_skipped.twnpos.parse_report", return_value=OCR_OK):
            result = reread_skipped.reread(limit=1, client=client, out=lambda *_: None)
        self.assertEqual((result["done"], result["ocr"], result["link"]), (1, 1, 0))
        self.assertEqual([c.args[1] for c in download.call_args_list], [VIEW])
        self.assertEqual([r.payload["document_url"] for r in reread_skipped.targets()], [url])

    def test_claude_reads_when_ocr_fails(self):
        skipped(self.src)
        ai = mock.Mock(return_value={"year": YEAR, "contributions": 18_632_832, "total_revenue": 19_745_769,
                                     "total_expenses": 16_849_371, "method": "ai"})
        result = self.run_it(parsed=EMPTY, extractor=ai)
        self.assertEqual(result["ai"], 1)
        self.assertEqual(FinancialYear.objects.get(organization=self.org).method, "ai")

    def test_not_whole_report_leaves_no_link_and_is_not_read_again(self):
        """LK-323：不是整個組織整年的，連結也不留（留了那一年會算成有公開財報）；記下來之後不再挑。"""
        skipped(self.src)

        def ex(pdf, year, title, org):
            ex.last_outcome, ex.last_note = financials.PARTIAL, "是預算，不是決算"
            return None
        ex.last_outcome = ex.last_note = ""
        result = self.run_it(parsed=EMPTY, extractor=ex)
        self.assertEqual((result["done"], result["partial"], result["link"], result["ai"]), (1, 1, 0, 0))
        self.assertFalse(FinancialYear.objects.exists())
        self.assertEqual(ReportReadAttempt.objects.get().note, "是預算，不是決算")
        self.assertEqual(reread_skipped.targets(ai=True), [])

    def test_claude_answer_for_another_year_is_not_used(self):
        skipped(self.src)
        result = self.run_it(parsed=EMPTY, extractor=mock.Mock(return_value={"year": YEAR - 1, "total_revenue": 1}))
        self.assertEqual((result["ai"], result["link"]), (0, 1))

    def test_one_per_report_and_skip_handled_ones(self):
        skipped(self.src, hash_="a")
        skipped(self.src, hash_="b")  # 同一份被略過兩次（舊版規則每次改版都重抓）：只處理一次
        other = skipped(self.src, ext=f"F0366-{YEAR - 1}", year=YEAR - 1, url=VIEW + "?2", hash_="c")
        CrawlRecord.objects.create(source=self.src, kind="financial", ubn=UBN, external_id=other.external_id,
                                   content_hash="d", status="auto", payload={"year": YEAR - 1})  # 之後已經有新的
        skipped(self.src, ext="F0366-x", url="", hash_="e")  # 沒有報告連結：不處理
        self.assertEqual([r.external_id for r in reread_skipped.targets()], [f"F0366-{YEAR}"])

    def test_limit_and_dry_run(self):
        skipped(self.src)
        out = StringIO()
        call_command("reread_skipped", "--dry-run", stdout=out)
        self.assertIn("要重讀的財報：1 份", out.getvalue())
        self.assertFalse(FinancialYear.objects.exists())
        self.assertEqual(self.run_it(limit=0)["done"], 0)

    def test_link_only_from_an_older_rule_is_read_again(self):
        """第一版重讀不認得「受贈收入」只留了連結：讀規則改版後再讀一次，讀過新版的不再讀。"""
        skipped(self.src)
        self.run_it(parsed=EMPTY)
        rec = CrawlRecord.objects.exclude(status="rejected").get()
        payload = {k: v for k, v in rec.payload.items() if k != "reread_rule"}  # 模擬第一版留下的紀錄
        CrawlRecord.objects.filter(pk=rec.pk).update(payload=payload)
        self.assertEqual([r.pk for r in reread_skipped.targets()], [rec.pk])
        self.run_it()
        self.assertEqual(FinancialYear.objects.get(organization=self.org).contributions, 18_632_832)
        self.assertEqual(reread_skipped.targets(), [])
        # 新版規則也讀不到、只留連結的：不再重讀
        CrawlRecord.objects.all().delete()
        skipped(self.src)
        self.run_it(parsed=EMPTY)
        self.assertEqual(reread_skipped.targets(), [])

    def test_link_only_goes_to_claude_once(self):
        """新規則讀不到、只留連結的：加了 Claude 再挑出來讀；Claude 讀過（不論讀到沒）就不再挑，不重複花額度。"""
        skipped(self.src)
        self.run_it(parsed=EMPTY)
        self.assertEqual(reread_skipped.targets(), [])
        self.assertEqual(len(reread_skipped.targets(ai=True)), 1)
        nothing = mock.Mock(return_value=None)
        result = self.run_it(parsed=EMPTY, extractor=nothing)
        self.assertEqual((result["done"], result["link"]), (1, 1))
        nothing.assert_called_once()
        self.assertEqual(reread_skipped.targets(ai=True), [])

    def link_only_before_claude(self, url=VIEW):
        """之前沒帶 Claude 重讀過、只留了連結：帶 Claude 時會再挑出來（LK-340 的起點，跟正式站一樣）。"""
        skipped(self.src, url=url)
        self.run_it(parsed=EMPTY)
        self.assertEqual(len(reread_skipped.targets(ai=True)), 1)

    def assert_handled_once(self, client):
        """Claude 在、但沒有檔可讀：這次只留連結，下次不再挑，也不再多一筆執行紀錄（LK-340）。"""
        ai = mock.Mock()
        with mock.patch("crawling.reread_skipped.orgsite.download_pdf", return_value=None):
            first = reread_skipped.reread(extractor=ai, client=client, out=lambda *_: None)
            runs = CrawlRun.objects.count()
            again = reread_skipped.reread(extractor=ai, client=client, out=lambda *_: None)
        ai.assert_not_called()
        self.assertEqual((first["done"], first["link"]), (1, 1))
        self.assertEqual(reread_skipped.targets(ai=True), [])
        self.assertEqual((again["total"], again["done"]), (0, 0))
        self.assertEqual(CrawlRun.objects.count(), runs)
        newest = CrawlRecord.objects.order_by("-id").first()
        self.assertIs(newest.payload["reread_ai"], False)  # 不是 Claude 讀過，之後查得出來
        self.assertTrue(FinancialYear.objects.get(organization=self.org, year=YEAR).document_url)  # 連結還在

    def test_missing_file_is_handled_once_with_claude(self):
        self.link_only_before_claude()
        self.assert_handled_once(no_rules_client())

    def test_off_limits_file_is_handled_once_with_claude(self):
        self.link_only_before_claude(url="https://npo.example.org/files/r.pdf")
        client = mock.MagicMock()
        client.get.return_value.text = "User-agent: *\nDisallow: /files/\n"
        self.assert_handled_once(client)

    def test_temporary_failures_are_still_picked_with_claude(self):
        """雲端硬碟暫時不行（LK-337）、讀不到規則檔（LK-338）：不能標成處理過，下次還會挑到。"""
        self.link_only_before_claude()
        busy = no_rules_client()
        drive.usage(busy).later.add(orgsite.drive_id(VIEW))
        no_rules = mock.MagicMock()
        no_rules.get.side_effect = OSError("連不上")
        for client in (busy, no_rules):
            with mock.patch("crawling.reread_skipped.orgsite.download_pdf", return_value=None):
                result = reread_skipped.reread(extractor=mock.Mock(), client=client, out=lambda *_: None)
            self.assertEqual((result["total"], result["done"]), (1, 0))
            self.assertEqual(len(reread_skipped.targets(ai=True)), 1)

    def test_dry_run_with_ai_lists_what_ai_would_read(self):
        self.link_only_before_claude()
        for args, count in (((), 0), (("--ai",), 1)):
            out = StringIO()
            call_command("reread_skipped", "--dry-run", *args, stdout=out)
            self.assertIn(f"要重讀的財報：{count} 份", out.getvalue())
