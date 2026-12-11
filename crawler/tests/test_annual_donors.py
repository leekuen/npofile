"""財團法人年度捐贈名單清冊（LK-48）：認清冊、讀 PDF／Excel／ODS／網頁表格、分類與個人門檻、官網爬蟲收檔。"""

import unittest
import zipfile
from io import BytesIO
from pathlib import Path

from npofile_crawler import annual_donors as ad
from npofile_crawler import orgsite

from test_orgsite import SITE, FakeClient, FakeResponse

FX = Path(__file__).parent / "fixtures"


class DirectionTests(unittest.TestCase):
    def test_titles(self):
        cases = {
            "113年創世支付獎助捐贈名單清冊": ad.PAY,
            "112年創世接受補助清冊": ad.RECEIVE,
            "114年接受政府補(捐)助名單清冊": ad.RECEIVE,
            "113年度捐贈名單清冊": ad.RECEIVE,  # 沒寫方向：當成接受
            "2024年度支付獎助、捐贈名單清冊": ad.PAY,
            "113年4月份捐款芳名錄": None,  # 每月的不收
            "113年度捐款徵信錄": None,
            "113 年徵信 /files/113捐款徵信名單.pdf": None,
            "113年度財務報告": None,
            "114年度接受本會補助(獎助)、捐贈名單清冊": ad.PAY,  # 拿到本會錢的名單（上海商銀文教）
            # 年後面直接接月份的是每月的（雅文 2026年3月…清冊，LK-166）；日期與整年範圍照樣算年度清冊
            "2026年3月受贈/捐贈/政府補助清冊": None,
            "2025年12月受贈/捐贈/政府補助清冊": None,
            "113年1月1日至12月31日接受捐贈名單清冊": ad.RECEIVE,
            "113年1月至12月支付獎助、捐贈名單清冊": ad.PAY,
            "112年1-12月接受捐贈名單清冊": ad.RECEIVE,
            "2025 10-12月《財團法人法》接受捐贈名單清冊": None,  # 一季（司改）
            "115年度1-5月接受捐贈清冊": None,  # 不到一整年（菩提）
            "20230321-20230630財團法人範例基金會捐贈名單清冊": None,  # 起訖日期不到一整年（紅絲帶）
            "20230101-20231231財團法人範例基金會捐贈名單清冊": ad.RECEIVE,
        }
        for text, want in cases.items():
            self.assertEqual(ad.direction(text), want, text)


def line(*cells):
    """（x 左, 字）… → PDF 的一列"""
    return [(x, x + 10 * len(t), t) for x, t in cells]


class PdfRowTests(unittest.TestCase):
    HEADER = line((196, "NO"), (223, "日期"), (290, "補助單位"), (361, "補助金額/物品"), (412, "備註"))

    def test_name_next_to_date_and_number_cells(self):
        rows = ad.rows_from_pdf_lines([
            line((100, "2024年度接受補助清冊")),
            self.HEADER,
            line((201, "1 2024/01/02"), (252, "衛福部"), (380, "1,502,200")),
            line((201, "2 2024/01/02"), (252, "台灣港務股份有限公司"), (388, "10,000"), (412, "物資")),
            line((201, "3"), (223, "2024/01/03"), (252, "財團法人範例基金會"), (388, "8,000")),
            line((201, "合計"), (380, "1,520,200")),
        ])
        self.assertEqual([(r.name, r.amount) for r in rows],
                         [("衛福部", 1502200), ("台灣港務股份有限公司", 10000), ("財團法人範例基金會", 8000)])

    def test_wrapped_name_from_line_above(self):
        rows = ad.rows_from_pdf_lines([
            self.HEADER,
            line((252, "社團法人國際社會福利協會中華民國總會")),
            line((201, "106 2024/04/29"), (252, "補助辦理113年社工專業知能加強計畫乙案"), (370, "1,700,000")),
            line((201, "104 2023/01~2023/12 社團法人台北市心生活協會附設心朋友的店"), (388, "53,575"), (412, "水餃")),
        ])
        self.assertEqual([(r.name, r.amount) for r in rows],
                         [("社團法人國際社會福利協會中華民國總會", 1700000), ("社團法人台北市心生活協會附設心朋友的店", 53575)])

    def test_amount_left_of_name_and_chinese_dates(self):
        """LK-133 盲人重建院：「項次｜收據日期｜金額｜捐款人｜備註」，名稱在金額右邊；原本名稱只剩「01月02日」。"""
        rows = ad.rows_from_pdf_lines([
            line((40, "項次"), (100, "收據日期"), (190, "捐贈金額"), (300, "捐款人"), (500, "備註")),
            line((52, "1"), (100, "01月02日"), (200, "15,000"), (291, "徐勝洲.林豐玉")),
            line((52, "3"), (100, "01月04日"), (200, "15,000"), (291, "社團法人台灣群益文化協會"), (500, "統編:88114464")),
            line((52, "4"), (100, "01月04日"), (177, "100,000財團法人範例教育基金會")),  # 金額黏著名稱、沒有 $
            line((75, "合計"), (177, "130,000")),
            line((313, "捐款收入"), (457, "17,551,006")),  # 最後的彙總表
        ])
        self.assertEqual([(r.name, r.amount) for r in rows],
                         [("徐勝洲.林豐玉", 15000), ("社團法人台灣群益文化協會", 15000), ("財團法人範例教育基金會", 100000)])

    def test_in_kind_table_takes_only_donor_column(self):
        """LK-133 捐物表「日期｜捐款人｜品名｜估價金額」：品名不黏進名稱；名稱太長黏到品名的切開；品名裡的數字不當金額。"""
        rows = ad.rows_from_pdf_lines([
            line((40, "項次"), (100, "收據日期"), (281, "捐款人"), (586, "品名"), (768, "估價金額")),
            line((52, "1"), (100, "01月05日"), (160, "李勘意"), (442, "蘿蔔糕"), (784, "3,225")),
            line((52, "2"), (100, "12月19日"), (160, "財團法人彩晶文教基金會"), (442, "捐物一批詳(如附表)"), (784, "930,360")),
            [(52, 62, "3"), (100, 140, "05月30日"), (160, 470, "財團法人新北市私立瀚邦國際社會福利慈善事業基金會毛毯"), (784, 820, "19,500")],
            # 後面接英數字（比較窄），照平均字寬會多切到「公務車」：切回「基金會」結尾
            [(52, 62, "4"), (102, 144, "05月08日"), (154, 544, "財團法人新北市私立瀚邦國際社會福利慈善事業基金會公務車BEK-6533壹輛"),
             (761, 800, "343,054")],
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [
            ("李勘意", 3225), ("財團法人彩晶文教基金會", 930360), ("財團法人新北市私立瀚邦國際社會福利慈善事業基金會", 19500),
            ("財團法人新北市私立瀚邦國際社會福利慈善事業基金會", 343054),
        ])

    def test_total_row_does_not_take_wrapped_line_as_name(self):
        """LK-133 惠光補助清冊：「合計」落在方案名稱欄，不能拿上一行折下來的「(B06-Y01)」當名稱。"""
        rows = ad.rows_from_pdf_lines([
            [(61, 116, "補助單位"), (305, 355, "方案名稱"), (524, 548, "金額")],
            [(12, 119, "台北市政府社會局"), (163, 438, "台北市政府社會局補助辦理2024導盲犬月宣導活動"), (526, 569, "100,000")],
            [(168, 220, "(B06-Y01)")],
            [(237, 266, "合計"), (513, 569, "1,626,000")],
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [("台北市政府社會局", 100000)])

    def test_side_by_side_tables_total_on_right_keeps_left_row(self):
        """LK-133 jointhink：左右並排兩張表，右邊那張的「總計」跟左邊的捐款在同一列，左邊那筆照收。"""
        rows = ad.rows_from_pdf_lines([
            [(48, 78, "捐款人"), (312, 333, "金額"), (370, 400, "單位"), (554, 577, "金額")],
            [(48, 78, "白于昀"), (312, 333, "5,500"), (367, 386, "總計"), (553, 577, "12,000")],
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [("白于昀", 5500)])

    def test_money_stuck_to_name_with_dollar_sign(self):
        """LK-133 惠光：「$500謝佳倫」金額和名稱在同一格，原本整段讀不到。"""
        rows = ad.rows_from_pdf_lines([
            line((37, "項次"), (79, "收據日期"), (190, "捐款金額"), (284, "捐款人"), (500, "備註")),
            line((51, "10"), (89, "1月31日"), (195, "$15,000沛華實業股份有限公司(統編30843062)")),
            line((51, "11"), (89, "1月31日"), (195, "$800善心人士")),
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [("沛華實業股份有限公司(統編30843062)", 15000), ("善心人士", 800)])

    def test_receipt_number_is_not_amount(self):
        """LK-133 衡山：金額格讀不到時不能拿「收據編號」111010102773 當金額。"""
        rows = ad.rows_from_pdf_lines([
            line((73, "捐款內容"), (148, "捐款日期"), (243, "捐款人"), (332, "捐款金額"), (410, "捐物內容"), (489, "收據編號")),
            line((39, "捐款"), (149, "111/01/03"), (188, "龔○莉"), (358, "200"), (479, "111010100002")),
            line((39, "捐款"), (149, "111/10/07"), (188, "上○下空老法師.慧3施,00師0父"), (479, "111010102773")),
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [("龔○莉", 200)])

    # 惠光原檔的表頭位置：名稱置中、資料靠左，名稱欄比表頭字寬
    HG_HEADER = [(37, 57, "項次"), (79, 119, "收據日期"), (175, 215, "捐款金額"), (284, 420, "捐款人"), (500, 520, "備註")]

    def test_interleaved_amount_and_name(self):
        """LK-135 惠光 112 年：長名稱跟金額的字疊在一起拼成一格，挑出有千分位的完整金額，其餘還給名稱。"""
        rows = ad.rows_from_pdf_lines([
            self.HG_HEADER,
            line((54, "2372"), (103, "4月17日"), (189, "$4,0財00團法人新北市私立瀚邦國際社會福利慈善事業基金會")),
            line((54, "4451"), (103, "7月20日"), (183, "$國15際,60扶輪0社中華民國總社臺灣省新北市新東扶輪社(統編95926847)")),
            line((54, "6896"), (101, "10月16日"), (183, "$54,00財0團法人臺中市私立華盛頓國民小學(統編19271018)")),
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [
            ("財團法人新北市私立瀚邦國際社會福利慈善事業基金會", 4000),
            ("國際扶輪社中華民國總社臺灣省新北市新東扶輪社(統編95926847)", 15600),
            ("財團法人臺中市私立華盛頓國民小學(統編19271018)", 54000),
        ])

    def test_interleaved_without_thousands_is_not_split(self):
        """LK-135：「$3重00慶國小…」湊不出千分位（分不出 300 還是 3,00x）：不拆、整列不收，也不拿序號 2182 當金額。"""
        rows = ad.rows_from_pdf_lines([
            self.HG_HEADER,
            line((54, "2182"), (103, "3月31日"), (201, "$3重00慶國小呂紀萱.黃詠瑱")),
            line((54, "2183"), (103, "3月31日"), (201, "$500"), (340, "善心人士")),
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [("善心人士", 500)])

    def test_glued_amount_without_dollar_in_amount_column(self):
        """LK-135 盲人重建院 112 年：金額欄裡沒有「$」的黏字「600社團法人…」與疊字「3,0永00慶…」。"""
        rows = ad.rows_from_pdf_lines([
            line((40, "項次"), (100, "收據日期"), (190, "捐贈金額"), (300, "捐款人"), (500, "備註")),
            line((46, "4093"), (102, "08月31日"), (200, "600社團法人台灣盲人福利協進會全國總會(統編52014167)")),
            line((46, "3617"), (102, "07月31日"), (188, "3,0永00慶不動產高雄巨蛋圓盛加盟店")),
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [
            ("社團法人台灣盲人福利協進會全國總會(統編52014167)", 600), ("永慶不動產高雄巨蛋圓盛加盟店", 3000),
        ])

    def test_title_number_is_not_glued_amount(self):
        """LK-135：頁首「112年度收據明細表」落在金額欄附近，不能拆成 112 元。"""
        rows = ad.rows_from_pdf_lines([
            self.HG_HEADER,
            line((180, "112年度收據明細表")),
            line((54, "1"), (103, "1月2日"), (201, "$100"), (340, "徐慧伶")),
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [("徐慧伶", 100)])

    def test_amount_split_by_comma_is_joined(self):
        """LK-135：千分位逗點掉到別列，「$1」「500」、「1」「600」被切成兩格，接回去。"""
        rows = ad.rows_from_pdf_lines([
            self.HG_HEADER,
            [(57, 70, "566"), (104, 130, "1月31日"), (189, 198, "$1"), (208, 226, "500"), (340, 370, "郭侑承")],
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [("郭侑承", 1500)])
        # 後半跟名稱黏在一起（惠光 111 年「$3」「000林口社大…」）：先拆再接
        rows = ad.rows_from_pdf_lines([
            self.HG_HEADER,
            [(54, 77, "1812"), (103, 141, "3月30日"), (195, 206, "$3"), (214, 372, "000林口社大週二佛朗明哥班")],
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [("林口社大週二佛朗明哥班", 3000)])

    def test_in_kind_amount_header_split_over_two_lines(self):
        """LK-135 惠光捐物明細：金額欄表頭折成「估價金」「額」上下兩列；「1」「600」接回 1,600。"""
        rows = ad.rows_from_pdf_lines([
            self.HG_HEADER,
            line((54, "1"), (103, "1月2日"), (201, "$100"), (340, "徐慧伶")),
            [(750, 780, "估價金")],
            [(50, 70, "項次"), (93, 133, "收據日期"), (237, 267, "捐款人"), (535, 555, "品名")],
            [(757, 767, "額")],
            [(61, 71, "11"), (100, 130, "3月26日"), (150, 250, "鍾慶貿易股份有限公司"), (373, 500, "犬貓食用肉餅"), (763, 800, "18,000")],
            [(61, 71, "25"), (103, 130, "5月3日"), (150, 250, "鍾慶貿易股份有限公司"), (393, 500, "魔法小餅各包5"),
             (769, 775, "1"), (779, 797, "600")],
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [
            ("徐慧伶", 100), ("鍾慶貿易股份有限公司", 18000), ("鍾慶貿易股份有限公司", 1600),
        ])

    def test_no_amount_in_amount_column_skips_row(self):
        """LK-135：「序號｜日期｜金額｜名稱」的表，金額欄讀不到金額時整列不收，不拿最左邊的序號（欄名沒寫序號也一樣）當金額。"""
        rows = ad.rows_from_pdf_lines([
            line((37, "NO"), (79, "日期"), (175, "金額"), (284, "捐款人")),
            line((54, "5141"), (103, "8月16日"), (284, "財團法人範例基金會")),
            line((54, "5142"), (103, "8月16日"), (189, "1,200"), (284, "王小明")),
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [("王小明", 1200)])

    def test_real_text_pdf(self):
        parsed = ad.parse("x.pdf", (FX / "annual_list_pts_114.pdf").read_bytes())
        self.assertEqual((parsed.format, parsed.scanned, len(parsed.rows)), ("pdf", False, 9))
        self.assertEqual(parsed.heading_direction, ad.RECEIVE)  # 「114年接受政府補(捐)助名單清冊」
        self.assertEqual(parsed.rows[0].amount, 900000000)  # 逗點的框比字低，也要接回同一列
        result = ad.summarize(ad.RECEIVE, parsed.rows)
        # 全部是政府機關：不算捐款人，只記筆數與金額
        self.assertEqual(result["rows"], [])
        s = result["summary"]
        self.assertEqual((s["government_rows"], s["government_amount"]), (9, 4079697790))

    def test_scanned_pdf(self):
        self.assertTrue(ad.parse_pdf(b"%PDF-1.4 not really").scanned)


def ods_bytes(rows):
    ns = ('xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
          'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
          'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"')
    body = "".join(
        "<table:table-row>" + "".join(f"<table:table-cell><text:p>{c}</text:p></table:table-cell>" for c in r)
        + "</table:table-row>" for r in rows
    )
    xml = f'<?xml version="1.0"?><office:document-content {ns}><office:body><office:spreadsheet>' \
          f'<table:table>{body}</table:table></office:spreadsheet></office:body></office:document-content>'
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        zf.writestr("content.xml", xml)
    return buf.getvalue()


def xlsx_bytes(rows):
    from openpyxl import Workbook

    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


TABLE = [
    ["財團法人範例基金會 113年度接受捐贈名單清冊"],
    ["編號", "捐贈者姓名或名稱", "捐贈金額"],
    ["1", "範例科技股份有限公司", "1,000,000"],
    ["2", "王小明", "500"],
    ["3", "總計", "1,000,500"],
]


class CompatAndSectionTests(unittest.TestCase):
    """LK-110／LK-111：部首區的字（萬海清冊）、一份檔接受與支付兩段接著放（海華、金車）。"""

    def test_radical_characters_fold_to_normal(self):
        self.assertEqual(ad.fold_compat("⾦額 ⼈ ⺠⻑"), "金額 人 民長")
        rows = ad.rows_from_pdf_lines([
            line((100, "⽀⾦航運慈善基金會支付獎助、捐贈名單清冊")),
            line((100, "單位名稱"), (300, "補助⾦額")),
            line((100, "中華⺠國唐氏症關愛者協會"), (300, "350,000")),
        ])
        self.assertEqual([(r.name, r.amount) for r in rows], [("中華民國唐氏症關愛者協會", 350000)])

    def test_amount_column_named_quota(self):
        rows = ad.rows_from_pdf_lines([line((100, "單位名稱"), (300, "補助額度")), line((100, "財團法人台北市覺修宮"), (300, "8,320,000"))])
        self.assertEqual([(r.name, r.amount) for r in rows], [("財團法人台北市覺修宮", 8320000)])

    def test_receive_and_pay_sections_in_one_file(self):
        parsed = ad.Parsed("pdf", ad.rows_from_pdf_lines([
            line((100, "114年度接受補助、捐贈名單清冊及支付獎助、捐贈名單清冊")),  # 總標題：兩種都寫，看不出段落
            line((100, "一、接受補助、捐贈名單清冊")),
            line((100, "捐贈者"), (300, "金額")),
            line((100, "範例科技股份有限公司"), (300, "500,000")),
            line((100, "二、支付獎助、捐贈名單清冊")),
            line((100, "受贈者"), (300, "金額")),
            line((100, "社團法人範例關懷協會"), (300, "80,000")),
        ]), heading_direction=ad.PAY)
        groups = ad.by_direction(parsed, ad.PAY)
        self.assertEqual([(d, [r.name for r in rows]) for d, rows in groups],
                         [(ad.RECEIVE, ["範例科技股份有限公司"]), (ad.PAY, ["社團法人範例關懷協會"])])

    def test_one_section_uses_heading_or_fallback(self):
        parsed = ad.Parsed("pdf", [ad.RawRow("甲協會", 1000)])
        self.assertEqual([d for d, _ in ad.by_direction(parsed, "unknown")], ["unknown"])
        parsed.heading_direction = ad.RECEIVE
        self.assertEqual([d for d, _ in ad.by_direction(parsed, ad.PAY)], [ad.RECEIVE])


class HeaderDirectionTests(unittest.TestCase):
    """連結與標題都看不出方向時看表頭（LK-166）。"""

    def test_header_words(self):
        cases = {
            ("序號", "受補助單位", "金額"): ad.PAY,
            ("日期", "受獎助/受贈人名稱或姓名", "金額"): ad.PAY,
            ("期間/日期", "支出對象", "給付總額"): ad.PAY,
            ("捐款日期", "收據編號", "捐款公司/個人", "捐款金額"): ad.RECEIVE,
            ("捐贈者", "金額"): ad.RECEIVE,
            ("補助單位", "補助金額"): None,  # 接受清冊也寫「補助單位」（補助我們的機關）
            ("姓名", "金額"): None,
            ("捐贈者", "受贈單位", "金額"): None,  # 兩種都有：看不出
        }
        for cells, want in cases.items():
            self.assertEqual(ad.header_direction(cells), want, cells)

    def test_header_used_only_when_link_and_heading_say_nothing(self):
        headers: list[str] = []
        rows, heading = ad.rows_from_table([["序號", "受贈單位", "金額"], ["1", "社團法人範例協會", "5,000"]], headers)
        parsed = ad.Parsed("xlsx", rows, heading_direction=heading, header_direction=headers[0])
        self.assertEqual([d for d, _ in ad.by_direction(parsed, ad.UNKNOWN)], [ad.PAY])
        self.assertEqual([d for d, _ in ad.by_direction(parsed, ad.RECEIVE)], [ad.RECEIVE])  # 連結字看得出就照連結字（同 LK-48）
        parsed.heading_direction = ad.RECEIVE
        self.assertEqual([d for d, _ in ad.by_direction(parsed, ad.UNKNOWN)], [ad.RECEIVE])  # 檔案標題優先

    def test_pdf_header_split_over_two_lines(self):
        pdf_lines = [
            line((100, "財團法人範例基金會")), line((100, "一百一十三年度清冊（依財團法人法公開）")),
            line((300, "金額")), line((60, "序號"), (100, "受獎助/受贈人名稱或姓名")), line((60, "1"), (100, "甲協會"), (300, "5,000")),
        ]
        original = ad._pdf_lines
        ad._pdf_lines = lambda data: iter(pdf_lines)
        try:
            parsed = ad.parse_pdf(b"%PDF fake" + b"x" * 100)
        finally:
            ad._pdf_lines = original
        self.assertEqual(parsed.header_direction, ad.PAY)


class HeadingTests(unittest.TestCase):
    def test_heading_beats_link_and_ignores_law_note(self):
        rows, heading = ad.rows_from_table([
            ["財團法人範例基金會"],
            ["依據財團法人法第25條規定，應主動公開接受補助、捐贈名單名冊及支付獎助、捐贈名單清冊"],
            ["113年度支付獎助、捐贈名單清冊"],
            ["編號", "單位名稱", "補助金額"],
            ["1", "社團法人範例協會", "50,000"],
        ])
        self.assertEqual(heading, ad.PAY)
        self.assertEqual([(r.name, r.amount) for r in rows], [("社團法人範例協會", 50000)])


class TableFormatTests(unittest.TestCase):
    def check(self, parsed, fmt):
        self.assertEqual(parsed.format, fmt)
        self.assertEqual([(r.name, r.amount) for r in parsed.rows], [("範例科技股份有限公司", 1000000), ("王小明", 500)])

    def test_xlsx(self):
        self.check(ad.parse("x.xlsx", xlsx_bytes([[c or None for c in r] for r in TABLE])), "xlsx")

    def test_ods(self):
        self.check(ad.parse("x.ods", ods_bytes(TABLE)), "ods")

    def test_html(self):
        html = "<html><body><table>" + "".join(
            "<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in TABLE
        ) + "</table></body></html>"
        self.check(ad.parse("https://npo.example.org/list", html.encode("utf-8"), "text/html"), "html")

    def test_old_xls_not_read(self):
        self.assertIsNone(ad.parse("x.xls", b"\xd0\xcf\x11\xe0 old excel"))


class SummarizeTests(unittest.TestCase):
    def test_receive_threshold_per_list(self):
        rows = [ad.RawRow(n, a) for n, a in [("陳大華", 60000), ("陳 大華", 50000), ("王小明", 500), ("善心人士", 100),
                                              ("範例科技股份有限公司", 9000)]]
        result = ad.summarize(ad.RECEIVE, rows)
        self.assertEqual(sorted((r["name"], r["kind"]) for r in result["rows"]),
                         sorted([("陳大華", "individual"), ("陳 大華", "individual"), ("範例科技股份有限公司", "company")]))
        s = result["summary"]
        self.assertEqual((s["small_individual_count"], s["anonymous_rows"], s["total_rows"]), (1, 1, 5))

    def test_government_not_donors(self):
        gov = ["衛福部", "文化部捐贈", "原民會", "台北市政府", "吉安鄉公所", "南投縣政府衛生局", "社會及家庭署",
               "客家委員會", "有線廣播電視事業發展基金", "行政院"]
        not_gov = ["財團法人範例基金會", "社團法人範例協會", "範例股份有限公司", "台北扶輪社", "範例商行門市部",
                   "台北醫學大學附設醫院", "範例同濟會"]
        for n in gov:
            self.assertEqual(ad.kind_of(ad.clean_name(n)), ad.GOVERNMENT, n)
        for n in not_gov:
            self.assertNotEqual(ad.kind_of(ad.clean_name(n)), ad.GOVERNMENT, n)
        result = ad.summarize(ad.RECEIVE, [ad.RawRow("衛福部", 30000), ad.RawRow("範例科技股份有限公司", 1000)])
        self.assertEqual([r["name"] for r in result["rows"]], ["範例科技股份有限公司"])
        self.assertEqual((result["summary"]["government_rows"], result["summary"]["government_amount"]), (1, 30000))

    def test_masked_names_are_anonymous(self):
        for n in ("華○工業有限公司", "陳Ｏ朝", "林〇儀", "王*明", "李O華"):
            self.assertEqual(ad.kind_of(ad.clean_name(n)), "anonymous", n)
        self.assertEqual(ad.kind_of("OSIM股份有限公司"), "company")  # 英文名裡的 O 不是遮字

    def test_pay_drops_individual_recipients(self):
        rows = [ad.RawRow("林〇儀喪葬補助費", 20000), ad.RawRow("社團法人範例協會", 500000), ad.RawRow("王大明", 200000)]
        result = ad.summarize(ad.PAY, rows)
        self.assertEqual([r["name"] for r in result["rows"]], ["社團法人範例協會"])
        s = result["summary"]
        self.assertEqual((s["small_individual_count"], s["anonymous_rows"]), (1, 1))  # 「林〇儀」被遮名：當匿名


DISCLOSURE = """<html><body>
<a href="/files/113年創世支付獎助捐贈名單清冊.pdf">113年支付獎助捐贈名單清冊</a>
<a href="/files/113receive.xlsx">113年接受捐贈名單清冊</a>
<a href="/files/113年度財務報告.pdf">113年度財務報告</a>
<a href="/files/105年接受捐贈名單清冊.pdf">105年接受捐贈名單清冊</a>
<a href="/files/捐贈名單清冊.pdf">捐贈名單清冊</a>
<a href="/files/113年3月份捐款芳名錄.pdf">113年3月份捐款芳名錄</a>
<a href="/donor-list-112">112年度接受捐贈名單清冊</a>
</body></html>"""


class LedgerFormatTests(unittest.TestCase):
    """會計帳格式的清冊（惟生 114 年，LK-282）：傳票編號不能當金額、累計列不收、名稱去掉客戶編號、小數不算。"""
    LINES = [
        [(36, 114, "科目代號:4101001"), (126, 169, "科目名稱:"), (181, 223, "捐贈收入")],
        [(41, 50, "月"), (64, 72, "日"), (93, 139, "傳票編號"), (219, 241, "摘要"), (310, 356, "借方金額"),
         (395, 441, "貸方金額"), (496, 519, "餘額")],
        [(42, 50, "01"), (63, 143, "02011401020000"), (153, 221, "A002801周進文"), (412, 460, "300,000.00"),
         (504, 552, "300,000.00")],
        [(154, 200, "1月份合計"), (412, 460, "300,000.00"), (504, 552, "300,000.00")],
        [(154, 174, "累計"), (412, 460, "300,000.00"), (504, 552, "300,000.00")],
        [(42, 51, "04"), (63, 143, "07011404070000"), (153, 253, "A002808傳飛投資股份"), (412, 460, "882,000.00"),
         (497, 552, "1,182,000.00")],
        # 沖銷列：借方有數字、貸方空的，不能當捐款
        [(42, 51, "04"), (63, 143, "08011404080000"), (153, 253, "A002808傳飛投資股份"), (320, 356, "1,000.00"),
         (497, 552, "1,181,000.00")],
    ]

    def test_ledger_rows(self):
        rows = ad.rows_from_pdf_lines(self.LINES)
        self.assertEqual([(ad.clean_name(r.name), r.amount) for r in rows], [("周進文", 300000), ("傳飛投資股份", 882000)])

    def test_code_prefix(self):
        self.assertEqual(ad.clean_name("A2723-傳飛投資股份有限公司"), "傳飛投資股份有限公司")
        self.assertEqual(ad.clean_name("3M台灣分公司"), "3M台灣分公司")
        self.assertEqual(ad.kind_of(ad.clean_name("A2728-OOO")), ad.donors.ANONYMOUS)
        self.assertEqual(ad.kind_of(ad.clean_name("NO112000211")), ad.donors.ANONYMOUS)
        self.assertNotEqual(ad.kind_of("Google台灣"), ad.donors.ANONYMOUS)


class SuspiciousTests(unittest.TestCase):
    def test_huge_amount_blocks_whole_list(self):
        rows = [ad.RawRow("傳飛投資股份有限公司", 7011404070000), ad.RawRow("華威聯合股份有限公司", 50000)]
        out = ad.summarize(ad.RECEIVE, rows)
        self.assertEqual(out["rows"], [])
        self.assertEqual(out["summary"]["total_amount"], 0)
        self.assertIn("人工檢查", out["review_note"])

    def test_normal_list_has_no_note(self):
        out = ad.summarize(ad.RECEIVE, [ad.RawRow("華威聯合股份有限公司", 50000)])
        self.assertNotIn("review_note", out)


class OrgSiteListTests(unittest.TestCase):
    def test_parse_links_finds_lists_without_touching_reports(self):
        docs, _ = orgsite.parse_links(DISCLOSURE, SITE + "disclosure")
        got = {(d.year, d.doc_kind, d.url.rsplit("/", 1)[-1]) for d in docs}
        self.assertEqual(got, {
            (113, "donor_pay", "113年創世支付獎助捐贈名單清冊.pdf"),
            (113, "donor_receive", "113receive.xlsx"),
            (113, "financial", "113年度財務報告.pdf"),
            (105, "donor_receive", "105年接受捐贈名單清冊.pdf"),
            (112, "donor_receive", "donor-list-112"),
        })  # 看不出年度的、每月芳名錄不收
        self.assertEqual(orgsite.pick_for_extraction(docs)[0].doc_kind, "financial")

    def test_fetch_downloads_and_parses_lists(self):
        client = FakeClient({
            SITE: '<a href="/disclosure">資訊公開</a>', SITE + "disclosure": DISCLOSURE,
            SITE + "files/113年創世支付獎助捐贈名單清冊.pdf": (FX / "annual_list_pts_114.pdf").read_bytes(),
            SITE + "donor-list-112": "<table>" + "".join(
                "<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in TABLE) + "</table>",
        })
        xlsx = xlsx_bytes([[c or None for c in r] for r in TABLE])
        original = client.get

        def get(url, **kw):
            if url.endswith("113receive.xlsx"):
                return FakeResponse(url, content=xlsx, ctype="application/vnd.openxmlformats")
            resp = original(url, **kw)
            if url.endswith("donor-list-112"):
                resp.content = resp.text.encode("utf-8")
            return resp

        client.get = get
        items = list(orgsite.fetch(client, targets=[("12345678", SITE)], since_roc=111))
        lists = {i.data["url"].rsplit("/", 1)[-1]: i for i in items if i.kind == "annual_list"}
        self.assertEqual(set(lists), {"113年創世支付獎助捐贈名單清冊.pdf", "113receive.xlsx", "donor-list-112"})
        self.assertTrue(all(i.ubn == "12345678" for i in lists.values()))
        x = lists["113receive.xlsx"].data
        self.assertEqual((x["year"], x["direction"], x["format"]), (113, "receive", "xlsx"))
        self.assertEqual([r["name"] for r in x["rows"]], ["範例科技股份有限公司"])
        self.assertEqual(lists["donor-list-112"].data["format"], "html")
        # 連結寫「支付」、檔案裡的標題是「接受…清冊」：以檔案為準（萬海的連結與檔案就不一致）
        self.assertEqual(lists["113年創世支付獎助捐贈名單清冊.pdf"].data["direction"], "receive")
        self.assertEqual({i.kind for i in items} - {"annual_list"}, {"document"})



class OrgSiteListPageTests(unittest.TestCase):
    """LK-166：清冊總表頁要走進去、看不出方向的清冊檔看檔案內容、沒有表格的網頁不記成清冊。"""

    LIST_INDEX = """<html><body><h2>財團法人法公開資訊</h2>
<a href="/files/113donors.xlsx">113年度捐贈名冊清單</a>
<a href="/files/112unknown.xlsx">112年度補助名冊</a>
<a href="/files/113得獎名單.pdf">113年獎助學金得獎名單</a>
<a href="/files/2026年3月受贈清冊.pdf">2026年3月受贈清冊</a>
<a href="/donor/114">114年度接受補助、捐贈名單清冊</a>
</body></html>"""

    def test_parse_links_list_nav_and_unknown(self):
        nav: list[str] = []
        docs, _ = orgsite.parse_links(
            '<a href="/donor-lists">捐贈清冊</a><a href="/files/113年度捐贈名冊清單.pdf">113年度捐贈名冊清單</a>'
            '<a href="/news/1">最新消息</a><a href="/files/113年度捐贈名冊清單.doc">113年度捐贈名冊清單</a>'
            '<a href="/page?id=89">政府指定應公開事項</a>'
            '<a href="/files/a.pdf">2025年「萬點繁星」捐款人名冊1-9月</a><a href="/files/b.pdf">2025年捐款人名冊10-12月</a>',
            SITE, nav)
        self.assertEqual(nav, [SITE + "donor-lists", SITE + "page?id=89"])
        self.assertEqual({(d.year, d.doc_kind) for d in docs}, {(113, "donor_unknown")})
        # 沒給 list_nav（清冊網址來源 LK-111 自己找）：照舊不收看不出方向的
        docs, _ = orgsite.parse_links('<a href="/files/113年度捐贈名冊清單.pdf">113年度捐贈名冊清單</a>', SITE)
        self.assertEqual(docs, [])

    def test_walks_into_list_index_and_reads_direction_from_file(self):
        receive = xlsx_bytes([["編號", "捐款公司/個人", "捐款金額"], ["1", "範例科技股份有限公司", "1,000"]])
        unclear = xlsx_bytes([["編號", "名稱", "金額"], ["1", "範例科技股份有限公司", "1,000"]])
        client = FakeClient({
            SITE: '<a href="/accountability">捐贈清冊</a>',  # 沒有年度、也不在原本的導覽字裡
            SITE + "accountability": self.LIST_INDEX,
            SITE + "donor/114": '<p>114年度清冊請下載：</p><a href="/files/114.pdf">114年度接受補助、捐贈名單清冊</a>',
        })
        original = client.get

        def get(url, **kw):
            if url.endswith("113donors.xlsx"):
                return FakeResponse(url, content=receive, ctype="application/vnd.openxmlformats")
            if url.endswith("112unknown.xlsx"):
                return FakeResponse(url, content=unclear, ctype="application/vnd.openxmlformats")
            if url.endswith("114.pdf"):
                return FakeResponse(url, content=(FX / "annual_list_pts_114.pdf").read_bytes(), ctype="application/pdf")
            resp = original(url, **kw)
            resp.content = resp.text.encode("utf-8")
            return resp

        client.get = get
        items = [i for i in orgsite.fetch(client, targets=[("12345678", SITE)], since_roc=111) if i.kind == "annual_list"]
        got = {i.data["url"].rsplit("/", 1)[-1]: i.data["direction"] for i in items}
        # 113donors：連結看不出方向、表頭「捐款公司/個人」＝接受；112unknown：表頭也看不出，不收；
        # donor/114：網頁沒有表格不記成清冊，改收頁裡的檔；得獎名單、每月的不收
        self.assertEqual(got, {"113donors.xlsx": "receive", "114.pdf": got.get("114.pdf")})
        self.assertIn("114.pdf", got)


if __name__ == "__main__":
    unittest.main()
