"""LK-113：衛福部賑災專戶公開徵信的法人捐款。清冊格式照 2026-12-01 實際打開的檔案（111～114 年半年清冊 ODS、
土耳其震災逐日 PDF）縮小；個人姓名一律是編的。"""

import io
import unittest
import zipfile
from datetime import date
from xml.sax.saxutils import escape

from npofile_crawler import relief

FLOOR = date(2022, 1, 1)


def ods(sheets: dict[str, list[tuple]]) -> bytes:
    def cell(v):
        return f'<table:table-cell office:value-type="string"><text:p>{escape(str(v))}</text:p></table:table-cell>'

    tables = "".join(
        f'<table:table table:name="{escape(name)}">'
        + "".join("<table:table-row>" + "".join(cell(v) for v in r) + "</table:table-row>" for r in rows)
        + "</table:table>"
        for name, rows in sheets.items()
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2">'
        f"<office:body><office:spreadsheet>{tables}</office:spreadsheet></office:body></office:document-content>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("content.xml", content)
    return buf.getvalue()


HEAD_112 = ("編號", "捐贈日期", "收據編號", "捐贈者名稱或姓名", "捐贈金額(新臺幣/元)", "捐贈用途", "指定用途", "說明(捐款管道)")
HEAD_111 = ("序號", "收據編號", "日期", "姓名", "金額(新臺幣)", "備註")
SAMPLE = ods({
    "賑災專戶-郵局": [
        ("衛生福利部\n捐贈清冊(賑災專戶)\n112年1月1日至112年6月30日止",),
        HEAD_112,
        ("1", "112年3月7日", "CA002701", "範例實業有限公司(統編:12345678)", "1,000", "土耳其震災", "是", "郵局"),
        ("2", "112年3月7日", "CA002702", "甲大明", "50,000", "土耳其震災", "是", "郵局"),
        ("3", "112年3月8日", "CA002703", "財團法人範例社會福利基金會", "30,000", "同上", "是", "郵局"),
        ("4", "112年3月8日", "CA002704", "範○○○○司", "100,000", "一般捐款", "否", "郵局"),
        ("5", "112年3月9日", "CA002705", "善心人士", "2,000", "一般捐款", "否", "郵局"),
        ("6", "112年3月9日", "CA002706", "範例鋼模有限公司乙小華", "20,000", "一般捐款", "否", "郵局"),
        ("7", "112年3月9日", "CA002707", "範例國小六年級全體師生", "3,000", "一般捐款", "否", "郵局"),
        ("8", "112年3月9日", "CA002708", "丙慶堂", "3,000", "一般捐款", "否", "郵局"),
        ("9", "112年3月9日", "CA002709", "範例鎮天宮", "22,000", "一般捐款", "否", "郵局"),
        ("合計", "", "", "", "231,000"),
    ],
    "賑災專戶-央行": [
        HEAD_112,
        ("1", "112年6月21日", "", "利息", "259,145"),
        ("2", "112年6月21日", "AH000001", "中央銀行", "518", "利息", "否", "央行"),
        ("3", "112年5月2日", "CA002799(作廢)", "範例投資股份有限公司", "-", "", "", ""),
        ("4", "112年5月3日", "CA002800", "範例投資股份有限公司", "5,000", "", "否", "央行"),
    ],
})
OLD_111 = ods({
    "111年上半季": [
        HEAD_111,
        ("1", "CA002199", "110.12.30", "範例舊年度有限公司", "1,000"),  # 近 5 年以前
        ("2", "CA002200", "111.01.12", "範例新年度有限公司", "1,000", "已退款"),
        ("3", "CA002201", "111.01.13", "範例新年度有限公司", "8,000"),
    ],
    "0403花蓮震災": [
        ("編號", "捐贈者名稱或姓名", "捐贈金額(新臺幣/元)", "捐贈日期", "捐贈用途", "指定用途", "說明\n(收據編號)"),
        ("1", "範例建設股份有限公司", "300,000", "113/04/08", "", "是", "CA003690"),
    ],
})


class LegalPersonTests(unittest.TestCase):
    def test_keeps_legal_persons(self):
        self.assertEqual(relief.legal_person("範例實業有限公司(統編:12345678)"), ("範例實業有限公司", "12345678", "company"))
        self.assertEqual(relief.legal_person("範例企業有限公司（統編：87654321）")[1], "87654321")
        self.assertEqual(relief.legal_person("財團法人範例社會福利基金會")[2], "group")
        self.assertEqual(relief.legal_person("範例鎮天宮")[2], "group")
        self.assertEqual(relief.legal_person("元大證券前金分公司")[0], "元大證券前金分公司")

    def test_drops_contact_person_after_company(self):
        self.assertEqual(relief.legal_person("範例鋼模有限公司乙小華")[0], "範例鋼模有限公司")
        self.assertEqual(relief.legal_person("範例企業社 乙小華")[0], "範例企業社")
        self.assertEqual(relief.legal_person("範例實業-乙小華")[0], "範例實業")

    def test_drops_people_masked_and_unclear(self):
        for name in ("甲大明", "善心人士", "無名氏", "丙慶堂", "甲大明、乙小華", "範例國小六年級全體師生", "範例國中九年忠班",
                     "範○○○○司", "和O股份有限公司", "毅Ｏ砂布紙有限公司", "財○○○○會", ""):
            self.assertIsNone(relief.legal_person(name), name)


class ParseTests(unittest.TestCase):
    def test_dates_and_amounts(self):
        self.assertEqual(relief.parse_date("112年2月7日"), date(2023, 2, 7))
        self.assertEqual(relief.parse_date("113/07/02"), date(2024, 7, 2))
        self.assertEqual(relief.parse_date("110.7.5"), date(2021, 7, 5))
        self.assertIsNone(relief.parse_date("合計"))
        self.assertEqual(relief.parse_amount("1,000"), 1000)
        self.assertIsNone(relief.parse_amount("-"))
        self.assertIsNone(relief.parse_amount("新臺幣壹仟元整"))

    def test_ods_keeps_only_legal_persons(self):
        stats = {}
        items = list(relief.file_items(relief.file_rows(SAMPLE), url="https://x/dl-1.html", default="一般捐款",
                                       floor=FLOOR, stats=stats))
        got = [(i.data["donor_name"], i.data["donor_ubn"], i.data["amount"], i.data["campaign"], i.data["donated_on"])
               for i in items]
        self.assertEqual(got, [
            ("範例實業有限公司", "12345678", 1000, "土耳其震災", date(2023, 3, 7)),
            ("財團法人範例社會福利基金會", "", 30000, "土耳其震災", date(2023, 3, 8)),  # 「同上」沿用上一列
            ("範例鋼模有限公司", "", 20000, "一般捐款", date(2023, 3, 9)),
            ("範例鎮天宮", "", 22000, "一般捐款", date(2023, 3, 9)),
            ("範例投資股份有限公司", "", 5000, "一般捐款", date(2023, 5, 3)),  # 作廢那列不收；工作表是收款管道，用預設名稱
        ])
        self.assertTrue(all(i.kind == "relief" and i.ubn == "" and i.data["recipient"] == "衛生福利部賑災專戶" for i in items))
        self.assertEqual(stats["masked"], 1)
        # 個人、匿名、遮蔽、一群人、利息都不出現在任何輸出
        dumped = repr([i.data for i in items])
        for name in ("甲大明", "乙小華", "善心人士", "丙慶堂", "全體師生", "中央銀行", "○"):
            self.assertNotIn(name, dumped)

    def test_window_refund_and_sheet_campaign(self):
        items = list(relief.file_items(relief.file_rows(OLD_111), url="u", default="一般捐款", floor=FLOOR))
        got = [(i.data["donor_name"], i.data["amount"], i.data["campaign"]) for i in items]
        self.assertEqual(got, [("範例新年度有限公司", 8000, "一般捐款"), ("範例建設股份有限公司", 300000, "0403花蓮震災")])

    def test_external_id_stable_and_duplicates_kept(self):
        rows = [{"name": "範例有限公司", "amount_text": "1000", "date_text": "112/03/01", "receipt": "", "purpose": "", "note": "",
                 "sheet": ""}] * 2
        ids = [i.external_id for i in relief.file_items(rows, url="u", default="一般捐款", floor=FLOOR)]
        self.assertEqual(len(ids), 2)
        self.assertEqual(ids[1], ids[0] + "-2")
        again = [i.external_id for i in relief.file_items(rows, url="u", default="一般捐款", floor=FLOOR)]
        self.assertEqual(ids, again)

    def test_campaign_names_tidied(self):
        self.assertEqual(relief.tidy_campaign("土耳其震災專案"), "土耳其震災")
        self.assertEqual(relief.tidy_campaign("0402台鐵408次列車事故專用"), "0402臺鐵408次列車事故")
        self.assertEqual(relief.tidy_campaign("0402臺鐵408次列車事故案"), "0402臺鐵408次列車事故")
        self.assertEqual(relief.tidy_campaign("一般捐款(1_1-6_30)"), "一般捐款")
        self.assertEqual(relief.tidy_campaign("0403花蓮震災"), "0403花蓮震災")

    def test_pdf_text_rows(self):
        text = ("編號 捐贈日期 收據編號 捐贈者名稱或姓名 捐贈金額(新臺幣/元) 捐贈用途 指定用途 說明(捐款管道)\r\n"
                "1 112年2月7日 DA356180 甲大明 15,000 土耳其震災專案 是 郵局\r\n"
                "2 112年2月8日 DA356181 範例 國際 實業有限公司 300,000 土耳其震災專案 是 郵局\r\n"
                "3 112年2月8日 DA356182 　範例科技股份有限公司　 3,000 土耳其震災專案 是 郵局\r\n"
                "合計 318,000\r\n第 1 頁，共 116 頁")
        rows = list(relief.text_rows(text))
        self.assertEqual([r["name"] for r in rows], ["甲大明", "範例 國際 實業有限公司", "範例科技股份有限公司"])
        items = list(relief.file_items(rows, url="u", default="土耳其震災專案", floor=FLOOR))
        self.assertEqual([(i.data["donor_name"], i.data["amount"], i.data["campaign"]) for i in items],
                         [("範例 國際 實業有限公司", 300000, "土耳其震災"), ("範例科技股份有限公司", 3000, "土耳其震災")])


LIST_PAGE = """<div id="center"><ul>
<li><a href="https://www.mohw.gov.tw/dl-99047-a34a5e5f-3269-47c8-811f-7f2be8c044d4.html" title="x">衛生福利部賑災專戶114年7月至12月辦理情形</a><span>115-01-02</span></li>
<li><a href="https://www.mohw.gov.tw/dl-87666-68102e45-73ed-49f6-bc7d-2a814b3062f5.html">衛生福利部賑災專戶112年1-6月民眾捐款公告徵信<span>112-06-30</span></a></li>
<li><a href="https://www.mohw.gov.tw/dl-68204-171db2b0-2382-425a-a3fc-161f2de213f0.html">衛生福利部賑災專戶109年7-12月民眾捐款公開徵信<span>110-02-05</span></a></li>
<li><a href="https://www.mohw.gov.tw/lp-6672-1.html">日本能登半島震災專案公開徵信</a></li>
</ul></div>"""


class FakeResponse:
    def __init__(self, text="", content=b""):
        self.text, self.content = text, content


class FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url):
        self.calls.append(url)
        value = self.pages.get(url, "")
        return FakeResponse(content=value) if isinstance(value, bytes) else FakeResponse(text=value)


class FetchTests(unittest.TestCase):
    def test_list_files(self):
        files = relief.list_files(LIST_PAGE, r"捐款.*徵信")
        self.assertEqual([(f[1], f[2]) for f in files], [
            ("衛生福利部賑災專戶112年1-6月民眾捐款公告徵信", date(2023, 6, 30)),
            ("衛生福利部賑災專戶109年7-12月民眾捐款公開徵信", date(2021, 2, 5)),
        ])

    def test_fetch_skips_old_files_and_pages_until_empty(self):
        dl = "https://www.mohw.gov.tw/dl-87666-68102e45-73ed-49f6-bc7d-2a814b3062f5.html"
        old = "https://www.mohw.gov.tw/dl-68204-171db2b0-2382-425a-a3fc-161f2de213f0.html"
        client = FakeClient({relief.LISTS[0][0].format(page=1): LIST_PAGE, dl: SAMPLE})
        stats = {}
        items = list(relief.fetch(client, since_roc=111, stats=stats))
        self.assertEqual(len(items), 5)
        self.assertNotIn(old, client.calls)  # 公告日期在近 5 年以前：不下載
        self.assertEqual(stats[dl]["kept"], 5)
        self.assertIn(relief.LISTS[0][0].format(page=2), client.calls)
        self.assertTrue(all(i.source_url == dl for i in items))


if __name__ == "__main__":
    unittest.main()
