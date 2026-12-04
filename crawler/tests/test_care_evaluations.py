"""LK-174 兒少安置機構評鑑結果：等第與複評、107 年度 CSV、111 年度一覽表 PDF（含折行名稱）、公告列表找新年度、對組織。

樣本取自 2026-12-02 真實檔案：CSV 留表頭＋6 列（cp950，含複評通過／不通過、臺北市自辦、更生團契兩家）；
PDF 只留一覽表第 2 頁（序號 19～36）；公告列表留第 21 頁的公告連結；公告頁只留附件那一段。
名單是政府公告的機構名稱，沒有個人姓名。
"""

import unittest
from pathlib import Path

from npofile_crawler import care_evaluations as c
from npofile_crawler.grants import OrgMatcher

FX = Path(__file__).parent / "fixtures" / "care_evaluations"

ORGS = [
    ("72856004", "財團法人基督教更生團契桃園市私立少年之家"),
    ("00985373", "財團法人基督教更生團契"),
    ("11111111", "財團法人天主教善牧社會福利基金會"),
]


class GradeTests(unittest.TestCase):
    def test_grades(self):
        self.assertEqual(c.parse_grade("甲"), ("甲", None, None, ""))
        self.assertEqual(c.parse_grade("丙(複評通過)"), ("丙", True, True, ""))
        self.assertEqual(c.parse_grade("丁(複評不通過)"), ("丁", True, False, ""))
        self.assertEqual(c.parse_grade("優(106年臺北市自行辦理)"), ("優", None, None, "106年臺北市自行辦理"))
        with self.assertRaises(ValueError):
            c.parse_grade("合格")


class CsvTests(unittest.TestCase):
    def test_rows(self):
        rows = c.parse_csv((FX / "eval107.csv").read_bytes())
        self.assertEqual(len(rows), 6)
        self.assertEqual({r.year for r in rows}, {107})
        by_seq = {r.seq: r for r in rows}
        self.assertEqual(by_seq[30].name, "財團法人基督教更生團契桃園市私立少年之家")
        self.assertEqual((by_seq[30].grade, by_seq[30].city), ("甲", "桃園市"))
        hl = by_seq[102]
        self.assertEqual((hl.grade, hl.recheck, hl.recheck_passed), ("丙", True, True))
        self.assertEqual((by_seq[24].grade, by_seq[24].recheck_passed), ("丁", False))
        self.assertEqual(by_seq[6].note, "106年臺北市自行辦理")


class PdfTests(unittest.TestCase):
    def test_page(self):
        # 片段從序號 19 開始：照整份讀（應從 1 開始）會當成版面變了而報錯
        with self.assertRaises(RuntimeError):
            c.parse_pdf((FX / "eval111-page2.pdf").read_bytes(), 111)
        rows = c.parse_pdf((FX / "eval111-page2.pdf").read_bytes(), 111, start=19)
        self.assertEqual([r.seq for r in rows], list(range(19, 37)))
        first = rows[0]
        self.assertEqual((first.name, first.grade, first.authority),
                         ("財團法人基督教更生團契桃園市私立少年之家", "乙", "桃園市政府社會局"))
        # 名稱折成兩行的要接回來
        self.assertEqual(rows[3].name, "財團法人勵馨社會福利事業基金會附設台中市私立春菊馨家園")
        self.assertEqual(rows[10].name, "財團法人天主教善牧社會福利基金會附設台南嬰兒之家")
        self.assertEqual(rows[13].grade, "丙")
        self.assertEqual({r.year for r in rows}, {111})
        self.assertTrue(all(r.recheck is None for r in rows))


class NoticeTests(unittest.TestCase):
    def test_list_and_pdf_link(self):
        found = c.notices((FX / "list.html").read_text(encoding="utf-8"))
        self.assertEqual(found, {111: "https://www.mohw.gov.tw/cp-18-78203-1.html"})
        self.assertEqual(c.pdf_link((FX / "notice.html").read_text(encoding="utf-8")),
                         "https://www.mohw.gov.tw/dl-88162-31a9a8bd-8079-47a1-b261-f815700f3e45.html")
        with self.assertRaises(RuntimeError):
            c.pdf_link("<html></html>")


class ItemTests(unittest.TestCase):
    def test_match(self):
        m = OrgMatcher(ORGS)
        rows = {r.seq: r for r in c.parse_csv((FX / "eval107.csv").read_bytes())}
        own = c.to_item(rows[30], m, c.DATASET_107, c.CSV_107)
        self.assertEqual((own.kind, own.ubn, own.external_id), ("care_eval", "72856004", "107-30"))
        self.assertEqual(own.data["grade"], "甲")
        attached = c.to_item(rows[102], m, c.DATASET_107, c.CSV_107)
        self.assertEqual(attached.ubn, "00985373")  # 附設機構歸給母法人
        self.assertEqual(attached.data["name"], "財團法人基督教更生團契附設花蓮縣私立信望愛少年學園")
        public = c.to_item(rows[6], m, c.DATASET_107, c.CSV_107)
        self.assertEqual(public.ubn, "")  # 對不上：統編空白，後端照存、後台指定


class FakeResponse:
    def __init__(self, text="", content=b""):
        self.text, self.content = text, content


class FakeClient:
    def __init__(self):
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        if url == c.CSV_107:
            return FakeResponse(content=(FX / "eval107.csv").read_bytes())
        if url.startswith(c.SITE + "/lp-18-1-"):
            return FakeResponse((FX / "list.html").read_text(encoding="utf-8") if "-1-1-" in url else "<html></html>")
        if url == c.KNOWN_NOTICES[111]:
            return FakeResponse((FX / "notice.html").read_text(encoding="utf-8"))
        raise AssertionError(url)


class FetchTests(unittest.TestCase):
    def test_fetch_limit(self):
        client = FakeClient()
        listed = [0]
        items = list(c.fetch(client, limit=4, orgs=ORGS, listed=listed))
        self.assertEqual(len(items), 4)
        self.assertEqual(listed[0], 2)  # 107 CSV＋111 公告
        self.assertEqual(len([u for u in client.urls if "/lp-18-1-" in u]), c.LIST_PAGES)


if __name__ == "__main__":
    unittest.main()
