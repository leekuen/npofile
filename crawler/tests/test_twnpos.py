"""自律聯盟會員財務報告（LK-25）。

fixtures（2026-11-27 下載的真實資料）：
- twnpos_report_A0364_114.pdf：台灣性別平等教育協會 114 年度財務報告（有文字的 PDF，捐款收入分三個子科目＋合計）
- twnpos_folder.html：新希望基金會財務報告資料夾的嵌入頁（Google 雲端公開資料夾）
- twnpos_ocr_makeawish_113_114.json：喜願協會 113、114 年度收支表（掃描檔）實際辨識出的詞與座標（2026-12-11 正式機辨識，LK-280）
影像辨識的部分用台灣世界展望會 114 年度收支餘絀表實際辨識出的詞與座標測（不在測試裡跑 OCR，太慢）。
"""

import importlib.util
import json
import unittest
from pathlib import Path

from npofile_crawler import twnpos

FX = Path(__file__).parent / "fixtures"

# 世界展望會收支餘絀表（掃描檔）辨識結果：(行 y, 左 x, 右 x, 文字)；「计」是辨識成簡體的「計」
WORLD_VISION_OCR = [
    (80, 108, 140, "收入"),
    (484, 124, 220, "捐款收入"), (484, 869, 1000, "3,724,146,641"), (484, 1047, 1070, "94"),
    (494, 559, 700, "3,963,597,229"), (494, 740, 760, "95"),
    (530, 127, 220, "委辨收入"), (530, 578, 700, "158,186,298"), (530, 888, 1000, "188,982,617"),
    (662, 145, 240, "收入合计"), (662, 559, 700, "4,152,603,677"), (662, 732, 760, "100"),
    (662, 869, 1000, "3,953,978,849"), (662, 1040, 1070, "100"),
]


class PickValuesTests(unittest.TestCase):
    def test_ocr_rows_take_leftmost_amount_as_this_year(self):
        self.assertEqual(twnpos.pick_values(WORLD_VISION_OCR, row_tol=18),
                         {"donation": 3_963_597_229, "income_total": 4_152_603_677, "expense_total": None})

    def test_rejects_donation_larger_than_total(self):
        bad = [(10, 0, 50, "捐款收入"), (10, 100, 200, "9,000,000"), (30, 0, 50, "收入合計"), (30, 100, 200, "1,000,000")]
        self.assertIsNone(twnpos.pick_values(bad, row_tol=5))

    def test_church_offering_counts_as_donation(self):
        # 舊鞋救命協會 114 年度（掃描檔）：「奉獻收入」辨識成「奉獻献收入」，收入總額「额」是簡體
        toks = [(5, 0, 80, "奉獻献收入"), (5, 100, 200, "70,396,875"), (5, 220, 240, "94"), (5, 300, 400, "54,460,493"),
                (20, 0, 80, "收入總额"), (20, 100, 200, "74,557,901"), (20, 300, 400, "57,976,024")]
        self.assertEqual(twnpos.pick_values(toks, row_tol=5), {"donation": 70_396_875, "income_total": 74_557_901,
                                                                            "expense_total": None})

    def test_total_may_be_missing(self):
        self.assertEqual(twnpos.pick_values([(10, 0, 50, "捐款收入"), (10, 100, 200, "9,000")], row_tol=5),
                         {"donation": 9000, "income_total": None, "expense_total": None})

    def test_needs_donation_row_and_well_formed_amounts(self):
        self.assertIsNone(twnpos.pick_values([(10, 0, 50, "收入合計"), (10, 100, 200, "9,000")], row_tol=5))
        # 辨識雜訊把千分位拆錯的數字不收
        self.assertIsNone(twnpos.pick_values([(10, 0, 50, "捐款收入"), (10, 100, 200, "45,98,1479")], row_tol=5))


def rows(*lines, gap=40):
    """[(科目, 金額…), …] → 一行一個 y 座標的詞（科目在左，金額依序往右）。"""
    out = []
    for i, (label, *nums) in enumerate(lines):
        y = 100 + i * gap
        out.append((y, 0, 90, label))
        out += [(y, 200 + j * 150, 320 + j * 150, n) for j, n in enumerate(nums)]
    return out


class ExpenseTests(unittest.TestCase):
    """LK-74 支出合計：2026-11-30 抽樣 24 份自律聯盟財報實際辨識出的寫法。"""

    def test_received_gifts_and_company_format_totals(self):
        """LK-280：財團法人寫「受贈收入」、公司格式寫「收益合計／費損合計」（建弘、海棠等自律聯盟掃描財報）。"""
        toks = rows(("業務收入", "9,000,000"), ("受赠收入", "6,000,000"), ("收益合計", "10,000,000"),
                    ("费损合計", "8,000,000"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5),
                         {"donation": 6_000_000, "income_total": 10_000_000, "expense_total": 8_000_000})

    def test_bare_donation_word_under_income(self):
        toks = rows(("捐贈", "3,000,000"), ("利息收入", "10,000"), ("收入合計", "3,010,000"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5)["donation"], 3_000_000)
        # 「捐贈支出」「捐贈收入以外」這種不算
        self.assertIsNone(twnpos.pick_values(rows(("捐贈支出", "3,000,000"), ("收入合計", "9,000,000")), row_tol=5))


    def test_ocr_expense_with_spaced_digits(self):
        # 41230651 114 年度：辨識在千分位後面多空白
        toks = rows(("捐款收入", "24, 657, 671", "66. 01"), ("收入合计", "37, 353, 328", "100. 00"),
                    ("業務支出", "20,339,838"), ("支出合计", "28, 986, 772", "77. 60", "31, 667, 428"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5),
                         {"donation": 24_657_671, "income_total": 37_353_328, "expense_total": 28_986_772})

    def test_doubled_suffix_and_parentheses(self):
        # 09017615：「支出合計计」；99381591：支出寫成括號
        toks = rows(("捐赠收入", "108, 856, 777"), ("收入合計", "292,501,154"), ("支出合計计", "284, 387, 815"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5)["expense_total"], 284_387_815)
        toks = rows(("捐赠收入", "32, 866, 364"), ("收入合计", "78, 689,436"), ("支出合计", "(72,555,158)", "(92)"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5)["expense_total"], 72_555_158)

    def test_deficit_year_keeps_expense_above_income(self):
        # 76740315：支出 7,542,085 大於收入 6,391,110（虧損年度）照收
        toks = rows(("捐赠收入", "4,123,668"), ("收入合计", "6,391,110"), ("支出合计", "7,542,085"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5)["expense_total"], 7_542_085)

    def test_budget_table_and_other_total_names(self):
        # 72587727：預算對照表「本會收入／本會支出」；07881155：「經費總收入合计／經費總支出合计」；10903061：「收入净额」
        toks = rows(("本會收入", "2,306,893", "2,835,300"), ("捐款收入", "2,128,071"), ("本會支出", "1,832,080", "2,318,500"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5),
                         {"donation": 2_128_071, "income_total": 2_306_893, "expense_total": 1_832_080})
        toks = rows(("捐赠收入", "47, 931, 814"), ("經费總收入合计", "67,236,095"), ("經费總支出合计", "61,089,235"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5)["expense_total"], 61_089_235)
        toks = rows(("捐款收入", "5, 988, 224"), ("收入净额", "10,129,864"), ("支出合計", "(9,855,038)"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5)["income_total"], 10_129_864)

    def test_cpa_report_funding_totals(self):
        # LK-214 司改會 20081965 111 年度會計師報告：「經費收入合計／經費支出合計」（辨識常認成簡體）
        toks = rows(("捐贈收入", "36,608,275", "95"), ("經費收入合計", "38,375,174", "99"),
                    ("活動支出", "9,166,989"), ("经费支出合计", "37,029,761", "96"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5),
                         {"donation": 36_608_275, "income_total": 38_375_174, "expense_total": 37_029_761})

    def test_label_notes_are_ignored(self):
        # 48718777：「捐贈收入（附註三及十五）」
        toks = rows(("捐贈收入（附註三及十五）", "58,700,000"), ("收入合計", "60,599,671"), ("支出合計", "57,160,011"))
        self.assertEqual(twnpos.pick_values(toks, row_tol=5),
                         {"donation": 58_700_000, "income_total": 60_599_671, "expense_total": 57_160_011})

    def test_cash_statement_and_far_off_amounts_not_used(self):
        # 現金出納表的「本期支出」跟收支表的支出合計不一樣，不收；差五倍以上的多半是對錯行
        toks = rows(("捐款收入", "1,800"), ("收入合計", "875,860"), ("本期支出", "808,850"))
        self.assertIsNone(twnpos.pick_values(toks, row_tol=5)["expense_total"])
        toks = rows(("捐款收入", "1,000,000"), ("收入合計", "2,000,000"), ("支出合計", "90,000,000"))
        self.assertIsNone(twnpos.pick_values(toks, row_tol=5)["expense_total"])

    def test_two_column_row_does_not_borrow_the_other_side(self):
        # 10795773：「收入合计 | 25,250,947|100%（辨識黏在一起）| 支出合計 | 24, 833, 877」——收入讀不到就留空，不拿右邊的支出
        toks = [(10, 0, 50, "捐款收入"), (10, 100, 200, "384, 500"),
                (40, 0, 50, "收入合计"), (40, 100, 200, "25,250,947|100%"), (40, 300, 360, "支出合計"),
                (40, 400, 500, "24, 833, 877")]
        self.assertEqual(twnpos.pick_values(toks, row_tol=5),
                         {"donation": 384_500, "income_total": None, "expense_total": 24_833_877})

    def test_expense_on_next_page(self):
        page1 = rows(("捐款收入", "3,000,000"), ("收入合計", "4,000,000"))
        page2 = rows(("其他費用", "248,143"), ("費用總計", "3,500,000"))
        self.assertEqual(twnpos._scan(iter([page1, page2]), row_tol=5),
                         {"donation": 3_000_000, "income_total": 4_000_000, "expense_total": 3_500_000})


class MergeCharsTests(unittest.TestCase):
    """LK-280：科目排成「捐　贈　收　入」，辨識一字一塊，接回一個詞才比對得到。"""

    @classmethod
    def setUpClass(cls):
        data = json.loads((FX / "twnpos_ocr_makeawish_113_114.json").read_text(encoding="utf-8"))
        cls.pages = {year: [tuple(t) for t in v["tokens"]] for year, v in data.items()}

    def test_spaced_labels_were_unreadable_before(self):
        self.assertIsNone(twnpos.pick_values(self.pages["114"], row_tol=18))

    def test_makeawish_114_and_113(self):
        got = {y: twnpos.pick_values(twnpos.merge_chars(p, row_tol=18), row_tol=18) for y, p in self.pages.items()}
        self.assertEqual(got["114"], {"donation": 18_119_308, "income_total": 19_214_798, "expense_total": 17_076_568})
        self.assertEqual(got["113"]["donation"], 18_632_832)
        self.assertEqual(got["113"]["income_total"], 19_745_769)

    def test_overlapping_boxes_still_join(self):
        # 「支」的框右緣超過「出」的左緣
        toks = [(10, 174, 227, "支"), (10, 218, 256, "出"), (10, 279, 310, "合"), (10, 333, 362, "計")]
        self.assertEqual([t[3] for t in twnpos.merge_chars(toks, row_tol=5)], ["支出合計"])

    def test_note_column_and_whole_words_stay_apart(self):
        toks = [(10, 0, 120, "捐贈收入"), (10, 135, 160, "三"),       # 本來就一整塊的詞不再接字
                (40, 0, 30, "收"), (40, 50, 80, "入"), (40, 250, 280, "三"),  # 遠處的附註欄不接
                (70, 0, 30, "費"), (70, 40, 90, "十五")]                       # 兩個字以上的附註不接
        self.assertEqual([t[3] for t in twnpos.merge_chars(toks, row_tol=5)], ["捐贈收入", "三", "收入", "三", "費", "十五"])

    def test_amounts_are_untouched(self):
        toks = [(10, 0, 30, "捐"), (10, 40, 70, "款"), (10, 200, 300, "1,000"), (10, 310, 330, "元")]
        self.assertEqual([t[3] for t in twnpos.merge_chars(toks, row_tol=5)], ["捐款", "1,000", "元"])


class ParseReportTests(unittest.TestCase):
    def test_text_pdf_uses_donation_subtotal(self):
        r = twnpos.parse_report((FX / "twnpos_report_A0364_114.pdf").read_bytes(), ocr=False)
        # 一般捐款 1,443,951＋公益勸募 329,288＋專案 2,211,666＝合計 3,984,905
        # 費用總計印在第 2 頁（LK-74：捐款那頁沒有支出合計就看下一頁）
        self.assertEqual(r, {"donation": 3_984_905, "income_total": 7_910_950, "expense_total": 7_018_788, "method": "文字"})

    def test_unreadable_gives_no_numbers(self):
        self.assertEqual(twnpos.parse_report(b"not a pdf", ocr=False),
                         {"donation": None, "income_total": None, "expense_total": None, "method": ""})


@unittest.skipUnless(importlib.util.find_spec("rapidocr_onnxruntime"), "沒裝 OCR 套件（Python 3.13 以上的開發機）")
class OcrInstalledTests(unittest.TestCase):
    """正式機映像檔（Python 3.12）裝得到 OCR、真的辨識得出字（LK-88）。只有一頁，約幾秒。"""

    def test_ocr_reads_words_from_rendered_page(self):
        words = next(twnpos._ocr_pages((FX / "twnpos_report_A0364_114.pdf").read_bytes()))
        text = "".join(w[3] for w in words)
        self.assertIn("捐", text)
        self.assertTrue(all(len(w) == 4 for w in words))


class FakeResponse:
    def __init__(self, payload=None, text="", content=b"", url=""):
        self._payload, self.text, self.content, self.url = payload, text, content, url

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self):
        self.urls = []

    def get(self, url, params=None, **kw):
        self.urls.append((url, params))
        if "api.oen.tw" in url:
            return FakeResponse({"data": {"articles": [
                {"id": "M1", "title": "財團法人新北市私立新希望基金會", "subtitle": "會員編號：F0587"},
                {"id": "M2", "title": "社團法人台灣性別平等教育協會", "subtitle": "會員編號：A0364"},
                {"id": "M3", "title": "對不到的協會", "subtitle": "會員編號：A9999"},
            ]}, "paging": {"next": None}})
        if url.endswith("/team/M1"):
            return FakeResponse({"post": {"i18nData": {"sections": [
                {"type": "callToAction", "content": {"text": "瀏覽財務報告",
                                                     "link": "https://drive.google.com/drive/folders/1mZW9OW87mpPbgJfiCUsfrE2p_MJF1Ty9"}}]}}})
        if url.endswith("/team/M2"):
            return FakeResponse({"post": {"i18nData": {"sections": [
                {"type": "callToAction", "content": {"text": "瀏覽財務報告", "link": "https://supr.link/abc"}}]}}})
        if url == "https://supr.link/abc":  # 短網址頁面裡才有雲端網址
            return FakeResponse(text='<a href="https://drive.google.com/open?id=FOLDER2abcdefghij&usp=drive_copy">')
        if url.endswith("/embeddedfolderview"):
            if params["id"] == "FOLDER2abcdefghij":
                return FakeResponse(text=(
                    '<a href="https://drive.google.com/file/d/FILE114/view?usp=drive_web"><div class="flip-entry-title">114_financial-report_A0364.pdf</div></a>'
                    '<a href="https://drive.google.com/file/d/FILE109/view?usp=drive_web"><div class="flip-entry-title">109_financial-report_A0364_01.pdf</div></a>'))
            return FakeResponse(text=(FX / "twnpos_folder.html").read_text(encoding="utf-8"))
        if url.endswith("/uc"):
            if params["id"] == "FILE114":
                return FakeResponse(content=(FX / "twnpos_report_A0364_114.pdf").read_bytes())
            return FakeResponse(content=b"<html>not a pdf</html>")
        raise AssertionError(url)


class FetchTests(unittest.TestCase):
    ORGS = [("10000587", "財團法人新北市私立新希望基金會"), ("10000364", "社團法人台灣性別平等教育協會")]

    def test_items_follow_short_links_and_skip_old_years(self):
        client = FakeClient()
        items = list(twnpos.fetch(client, since_roc=111, orgs=self.ORGS))
        self.assertEqual([(i.ubn, i.external_id) for i in items], [("10000587", "F0587-114"), ("10000364", "A0364-114")])
        a0364 = items[1]
        self.assertEqual(a0364.data["contributions"], 3_984_905)
        self.assertEqual(a0364.data["total_revenue"], 7_910_950)
        self.assertEqual(a0364.data["total_expenses"], 7_018_788)
        self.assertEqual(a0364.data["parser"], twnpos.PARSER_VERSION)
        self.assertEqual(a0364.data["method"], "text")
        self.assertEqual(a0364.data["document_url"], "https://drive.google.com/file/d/FILE114/view")
        self.assertEqual(a0364.source_url, "https://drive.google.com/file/d/FILE114/view")
        # 新希望的檔案下載回來不是 PDF：照樣記一筆（留報告連結），數字留空
        self.assertIsNone(items[0].data["contributions"])
        self.assertFalse(any("M3" in u for u, _ in client.urls))  # 對不到的會員不看會員頁

    def test_known_reports_not_downloaded(self):
        client = FakeClient()
        items = list(twnpos.fetch(client, since_roc=111, orgs=self.ORGS, have={"A0364-114"}))
        self.assertEqual([i.external_id for i in items], ["F0587-114"])
        self.assertFalse(any(p and p.get("id") == "FILE114" for u, p in client.urls if u.endswith("/uc")))

    def test_listed_counts_members_even_when_nothing_new(self):
        listed = [0]
        items = list(twnpos.fetch(FakeClient(), since_roc=111, orgs=self.ORGS, have={"A0364-114", "F0587-114"},
                                  listed=listed))
        self.assertEqual(items, [])
        self.assertGreater(listed[0], 0)


if __name__ == "__main__":
    unittest.main()
