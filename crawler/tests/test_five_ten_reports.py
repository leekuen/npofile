"""一起夢想代募款的月報（LK-271）。金額表照 2026-12-26 的真實報告頁抄，只留表格，不放故事內容。"""

import unittest
from datetime import date
from pathlib import Path

import httpx

from npofile_crawler import five_ten_reports as reports
from npofile_crawler.five_ten_agencies import list_url
from npofile_crawler.five_ten_reports import Amounts, Row

FX = Path(__file__).parent / "fixtures"
UBN, NAME = "10965306", "社團法人南投縣三塊厝愛鄉協會"
TODAY = date(2026, 12, 26)


def table(*rows: tuple[str, ...]) -> str:
    body = "".join("<tr>" + "".join(f"\n  <td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<p>本月支出很多，謝謝 5,000 元的支持</p><p>本月款項使用狀況：</p><table>{body}</table><p>◉◉ 簽名檔 ◉◉</p>"


def new_table(income: str, spent: str, balance: str, total: str) -> str:
    return table(("本月補助款", income), ("本月支出", spent), ("本月餘款", balance),
                 (f"截至本月底，總累計餘款 (前期累積餘款+本月餘款)：{total}",))


NEW = new_table("單次＋定期定額捐款 8,700 元", "人力：9,000元<br>\n雜支：660元<br>", "-960 元", "140,895元")


def row(name: str, no: int, ubn: str = "", month: str = "2026年11月份") -> str:
    link = f'<a href="https://510.org.tw/donations/elders/{ubn}">' if ubn else "<a>"
    return f'<li>{month} {link}【{name}】</a> <a href="https://510.org.tw/credit-investment/{no}">款項使用報告</a></li>'


class AmountTests(unittest.TestCase):
    def test_new_format(self):
        self.assertEqual(reports.parse_amounts(NEW), Amounts(8700, 0, 9660, -960, 140895))

    def test_topped_up_is_not_a_donation(self):
        html = new_table("單次＋定期定額捐款 21,500 元 ＋ 填補 64,500 元 ＝ 86,000 元",
                         "正職人力：35,000元<br>場地：27,000元<br>送餐：24,000元<br>", "0 元", "0元")
        self.assertEqual(reports.parse_amounts(html), Amounts(21500, 64500, 86000, 0, 0))

    def test_only_the_last_amount_of_each_spending_line_counts(self):
        html = new_table("單次＋定期定額捐款 14,100 元",
                         "食材費25人*22天*60元=33,000元：14,100元<br>\n廚工1人*22天*3小時*250元=16,500元：0元<br>", "0 元", "0元")
        self.assertEqual(reports.parse_amounts(html).spent, 14100)

    def test_spending_that_does_not_add_up_is_left_blank(self):
        got = reports.parse_amounts(new_table("單次＋定期定額捐款 100 元", "人力：70元", "50 元", "50元"))
        self.assertEqual((got.raised, got.spent, got.balance), (100, None, 50))

    def test_income_that_does_not_add_up_is_left_blank(self):
        got = reports.parse_amounts(new_table("捐款 100 元 ＋ 填補 50 元 ＝ 200 元", "人力：70元", "80 元", "80元"))
        self.assertEqual((got.raised, got.topped_up, got.spent), (None, None, None))

    def test_unknown_income_item_is_not_guessed(self):
        got = reports.parse_amounts(new_table("捐款 100 元 ＋ 政府補助 50 元 ＝ 150 元", "人力：70元", "80 元", "80元"))
        self.assertEqual((got.raised, got.topped_up, got.spent, got.balance), (None, None, None, 80))

    def test_old_format_has_no_spending(self):
        html = table(("本月募得金額", "單次＋定期定額捐款 62,900 元"), ("上個月募得金額使用項目", "瓦斯：1,200元<br>雜支：800元"),
                     ("目前總剩餘金額", "累積剩餘 57,700 元 － 上月使用金額 45,294 元 ＋ 本月募得 62,900 元\n ＝ 75,306 元"))
        self.assertEqual(reports.parse_amounts(html), Amounts(raised=62900, total_balance=75306))

    def test_free_text_balance_is_blank_not_zero(self):
        html = table(("本月定期定額募得金額", "22300 元"), ("上個月募得金額使用項目", "<p>影印紙一箱380元</p>"),
                     ("目前總剩餘金額（累積剩餘＋本月募得）", "結餘22840元(上期結餘540元+本期募得22300元)"), ("剩餘金額預計使用項目", "<p>20元</p>"))
        self.assertEqual(reports.parse_amounts(html), Amounts(raised=22300))

    def test_unknown_page_gives_nothing(self):
        self.assertEqual(reports.parse_amounts("<p>這個月募到 300 元</p>"), Amounts())


class ListTests(unittest.TestCase):
    def test_real_list_page(self):
        rows, total = reports.parse_rows((FX / "five_ten_list_2026_10_p7.html").read_text(encoding="utf-8"))
        self.assertEqual((total, len(rows)), (4, 4))
        self.assertEqual((rows[1].year, rows[1].month, rows[1].name, rows[1].ubn), (2026, 10, "新竹市肢體障礙自強協會", "98273834"))

    def test_row_without_link_keeps_the_name(self):
        rows, _ = reports.parse_rows("credit-table" + row("已結束的協會", 7))
        self.assertEqual(rows, [Row(2026, 11, "7", "已結束的協會")])


class FakeClient:
    def __init__(self, pages):
        self.pages, self.urls = pages, []

    def get(self, url):
        self.urls.append(url)
        page = self.pages.get(url, "")
        if isinstance(page, Exception):
            raise page
        return type("R", (), {"text": page})()


def report(no: int) -> str:
    return f"https://510.org.tw/credit-investment/{no}"


def gone(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", report(1))
    return httpx.HTTPStatusError("x", request=request, response=httpx.Response(status, request=request))


class FetchTests(unittest.TestCase):
    def fetch(self, pages, orgs=None, since=date(2026, 11, 1), **kw):
        self.client = FakeClient(pages)
        return reports.fetch(self.client, report_orgs=orgs or {UBN: NAME}, since_date=since, today=TODAY, **kw)

    def test_one_item_per_report(self):
        item, = self.fetch({list_url(2026, 11): "credit-table" + row(NAME, 1, UBN), report(1): NEW})
        self.assertEqual((item.kind, item.ubn, item.external_id, item.source_url), ("agency_report", UBN, "1", report(1)))
        self.assertEqual(item.data, {"year": 2026, "month": 11, "raised": 8700, "topped_up": 0, "spent": 9660, "balance": -960,
                                     "total_balance": 140895})

    def test_ended_agency_is_matched_by_name_only_when_unique(self):
        pages = {list_url(2026, 11): "credit-table" + row("臺中市「夢想」協會", 1) + row("同名協會", 2) + row("沒有的協會", 3), report(1): NEW}
        orgs = {"11111111": "社團法人台中市夢想協會", "22222222": "同名協會", "33333333": "社團法人同名協會"}
        unmatched = []
        self.assertEqual([i.ubn for i in self.fetch(pages, orgs, unmatched=unmatched)], ["11111111"])
        self.assertEqual(unmatched, ["同名協會", "沒有的協會"])
        self.assertNotIn(report(2), self.client.urls)

    def test_agency_not_on_site_is_not_opened(self):
        unmatched = []
        self.assertEqual(list(self.fetch({list_url(2026, 11): "credit-table" + row("外人", 1, "99999999")}, unmatched=unmatched)), [])
        self.assertEqual((unmatched, report(1) in self.client.urls), (["99999999"], False))

    def test_reports_already_kept_are_not_opened_again(self):
        listed = [0]
        self.assertEqual(list(self.fetch({list_url(2026, 11): "credit-table" + row(NAME, 1, UBN)}, have={"1"}, listed=listed)), [])
        self.assertEqual((listed, report(1) in self.client.urls), ([1], False))

    def test_2021_keeps_the_link_only(self):
        pages = {list_url(2021, 8): "credit-table" + row(NAME, 5, UBN, "2021年08月份")}
        item, = self.fetch(pages, since=None)
        self.assertEqual((item.data["year"], item.data["month"], item.data["raised"]), (2021, 8, None))
        self.assertNotIn(report(5), self.client.urls)
        self.assertEqual(self.client.urls[-1], list_url(2021, 1))

    def test_own_reports_are_work_documents(self):
        item, = self.fetch({list_url(2026, 11): "credit-table" + row("社團法人台灣一起夢想公益協會|支持一起夢想運作", 9)}, {"31894406": "一起夢想"})
        self.assertEqual((item.kind, item.ubn, item.data["doc_kind"]), ("document", "31894406", "work"))
        self.assertEqual(list(self.fetch(self.client.pages, have={"9"})), [])

    def test_next_page_only_when_full(self):
        full = "credit-table" + "".join(row("外人", 100 + i, "99999999") for i in range(50))
        items = list(self.fetch({list_url(2026, 11): full, list_url(2026, 11, 2): "credit-table" + row(NAME, 1, UBN), report(1): NEW}))
        self.assertEqual(len(items), 1)
        self.assertNotIn(list_url(2026, 11, 3), self.client.urls)

    def test_removed_report_keeps_the_link(self):
        item, = self.fetch({list_url(2026, 11): "credit-table" + row(NAME, 1, UBN), report(1): gone(404)})
        self.assertIsNone(item.data["raised"])

    def test_broken_report_is_skipped_then_the_run_fails(self):
        pages = {list_url(2026, 11): "credit-table" + row(NAME, 1, UBN) + row(NAME, 2, UBN, "2026年10月份"), report(1): gone(500), report(2): NEW}
        got = []
        with self.assertRaisesRegex(RuntimeError, "1 份月報讀不到.*1"):
            for item in self.fetch(pages):
                got.append(item.external_id)
        self.assertEqual(got, ["2"])

    def test_scattered_broken_reports_do_not_block_older_ones(self):
        rows, pages = "", {}
        for no in range(1, 13):
            rows += row(NAME, no, UBN)
            pages[report(no)] = NEW if no % 2 == 0 else gone(500)
        got = []
        with self.assertRaisesRegex(RuntimeError, "6 份月報讀不到"):
            for item in self.fetch({**pages, list_url(2026, 11): "credit-table" + rows}):
                got.append(item.external_id)
        self.assertEqual(len(got), 6)

    def test_five_broken_in_a_row_stops(self):
        rows = "".join(row(NAME, no, UBN) for no in range(1, 9))
        with self.assertRaises(httpx.HTTPStatusError):
            list(self.fetch({list_url(2026, 11): "credit-table" + rows, **{report(no): gone(500) for no in range(1, 9)}}))
        self.assertNotIn(report(6), self.client.urls)

    def test_own_row_without_series_is_never_an_agency_report(self):
        page = "credit-table" + row("社團法人台灣一起夢想公益協會", 1) + row("一起夢想", 2, "31894406")
        self.assertEqual(list(self.fetch({list_url(2026, 11): page}, {"31894406": "社團法人台灣一起夢想公益協會"})), [])

    def test_limit_counts_reports(self):
        pages = {list_url(2026, 11): "credit-table" + row(NAME, 1, UBN) + row(NAME, 2, UBN), report(1): NEW, report(2): NEW}
        self.assertEqual(len(list(self.fetch(pages, limit=1))), 1)


if __name__ == "__main__":
    unittest.main()
