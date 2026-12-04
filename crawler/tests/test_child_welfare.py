"""LK-172 社家署兒少法裁罰專區：列表解析、詳情解析、人名清除、附設機構對回母法人、只讀沒抓過的、翻頁規則。

樣本取自 2026-12-02 真實頁面（只留主要內容、拿掉下載連結與 script），9 筆：
更生團契附設少年學園（9950）、禪光育幼院（9951）、虐待（12165，第 107 條）、括號夾人名（1206）、「某某即○○中心」（4094）、
名稱後面接人名（952）、「某某未立案托嬰中心」（2674）、機構欄只有個人姓名（1089）、「未立案托嬰中心」＋行為人（11871）。
**所有人名都已換成假名**（王大明、李小華…），repo 裡不放真實姓名。
"""

import unittest
from datetime import date
from pathlib import Path

from npofile_crawler import child_welfare as cw
from npofile_crawler.grants import OrgMatcher

FX = Path(__file__).parent / "fixtures" / "child_welfare"
FAKE_NAMES = ("王大明", "李小華", "陳美玲", "林志強", "張雅婷", "黃俊傑", "吳淑芬", "劉建國", "周文雄")
ORGS = [("00985373", "財團法人基督教更生團契"), ("12345678", "財團法人佛教私立禪光育幼院")]


def page(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


def detail(did: str) -> dict:
    row = cw.parse_detail(page(f"detail-{did}.html"), did)
    assert row is not None
    return row


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeClient:
    def __init__(self, pages=None):
        self.calls: list[str] = []
        self.pages = pages or {1: page("list.html")}

    def get(self, url, **kwargs):
        self.calls.append(url)
        if "/Sanction" in url:
            n = int(url.split("page=")[1].split("&")[0])
            return FakeResponse(self.pages.get(n, ""))
        return FakeResponse(page(f"detail-{url.rsplit('/', 1)[-1]}.html"))


class ListTests(unittest.TestCase):
    def test_rows_and_pages(self):
        rows = cw.list_rows(page("list.html"))
        self.assertEqual(len(rows), 9)
        self.assertIn(("9950", "財團法人基督教更生團契附設花蓮縣私立信望愛少年學園 王大明"), rows)
        self.assertEqual(cw.total_pages(page("list.html")), 1)

    def test_list_url_has_dosearch_and_target(self):
        url = cw.LIST_URL.format(page=2, size=100)
        self.assertIn("target=componey", url)
        self.assertIn("dosearch=true", url)
        self.assertIn("page=2", url)

    def test_maybe_institution_skips_person_only(self):
        self.assertTrue(cw.maybe_institution("財團法人佛教私立禪光育幼院 李小華"))
        self.assertTrue(cw.maybe_institution("張雅婷即小樹苗教育中心//張雅婷"))
        self.assertFalse(cw.maybe_institution("劉建國"))
        self.assertFalse(cw.maybe_institution("劉建國(托嬰中心稽查時尚無招牌)"))
        self.assertFalse(cw.maybe_institution("未立案托嬰中心//周文雄"))
        self.assertFalse(cw.maybe_institution("未立案/劉建國//劉建國"))


class DetailTests(unittest.TestCase):
    def test_fields(self):
        row = detail("9950")
        self.assertEqual(row["decided_on"], date(2025, 8, 5))
        self.assertEqual(row["county"], "花蓮縣")
        self.assertEqual(row["institution"], "財團法人基督教更生團契附設花蓮縣私立信望愛少年學園")
        self.assertEqual(row["persons"], ["王大明"])
        self.assertEqual(row["basis"], "兒童及少年福利與權益保障法第108條第1項")
        self.assertEqual(row["violated"], "第84條第3項規定")
        self.assertEqual(row["violated_desc"], "經評鑑丙等或丁等，拒不遵從停辦或停辦屆滿未改")
        self.assertEqual(row["summary"], "機構評鑑複評未通過且未能聘足專業人力")

    def test_law_text(self):
        self.assertEqual(cw.law_text(detail("9950")),
                         "兒童及少年福利與權益保障法第108條第1項（違反第84條第3項：經評鑑丙等或丁等，拒不遵從停辦或停辦屆滿未改）")
        self.assertEqual(cw.law_text(detail("12165")),
                         "兒童及少年福利與權益保障法第107條第1項（違反第83條第1款：虐待或妨害兒少身心健康）")

    def test_authority(self):
        self.assertEqual(cw.authority("台南市"), "臺南市政府")
        self.assertEqual(cw.authority("花蓮縣"), "花蓮縣政府")


class NameTests(unittest.TestCase):
    """人名一律不存：機構欄夾帶的、負責人／行為人欄的、事實摘要裡的。"""

    def clean(self, did):
        row = detail(did)
        return cw.clean_name(row["institution"], row["persons"])

    def test_institution_names(self):
        self.assertEqual(self.clean("9950"), "財團法人基督教更生團契附設花蓮縣私立信望愛少年學園")
        self.assertEqual(self.clean("1206"), "新北市私立彤言彤語托嬰中心")  # 「(林志強)」
        self.assertEqual(self.clean("4094"), "小樹苗教育中心")  # 「張雅婷即小樹苗教育中心」
        self.assertEqual(self.clean("952"), "桃園市私立鵝媽媽托嬰中心")  # 「(已更名)黃俊傑」

    def test_person_only_or_generic_dropped(self):
        self.assertEqual(self.clean("1089"), "")  # 機構欄只寫個人姓名
        self.assertEqual(self.clean("11871"), "")  # 「未立案托嬰中心」＋行為人
        self.assertEqual(self.clean("2674"), "")  # 「吳淑芬未立案托嬰中心」
        self.assertEqual(cw.clean_name("臺南市私立愛樂分 托嬰中心(負責人王大明)"), "臺南市私立愛樂分托嬰中心")
        self.assertEqual(cw.clean_name("新北市私立淯新托嬰中心(停業)"), "新北市私立淯新托嬰中心")
        self.assertEqual(cw.clean_name("新竹市私立愛格樂國際音樂托嬰中心慈雲校"), "新竹市私立愛格樂國際音樂托嬰中心慈雲校")

    def test_scrub_summary(self):
        self.assertEqual(cw.scrub("王大明女士未經設立許可收托", ["王大明"]), "○○○未經設立許可收托")
        self.assertEqual(cw.scrub("中心主任李小華未落實督導", ["李小華"]), "中心主任○○○未落實督導")

    def test_items_have_no_person_names(self):
        rows = [detail(d) for d in ("9950", "9951", "12165", "1206", "4094", "952", "2674", "1089", "11871")]
        rows[2] = {**rows[2], "summary": f"負責人{rows[2]['persons'][0]}對收托兒童為妨害身心健康之行為"}  # 加工：摘要夾人名
        items = list(cw.to_items(rows, OrgMatcher(ORGS)))
        self.assertEqual(len(items), 6)
        for item in items:
            blob = repr(item.data) + item.source_url + item.external_id
            for name in FAKE_NAMES:
                self.assertNotIn(name, blob)
        self.assertEqual(items[2].data["content"], "負責人○○○對收托兒童為妨害身心健康之行為")


class MatchTests(unittest.TestCase):
    def test_attached_institution_to_parent(self):
        items = {i.external_id: i for i in cw.to_items([detail("9950"), detail("9951"), detail("12165")], OrgMatcher(ORGS))}
        item = items[f"{cw.KEY}-9950"]
        self.assertEqual(item.ubn, "00985373")
        self.assertEqual(item.kind, "penalty")
        self.assertEqual(item.source_url, "https://crc.sfaa.gov.tw/ChildYoungLaw/Detail/9950")
        d = item.data
        self.assertEqual(d["category"], "child_welfare")
        self.assertEqual(d["authority"], "花蓮縣政府")
        self.assertEqual(d["decided_on"], date(2025, 8, 5))
        self.assertEqual(d["content"], "機構評鑑複評未通過且未能聘足專業人力")
        self.assertEqual(items[f"{cw.KEY}-9951"].ubn, "12345678")
        self.assertEqual(items[f"{cw.KEY}-12165"].ubn, "")  # 私立托嬰中心對不上：進「對不上組織」

    def test_parent_name(self):
        self.assertEqual(cw.parent_name("財團法人基督教更生團契附設花蓮縣私立信望愛少年學園"), "財團法人基督教更生團契")
        self.assertEqual(cw.parent_name("臺北市私立芽芽托嬰中心"), "")

    def test_empty_summary_falls_back_to_violation(self):
        item = next(cw.to_items([detail("1206")], OrgMatcher([])))
        self.assertEqual(item.data["content"], "未立案辦理兒少福利機構")  # 事實摘要寫「無」：用違法條文的說明


class FetchTests(unittest.TestCase):
    def test_first_run_reads_candidates_only(self):
        client = FakeClient()
        listed, skipped = [0], []
        items = list(cw.fetch(client, orgs=ORGS, listed=listed, skipped=skipped))
        self.assertEqual(len(items), 6)
        self.assertEqual(listed[0], 9)
        details = [u for u in client.calls if "/Detail/" in u]
        self.assertEqual(len(details), 7)  # 1089、11871 列表上就看得出是個人／認不出機構，不讀詳情
        self.assertNotIn(cw.DETAIL_URL.format(id="1089"), details)
        self.assertEqual(skipped, ["機構欄是個人姓名或認不出機構 1 筆（不收）"])  # 2674 讀了才知道

    def test_have_not_refetched(self):
        client = FakeClient()
        have = {f"{cw.KEY}-9950", f"{cw.KEY}-9951"}
        items = list(cw.fetch(client, orgs=ORGS, have=have))
        self.assertNotIn(cw.DETAIL_URL.format(id="9950"), client.calls)
        self.assertEqual({i.external_id for i in items} & have, set())

    def test_limit_counts_details(self):
        client = FakeClient()
        list(cw.fetch(client, limit=2, orgs=ORGS))
        self.assertEqual(len([u for u in client.calls if "/Detail/" in u]), 2)

    def test_paging(self):
        full = page("list.html")
        rows = cw.list_rows(full)
        # 假裝一頁 100 筆：把 9 列複製成 100 列（編號不同）
        def fake_page(prefix: str) -> str:
            body = "".join(
                f'<div class="tr" role="row"><div data-th="裁罰對象"><span>某某托嬰中心{n}</span></div>'
                f'<a class="detailBtn" href="/ChildYoungLaw/Detail/{prefix}{n}">詳情</a></div>' for n in range(100))
            return f"<html><body>{body}<div>第 1 頁，共 2 頁</div></body></html>"
        p1, p2 = fake_page("1"), page("list.html").replace("共 1 頁", "共 2 頁")
        # 第一次（都沒收過）：讀到第 2 頁
        client = FakeClient({1: p1, 2: p2})
        ids = cw.new_ids(client, set())
        self.assertEqual(len(ids), 100 + 7)
        # 每天：第 1 頁最舊的那筆已收過 → 不翻頁
        client = FakeClient({1: p1, 2: p2})
        have = {f"{cw.KEY}-1{n}" for n in range(50, 100)}
        ids = cw.new_ids(client, have)
        self.assertEqual(len(ids), 50)
        self.assertEqual(len([u for u in client.calls if "/Sanction" in u]), 1)
        self.assertEqual(len(rows), 9)

    def test_empty_list_raises(self):
        with self.assertRaises(RuntimeError):
            cw.new_ids(FakeClient({1: "<html></html>"}), set())


if __name__ == "__main__":
    unittest.main()
