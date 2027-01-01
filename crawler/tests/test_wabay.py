import unittest
from datetime import date
from pathlib import Path

import httpx

from npofile_crawler import wabay

FX = Path(__file__).parent / "fixtures"


def read(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


class ParseProjectTests(unittest.TestCase):
    def test_monthly_project_records_one_time_amount_separately(self):
        p = wabay.parse_project(read("wabay_project_monthly.html"), "twsma")
        self.assertEqual(p.name, "第二扇窗｜SMA 病友全方位支持計畫")
        self.assertEqual(p.proposer, "社團法人台灣生命之窗慈善協會")
        self.assertEqual(p.ubn, "88114366")
        self.assertEqual(p.raised, 4831060)      # 單次贊助，不是「已募集 683,037／月」
        self.assertEqual(p.monthly, 280449)
        self.assertIsNone(p.target)              # 目標是每月的，不記成預募金額
        self.assertEqual(p.backers, 2328)
        self.assertEqual(p.start_date, date(2026, 9, 24))
        self.assertEqual(p.end_date, date(2026, 12, 25))
        self.assertFalse(p.long_term)
        self.assertEqual(p.tags, ["公益"])

    def test_one_time_long_term_project(self):
        p = wabay.parse_project(read("wabay_project_longterm.html"), "read")
        self.assertEqual(p.ubn, "93463379")
        self.assertEqual(p.target, 500000)
        self.assertEqual(p.raised, 156046)
        self.assertIsNone(p.monthly)
        self.assertEqual(p.backers, 48)
        self.assertTrue(p.long_term)
        self.assertIsNone(p.end_date)
        self.assertEqual(p.start_date, date(2025, 8, 8))
        self.assertEqual(p.tags, ["公益", "出版", "文化"])

    def test_monthly_long_term_uses_legal_proposer_name(self):
        p = wabay.parse_project(read("wabay_project_monthly_longterm.html"), "fluffylove")
        self.assertEqual(p.proposer, "解脫協會")  # 團隊顯示名稱是「毛孩樂土」，提案者名稱才是登記的
        self.assertEqual(p.ubn, "42521621")
        self.assertEqual(p.raised, 9155108)
        self.assertEqual(p.monthly, 618435)
        self.assertEqual(p.backers, 10240)
        self.assertTrue(p.long_term)

    def test_company_project_still_parses(self):
        p = wabay.parse_project(read("wabay_project_company.html"), "newsveg-tw2027")
        self.assertEqual(p.ubn, "52962610")
        self.assertEqual(p.raised, 1197897)
        self.assertEqual(p.end_date, date(2026, 12, 4))

    def test_ended_monthly_project_reads_same_cells(self):
        """結束後「已募集」換成「專案紀錄」：金額仍取單次贊助與定期定額，不取換算成每月的那一格（LK-344）。"""
        p = wabay.parse_project(read("wabay_project_ended_monthly.html"), "2026maria")
        self.assertEqual(p.name, "一步一步，陪你長大，陪你變老｜心智障礙者，安老家園建造計畫")
        self.assertEqual(p.raised, 21809546)
        self.assertEqual(p.monthly, 212408)
        self.assertEqual(p.backers, 5072)
        self.assertIsNone(p.target)
        self.assertEqual((p.start_date, p.end_date), (date(2026, 8, 7), date(2026, 12, 23)))
        self.assertFalse(p.long_term)
        self.assertEqual(p.tags, ["公益"])

    def test_ended_one_time_project(self):
        p = wabay.parse_project(read("wabay_project_ended.html"), "taichung-lezhi")
        self.assertEqual(p.raised, 169328)       # 已募集，不是「專案紀錄 157,840」
        self.assertIsNone(p.monthly)
        self.assertEqual(p.backers, 71)
        self.assertEqual(p.end_date, date(2026, 11, 30))

    def test_record_amount_alone_is_not_taken(self):
        """只有「專案紀錄」、找不到我們要的格子：當成認不出來，不拿它當募得金額。"""
        html = read("wabay_project_ended.html").replace("<div>已募集</div>\n<div>TWD$ 169,328</div>\n", "")
        self.assertNotIn("已募集", html)
        self.assertIsNone(wabay.parse_project(html, "x"))

    def test_hashtags_in_thank_you_note_are_not_tags(self):
        html = read("wabay_project_ended_monthly.html").replace(
            "<div>結束</div>", "<div>結束</div><div>給 贊助者的話</div><div>#謝謝大家</div>")
        self.assertEqual(wabay.parse_project(html, "x").tags, ["公益"])

    def test_unrecognised_page_returns_none(self):
        self.assertIsNone(wabay.parse_project("<html><body>維護中</body></html>", "x"))

    def test_item_has_own_description_not_site_copy(self):
        p = wabay.parse_project(read("wabay_project_monthly.html"), "twsma")
        item = wabay.to_item(p)
        self.assertEqual(item.kind, "project")
        self.assertEqual(item.external_id, "twsma")
        self.assertEqual(item.source_url, "https://wabay.tw/projects/twsma")
        self.assertEqual(item.data["channel"], "crowdfunding")
        self.assertEqual(
            item.data["description"],
            "挖貝群眾集資：定期定額每月 280,449 元、單次贊助 4,831,060 元，2,328 人參與（挖貝頁面顯示的即時金額）",
        )


    def test_long_term_mark_only_when_page_says_so(self):
        """LK-346：頁面寫「長期集資」才帶記號；有結束日、或日期讀不出來的都不帶。"""
        long_term = wabay.to_item(wabay.parse_project(read("wabay_project_monthly_longterm.html"), "fluffylove"))
        self.assertIs(long_term.data["long_term"], True)
        dated = read("wabay_project_monthly.html")
        self.assertNotIn("long_term", wabay.to_item(wabay.parse_project(dated, "twsma")).data)
        p = wabay.parse_project(dated.replace("2026/12/25", "日期待公布"), "twsma")
        self.assertIsNone(p.end_date)
        self.assertNotIn("long_term", wabay.to_item(p).data)


class ListingTests(unittest.TestCase):
    def test_index_lists_project_slugs_only(self):
        slugs = wabay.list_slugs(read("wabay_index.html"))
        self.assertGreaterEqual(len(slugs), 10)
        self.assertEqual(len(slugs), len(set(slugs)))
        self.assertTrue(all("?" not in s and "/" not in s for s in slugs))

    def test_empty_page(self):
        self.assertEqual(wabay.list_slugs(read("wabay_index_empty.html")), [])


class FakeClient:
    def __init__(self, pages: dict[str, str], broken: dict[str, object] | None = None):
        self.pages = pages
        self.broken = broken or {}  # 專案代號 → 狀態碼、"age"（年齡確認頁）或要丟的錯誤
        self.urls: list[str] = []

    def get(self, url: str):
        self.urls.append(url)
        fault = self.broken.get(url.split("/projects/")[-1].split("?")[0]) if "/projects/" in url else None
        if isinstance(fault, Exception):
            raise fault
        if fault is not None:
            # 跟完轉址後的最後網址：真實的年齡確認頁回 406、內容 0 位元組
            final = url.replace("?", "/adult_restricted?") if fault in ("age", "age200") else url
            status = {"age": 406, "age200": 200}.get(fault, fault)
            req = httpx.Request("GET", final)
            resp = httpx.Response(status, request=req)
            if status < 400:
                return resp
            raise httpx.HTTPStatusError(str(status), request=req, response=resp)
        if url not in self.pages:
            req = httpx.Request("GET", url)
            raise httpx.HTTPStatusError("404", request=req, response=httpx.Response(404, request=req))
        return httpx.Response(200, text=self.pages[url], request=httpx.Request("GET", url))


def page(slugs: list[str]) -> str:
    return "".join(f'<a href="/projects/{s}?context=projects_index&amp;locale=zh-TW">x</a>' for s in slugs)


class FetchTests(unittest.TestCase):
    def setUp(self):
        idx = wabay.INDEX_URL
        proj = wabay.PROJECT_URL + "?locale=zh-TW"
        self.client = FakeClient({
            idx.format(page=1): page(["twsma", "newsveg-tw2027"]),
            idx.format(page=2): page(["read", "twsma"]),
            idx.format(page=3): page([]),
            proj.format(slug="twsma"): read("wabay_project_monthly.html"),
            proj.format(slug="newsveg-tw2027"): read("wabay_project_company.html"),
            proj.format(slug="read"): read("wabay_project_longterm.html"),
            proj.format(slug="fluffylove"): read("wabay_project_monthly_longterm.html"),
        })

    def test_walks_pages_until_empty_then_revisits(self):
        items = list(wabay.fetch(self.client, revisit=["fluffylove", "read", "gone"]))
        self.assertEqual([i.external_id for i in items], ["twsma", "newsveg-tw2027", "read", "fluffylove"])
        # 下架的專案（404）跳過，不讓整個來源失敗
        self.assertIn(wabay.PROJECT_URL.format(slug="gone") + "?locale=zh-TW", self.client.urls)

    def test_limit_counts_projects(self):
        items = list(wabay.fetch(self.client, limit=1))
        self.assertEqual([i.external_id for i in items], ["twsma"])

    def slugs(self, broken, revisit=("fluffylove",)):
        """讀一輪：回傳（讀到的代號, 備註, 丟出來的錯誤）。"""
        self.client.broken = broken
        got, notes, error = [], [], None
        try:
            for item in wabay.fetch(self.client, revisit=revisit, skipped=notes):
                got.append(item.external_id)
        except wabay.ProjectsUnread as exc:
            error = str(exc)
        return got, notes, error

    def test_age_gated_project_is_skipped_and_rest_is_read(self):
        for fault in ("age", "age200"):
            with self.subTest(fault):
                got, notes, error = self.slugs({"newsveg-tw2027": fault})
                self.assertEqual(got, ["twsma", "read", "fluffylove"])  # 後面的與回頭看的都有讀
                self.assertEqual(notes, ["要先確認年齡才能看的專案 newsveg-tw2027（不讀）"])
                self.assertIsNone(error)
        self.assertFalse([u for u in self.client.urls if "adult" in u])  # 不自己去開年齡確認頁

    def test_unreadable_project_does_not_stop_the_rest_but_fails_the_run(self):
        for fault, why in ((503, "HTTP 503"), (406, "HTTP 406"), (httpx.ReadTimeout("x"), "逾時"),
                           (httpx.ConnectError("x"), "ConnectError")):
            with self.subTest(why):
                got, notes, error = self.slugs({"newsveg-tw2027": fault})
                self.assertEqual(got, ["twsma", "read", "fluffylove"])
                self.assertEqual(notes, [])
                self.assertIn(f"newsveg-tw2027（{why}）", error)

    def test_three_in_a_row_stops(self):
        got, _, error = self.slugs({"twsma": 503, "newsveg-tw2027": 503, "read": 503})
        self.assertEqual(got, [])
        self.assertIn("連續 3 個", error)
        self.assertFalse([u for u in self.client.urls if "fluffylove" in u])  # 停了就不再請求

    def test_scattered_failures_do_not_stop(self):
        """中間有讀到（或下架、年齡確認這種有正常回應的）就重新計數。"""
        got, _, error = self.slugs({"twsma": 503, "newsveg-tw2027": 503, "fluffylove": 503}, revisit=("fluffylove", "gone"))
        self.assertEqual(got, ["read"])
        self.assertIn("3 個專案讀不到（其餘都讀完了）", error)

    def test_429_stops_at_once(self):
        got, _, error = self.slugs({"newsveg-tw2027": 429})
        self.assertEqual(got, ["twsma"])
        self.assertIn("對方要求放慢", error)
        self.assertFalse([u for u in self.client.urls if "/projects/read" in u])

    def test_unrecognised_page_is_noted(self):
        self.client.pages[wabay.PROJECT_URL.format(slug="read") + "?locale=zh-TW"] = "<html><body>改版了</body></html>"
        got, notes, error = self.slugs({})
        self.assertEqual(got, ["twsma", "newsveg-tw2027", "fluffylove"])
        self.assertEqual(notes, ["認不出來的專案頁 read"])
        self.assertIsNone(error)


if __name__ == "__main__":
    unittest.main()
