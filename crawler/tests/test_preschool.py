"""LK-349 教保資訊網裁罰：翻頁、只收罰機構的、人名不存、用處分當時的園名對組織、頁面變了就停。

樣本是 2027-01-01 的查詢結果，只留 5 家；負責人、行為人姓名全部換成假名，地址電話與表單的加密欄位拿掉。
"""

import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from npofile_crawler import preschool as p
from npofile_crawler.grants import OrgMatcher
from npofile_crawler.sources import SOURCES

FX = Path(__file__).parent / "fixtures" / "preschool"
FAKE_NAMES = ("王大明", "李小華", "陳美玲", "林志強", "張雅婷", "黃俊傑", "吳淑芬", "劉建國", "周文雄", "鄭家豪", "許雅文", "蔡明哲", "謝佩君", "郭柏翰")
ORGS = [
    ("1", "財團法人中華民國唐氏症基金會"), ("2", "財團法人實踐大學"), ("3", "社團法人中華音樂舞蹈暨表演藝術教育協會"),
    ("4", "社團法人家庭婦幼關懷協會"), ("5", "財團法人台北市中華基督教青年會"),
]


def text(name):
    return (FX / name).read_text(encoding="utf-8")


class FakeClient:
    """照順序回查詢結果：搜尋 → 第 1 頁，按下一頁 → 第 2 頁。"""

    def __init__(self, replace=(), pages=("list-1.html", "list-2.html")):
        self.replace, self.pages, self.posts, self.details = replace, pages, [], []

    def _reply(self, body):
        for old, new in self.replace:
            body = body.replace(old, new)
        return mock.Mock(text=body)

    def get(self, url, **kwargs):
        if "sch=" not in url:
            return self._reply(text("list-1.html"))
        self.details.append(url)
        return self._reply(text(f"detail-{url.split('sch=')[1][0]}.html"))

    def post(self, url, data, **kwargs):
        self.posts.append(data)
        return self._reply(text(self.pages[1 if "__EVENTTARGET" in data else 0]))


def detail(name="甲幼兒園", role="負責人：王大明", basis="幼兒教育及照顧法<br>第52條第6款(111/6/29修正公布)", violated="第43條第3項-費用超收<br>說明。",
           day="2026/1/5", no="字第1號", penalty="罰鍰：6,000&nbsp;元"):
    head = "".join(f"<th>{h}</th>" for h in p.DETAIL_HEADERS)
    cells = "".join(f"<td><span>{c}</span></td>" for c in (day, name, no, basis, violated, role, penalty))
    return f'<table id="GridView1"><tr>{head}</tr><tr>{cells}</tr></table>'


class ListTests(unittest.TestCase):
    def test_pages_and_dedupe(self):
        client, listed = FakeClient(), [0]
        items = list(p.fetch(client, orgs=ORGS, listed=listed))
        self.assertEqual((len(items), listed[0], len(client.details)), (6, 5, 5))  # 5 個關鍵字查到同一批，明細只讀一次
        self.assertEqual([d["txtKeyNameS"] for d in client.posts[::2]], list(p.KEYWORDS))
        self.assertEqual(client.posts[1]["__EVENTTARGET"], "PageControl1$lbNextPage")
        self.assertNotIn("btnSearch", client.posts[1])
        self.assertTrue(client.details[0].endswith("?sch=a%2b=="))

    def test_limit(self):
        client = FakeClient()
        list(p.fetch(client, limit=2, orgs=ORGS))
        self.assertEqual(len(client.details), 2)

    def test_changed_list_fails(self):
        cases = {
            "沒有表單": FakeClient([("__VIEWSTATE", "x")]),
            "沒有結果": FakeClient([("GridView1_lbView_", "x")]),
            "沒有明細連結": FakeClient([("punish_view", "other")]),
            "沒有下一頁": FakeClient([("PageControl1_lbNextPage", "x")]),
            "翻頁翻不動": FakeClient(pages=("list-1.html", "list-1.html")),
        }
        for label, client in cases.items():
            with self.subTest(label), self.assertRaises(p.PageChanged):
                list(p.fetch(client, orgs=ORGS))


class DetailTests(unittest.TestCase):
    def test_only_institutions(self):
        """行為人（老師）不收；寫「負責人」但依據是只罰個人的條文也不收（d）。"""
        self.assertEqual([len(p.parse_detail(text(f"detail-{k}.html"), "臺北市")) for k in "abcde"], [1, 2, 1, 0, 2])
        self.assertEqual(p.parse_detail(detail(role="負責人：王大明", basis="教保服務人員條例<br>第40條第2款"), "臺北市"), [])

    def test_no_person_names(self):
        blob = repr(list(p.fetch(FakeClient(), orgs=ORGS)))
        for name in FAKE_NAMES:
            self.assertNotIn(name, blob)
        row = p.parse_detail(detail(name="王大明幼兒園", violated="第1條<br>王大明未改善。"), "臺北市")[0]
        self.assertEqual((row.name, row.detail), ("○○○幼兒園", "○○○未改善。"))

    def test_bad_cell_fails_without_leaking(self):
        for change in ({"role": "王大明"}, {"day": "115年"}, {"no": ""}, {"name": ""}, {"basis": ""}, {"violated": ""}, {"penalty": ""}):
            with self.subTest(change), self.assertRaises(p.PageChanged) as caught:
                p.parse_detail(detail(**change), "臺北市")
            self.assertNotIn("王大明", str(caught.exception))
        for html in ("", detail().replace("處分依據", "依據"), detail().replace("<td><span>字第1號</span></td>", "")):
            with self.assertRaises(p.PageChanged):
                p.parse_detail(html, "臺北市")


class MatchTests(unittest.TestCase):
    def test_operator_at_the_time(self):
        """大直、瑠公後來換了承辦單位：掛處分當時那一家，不掛現在的。"""
        items = list(p.fetch(FakeClient(), orgs=ORGS))
        self.assertEqual([i.ubn for i in items], ["2", "3", "3", "", "5", "5"])

    def test_school_page_first(self):
        name = "臺北市甲非營利幼兒園（委託社團法人乙協會辦理）"
        matcher = OrgMatcher([("1", name), ("2", "社團法人乙協會")])
        self.assertEqual(p.match(matcher, name), "1")

    def test_same_school_other_operator_not_used(self):
        """站上只有沒寫承辦單位的同一個園：分不出是哪一手，不掛；承辦單位對得到就掛承辦單位。"""
        name = "臺北市甲非營利幼兒園（委託社團法人乙協會辦理）"
        bare = ("1", "臺北市甲非營利幼兒園")
        self.assertEqual(p.match(OrgMatcher([bare]), name), "")
        self.assertEqual(p.match(OrgMatcher([bare, ("2", "社團法人乙協會")]), name), "2")

    def test_attached_school(self):
        name = "財團法人甲堂附設臺北市私立乙幼兒園"
        self.assertEqual(p.match(OrgMatcher([("1", "財團法人甲堂")]), name), "1")
        self.assertEqual(p.match(OrgMatcher([("1", "財團法人甲堂"), ("2", name)]), name), "2")
        self.assertEqual(p.match(OrgMatcher([("1", "財團法人甲堂"), ("2", "財團法人甲堂")]), name), "")


class ItemTests(unittest.TestCase):
    def test_fields(self):
        item = list(p.fetch(FakeClient(), orgs=ORGS))[4]
        name = "財團法人台北市中華基督教青年會附設臺北市私立永吉幼兒園"
        self.assertEqual(item.source_url, p.SEARCH_URL)
        self.assertEqual(item.data, {
            "category": "preschool", "org_name": name, "county": "臺北市", "authority": "臺北市政府",
            "decided_on": date(2025, 6, 16), "document_no": "北市教前字第1143071448號",
            "law": "幼兒教育及照顧法第52條第6款（違反第43條第3項：費用超收）", "content": "幼兒園收費超過備查數額及項目。",
            "fine_text": "罰鍰新臺幣 60,000 元", "reason": f"受處分機構（處分當時的園名）：{name}",
        })

    def test_not_a_fine(self):
        data = list(p.fetch(FakeClient(), orgs=ORGS))[3].data
        self.assertEqual(data["fine_text"], "")
        self.assertTrue(data["content"].startswith("停止招生：2022/11/10～2023/01/31。"))

    def test_id_stable_when_corrected(self):
        one = lambda **k: p.external_id(p.parse_detail(detail(**k), "臺北市")[0])  # noqa: E731
        self.assertEqual(one(), one(penalty="罰鍰：9,000元", violated="第43條第3項-費用超收<br>更正後的說明。"))
        self.assertEqual(len({one(), one(no="字第2號"), one(day="2026/1/6"), one(name="乙幼兒園"), one(violated="第16條<br>說明。")}), 5)
        self.assertLessEqual(len(one()), 50)

    def test_source(self):
        src = SOURCES[p.KEY]
        self.assertEqual((src.official, src.every_days), (True, 7))


if __name__ == "__main__":
    unittest.main()
