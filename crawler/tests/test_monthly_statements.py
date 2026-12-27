import unittest

from npofile_crawler import monthly_statements as ms

HOME = ('<script>window.HN_DON = {"donate":{"2025":{"2":"https:\\/\\/x.tw\\/b.pdf","1":"https:\\/\\/x.tw\\/a.pdf"}},'
        '"goods":{"2025":{"1":"https:\\/\\/x.tw\\/g.pdf"}},"public":{"2026":{"4":"https:\\/\\/x.tw\\/p.pdf"}}};\n</script>')

# 姓名都是虛構的
LINES = [
    ["範例弘能家園"], ["每月捐款明細111年03月份"], ["日期", "流水編號", "捐款芳名及慈善團體", "金額", "捐款用途"],
    ["111/3/15", "000001", "王範例", "25,000", "一般捐款"],
    ["111/3/15", "000002", "範例工業股份有限公司", "1,000", "一般捐款"],
    ["111/3/15", "000003", "李虛構", "一般捐款"],
    ["111/3/21", "000004", "範例電機行", "500"],
    ["000005", "範例汽車有限公司"],
]


class MonthlyStatementTests(unittest.TestCase):
    def test_only_donation_files_in_month_order(self):
        self.assertEqual(ms.file_urls(HOME), ["https://x.tw/a.pdf", "https://x.tw/b.pdf"])
        self.assertEqual(ms.file_urls("<p>改版了</p>"), [])

    def test_parse_keeps_only_legal_names_with_amount(self):
        self.assertEqual(ms.parse(LINES), (111, 3, [("範例工業股份有限公司", 1000), ("範例電機行", 500)]))

    def test_wrapped_name_six_digit_amount_and_month_from_dates(self):
        lines = [["每月捐款明細111年06月份"],  # 表頭打錯：每筆日期是 7 月
                 ["111/7/1", "003578", "社團法人範例市社", "100,000"], ["會福利推展協會"],
                 ["111/7/2", "003579", "範例營造有限公司", "111450"],
                 ["範例基金會附設範例弘能家園"]]
        self.assertEqual(ms.parse(lines), (111, 7, [("社團法人範例市社會福利推展協會", 100000),
                                                    ("範例營造有限公司", 111450)]))

    def test_goods_statement_ignored(self):
        self.assertIsNone(ms.parse([["每月捐物明細114年6月份"], ["000001", "範例工業股份有限公司", "3"]]))


if __name__ == "__main__":
    unittest.main()
