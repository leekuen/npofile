"""組織在工具包貼報告網址（LK-106）：送件 API、防內網、讀 PDF／網頁、進待審核、核准上架。"""

from types import SimpleNamespace
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from npofile_crawler import drive, financials, orgsite
from rest_framework.test import APIClient

from community.models import OrgSubmission
from crawling import org_submissions
from crawling.ingest import apply_records
from crawling.models import CrawlerSource, CrawlRecord, CrawlRun, ReportReadAttempt
from crawling.tests.http_fakes import http_error
from orgs import period
from orgs.models import OrgDocument, Organization

UBN = "00968297"
SITE = "https://npo.example.org"
YEAR = period.today().year - 1911 - 1  # 去年


class FakeResp(SimpleNamespace):
    pass


class FakeClient:
    """網址 → (content-type, 內容)；沒列的網址丟例外（當作 404）。"""

    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def request(self, method, url, **kw):
        self.calls.append((method, url))
        if url not in self.pages:
            raise http_error(url)
        if isinstance(self.pages[url], Exception):
            raise self.pages[url]
        ctype, text = self.pages[url]
        return FakeResp(url=url, text=text, headers={"content-type": ctype})

    def get(self, url, **kw):
        return self.request("GET", url)


def public(*_a, **_k):
    return None


class SubmitApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(ubn=UBN, name="財團法人測試基金會", website=f"{SITE}/")
        self.client = APIClient()

    def post(self, **data):
        body = {"url": f"{SITE}/files/report.pdf", "kind": "work", "year": YEAR, **data}
        return self.client.post(f"/api/orgs/{UBN}/submissions", body, format="json")

    def test_creates_queued_submission(self):
        r = self.post(contact="staff@npo.example.org", note="去年的成果報告")
        self.assertEqual(r.status_code, 201)
        sub = OrgSubmission.objects.get()
        self.assertEqual((sub.organization, sub.status, sub.year), (self.org, "queued", YEAR))

    def test_rejects_bad_input(self):
        self.assertEqual(self.post(url="ftp://x.org/a.pdf").status_code, 400)
        self.assertEqual(self.post(year=period.since_roc_year() - 1).status_code, 400)
        self.assertEqual(self.post(contact="不是email").status_code, 400)
        self.assertEqual(self.client.post("/api/orgs/99999999/submissions", {}, format="json").status_code, 404)
        self.assertFalse(OrgSubmission.objects.exists())

    def test_honeypot_not_saved(self):
        self.assertEqual(self.post(website="spam").status_code, 201)
        self.assertFalse(OrgSubmission.objects.exists())

    def test_requires_csrf(self):
        c = APIClient(enforce_csrf_checks=True)
        r = c.post(f"/api/orgs/{UBN}/submissions", {"url": f"{SITE}/a.pdf", "kind": "work", "year": YEAR}, format="json")
        self.assertEqual(r.status_code, 403)


class CheckPublicTests(TestCase):
    def test_internal_addresses_refused(self):
        for url in ("http://127.0.0.1/", "http://localhost:8000/admin/", "http://10.0.0.5/a.pdf",
                    "http://169.254.169.254/latest/", "http://[::1]/", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(org_submissions.UnsafeURL):
                org_submissions.check_public(url)

    def test_public_address_ok(self):
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("140.112.8.116", 443))]):
            org_submissions.check_public("https://www.ntu.edu.tw/")

    def test_dns_rebinding_refused_at_connect(self):
        """LK-155：先查 DNS 是公網（check_public 與轉址檢查都過），真正連線時再查變成 127.0.0.1 → 不連、記失敗。"""
        org = Organization.objects.create(ubn=UBN, name="財團法人測試基金會")
        sub = OrgSubmission.objects.create(organization=org, url="http://rebind.example.org/report", kind="work", year=YEAR)
        asked = []

        def resolver(host, port, *a, **kw):
            asked.append(host)
            ip = "140.112.8.116" if len(asked) <= 2 else "127.0.0.1"  # 前兩次：check_public、請求前的檢查
            return [(2, 1, 6, "", (ip, port))]

        with mock.patch("socket.getaddrinfo", side_effect=resolver),                 mock.patch("httpcore.SyncBackend.connect_tcp", side_effect=AssertionError("不該連出去")) as connect:
            with org_submissions.safe_client() as client:
                org_submissions.process(sub, client)
        sub.refresh_from_db()
        self.assertEqual(sub.status, "failed")
        self.assertIn("ConnectError", sub.result)
        self.assertEqual(len(asked), 3)
        connect.assert_not_called()


@override_settings(REPORT_NOTIFY_EMAIL=["admin@example.com"], EMAIL_HOST="smtp.example.com",
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
@mock.patch("crawling.org_submissions.check_public", public)
class ReadTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn=UBN, name="財團法人測試基金會", website=f"{SITE}/")

    def submit(self, url, kind="work", **kw):
        return OrgSubmission.objects.create(organization=self.org, url=url, kind=kind, year=YEAR, **kw)

    def run_queue(self, pages):
        fake = FakeClient(pages)
        with mock.patch("crawling.org_submissions.safe_client", return_value=mock.MagicMock(
                __enter__=lambda s: fake, __exit__=lambda *a: None)):
            call_command("read_org_submissions", stdout=mock.MagicMock())
        return fake

    def test_pdf_goes_to_review_then_approve_publishes(self):
        pdf = f"{SITE}/files/report.pdf"
        sub = self.submit(pdf, note="", contact="staff@npo.example.org")
        self.run_queue({pdf: ("application/pdf", "")})
        sub.refresh_from_db()
        self.assertEqual((sub.status, sub.found), ("read", 1))
        rec = CrawlRecord.objects.get()
        self.assertEqual((rec.source.key, rec.status, rec.kind), ("org_submit", "pending", "document"))
        self.assertEqual(rec.payload["title"], f"{YEAR}年度工作／成果報告")
        self.assertIn(f"組織提供 #{sub.pk}", rec.review_note)
        self.assertFalse(OrgDocument.objects.exists())  # 還沒核准，不上架
        self.assertFalse(CrawlerSource.objects.get(key="org_submit").auto_approve)
        # 管理員收到信，回覆會寄給組織
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].reply_to, ["staff@npo.example.org"])
        self.assertIn("待審核", mail.outbox[0].body)

        apply_records([rec], CrawlRecord.Status.APPROVED)
        d = OrgDocument.objects.get()
        self.assertEqual((d.year, d.kind, d.url, d.source_name), (YEAR, "work", pdf, "組織提供"))

    def test_pdf_title_ignores_note(self):
        """補充說明不當標題、只進審核備註（LK-273）。"""
        pdf = f"{SITE}/files/fin.pdf"
        self.submit(pdf, kind="financial", note="請幫我更新")
        self.run_queue({pdf: ("application/pdf", "")})
        rec = CrawlRecord.objects.get(kind="document")
        self.assertEqual(rec.payload["title"], f"{YEAR}年度財務報告")
        self.assertIn("說明：請幫我更新", rec.review_note)

    def test_page_finds_reports_on_it(self):
        page = f"{SITE}/disclosure"
        html = (f'<html><head><title>資訊公開</title></head><body>'
                f'<a href="/files/{YEAR}fin.pdf">{YEAR}年度財務報告</a>'
                f'<a href="/files/{YEAR}work.pdf">{YEAR}年度工作報告</a></body></html>')
        sub = self.submit(page, kind="financial")
        self.run_queue({page: ("text/html", html)})
        sub.refresh_from_db()
        urls = sorted(r.payload["url"] for r in CrawlRecord.objects.all())
        self.assertEqual(urls, [f"{SITE}/files/{YEAR}fin.pdf", f"{SITE}/files/{YEAR}work.pdf"])  # 網頁本身不收
        self.assertEqual(sub.found, 2)

    def test_work_submission_still_reads_split_income_statement(self):
        """LK-214：組織選「工作」，那一頁有拆開的財報檔照樣讀數字——挑收支表；同一份讀過就不再讀。"""
        page = f"{SITE}/articles/3174"
        html = (f'<html><head><title>{YEAR}年度工作報告與財務報告</title></head><body>'
                f'<a href="/files/{YEAR}-net.pdf">{YEAR}年度淨值變動決算表</a>'
                f'<a href="/files/{YEAR}-bs.pdf">{YEAR}年度資產負債表</a>'
                f'<a href="/files/{YEAR}-ie.pdf">{YEAR}年度收支營運決算表</a>'
                f'<a href="/files/{YEAR}-work.pdf">{YEAR}年度工作報告</a></body></html>')
        calls = []

        def extractor(pdf, year, title, org):
            calls.append(title)
            return {"year": year, "total_revenue": 24_372_487, "total_expenses": 32_122_819}

        self.submit(page, kind="work")
        with mock.patch("crawling.org_submissions.orgsite_targets.extractor", return_value=extractor), \
                mock.patch("crawling.org_submissions.orgsite.download_pdf", return_value=b"%PDF-1.4"):
            self.run_queue({page: ("text/html", html)})
            self.assertEqual(calls, [f"{YEAR}年度收支營運決算表"])
            fin = CrawlRecord.objects.get(kind="financial")
            self.assertEqual((fin.status, fin.payload["document_url"], fin.payload["total_expenses"]),
                             ("pending", f"{SITE}/files/{YEAR}-ie.pdf", 32_122_819))

            self.submit(page, kind="work")  # 再送一次：那份讀過了，不再花一次讀
            self.run_queue({page: ("text/html", html)})
            self.assertEqual(len(calls), 1)

    def test_not_whole_report_keeps_document_and_says_why(self):
        """LK-323：組織貼的是據點的報表：報告照樣送審，數字不帶，結果寫明原因；之後官網爬蟲也不再讀這份。"""
        pdf = f"{SITE}/files/unit.pdf"

        def extractor(content, year, title, org):
            extractor.last_outcome, extractor.last_note = financials.PARTIAL, "附設機構或據點的報告：某日照中心"
            return None
        extractor.last_outcome = extractor.last_note = ""
        sub = self.submit(pdf, kind="financial")
        with mock.patch("crawling.org_submissions.orgsite_targets.extractor", return_value=extractor), \
                mock.patch("crawling.org_submissions.orgsite.download_pdf", return_value=b"%PDF-1.4"):
            self.run_queue({pdf: ("application/pdf", "")})
        sub.refresh_from_db()
        self.assertEqual(list(CrawlRecord.objects.values_list("kind", flat=True)), ["document"])
        self.assertEqual(sub.result, f"讀到 1 筆，1 筆進待審核；「{YEAR}年度財務報告」的數字沒採用（附設機構或據點的報告：某日照中心）")
        self.assertEqual(list(ReportReadAttempt.objects.values_list("ubn", "url", "result")), [(self.org.ubn, pdf, "partial")])

    def test_pasted_drive_download_link_is_checked_on_the_share_page(self):
        """LK-337：有金鑰時，貼來的 /uc 下載網址改從分享頁確認，不碰規則檔不准的下載網址。"""
        file_id = "1PCjZCfi01ZCTmwDKlndQJ4fAbIWNWH4X"
        share = f"https://drive.google.com/file/d/{file_id}/view"
        sub = mock.Mock(url=f"https://drive.google.com/uc?export=download&id={file_id}", year=YEAR, kind="financial",
                        organization=self.org, get_kind_display=lambda: "財務報告")
        for key, opened in (("test-key", share), ("", sub.url)):
            with mock.patch.dict("os.environ", {"GOOGLE_DRIVE_API_KEY": key}), \
                    mock.patch("crawling.org_submissions.check_public"), \
                    mock.patch("crawling.org_submissions.orgsite._final_url", return_value=share) as final:
                org_submissions.read(sub, mock.Mock())
            self.assertEqual(final.call_args.args[1], opened)

    def test_drive_file_not_available_now_says_so(self):
        """LK-337：雲端硬碟暫時下載不到：報告照樣送審，結果寫明數字還沒讀。"""
        url = "https://drive.google.com/file/d/1PCjZCfi01ZCTmwDKlndQJ4fAbIWNWH4X/view"
        sub = self.submit(url, kind="financial")

        def later(client, _url):
            drive.usage(client).later.add("1PCjZCfi01ZCTmwDKlndQJ4fAbIWNWH4X")

        with mock.patch("crawling.org_submissions.orgsite_targets.extractor", return_value=mock.Mock()), \
                mock.patch("crawling.org_submissions.orgsite.download_pdf", side_effect=later):
            self.run_queue({url: ("text/html", "")})
        sub.refresh_from_db()
        self.assertEqual(list(CrawlRecord.objects.values_list("kind", flat=True)), ["document"])
        self.assertIn("在雲端硬碟，暫時下載不到，還沒讀數字", sub.result)

    def test_pasted_file_is_opened_whatever_the_rules_say(self):
        """LK-329：貼上的那一個網址是請我們看的，照開、照讀數字。"""
        pdf = f"{SITE}/files/fin.pdf"
        sub = self.submit(pdf, kind="financial")
        extractor = mock.Mock(return_value={"year": YEAR, "total_revenue": 5})
        with mock.patch("crawling.org_submissions.orgsite_targets.extractor", return_value=extractor), \
                mock.patch("crawling.org_submissions.orgsite.download_pdf", return_value=b"%PDF-1.4") as download:
            self.run_queue({f"{SITE}/robots.txt": ("text/plain", "User-agent: *\n\nDisallow: /\n"), pdf: ("application/pdf", "")})
        sub.refresh_from_db()
        self.assertEqual((sub.status, sub.found), ("read", 2))
        self.assertEqual([c.args[1] for c in download.call_args_list], [pdf])

    def test_pasted_page_opens_but_files_on_it_follow_the_rules(self):
        """LK-329：貼上的網頁照開；從那頁找到的檔，不准程式打開的只列標題和連結，同一年准的那份照讀。"""
        page = f"{SITE}/files/disclosure"
        html = (f'<html><head><title>資訊公開</title></head><body><a href="/files/fin.pdf">{YEAR}年度財務報告</a>'
                f'<a href="/open/annual.pdf">{YEAR}年度年報</a></body></html>')
        self.submit(page, kind="financial")
        extractor = mock.Mock(return_value={"year": YEAR, "total_revenue": 5})
        with mock.patch("crawling.org_submissions.orgsite_targets.extractor", return_value=extractor), \
                mock.patch("crawling.org_submissions.orgsite.download_pdf", return_value=b"%PDF-1.4") as download:
            fake = self.run_queue({f"{SITE}/robots.txt": ("text/plain", "User-agent: *\n\nDisallow: /files/\n"),
                                   page: ("text/html", html)})
        self.assertIn(("GET", page), fake.calls)
        self.assertEqual(sorted(r.payload["url"] for r in CrawlRecord.objects.filter(kind="document")),
                         [f"{SITE}/files/fin.pdf", f"{SITE}/open/annual.pdf"])
        self.assertEqual([c.args[1] for c in download.call_args_list], [f"{SITE}/open/annual.pdf"])
        self.assertEqual([u for _, u in fake.calls if u.endswith("fin.pdf")], [])

    def test_files_on_a_host_whose_rules_cannot_be_read_wait(self):
        """LK-338：貼上的網頁照開；頁裡的檔放在這次讀不到規則檔的主機：照收、不下載，也不改讀同一年的別份。"""
        page, host = f"{SITE}/files/disclosure", "https://files.example.org"
        html = (f'<html><head><title>資訊公開</title></head><body><a href="{host}/fin.pdf">{YEAR}年度財務報告</a>'
                f'<a href="/open/annual.pdf">{YEAR}年度年報</a></body></html>')
        sub = self.submit(page, kind="financial")
        extractor = mock.Mock(return_value={"year": YEAR, "total_revenue": 5})
        with mock.patch("crawling.org_submissions.orgsite_targets.extractor", return_value=extractor), \
                mock.patch("crawling.org_submissions.orgsite.download_pdf", return_value=b"%PDF-1.4") as download:
            self.run_queue({f"{host}/robots.txt": http_error(host, 500), page: ("text/html", html)})
        download.assert_not_called()
        sub.refresh_from_db()
        self.assertEqual(sorted(r.payload["url"] for r in CrawlRecord.objects.all()), [f"{host}/fin.pdf", f"{SITE}/open/annual.pdf"])
        self.assertIn(orgsite.ROBOTS_UNREAD, sub.result)
        self.assertFalse(ReportReadAttempt.objects.exists())

    def test_web_report_page_itself(self):
        page = f"{SITE}/{YEAR}-impact"
        html = f"<html><head><title>{YEAR}年度影響力報告｜測試基金會</title></head><body>服務了 300 人</body></html>"
        self.submit(page, kind="annual")
        self.run_queue({page: ("text/html", html)})
        rec = CrawlRecord.objects.get()
        self.assertEqual((rec.payload["url"], rec.payload["doc_kind"]), (page, "annual"))
        self.assertIn("影響力報告", rec.payload["title"])

    def test_homepage_itself_not_a_report(self):
        page = f"{SITE}/"
        sub = self.submit(page)
        self.run_queue({page: ("text/html", "<html><head><title>測試基金會</title></head><body>歡迎</body></html>")})
        sub.refresh_from_db()
        self.assertEqual((sub.status, CrawlRecord.objects.count()), ("nothing", 0))
        self.assertEqual(len(mail.outbox), 1)  # 沒找到也通知，管理員可以聯絡組織

    def test_other_domain_flagged_and_unreachable_failed(self):
        pdf = "https://drive.example.com/x/report.pdf"
        self.submit(pdf)
        bad = self.submit(f"{SITE}/gone.pdf")
        self.run_queue({pdf: ("application/pdf", "")})
        self.assertIn("網域跟登記官網", CrawlRecord.objects.get().review_note)
        bad.refresh_from_db()
        self.assertEqual(bad.status, "failed")
        self.assertIn("讀不到", bad.result)

    def test_already_on_site_skipped_unless_kind_differs(self):
        pdf = f"{SITE}/files/{YEAR}work-fin.pdf"
        OrgDocument.objects.create(organization=self.org, year=YEAR, kind="financial", title="工作報告及財務報告", url=pdf)
        same = self.submit(pdf, kind="financial")
        self.run_queue({pdf: ("application/pdf", "")})
        same.refresh_from_db()
        self.assertEqual((same.found, CrawlRecord.objects.count()), (0, 0))
        self.assertIn("本站已經有", same.result)

        other = self.submit(pdf, kind="work")  # 組織說這份也是工作報告
        self.run_queue({pdf: ("application/pdf", "")})
        rec = CrawlRecord.objects.get()
        self.assertEqual(rec.payload["doc_kind"], "work")
        self.assertIn("本站目前把這份歸成「財務報告」", rec.review_note)

    def test_resubmit_same_report_not_duplicated(self):
        pdf = f"{SITE}/files/report.pdf"
        self.submit(pdf)
        self.run_queue({pdf: ("application/pdf", "")})
        again = self.submit(pdf)
        self.run_queue({pdf: ("application/pdf", "")})
        again.refresh_from_db()
        self.assertEqual(CrawlRecord.objects.count(), 1)
        self.assertIn("沒有新的要審", again.result)

    def test_unsafe_url_never_fetched(self):
        sub = self.submit("http://127.0.0.1/a.pdf")
        with mock.patch("crawling.org_submissions.check_public", side_effect=org_submissions.UnsafeURL("網址指向內部網路，不讀")):
            fake = self.run_queue({})
        sub.refresh_from_db()
        self.assertEqual((sub.status, fake.calls), ("failed", []))


class CrawlAllSkipsTests(TestCase):
    def test_crawl_all_does_not_run_org_submit(self):
        src = org_submissions.source()
        src.enabled = True  # 就算管理員把它打開，crawl all 也不跑
        src.save()
        CrawlerSource.objects.exclude(key="org_submit").update(enabled=False)
        call_command("crawl", "all", stdout=mock.MagicMock())
        self.assertFalse(CrawlRun.objects.filter(source__key="org_submit").exists())
