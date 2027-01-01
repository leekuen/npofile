"""LK-350 長照機構裁處名冊：公告頁找檔、逐字分欄、人名不存、版面變了整份不收、識別碼不隨更正改變、對組織。

樣本 roster.json 是 2026-12-15 版名冊的字與座標（[x0, y, 字寬, 文字]），只留 12 列，負責人姓名全部換成假名。
"""

import json
import unittest
from datetime import date
from pathlib import Path

from npofile_crawler import long_term_care as l
from npofile_crawler.grants import OrgMatcher
from npofile_crawler.sources import SOURCES

FX = Path(__file__).parent / "fixtures" / "long_term_care"
FAKE_NAMES = ("王大明", "李小華", "陳美玲", "林志強", "張雅婷", "黃俊傑", "吳淑芬", "劉建國", "周文雄", "鄭家豪", "許雅文", "蔡明哲", "謝佩君")
ORGS = [
    ("95066924", "清田長照社團法人"), ("85521776", "佳醫長照社團法人"), ("50694012", "社團法人桃園市溫暖關懷協會"),
    ("38455085", "社團法人中華長照協會"), ("17870712", "財團法人桃園市私立國宏老人長期照顧中心（養護型）"),
    ("39685281", "社團法人南投縣左岸成長學苑關懷協會"), ("47919847", "社團法人嘉義縣健康促進暨照顧協會"),
    ("94286062", "財團法人嘉義縣私立瑞泰社會福利基金會私立幸福居家長照機構"),
]


def run_glyphs(x0, y, width, text):
    return [l.Glyph(x0 + i * width, x0 + (i + 1) * width, y, ch) for i, ch in enumerate(text)]


def roster():
    return [[g for line in page for run in line for g in run_glyphs(*run)]
            for page in json.loads((FX / "roster.json").read_text(encoding="utf-8"))]


def line(y=700.0, code="01", county="新北市", decided="115年5月2日", name="財團法人甲基金會附設乙居家長照機構",
         person="王大明", law="第23條", reason="未經主管機關許可遷移。", fine="6萬元"):
    cells = ((30, code), (45, county), (67, decided), (119, name), (438, person), (569, law), (598, reason), (1142, fine))
    return [g for x, text in cells for g in run_glyphs(x, y, 2.88 if x < 45 else 5.0, text)]


class NoticeTests(unittest.TestCase):
    URL = "https://www.mohw.gov.tw/dl-99764-d12741a5-7e6d-4bf6-8b02-4f882cc052d8.html"

    def test_link(self):
        page = (FX / "notice.html").read_text(encoding="utf-8")
        self.assertEqual(l.roster_url(page), self.URL)
        self.assertEqual(l.roster_url(page + page), self.URL)  # 同一個連結出現兩次

    def test_unclear_link_fails(self):
        page = (FX / "notice.html").read_text(encoding="utf-8")
        for bad in ("", page.replace("裁處案件名冊", "申請書"), page + page.replace("dl-99764", "dl-1"),
                    page.replace("https://www.mohw.gov.tw/", "https://example.com/")):
            with self.assertRaises(RuntimeError):
                l.roster_url(bad)


class ParseTests(unittest.TestCase):
    def test_roster(self):
        rows = l.parse(roster())
        self.assertEqual(len(rows), 12)  # 表頭、頁碼、附註的條文都不算
        self.assertEqual(rows[2], l.Row("新北市", date(2026, 11, 9), "佳醫長照社團法人附設新北市私立八里佳醫住宿長照機構",
                                        "第44條", "對長照服務使用者未予以適當之照顧與保護，致傷害之情事", "6萬元"))
        self.assertEqual(rows[1].reason, "對長照服務使用者未予以適當之照顧與保護,致傷害之情事。")  # 開頭的逗號去掉
        self.assertEqual({r.law for r in rows}, {"第23條", "第44條"})
        self.assertEqual(next(r.fine for r in rows if "瑞泰" in r.name), "22萬元")
        self.assertNotIn("資料來源", repr(rows))

    def test_wide_fine_not_cut(self):
        """罰鍰置中，寬的會往左凸出：數字不能掉進事由。"""
        glyphs = [g for g in line(fine="") if g.x0 < 1100] + run_glyphs(1104, 700, 5.0, "20萬元及10萬元")
        row = l.parse([glyphs])[0]
        self.assertEqual((row.reason, row.fine), ("未經主管機關許可遷移。", "20萬元及10萬元"))

    def test_person_names_dropped(self):
        for name in FAKE_NAMES:
            self.assertNotIn(name, repr(l.parse(roster())))
        row = l.parse([line(name="王大明即甲長照機構", person="王大明、李小華", reason="李小華未經許可收容。")])[0]
        self.assertEqual((row.name, row.reason), ("○○○即甲長照機構", "○○○未經許可收容。"))

    def test_bad_cell_fails_without_leaking(self):
        good = line(y=720)
        bad = {
            "代碼": {"code": "甲"}, "縣市": {"county": ""}, "裁處日期": {"decided": "115年5月"}, "機構名稱": {"name": ""},
            "負責人姓名": {"person": ""}, "違反法規": {"law": "長照法"}, "裁罰事由": {"reason": ""}, "罰鍰金額": {"fine": "不明"},
        }
        for label, change in bad.items():
            with self.subTest(label), self.assertRaises(l.LayoutChanged) as caught:
                l.parse([good + line(**change)])
            self.assertIn(label, str(caught.exception))
            self.assertNotIn("王大明", str(caught.exception))
            self.assertNotIn("甲基金會", str(caught.exception))

    def test_shifted_person_column_fails(self):
        """負責人欄往左移、落進機構名稱欄：不能把姓名當成機構名稱的一部分。"""
        glyphs = [g for g in line(person="李") if not 119 <= g.x0 < 437]
        glyphs += run_glyphs(119, 700, 5.0, "甲機構") + run_glyphs(400, 700, 5.0, "王大明")
        with self.assertRaises(l.LayoutChanged):
            l.parse([glyphs])

    def test_wrapped_or_unknown_line_fails(self):
        for extra in (run_glyphs(598, 691, 5.0, "事由的第二行"), run_glyphs(119, 691, 5.0, "名稱的第二行")):
            with self.assertRaises(l.LayoutChanged):
                l.parse([line() + extra + line(y=682)])
            with self.assertRaises(l.LayoutChanged):
                l.parse([line() + extra])

    def test_empty_fails(self):
        with self.assertRaises(l.LayoutChanged):
            l.parse([[]])

    def test_read_glyphs_from_real_pdf(self):
        """PDF → 字與座標：用別的來源的真實 PDF（沒有人名）驗，長照名冊本身有姓名、不放進版控。"""
        pages = l.read_glyphs((FX.parent / "care_evaluations" / "eval111-page2.pdf").read_bytes())
        self.assertEqual(len(pages), 1)
        text = [l._text(x) for x in l._lines(pages[0])]
        self.assertTrue(any("財團法人基督教更生團契桃園市私立少年之家" in t for t in text))


class IdTests(unittest.TestCase):
    def ids(self, *glyphs):
        return l.external_ids(l.parse([[g for x in glyphs for g in x]]))

    def test_stable_when_corrected(self):
        base = self.ids(line(name="社團法人台灣甲協會附設乙長照機購"))
        self.assertEqual(base, self.ids(line(name="社團法人臺灣甲協會附設乙長照機構", fine="12萬元", reason="更正後的事由。")))
        self.assertLessEqual(len(base[0]), 50)

    def test_different_cases_differ(self):
        ids = self.ids(line(y=700), line(y=690), line(y=680, law="第44條"), line(y=670, decided="115年5月3日"))
        self.assertEqual(len(set(ids)), 4)

    def test_unaffected_by_other_rows(self):
        """名冊前面插進別的處分，原本的識別碼不變。"""
        self.assertEqual(self.ids(line(y=700))[0], self.ids(line(y=710, name="別家"), line(y=700))[1])


class ItemTests(unittest.TestCase):
    def test_match_and_filter(self):
        items = list(l.to_items(l.parse(roster()), OrgMatcher(ORGS)))
        by_name = {i.data["org_name"]: i.ubn for i in items}
        self.assertEqual(len(items), 10)  # 12 列裡兩列是公司附設的，不收
        self.assertFalse(any("股份有限公司" in n for n in by_name))
        self.assertEqual([n for n, u in by_name.items() if not u],
                         ["財團法人台南市私立蓮心園社會福利慈善事業基金會附設嘉義縣私立蓮心園居家長照機構"])
        self.assertIn("17870712", by_name.values())  # 「…中心(養護型)附設…」歸母法人

    def test_item_fields(self):
        item = next(i for i in l.to_items(l.parse(roster()), OrgMatcher(ORGS)) if i.ubn == "94286062")
        self.assertEqual(item.source_url, l.NOTICE_URL)
        self.assertEqual(item.data, {
            "category": "long_term_care", "org_name": "財團法人嘉義縣私立瑞泰社會福利基金會私立幸福居家長照機構",
            "county": "嘉義縣", "authority": "嘉義縣政府", "decided_on": date(2026, 9, 7), "law": "長期照顧服務法第44條",
            "content": "未對長照服務使用者予以適當之照顧與保護，有傷害情事。", "fine_text": "罰鍰新臺幣 22 萬元",
            "reason": "受處分機構：財團法人嘉義縣私立瑞泰社會福利基金會私立幸福居家長照機構",
        })

    def test_fine_text(self):
        row = l.parse([line(fine="19萬5仟元")])[0]
        self.assertEqual(l.to_item(row, "x", "").data["fine_text"], "罰鍰新臺幣 19 萬 5 仟元")

    def test_same_name_orgs_and_persons_not_attached(self):
        """同名的組織有兩個就不掛；名稱裡夾著負責人姓名又對不到的不收。"""
        rows = l.parse([line(name="甲協會"), line(name="社團法人王大明協會")])
        items = list(l.to_items(rows, OrgMatcher([("1", "甲協會"), ("2", "甲協會")])))
        self.assertEqual([(i.ubn, i.data["org_name"]) for i in items], [("", "甲協會")])

    def test_source(self):
        src = SOURCES[l.KEY]
        self.assertEqual((src.official, src.every_days), (True, 7))


if __name__ == "__main__":
    unittest.main()
