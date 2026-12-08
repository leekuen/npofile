"""LK-260 知名 NPO 獎項：公益貢獻獎 CSV（104 年舊制等第、112 年度年度欄寫錯）、人工名單、對組織、去重。

樣本取自 2026-12-08 政府資料開放平臺 45434（104 年優等）與 170198（112 年金質獎）的前 3 列；
人工名單樣本的網址是假的（example.org），只測讀法。名單都是團體名稱，沒有個人。
"""

import unittest
from pathlib import Path

from npofile_crawler import awards as a
from npofile_crawler.grants import OrgMatcher

FX = Path(__file__).parent / "fixtures" / "awards"


class SocialCsvTests(unittest.TestCase):
    def test_old_system_name(self):
        rows = a.parse_social_csv((FX / "social104.csv").read_bytes(), None, "https://data.gov.tw/dataset/45434", "f")
        self.assertEqual(len(rows), 3)
        self.assertEqual({(r.year, r.level) for r in rows}, {(104, "優等")})
        self.assertEqual(rows[0].award_name, "104年度全國性社會團體工作評鑑")
        self.assertEqual(rows[0].organizer, a.SOCIAL_ORGANIZER)

    def test_dataset_year_wins(self):
        # 112 年度的 CSV 年度欄從 112 一路加上去：一律用資料集的年度
        rows = a.parse_social_csv((FX / "social112.csv").read_bytes(), 112, "u", "f")
        self.assertEqual({r.year for r in rows}, {112})
        self.assertEqual({r.level for r in rows}, {"金質獎"})
        self.assertEqual(rows[0].award_name, "112年度全國性社會團體公益貢獻獎")

    def test_big5_and_blank_rows(self):
        text = "SeqNo,YYY(ROC),type,Accociation Name,Result,Accociation Name\r\n1,108,全國性,臺灣建築學會,銀質獎 ,x\r\n2,108,全國性,,銀質獎,x\r\n"
        rows = a.parse_social_csv(text.encode("cp950"), None, "u", "f")
        self.assertEqual([(r.name, r.level) for r in rows], [("臺灣建築學會", "銀質獎")])

    def test_bad_year_raises(self):
        text = "SeqNo,YYY(ROC),type,Accociation Name,Result,x\n1,一百,全國性,某協會,金質獎,x\n"
        with self.assertRaises(RuntimeError):
            a.parse_social_csv(text.encode(), None, "u", "f")


class CuratedTests(unittest.TestCase):
    def test_rows(self):
        rows = a.parse_curated((FX / "curated.csv").read_text(encoding="utf-8"))
        self.assertEqual([(r.award, r.year, r.level) for r in rows],
                         [("chuanshan", 113, "得獎"), ("cw_csr", 112, "非營利組織組 大型")])

    def test_missing_source_raises(self):
        text = "award,award_name,organizer,year,level,winner_name,source_url\nchuanshan,傳善獎,x,113,得獎,某基金會,\n"
        with self.assertRaises(ValueError):
            a.parse_curated(text)

    def test_unknown_award_raises(self):
        text = "award,award_name,organizer,year,level,winner_name,source_url\nnobel,諾貝爾,x,113,得獎,某基金會,https://x\n"
        with self.assertRaises(ValueError):
            a.parse_curated(text)

    def test_bundled_file_parses(self):
        # 跟程式一起出貨的人工名單：每列都要讀得進來、有出處
        if a.CURATED.exists():
            rows = a.parse_curated(a.CURATED.read_text(encoding="utf-8"))
            self.assertTrue(all(r.source_url.startswith("http") for r in rows))


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.m = OrgMatcher([
            ("01013685", "社團法人中華民國智障者家長總會"),
            ("11111111", "社團法人中國工程師學會"),
            ("22222222", "財團法人中國工程師學會"),
            ("33333333", "財團法人罕見疾病基金會"),
        ], loose_prefix=True)

    def test_bare_name_matches_unique(self):
        self.assertEqual(a.match(self.m, "中華民國智障者家長總會"), "01013685")
        self.assertEqual(a.match(self.m, "財團法人罕見疾病基金會"), "33333333")

    def test_ambiguous_and_missing(self):
        self.assertEqual(a.match(self.m, "中國工程師學會"), "")
        self.assertEqual(a.match(self.m, "中華民國健行登山會"), "")

    def test_item_and_id(self):
        row = a.Row("social_contribution", "109年度全國性社會團體公益貢獻獎", a.SOCIAL_ORGANIZER, 109, "金質獎",
                    "中華民國智障者家長總會", "https://data.gov.tw/dataset/45434")
        item = a.to_item(row, self.m)
        self.assertEqual((item.kind, item.ubn), ("award", "01013685"))
        self.assertTrue(item.external_id.startswith("social_contribution-109-"))
        self.assertEqual(item.external_id, a.external_id(row))


class AliveTests(unittest.TestCase):
    def test_same_name_picks_the_one_not_cancelled(self):
        orgs = [("94800552", "財團法人中華民國佛教慈濟慈善事業基金會"), ("38922027", "財團法人中華民國佛教慈濟慈善事業基金會"),
                ("11111111", "社團法人中國工程師學會"), ("22222222", "財團法人中國工程師學會")]
        m = a.AwardMatcher(orgs, cancelled=["38922027"])
        self.assertEqual(a.match(m, "財團法人中華民國佛教慈濟慈善事業基金會"), "94800552")
        self.assertEqual(a.match(m, "中國工程師學會"), "")  # 兩家都營運中：照舊不掛
        self.assertEqual(a.match(a.AwardMatcher(orgs), "財團法人中華民國佛教慈濟慈善事業基金會"), "")


class FetchTests(unittest.TestCase):
    def test_dedupes_and_counts_files(self):
        class Resp:
            def __init__(self, content=b"", data=None):
                self.content, self._data = content, data

            def json(self):
                return self._data

        csv104 = (FX / "social104.csv").read_bytes()

        class Client:
            def get(self, url):
                if "/api/v2/rest/dataset/" in url:
                    return Resp(data={"result": {"distribution": [{"resourceDownloadUrl": "https://x/a"},
                                                                  {"resourceDownloadUrl": "https://x/b"}]}})
                return Resp(content=csv104)  # 兩份檔內容一樣：同一筆只出一次

        old = a.DATASETS
        a.DATASETS = {45434: None}
        try:
            listed = [0]
            items = list(a.fetch(Client(), orgs=[("01", "台灣建築學會")], listed=listed))
        finally:
            a.DATASETS = old
        social = [i for i in items if i.data["award"] == a.SOCIAL_AWARD]
        self.assertEqual(len(social), 3)
        self.assertEqual(listed[0], 3)  # 兩份 CSV＋人工名單


if __name__ == "__main__":
    unittest.main()
