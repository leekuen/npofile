"""Google 雲端硬碟的官方下載服務：成功、不公開、額度用完、沒設金鑰，還有不能退回舊網址。"""

import json
import os
import unittest
from unittest import mock

import httpx

from npofile_crawler import drive, orgsite, twnpos
from npofile_crawler.http import PoliteClient

KEY = "test-key-not-real"
FILE = "1PCjZCfi01ZCTmwDKlndQJ4fAbIWNWH4X"
SHARE = f"https://drive.google.com/file/d/{FILE}/view"
PDF = b"%PDF-1.4 test"
API_HOST = "www.googleapis.com"


def refuse(status, *reasons, details=()):
    return httpx.Response(status, json={"error": {"code": status, "errors": [{"reason": r} for r in reasons],
                                                  "details": [{"reason": r} for r in details]}})


class DriveCase(unittest.TestCase):
    """每個請求都交給 self.answer(request)；沒連網。"""

    key = KEY

    def setUp(self):
        self.requests, self.slept = [], []
        env = {k: v for k, v in os.environ.items() if k != drive.KEY_ENV}
        for patch in (mock.patch.dict(os.environ, {**env, **({drive.KEY_ENV: self.key} if self.key else {})}, clear=True),
                      mock.patch("time.sleep", self.slept.append)):
            patch.start()
            self.addCleanup(patch.stop)
        self.client = self.new_client()

    def new_client(self):
        client = PoliteClient(min_interval=0, retries=0)
        client._client = httpx.Client(transport=httpx.MockTransport(self.handle), follow_redirects=True)
        self.addCleanup(client.close)
        return client

    def handle(self, request):
        self.requests.append(request)
        return self.answer(request)

    def answer(self, request):
        return httpx.Response(200, content=PDF, headers={"content-type": "application/pdf"})

    def hosts(self):
        return {r.url.host for r in self.requests}

    def usage(self):
        return drive.usage(self.client)


class DownloadTests(DriveCase):
    def test_success(self):
        self.assertEqual(orgsite.download_pdf(self.client, SHARE), PDF)
        [request] = self.requests
        self.assertEqual((request.url.host, request.url.path), (API_HOST, f"/drive/v3/files/{FILE}"))
        self.assertEqual(request.url.params["alt"], "media")
        self.assertEqual(request.headers["x-goog-api-key"], KEY)
        self.assertNotIn(KEY, str(request.url))
        self.assertEqual(drive.note(self.client), "雲端硬碟：下載 1 份")

    def test_every_link_form_uses_the_service(self):
        for url in (SHARE, f"https://drive.google.com/open?id={FILE}", f"https://drive.google.com/uc?export=download&id={FILE}",
                    "https://drive.google.com/file/d/abc-1/preview"):
            self.assertEqual(orgsite.download_pdf(self.client, url), PDF)
        self.assertEqual(self.hosts(), {API_HOST})

    def test_redirected_download_host_uses_the_service(self):
        url = f"https://drive.usercontent.google.com/download?id={FILE}&export=download"
        self.assertEqual(orgsite.download_pdf(self.client, url), PDF)
        self.assertEqual(self.hosts(), {API_HOST})

    def test_other_sites_never_get_the_key(self):
        orgsite.download_pdf(self.client, "https://npo.example.org/114.pdf")
        self.assertNotIn("x-goog-api-key", self.requests[0].headers)
        self.assertEqual(drive.note(self.client), "")

    def test_redirect_is_not_followed(self):
        self.answer = lambda r: httpx.Response(302, headers={"location": "https://elsewhere.example.org/x"})
        self.assertIsNone(orgsite.download_pdf(self.client, SHARE))
        self.assertEqual(self.hosts(), {API_HOST})

    def test_not_public(self):
        self.answer = lambda r: refuse(404, "notFound")
        self.assertIsNone(orgsite.download_pdf(self.client, SHARE))
        self.assertFalse(drive.is_later(self.client, FILE))
        self.assertFalse(self.usage().stopped)
        self.assertEqual(drive.note(self.client), "雲端硬碟：不公開或已刪除 1")
        self.assertEqual(self.hosts(), {API_HOST})  # 沒有改用舊網址

    def test_google_refuses_the_file(self):
        self.answer = lambda r: refuse(403, "cannotDownloadAbusiveFile")
        self.assertIsNone(orgsite.download_pdf(self.client, SHARE))
        self.assertEqual((self.usage().refused, self.usage().stopped, self.usage().later), (1, False, set()))

    def test_file_too_big(self):
        self.answer = lambda r: httpx.Response(200, headers={"content-length": str(50 * 1024 * 1024)}, content=PDF)
        self.assertIsNone(orgsite.download_pdf(self.client, SHARE))
        self.assertEqual((self.usage().refused, self.usage().later), (1, set()))

    def test_not_a_pdf(self):
        self.answer = lambda r: httpx.Response(200, content=b"<html>")
        self.assertIsNone(orgsite.download_pdf(self.client, SHARE))

    def test_quota_used_up_waits_then_stops(self):
        self.answer = lambda r: refuse(403, "userRateLimitExceeded")
        self.assertIsNone(orgsite.download_pdf(self.client, SHARE))
        self.assertEqual([s for s in self.slept if s in drive.QUOTA_WAITS], list(drive.QUOTA_WAITS))
        self.assertTrue(drive.is_later(self.client, FILE))
        sent = len(self.requests)
        self.assertIsNone(orgsite.download_pdf(self.client, "https://drive.google.com/file/d/another/view"))
        self.assertEqual(len(self.requests), sent)  # 停了就不再呼叫
        self.assertEqual(drive.note(self.client), "雲端硬碟：下次再試 2（額度用完，這次先停）")
        self.assertEqual(self.hosts(), {API_HOST})

    def test_quota_comes_back_after_waiting(self):
        answers = iter([refuse(429, "rateLimitExceeded"), httpx.Response(200, content=PDF)])
        self.answer = lambda r: next(answers)
        self.assertEqual(orgsite.download_pdf(self.client, SHARE), PDF)
        self.assertEqual(drive.note(self.client), "雲端硬碟：下載 1 份")

    def test_one_file_over_its_own_limit_does_not_stop_the_rest(self):
        self.answer = lambda r: refuse(403, "downloadQuotaExceeded") if FILE in r.url.path else httpx.Response(200, content=PDF)
        self.assertIsNone(orgsite.download_pdf(self.client, SHARE))
        self.assertTrue(drive.is_later(self.client, FILE))
        self.assertEqual(orgsite.download_pdf(self.client, "https://drive.google.com/file/d/another/view"), PDF)

    def test_bad_key_or_service_off_stops_at_once(self):
        for resp, reason in ((refuse(400, "badRequest", details=["API_KEY_INVALID"]), "金鑰無效"),
                             (refuse(403, "accessNotConfigured"), "服務沒啟用，或金鑰限制不允許"),
                             (refuse(403, "dailyLimitExceeded"), "額度用完")):
            with self.subTest(reason=reason):
                self.client, self.requests = self.new_client(), []
                self.answer = lambda r: resp
                with self.assertLogs("npofile_crawler.drive", "WARNING") as logs:
                    orgsite.download_pdf(self.client, SHARE)
                    orgsite.download_pdf(self.client, SHARE)
                self.assertEqual((len(self.requests), self.hosts()), (1, {API_HOST}))
                self.assertIn(reason, drive.note(self.client))
                self.assertNotIn(KEY, "".join(logs.output) + drive.note(self.client))

    def test_strange_failures_stop_only_when_they_keep_coming(self):
        self.answer = lambda r: httpx.Response(403, text="<html>automated queries</html>")
        for n in range(drive.MAX_STRANGE):
            self.assertFalse(self.usage().stopped)
            orgsite.download_pdf(self.client, f"https://drive.google.com/file/d/file{n}/view")
        self.assertTrue(self.usage().stopped)
        self.assertEqual(len(self.usage().later), drive.MAX_STRANGE)
        self.assertIn("Google 認為自動下載太多", drive.note(self.client))
        self.assertEqual(self.hosts(), {API_HOST})  # 被擋也不改用舊網址

    def test_unknown_reasons_never_stop_the_rest(self):
        """同一個組織的好幾份檔都回不認得的原因：每份下次再試，後面的照讀。"""
        self.answer = lambda r: refuse(403, "somethingNew") if "/odd" in r.url.path else httpx.Response(200, content=PDF)
        for n in range(drive.MAX_STRANGE + 2):
            self.assertIsNone(orgsite.download_pdf(self.client, f"https://drive.google.com/file/d/odd{n}/view"))
        self.assertEqual(orgsite.download_pdf(self.client, SHARE), PDF)
        self.assertEqual(drive.note(self.client), "雲端硬碟：下載 1 份、下次再試 5（HTTP 403 somethingNew）")

    def test_connection_failure_is_later(self):
        def answer(request):
            raise httpx.ConnectTimeout("慢")
        self.answer = answer
        self.assertIsNone(orgsite.download_pdf(self.client, SHARE))
        self.assertTrue(drive.is_later(self.client, FILE))

    def test_donor_list_spreadsheet(self):
        """清冊是試算表檔：官方服務給的檔案類型照樣交給清冊讀法判斷。"""
        kind = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        self.answer = lambda r: httpx.Response(200, content=b"PK..", headers={"content-type": kind})
        d = orgsite.DocLink(114, orgsite.LIST_PREFIX + "received", "114年度受贈名單", SHARE, "")
        with mock.patch.object(orgsite.annual_donors, "parse", return_value=None) as parse:
            self.assertEqual(orgsite.download_list(self.client, d), [])
        parse.assert_called_once_with(SHARE, b"PK..", kind)
        self.assertEqual(self.hosts(), {API_HOST})

    def test_donor_list_not_available(self):
        self.answer = lambda r: refuse(404, "notFound")
        d = orgsite.DocLink(114, orgsite.LIST_PREFIX + "received", "114年度受贈名單", SHARE, "")
        self.assertEqual(orgsite.download_list(self.client, d), [])


class NoKeyTests(DriveCase):
    """沒設金鑰：請求跟以前一模一樣（使用者 2026-12-26 決定），執行紀錄寫一句。"""

    key = ""

    def test_same_request_as_before(self):
        self.assertEqual(orgsite.download_pdf(self.client, SHARE), PDF)
        self.assertEqual([str(r.url) for r in self.requests], [f"https://drive.google.com/uc?export=download&id={FILE}"])
        self.assertNotIn("x-goog-api-key", self.requests[0].headers)
        self.assertEqual(drive.note(self.client), "雲端硬碟：沒設金鑰，用舊方式讀 1 次")

    def test_twnpos_same_requests_as_before(self):
        self.answer = lambda r: httpx.Response(200, text="<html></html>")
        self.assertEqual(twnpos.list_reports(self.client, "https://drive.google.com/drive/folders/FOLDER12345"), [])
        self.assertIsNone(twnpos.download(self.client, FILE))
        self.assertEqual([str(r.url) for r in self.requests],
                         ["https://drive.google.com/embeddedfolderview?id=FOLDER12345",
                          f"https://drive.google.com/uc?export=download&id={FILE}"])


class FolderTests(DriveCase):
    def test_pages_shortcuts_and_google_files(self):
        first = {"nextPageToken": "T2", "files": [
            {"id": "A", "name": "113_financial-report_A0364.pdf", "mimeType": "application/pdf"},
            {"id": "D", "name": "說明", "mimeType": "application/vnd.google-apps.document"}]}
        second = {"files": [{"id": "S", "name": "114_financial-report_A0364.pdf", "mimeType": drive.SHORTCUT,
                             "shortcutDetails": {"targetId": "B", "targetMimeType": "application/pdf"}}]}
        self.answer = lambda r: httpx.Response(200, json=second if r.url.params.get("pageToken") == "T2" else first)
        self.assertEqual(drive.list_folder(self.client, "FOLDER12345"),
                         [("A", "113_financial-report_A0364.pdf"), ("B", "114_financial-report_A0364.pdf")])
        self.assertEqual(self.requests[0].url.params["q"], "'FOLDER12345' in parents and trashed = false")
        self.assertEqual(self.hosts(), {API_HOST})

    def test_empty_folder_shows_in_the_note(self):
        self.answer = lambda r: httpx.Response(200, json={"files": []})
        self.assertEqual(drive.list_folder(self.client, "FOLDER12345"), [])
        self.assertEqual(drive.note(self.client), "雲端硬碟：資料夾裡沒有檔案 1")


class TwnposTests(DriveCase):
    """自律聯盟：暫時下載不到的不能記成收過，不然之後永遠不再下載。"""

    ORGS = [("10000364", "社團法人範例協會")]

    def setUp(self):
        super().setUp()
        self.file_answer = lambda: httpx.Response(200, content=PDF)

    def answer(self, request):
        url = str(request.url)
        if "api.oen.tw" in url:
            return httpx.Response(200, json={"data": {"articles": [
                {"id": "M2", "title": "社團法人範例協會", "subtitle": "會員編號：A0364"}]}, "paging": {"next": None}})
        if "/team/M2" in url:
            return httpx.Response(200, json={"post": {"i18nData": {"sections": [{"type": "callToAction", "content": {
                "text": "瀏覽財務報告", "link": "https://drive.google.com/drive/folders/FOLDER12345"}}]}}})
        if request.url.path == "/drive/v3/files":
            return httpx.Response(200, content=json.dumps({"files": [
                {"id": f"F{y}", "name": f"{y}_financial-report_A0364.pdf", "mimeType": "application/pdf"} for y in (113, 114)]}))
        return self.file_answer()

    def fetch(self):
        values = {"donation": 1000, "income_total": 2000, "expense_total": 1500, "method": "文字"}
        with mock.patch.object(twnpos, "parse_report", return_value=values):
            return list(twnpos.fetch(self.client, since_roc=111, orgs=self.ORGS))

    def test_reads_through_the_service(self):
        items = self.fetch()
        self.assertEqual([(i.external_id, i.data["contributions"]) for i in items], [("A0364-114", 1000), ("A0364-113", 1000)])
        self.assertEqual(items[0].source_url, "https://drive.google.com/file/d/F114/view")
        self.assertNotIn("drive.google.com", self.hosts())

    def test_quota_used_up_is_retried_next_time(self):
        self.file_answer = lambda: refuse(403, "rateLimitExceeded")
        self.assertEqual(self.fetch(), [])
        self.assertEqual(drive.note(self.client), "雲端硬碟：下次再試 1（額度用完，這次先停）")
        self.client = self.new_client()  # 下一次執行
        self.file_answer = lambda: httpx.Response(200, content=PDF)
        self.assertEqual(len(self.fetch()), 2)

    def test_one_busy_file_is_skipped_and_the_rest_read(self):
        answers = iter([refuse(403, "downloadQuotaExceeded"), httpx.Response(200, content=PDF)])
        self.file_answer = lambda: next(answers)
        self.assertEqual([i.external_id for i in self.fetch()], ["A0364-113"])

    def test_gone_file_keeps_the_link(self):
        self.file_answer = lambda: refuse(404, "notFound")
        self.assertEqual([i.data["contributions"] for i in self.fetch()], [None, None])


if __name__ == "__main__":
    unittest.main()
