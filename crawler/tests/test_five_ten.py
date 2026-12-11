import unittest
from pathlib import Path

from npofile_crawler import five_ten

FX = Path(__file__).parent / "fixtures"


def read(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


class FakeResponse:
    def __init__(self, text: str):
        self.text = text


class FakeClient:
    def __init__(self, pages: dict[str, str]):
        self.pages = pages
        self.urls: list[str] = []

    def get(self, url: str):
        self.urls.append(url)
        return FakeResponse(self.pages[url])


class ParseReportsTests(unittest.TestCase):
    def test_first_page_reads_month_series_and_report_link(self):
        rows = five_ten.parse_reports(read("five_ten_own_p1.html"))
        self.assertEqual(len(rows), 50)
        r = rows[0]
        self.assertEqual((r.year, r.month), (2026, 10))
        self.assertEqual(r.series, "支持一起夢想運作")
        self.assertEqual(r.url, "https://510.org.tw/credit-investment/10057")
        self.assertEqual(r.roc_year, 115)
        self.assertEqual(r.title, "2026 年 10 月 款項使用與工作報告（支持一起夢想運作）")
        self.assertEqual(rows[1].series, "支持全台微型社福")
        self.assertEqual(rows[1].url, "https://510.org.tw/credit-investment/10056")

    def test_old_rows_with_donor_list_link_still_use_report_link(self):
        # 2020 年的列表多一個「捐款芳名錄」連結：只取款項使用報告，芳名錄不收
        rows = five_ten.parse_reports(read("five_ten_own_p3.html"))
        last = rows[-1]
        self.assertEqual((last.year, last.month), (2020, 1))
        self.assertEqual(last.url, "https://510.org.tw/credit-investment/19")
        self.assertTrue(all("credit-investment/" in r.url for r in rows))

    def test_last_page_from_pagination(self):
        self.assertEqual(five_ten.last_page(read("five_ten_own_p1.html")), 3)
        self.assertEqual(five_ten.last_page("<ul></ul>"), 1)


class FetchTests(unittest.TestCase):
    def test_fetch_keeps_since_year_and_dedupes(self):
        p1 = read("five_ten_own_p1.html")
        client = FakeClient({
            five_ten.list_url(): p1,
            five_ten.list_url(page=2): p1,  # 同一頁再出現一次也不重複
            five_ten.list_url(page=3): read("five_ten_own_p3.html"),
        })
        rows = list(five_ten.fetch_own_reports(client, since_year=2022))
        self.assertEqual(len(rows), 50)
        self.assertEqual(len({r.url for r in rows}), 50)
        self.assertTrue(all(r.year >= 2022 for r in rows))
        self.assertEqual(len(client.urls), 3)

    def test_to_item_is_work_document_with_series_and_month(self):
        r = five_ten.MonthlyReport(2025, 3, "支持全台微型社福", "https://510.org.tw/credit-investment/7227")
        item = five_ten.to_item(r)
        self.assertEqual(item.kind, "document")
        self.assertEqual(item.ubn, "31894406")
        self.assertEqual(item.data["year"], 114)
        self.assertEqual(item.data["doc_kind"], "work")
        self.assertEqual(item.data["series"], "支持全台微型社福")
        self.assertEqual(item.data["month"], 3)
        self.assertTrue(item.data["found_on"].startswith("https://510.org.tw/credit-investment?agencyName="))


if __name__ == "__main__":
    unittest.main()
