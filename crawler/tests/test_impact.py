"""組織官網服務計畫與成果數字（LK-59）：選哪幾頁、Claude 回答怎麼收、編出來的數字丟掉。不連網、不叫 Claude。"""

import json
import unittest
from types import SimpleNamespace

from npofile_crawler import impact

from http_fakes import http_error

SITE = "https://npo.example.org/"

HOME = """<html><body>
<nav><a href="/news">最新消息</a><a href="/about">關於我們</a><a href="/reports/">年度報告</a>
<a href="/services">服務項目</a><a href="/donate">我要捐款</a><a href="/join-us">加入我們</a>
<a href="https://www.facebook.com/npo">臉書</a><a href="/files/impact.pdf">影響力報告 PDF</a></nav>
<div><h1>讓每個孩子都喜歡學習</h1><p>2012 年至今，平台擁有 32,000+ 部影片 5,570,000+ 位註冊使用者 *以上數據更新於 2025.12</p></div>
<footer>版權所有 © 2026 地址：台北市</footer>
</body></html>"""

SERVICES = """<html><body><header>網站名稱</header>
<h2>學習影片與習題</h2><p>免費、符合課綱的學習影片搭配互動式習題，提供國中小學生自學。</p>
<h2>教師培訓</h2><p>協助全國老師把數位學習融入教學，113 年培訓 1,200 位教師。</p>
<footer>電話 02-1234-5678</footer></body></html>"""

PAGES = {SITE: HOME, SITE + "reports/": "<html><body><p>2024 年度報告：服務 12 萬名學生。</p></body></html>",
         SITE + "services": SERVICES, SITE + "about": "<html><body><p>本會成立於 2012 年。</p></body></html>"}


class FakeResponse:
    def __init__(self, url, text="", ctype="text/html", content=None):
        self.url = url
        self.text = text
        self.content = content if content is not None else text.encode("utf-8")
        self.headers = {"content-type": ctype}


class FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, **kwargs):
        self.requested.append(url)
        if url not in self.pages:
            raise http_error(url)
        page = self.pages[url]
        return page if isinstance(page, FakeResponse) else FakeResponse(url, text=page)


def pages():
    return impact.discover(FakeClient(PAGES), SITE)


GOOD = {
    "programs": [
        {"name": "學習影片與習題", "description": "免費學習影片與習題", "audience": "國中小學生", "region": "全國",
         "page_url": SITE + "services"},
        {"name": "學習影片與習題", "description": "重複的", "audience": "", "region": "", "page_url": ""},
        {"name": "教師培訓", "description": "培訓老師", "audience": "教師", "region": "", "page_url": "https://evil.example/"},
    ],
    "metrics": [
        {"label": "註冊使用者", "value_text": "5,570,000+", "unit": "人", "as_of": "2025-12",
         "quote": "5,570,000+ 位註冊使用者", "page_url": SITE},
        {"label": "培訓教師", "value_text": "1,200", "unit": "位", "as_of": "2024",
         "quote": "113 年培訓 1,200 位教師", "page_url": SITE + "services"},
        {"label": "服務學生", "value_text": "12 萬", "unit": "名", "as_of": "2024",
         "quote": "服務 12 萬名學生", "page_url": SITE + "reports/"},
        # 編出來的：原文沒有這一句
        {"label": "受助家庭", "value_text": "3,000", "unit": "戶", "as_of": "2024", "quote": "幫助 3,000 戶家庭", "page_url": SITE},
        # 一句是真的，但數字不在那一句裡
        {"label": "影片", "value_text": "99,999", "unit": "部", "as_of": "", "quote": "32,000+ 部影片", "page_url": SITE},
        # 時間格式不對 → 留空，但指標照收
        {"label": "影片", "value_text": "32,000+", "unit": "部", "as_of": "民國114年", "quote": "32,000+ 部影片", "page_url": SITE},
    ],
}


class LinkTests(unittest.TestCase):
    def test_reports_before_services_before_about_and_skips_donate_and_files(self):
        links = impact.impact_links(HOME, SITE)
        self.assertEqual(links, [SITE + "reports/", SITE + "services", SITE + "about"])

    def test_page_text_drops_menu_and_footer(self):
        text = impact.page_text(SERVICES)
        self.assertIn("1,200 位教師", text)
        self.assertNotIn("電話", text)
        self.assertNotIn("網站名稱", text)


class DiscoverTests(unittest.TestCase):
    def test_home_plus_linked_pages(self):
        got = pages()
        self.assertEqual([p.url for p in got], [SITE, SITE + "reports/", SITE + "services", SITE + "about"])
        self.assertNotIn("最新消息", got[0].text)  # nav 去掉

    def test_redirect_to_facebook_gives_nothing(self):
        client = FakeClient({SITE: FakeResponse("https://www.facebook.com/npo", text=HOME)})
        self.assertEqual(impact.discover(client, SITE), [])


class CleanTests(unittest.TestCase):
    def setUp(self):
        self.result = impact.clean_result(GOOD, pages())

    def test_programs_deduped_and_urls_kept_on_site(self):
        progs = self.result["programs"]
        self.assertEqual([p["name"] for p in progs], ["學習影片與習題", "教師培訓"])
        self.assertEqual(progs[1]["page_url"], SITE)  # 不是讀過的頁 → 改成首頁

    def test_made_up_metrics_dropped(self):
        labels = [m["label"] for m in self.result["metrics"]]
        self.assertEqual(labels, ["註冊使用者", "培訓教師", "服務學生", "影片"])
        self.assertEqual(self.result["dropped"], 2)

    def test_numbers_parsed(self):
        by = {m["label"]: m for m in self.result["metrics"]}
        self.assertEqual(by["註冊使用者"]["value"], 5_570_000)
        self.assertEqual(by["註冊使用者"]["value_text"], "5,570,000+")
        self.assertEqual(by["服務學生"]["value"], 120_000)
        self.assertEqual(by["影片"]["as_of"], "")

    def test_parse_number(self):
        self.assertEqual(impact.parse_number("1.2億"), 120_000_000)
        self.assertEqual(impact.parse_number("3，200 人"), 3200)
        self.assertIsNone(impact.parse_number("很多"))

    def test_garbage_answer(self):
        self.assertEqual(impact.clean_result({"programs": "x", "metrics": [1, None]}, pages()),
                         {"programs": [], "metrics": [], "dropped": 0})


class FakeExtractor:
    model = "fake-model"

    def __init__(self, answer):
        self.answer = answer
        self.names = []

    def __call__(self, name, pages):
        self.names.append(name)
        return self.answer


class FetchTests(unittest.TestCase):
    def test_yields_one_impact_item(self):
        ex = FakeExtractor(GOOD)
        counts = {}
        items = list(impact.fetch(FakeClient(PAGES), impact_targets=[("12345678", "測試基金會", SITE)],
                                  impact_extractor=ex, impact_counts=counts))
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual((item.kind, item.ubn, item.external_id), ("impact", "12345678", "impact"))
        self.assertEqual(len(item.data["metrics"]), 4)
        self.assertEqual(item.data["model"], "fake-model")
        self.assertEqual(counts["dropped"], 2)
        self.assertEqual(ex.names, ["測試基金會"])

    def test_same_text_not_sent_again(self):
        h = impact.text_hash(pages())
        ex = FakeExtractor(GOOD)
        items = list(impact.fetch(FakeClient(PAGES), impact_targets=[("12345678", "測試", SITE)],
                                  impact_extractor=ex, impact_seen={"12345678": h}))
        self.assertEqual(items, [])
        self.assertEqual(ex.names, [])  # 沒變就不花錢再整理

    def test_no_extractor_counts_skipped(self):
        counts = {}
        items = list(impact.fetch(FakeClient(PAGES), impact_targets=[("1", "a", SITE), ("2", "b", "https://www.facebook.com/x")],
                                  impact_extractor=None, impact_counts=counts))
        self.assertEqual(items, [])
        self.assertEqual(counts["skipped"], 1)  # 臉書不算

    def test_nothing_found_counts_empty(self):
        counts = {}
        items = list(impact.fetch(FakeClient(PAGES), impact_targets=[("1", "a", SITE)],
                                  impact_extractor=FakeExtractor({"programs": [], "metrics": []}), impact_counts=counts))
        self.assertEqual(items, [])
        self.assertEqual(counts["empty"], 1)

    def test_limit_counts_orgs(self):
        ex = FakeExtractor(GOOD)
        targets = [(str(i), "x", SITE) for i in range(3)]
        self.assertEqual(len(list(impact.fetch(FakeClient(PAGES), 2, impact_targets=targets, impact_extractor=ex))), 2)

    def test_mohw_probe(self):
        url = "https://sasw.mohw.gov.tw/app39/fundactivity/exportResultReport?P_ID=1"
        counts = {}
        client = FakeClient({url: FakeResponse(url, content=b"null")})
        list(impact.fetch(client, impact_targets=[], mohw_probe=url, impact_counts=counts))
        self.assertIn("仍不能用", counts["probe"])
        client = FakeClient({url: FakeResponse(url, content=b"%PDF-1.7")})
        list(impact.fetch(client, impact_targets=[], mohw_probe=url, impact_counts=counts))
        self.assertIn("成功", counts["probe"])

    def test_mohw_probe_sends_activity_page_as_referer(self):
        # 不帶活動頁當來源頁，衛福部回 404（LK-343）
        seen = {}

        class Client:
            def get(self, url, **kw):
                seen.update(kw.get("headers") or {})
                return FakeResponse(url, content=b"%PDF-1.7")

        impact.probe_mohw_report(Client(), "https://sasw.mohw.gov.tw/app39/fundactivity/exportResultReport?P_ID=123")
        self.assertEqual(seen, {"Referer": "https://sasw.mohw.gov.tw/app39/fundactivity/fundactivityDetails/123"})


class ExtractorTests(unittest.TestCase):
    def test_api_extractor_uses_json_schema(self):
        calls = []

        class Messages:
            def create(self, **kw):
                calls.append(kw)
                return SimpleNamespace(stop_reason="end_turn",
                                       content=[SimpleNamespace(type="text", text=json.dumps(GOOD, ensure_ascii=False))])

        ex = impact.ClaudeImpactExtractor(SimpleNamespace(messages=Messages()), model="m")
        self.assertEqual(ex("測試", pages()), GOOD)
        self.assertEqual(calls[0]["output_config"]["format"]["type"], "json_schema")
        self.assertIn("測試", calls[0]["messages"][0]["content"])

    def test_api_extractor_error_and_refusal(self):
        class Boom:
            def create(self, **kw):
                raise RuntimeError("no credit")

        self.assertIsNone(impact.ClaudeImpactExtractor(SimpleNamespace(messages=Boom()))("x", pages()))

        class Refuse:
            def create(self, **kw):
                return SimpleNamespace(stop_reason="refusal", content=[])

        self.assertIsNone(impact.ClaudeImpactExtractor(SimpleNamespace(messages=Refuse()))("x", pages()))

    def test_cli_extractor_no_tools_and_structured_output(self):
        seen = {}

        def run(args, **kw):
            seen["args"], seen["input"] = args, kw["input"]
            return SimpleNamespace(returncode=0, stdout=json.dumps({"is_error": False, "structured_output": GOOD}), stderr="")

        ex = impact.ClaudeCodeImpactExtractor("claude", model="m", run=run, max_calls=1)
        self.assertEqual(ex("測試", pages()), GOOD)
        i = seen["args"].index("--tools")
        self.assertEqual(seen["args"][i + 1], "")  # 不開任何工具
        self.assertIn("一律不理", seen["input"])
        self.assertIsNone(ex("測試", pages()))  # 超過 max_calls


if __name__ == "__main__":
    unittest.main()
