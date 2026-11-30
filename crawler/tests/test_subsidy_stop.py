"""LK-67 衛福部違規停止補助名單：token、明細編號、明細頁欄位、只收非營利、編號穩定、查詢帶含過期。

樣本取自 2026-11-30 真實頁面（去掉 script、token 換成 test-token）：查詢結果留 3 筆（協會、診所、財團法人）、
明細頁 3 份。名單是政府公告的單位名稱，沒有個人姓名。
"""

import unittest
from datetime import date
from pathlib import Path

from npofile_crawler import subsidy_stop as s
from npofile_crawler.grants import OrgMatcher

FX = Path(__file__).parent / "fixtures" / "subsidy_stop"


def page(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


ORGS = [("81290866", "社團法人臺南市繻愛希望教育關懷協會")]


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeClient:
    def __init__(self):
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, None))
        if url == s.INDEX_URL:
            return FakeResponse(page("index.html"))
        vid = url.rsplit("/", 1)[-1]
        return FakeResponse(page(f"view-{vid}.html"))

    def post(self, url, data=None, **kwargs):
        self.calls.append(("POST", url, data))
        return FakeResponse(page("search.html"))


class ParseTests(unittest.TestCase):
    def test_token_and_ids(self):
        self.assertEqual(s.token(page("index.html")), "test-token")
        self.assertEqual(s.view_ids(page("search.html")), ["1487855", "2327862", "2653255"])
        with self.assertRaises(RuntimeError):
            s.token("<html></html>")

    def test_view_fields(self):
        row = s.parse_view(page("view-1487855.html"), "1487855")
        self.assertEqual(row["name"], "社團法人臺南市繻愛希望教育關懷協會")
        self.assertEqual(row["county"], "臺南市")
        self.assertEqual(row["reason"], "薪資未全額給付")
        self.assertEqual(row["authority"], "衛生福利部社會及家庭署")
        self.assertEqual(row["found_on"], date(2023, 4, 27))
        self.assertEqual(row["announced_on"], date(2023, 6, 1))
        self.assertEqual((row["stop_from"], row["stop_to"]), (date(2023, 4, 27), date(2025, 4, 26)))
        self.assertIn("不再給予補助", row["rule"])

    def test_view_missing_name(self):
        self.assertIsNone(s.parse_view("<html><p>空的</p></html>", "1"))

    def test_cjk_date(self):
        self.assertEqual(s.cjk_date("自 115年01月01日"), date(2026, 1, 1))
        self.assertIsNone(s.cjk_date("115年13月01日"))
        self.assertIsNone(s.cjk_date(""))


class ItemTests(unittest.TestCase):
    def setUp(self):
        self.rows = [s.parse_view(page(f"view-{v}.html"), v) for v in ("1487855", "2327862", "2653255")]

    def test_only_npo_or_known(self):
        items = list(s.to_items(self.rows, OrgMatcher(ORGS)))
        names = [i.data["org_name"] for i in items]
        self.assertEqual(names, ["社團法人臺南市繻愛希望教育關懷協會", "財團法人苗栗縣私立海青老人養護中心"])
        self.assertNotIn("旅行心理治療所", names)  # 診所不收
        self.assertEqual([i.ubn for i in items], ["81290866", ""])  # 對不上的統編空白、進審核清單

    def test_item_fields(self):
        item = next(s.to_items(self.rows[:1], OrgMatcher(ORGS)))
        self.assertEqual(item.kind, "penalty")
        self.assertEqual(item.external_id, "mohw_subsidy_stop-1487855")
        self.assertEqual(item.source_url, "https://socialcom.mohw.gov.tw/swalPublic/front/taView/1487855")
        d = item.data
        self.assertEqual(d["category"], "subsidy_stop")
        self.assertEqual(d["authority"], "衛生福利部社會及家庭署")
        self.assertEqual(d["decided_on"], date(2023, 4, 27))
        self.assertEqual(d["content"], "停止補助：薪資未全額給付；停止補助期間 112/04/27～114/04/26")
        self.assertTrue(d["reason"].startswith("公告日期 112/06/01"))
        self.assertNotIn("fine_text", d)


class FetchTests(unittest.TestCase):
    def test_fetch_posts_with_expired_and_reads_each_view(self):
        client = FakeClient()
        listed = [0]
        items = list(s.fetch(client, orgs=ORGS, listed=listed))
        self.assertEqual(len(items), 2)
        self.assertEqual(listed, [3])
        post = next(c for c in client.calls if c[0] == "POST")
        self.assertEqual(post[2]["isOver"], "1")
        self.assertEqual(post[2]["SYNCHRONIZER_TOKEN"], "test-token")
        views = [c[1] for c in client.calls if "taView" in c[1]]
        self.assertEqual(len(views), 3)

    def test_fetch_limit(self):
        self.assertEqual(len(list(s.fetch(FakeClient(), limit=1, orgs=ORGS))), 1)

    def test_same_id_across_runs(self):
        a = [i.external_id for i in s.fetch(FakeClient(), orgs=ORGS)]
        b = [i.external_id for i in s.fetch(FakeClient(), orgs=ORGS)]
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
