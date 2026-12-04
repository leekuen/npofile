"""管理員登記的清冊網址（LK-111）：找頁上的清冊、方向以檔案為準、看不出方向不收、已收過的不再下載、個人獎助不留。"""

import unittest
from pathlib import Path

from npofile_crawler import donor_list_urls as dlu
from npofile_crawler import orgsite

from test_orgsite import FakeClient

FX = Path(__file__).parent / "fixtures"
PAGE = "https://charity.example.org/about/donation-list/"
RECEIVE_PDF = (FX / "moe_receive_scsb_113.pdf").read_bytes()  # 標題寫「接受」
PAY_PDF = (FX / "moe_pay_lingtung_113.pdf").read_bytes()  # 標題看不出方向；大多是學生獎助學金
HTML = """<html><body><h2>補助及捐贈清冊</h2><ul>
<li><a href="/files/2025.pdf">2025年度 補助及捐贈清冊</a></li>
<li><a href="/files/113pay.pdf">113年支付獎助、捐贈名單清冊</a></li>
<li><a href="/files/2024.pdf">2024年度 補助及捐贈清冊</a></li>
<li><a href="/files/113-12.pdf">113年12月份捐款芳名錄</a></li>
<li><a href="/files/113report.pdf">113年度工作報告</a></li>
<li><a href="/files/2019.pdf">2019年度 補助及捐贈清冊</a></li>
</ul></body></html>"""


def client():
    return FakeClient({
        PAGE: HTML,
        "https://charity.example.org/files/2025.pdf": RECEIVE_PDF,
        "https://charity.example.org/files/113pay.pdf": PAY_PDF,
        "https://charity.example.org/files/2024.pdf": PAY_PDF,
        "https://charity.example.org/files/2019.pdf": PAY_PDF,
    })


class FindListsTests(unittest.TestCase):
    maxDiff = None

    def test_lists_on_page_including_unknown_direction(self):
        got = {(d.year, d.doc_kind, d.url.rsplit("/", 1)[-1]) for d in dlu.find_lists(HTML, PAGE)}
        self.assertEqual(got, {
            (114, "donor_unknown", "2025.pdf"), (113, "donor_unknown", "2024.pdf"), (108, "donor_unknown", "2019.pdf"),
            (113, "donor_pay", "113pay.pdf"),
        })  # 每月芳名錄、工作報告不收


    def test_hints_from_link_words_and_page_title(self):
        html = """<html><head><title>捐款芳名錄</title></head><body>
        <a href="/f/114a.pdf">民國114年度受助單位清單</a><a href="/f/114b.pdf">民國114年度捐助單位清單</a>
        <a href="/f/114c.pdf">114年度</a><a href="/f/114plan.pdf">115年度工作計畫</a><a href="/f/114fin.pdf">114年度 財報</a>
        <a href="List.aspx?fid=1">113年度獎助捐贈名單</a></body></html>"""
        got = {(d.year, d.doc_kind, d.url.rsplit("/", 1)[-1]) for d in dlu.find_lists(html, PAGE)}
        self.assertEqual(got, {
            (114, "donor_pay", "114a.pdf"), (114, "donor_receive", "114b.pdf"),
            (114, "donor_receive", "114c.pdf"),  # 連結只寫年度：看頁面標題「捐款芳名錄」
            (113, "donor_pay", "List.aspx?fid=1"),  # 同站的下載程式，連結字寫明是名單
        })  # 工作計畫、財報不收

    def test_big5_page_without_charset_header(self):
        html = '<html><head><meta http-equiv="Content-Type" content="text/html; charset=big5"></head><body>'                '<a href="108年捐款人資訊.pdf"></a></body></html>'

        class Big5Resp:
            content = html.encode("cp950")
            text = content.decode("utf-8", errors="replace")  # httpx 沒有編碼時當 UTF-8 解：亂碼
            headers = {"content-type": "text/html"}

        self.assertIn("108年捐款人資訊.pdf", dlu.html_text(Big5Resp()))


class FetchTests(unittest.TestCase):
    def test_direction_from_file_or_link_and_unknown_skipped(self):
        c = client()
        items = list(dlu.fetch(c, since_roc=110, list_urls=[("12345678", PAGE)]))
        got = {i.data["url"].rsplit("/", 1)[-1]: i.data for i in items}
        # 2025.pdf：連結看不出方向，檔案標題是「接受」→ 收；2024.pdf：檔案也看不出 → 不收（不猜）
        self.assertEqual(set(got), {"2025.pdf", "113pay.pdf"})
        self.assertEqual(got["2025.pdf"]["direction"], "receive")
        self.assertEqual(got["113pay.pdf"]["direction"], "pay")
        self.assertTrue(all(i.ubn == "12345678" for i in items))
        self.assertNotIn("https://charity.example.org/files/2019.pdf", c.requested)  # 太舊的不下載

    def test_individual_scholarships_leave_no_rows(self):
        items = list(dlu.fetch(client(), since_roc=110, list_urls=[("12345678", PAGE)]))
        pay = next(i.data for i in items if i.data["direction"] == "pay")
        self.assertTrue(all(r["kind"] in ("group", "company") for r in pay["rows"]))
        self.assertEqual(pay["summary"]["small_individual_count"], 10)  # 學生只留人數與金額

    def test_have_skips_download(self):
        c = client()
        have = {orgsite.url_id("https://charity.example.org/files/2025.pdf"),
                orgsite.url_id("https://charity.example.org/files/113pay.pdf")}
        items = list(dlu.fetch(c, since_roc=110, list_urls=[("12345678", PAGE)], have=have))
        self.assertEqual(items, [])
        self.assertNotIn("https://charity.example.org/files/2025.pdf", c.requested)

    def test_have_under_other_org_refetched_with_site_reader(self):
        """LK-124 修正：玉山文教的清冊先用通用讀法記在玉山志工名下（同來源收過），之後文教設了站別讀法——
        記在別的組織名下的檔要重新下載、交給文教；已經記在自己名下的照舊不下載；沒指定讀法的照舊不動。"""
        from unittest import mock

        from npofile_crawler import donor_list_sites

        f2025 = orgsite.url_id("https://charity.example.org/files/2025.pdf")
        f113 = orgsite.url_id("https://charity.example.org/files/113pay.pdf")
        have = {f2025, f113}
        owners = {f2025: {"00000033"}, f113: {"12345678"}}  # 2025 記在志工名下、113 已在自己名下
        site = donor_list_sites.SiteReader("測試", lambda c, url, ubn: dlu.find_lists(c.get(url).text, url))
        with mock.patch.dict(donor_list_sites.READERS, {"fake": site}):
            c = client()
            items = list(dlu.fetch(c, since_roc=110, list_urls=[("12345678", PAGE, "fake")], have=have, have_ubns=owners))
            self.assertEqual([(i.ubn, i.data["url"], i.data["reader"]) for i in items],
                             [("12345678", "https://charity.example.org/files/2025.pdf", "fake")])
            self.assertNotIn("https://charity.example.org/files/113pay.pdf", c.requested)
            # 同一輪後面再遇到同一份檔（例：志工那一列）不再下載
            c = client()
            items = list(dlu.fetch(c, since_roc=110, have=have, have_ubns=owners,
                                   list_urls=[("12345678", PAGE, "fake"), ("00000033", PAGE, "fake")]))
            self.assertEqual(len([i for i in items if i.data["url"].endswith("2025.pdf")]), 1)
        c = client()  # 通用讀法：收過就不下載，不管記在誰名下
        self.assertEqual(list(dlu.fetch(c, since_roc=110, list_urls=[("12345678", PAGE)], have=have, have_ubns=owners)), [])

    def test_url_is_the_file_itself(self):
        url = "https://charity.example.org/files/113年支付獎助清冊.pdf"
        c = FakeClient({url: PAY_PDF})
        items = list(dlu.fetch(c, list_urls=[("12345678", url)]))
        self.assertEqual([(i.data["year"], i.data["direction"]) for i in items], [(113, "pay")])  # 檔案看不出方向：照網址
        c = FakeClient({url: RECEIVE_PDF})
        items = list(dlu.fetch(c, list_urls=[("12345678", url)]))
        self.assertEqual([(i.data["year"], i.data["direction"]) for i in items], [(113, "receive")])

    def test_broken_site_does_not_stop_others(self):
        c = client()
        items = list(dlu.fetch(c, since_roc=110, list_urls=[("1", "https://down.example.org/"), ("2", PAGE)], limit=2))
        self.assertEqual({i.ubn for i in items}, {"2"})


if __name__ == "__main__":
    unittest.main()
