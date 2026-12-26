"""一起夢想機構頁：機構清單、財報連結、介紹（LK-270）。樣本是 2026-12-26 存的真實網頁。"""

import unittest
from datetime import date
from pathlib import Path

from npofile_crawler import five_ten_agencies as agencies

FX = Path(__file__).parent / "fixtures"
UBN = "10965306"
NAME = "社團法人南投縣三塊厝愛鄉協會"
PAGE = f"https://510.org.tw/donations/elders/{UBN}"


def read(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


def row(ubn: str, name: str, no: int) -> str:
    link = f'<a href="https://510.org.tw/donations/elders/{ubn}">' if ubn else "<a>"
    return f'<li>2026年11月份 {link}【{name}】</a> <a href="https://510.org.tw/credit-investment/{no}">款項使用報告</a></li>'


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeClient:
    def __init__(self, pages):
        self.pages, self.urls = pages, []

    def get(self, url):
        self.urls.append(url)
        page = self.pages.get(url, "")
        if isinstance(page, Exception):
            raise page
        return FakeResponse(page)


class FakeClaude:
    method = "claude"

    def __init__(self, out=None):
        self.out, self.names = out, []

    def __call__(self, name, text, origin=""):
        self.names.append(name)
        return self.out


SUMMARY = {"summary": "在南投三興里陪伴長輩健康老化的社區協會", "intro": ["開辦社區照顧關懷據點"]}


class ParseTests(unittest.TestCase):
    def test_list_page_gives_agencies_with_ubn(self):
        found, rows = agencies.parse_agencies(read("five_ten_list_2026_10_p7.html"))
        self.assertEqual((len(found), rows), (4, 4))
        self.assertEqual(found[1], agencies.Agency("98273834", "新竹市肢體障礙自強協會",
                                                   "https://510.org.tw/donations/disable/98273834"))

    def test_both_report_files_with_year_and_title(self):
        self.assertEqual(agencies.parse_reports(read("five_ten_agency_10965306.html")), [
            (114, "餘絀及稅額計算表", "https://storage.googleapis.com/g-510-dev/agencyLabor/6a4d4105ce3ad.pdf"),
            (114, "資產負債表", "https://storage.googleapis.com/g-510-dev/agencyLabor/6a4d4105e740d.pdf"),
        ])
        self.assertEqual(agencies.parse_reports("<p>沒有財報</p>"), [])

    def test_intro_is_the_section_titled_with_the_agency_name(self):
        self.assertTrue(agencies.parse_intro(read("five_ten_agency_10965306.html"), NAME).startswith("三塊厝愛鄉協會由在地熱心人士籌組"))
        # 同一頁有「傳遞瑪潮關懷協會的關懷行動」這種故事標題，不能誤認
        self.assertTrue(agencies.parse_intro(read("five_ten_agency_story.html"), "社團法人桃園市瑪潮關懷協會").startswith("瑪潮的意義取自"))

    def test_no_intro_section_gives_empty(self):
        self.assertEqual(agencies.parse_intro(read("five_ten_agency_no_intro.html"), "社團法人某某協會"), "")

    def test_months_go_back_across_the_year(self):
        self.assertEqual(agencies.recent_months(date(2027, 1, 5), 3), [(2027, 1), (2026, 12), (2026, 11)])


class FetchTests(unittest.TestCase):
    TODAY = date(2026, 12, 26)

    def client(self, page=None):
        listing = "credit-table" + row(UBN, NAME, 1) + row("99999999", "站上沒有的協會", 2) + row("31894406", "一起夢想", 3) + row("", "已結束合作", 4)
        return FakeClient({agencies.list_url(2026, 11): listing, agencies.list_url(2026, 10): listing,
                           PAGE: page or read("five_ten_agency_10965306.html")})

    def fetch(self, client, needs_type=True, needs_mission=True, name=NAME, **kw):
        orgs = {UBN: {"name": name, "needs_type": needs_type, "needs_mission": needs_mission}, "31894406": {}}
        return list(agencies.fetch(client, agency_orgs=orgs, today=self.TODAY, **kw))

    def test_reports_type_and_intro(self):
        client, listed, unmatched = self.client(), [0], []
        items = self.fetch(client, summarizer=FakeClaude(SUMMARY), listed=listed, unmatched=unmatched)
        self.assertEqual([i.kind for i in items], ["document", "document", "org", "mission"])
        self.assertEqual(items[0].data, {"year": 114, "doc_kind": "financial", "title": "餘絀及稅額計算表", "found_on": PAGE,
                                         "url": "https://storage.googleapis.com/g-510-dev/agencyLabor/6a4d4105ce3ad.pdf"})
        self.assertEqual(items[2].data, {"org_type": "社團法人"})  # 不帶名稱，站上的名稱不會被蓋掉
        self.assertEqual((items[3].data["origin"], items[3].data["page_url"]), ("five_ten", PAGE))
        # 兩個月只讀一次機構頁；站上沒有的、一起夢想自己的都不開
        self.assertEqual([u for u in client.urls if "/donations/" in u], [PAGE])
        self.assertEqual((listed, unmatched), ([2], ["99999999"]))

    def test_existing_type_and_intro_are_left_alone(self):
        items = self.fetch(self.client(), needs_type=False, needs_mission=False, summarizer=FakeClaude(SUMMARY))
        self.assertEqual([i.kind for i in items], ["document", "document"])

    def test_type_only_when_the_name_says_so(self):
        client = self.client()
        client.pages = {u: p.replace(NAME, "南投縣三塊厝愛鄉協會") if isinstance(p, str) else p for u, p in client.pages.items()}
        self.assertNotIn("org", [i.kind for i in self.fetch(client, name="南投縣三塊厝愛鄉協會")])

    def test_no_intro_without_claude_or_when_quota_is_gone(self):
        self.assertNotIn("mission", [i.kind for i in self.fetch(self.client())])
        self.assertNotIn("mission", [i.kind for i in self.fetch(self.client(), summarizer=FakeClaude(None))])

    def test_same_intro_is_not_summarized_again(self):
        claude = FakeClaude(SUMMARY)
        seen = {UBN: agencies.mission.text_hash(agencies.parse_intro(read("five_ten_agency_10965306.html"), NAME))}
        self.fetch(self.client(), summarizer=claude, mission_seen=seen)
        self.assertEqual(claude.names, [])

    def test_one_broken_page_is_skipped_but_a_dead_site_fails(self):
        client = self.client()
        client.pages[PAGE] = RuntimeError("連不上")
        self.assertEqual(self.fetch(client), [])
        rows = [(f"1000000{i}", f"社團法人第{i}協會") for i in range(agencies.MAX_FAILS)]
        pages = {agencies.list_url(2026, 11): "credit-table" + "".join(row(u, n, 1) for u, n in rows)}
        pages |= {f"https://510.org.tw/donations/elders/{u}": RuntimeError("連不上") for u, _ in rows}
        with self.assertRaises(RuntimeError):
            list(agencies.fetch(FakeClient(pages), today=self.TODAY,
                                agency_orgs={u: {"name": n, "needs_type": True, "needs_mission": True} for u, n in rows}))
