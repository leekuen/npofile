"""年報與官網的企業夥伴（LK-115）：找哪幾頁、Claude 回答怎麼把關、個人姓名不留任何紀錄。不連網、不叫 Claude。"""

import json
import subprocess
import unittest
from unittest import mock

from npofile_crawler import partners

from http_fakes import http_error

SITE = "https://npo.example.org/"

HOME = """<html><body>
<nav><a href="/news">最新消息</a><a href="/about">關於我們</a><a href="/partners">合作夥伴</a>
<a href="/thanks">感謝名單</a><a href="/donate">我要捐款</a><a href="/report/徵信">捐款徵信</a>
<a href="/files/sponsor.pdf">贊助方案 PDF</a><a href="https://www.facebook.com/npo">臉書</a>
<a href="/join">成為夥伴</a></nav>
<div><h1>讓每個孩子都喜歡學習</h1><p>2012 年至今，服務 12 萬名學生。</p></div>
<footer>版權所有 © 2026 地址：台北市</footer>
</body></html>"""

PARTNERS = """<html><body><nav><a href="/news">最新消息</a><a href="/about">關於我們</a></nav>
<h2>企業夥伴</h2>
<div class="logos"><a href="https://www.tsmc.com/" title="台積電"><img src="/l/1.png"></a>
<img src="/l/2.png" alt="台積電文教基金會"><img src="/l/3.png" alt="好鄰居股份有限公司"></div>
<p>2024 年台積電文教基金會捐贈 500 萬元支持偏鄉數位學習。</p>
<p>感謝王小明先生、陳美麗女士與善心人士的支持。</p>
<footer>版權所有 © 2026 地址：台北市</footer></body></html>"""

THANKS = "<html><body><h2>感謝名單</h2><p>阿土伯咖啡工作室、王大同、林小姐</p></body></html>"

PAGES = {SITE: HOME, SITE + "partners": PARTNERS, SITE + "thanks": THANKS}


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


# 名冊：短名「台積電」對得到上市櫃簡稱；基金會對得到站上組織；工作室不在名冊
REGISTRY = {
    "台積電": {"kind": "company", "ubn": "22099131", "name": "台灣積體電路製造股份有限公司", "via": "上市櫃簡稱"},
    "台積電文教基金會": {"kind": "group", "ubn": "11111111", "name": "財團法人台積電文教基金會", "via": "站上組織"},
    "好鄰居股份有限公司": {"kind": "company", "ubn": "22222222", "name": "好鄰居股份有限公司", "via": "商工登記"},
    "示範協會": {"kind": "group", "ubn": "99999999", "name": "社團法人示範協會", "via": "站上組織"},
}


def resolver(name):
    return REGISTRY.get(name)


def sources():
    return partners.discover_pages(FakeClient(PAGES), SITE)


def answer(**extra):
    base = [
        {"name": "台積電", "relation": "合作", "year": "", "amount_text": "", "quote": "", "page_url": SITE + "partners"},
        {"name": "台積電文教基金會", "relation": "捐贈", "year": "2024", "amount_text": "500 萬元",
         "quote": "2024 年台積電文教基金會捐贈 500 萬元支持偏鄉數位學習", "page_url": SITE + "partners"},
        # 記錯來源網址：程式自己找真的有這個名稱的來源
        {"name": "好鄰居股份有限公司", "relation": "贊助", "year": "", "amount_text": "", "quote": "", "page_url": SITE + "thanks"},
        # 編出來的：原文沒有
        {"name": "鴻海精密工業股份有限公司", "relation": "贊助", "year": "2024", "amount_text": "", "quote": "", "page_url": SITE},
        # 個人：模型違規列出來，也不能留下任何紀錄
        {"name": "王小明", "relation": "捐贈", "year": "", "amount_text": "", "quote": "", "page_url": SITE + "partners"},
        {"name": "王大同", "relation": "捐贈", "year": "", "amount_text": "", "quote": "", "page_url": SITE + "thanks"},
        {"name": "善心人士", "relation": "捐贈", "year": "", "amount_text": "", "quote": "", "page_url": SITE + "partners"},
        # 像公司但名冊對不到：只記名稱
        {"name": "阿土伯咖啡工作室", "relation": "合作", "year": "", "amount_text": "", "quote": "", "page_url": SITE + "thanks"},
    ]
    base += extra.get("more", [])
    return {"partners": base}


class LinkTests(unittest.TestCase):
    def test_partner_and_thanks_pages_only(self):
        self.assertEqual(partners.partner_links(HOME, SITE), [SITE + "partners", SITE + "thanks"])

    def test_image_alt_and_link_title_become_text(self):
        lines = partners.page_lines(PARTNERS)
        self.assertIn("台積電", lines)
        self.assertIn("台積電文教基金會", lines)
        self.assertIn("好鄰居股份有限公司", lines)

    def test_discover_skips_home_without_section_and_drops_shared_menu(self):
        found = sources()
        self.assertEqual([s.url for s in found], [SITE + "partners", SITE + "thanks"])
        self.assertNotIn("最新消息", found[0].text)  # 選單是首頁也有的行
        self.assertTrue(all(s.kind == "page" for s in found))

    def test_home_with_partner_section_is_read(self):
        home = HOME.replace("<h1>", "<h2>合作夥伴</h2><img alt='好鄰居股份有限公司'><h1>")
        found = partners.discover_pages(FakeClient({**PAGES, SITE: home}), SITE)
        self.assertEqual(found[0].url, SITE)

    def test_robots_disallow_is_respected(self):
        robots = FakeResponse(SITE + "robots.txt", "User-agent: *\nDisallow: /partners\n")
        client = FakeClient({**PAGES, SITE + "robots.txt": robots})
        found = partners.discover_pages(client, SITE)
        self.assertEqual([s.url for s in found], [SITE + "thanks"])
        self.assertNotIn(SITE + "partners", client.requested)

    def test_robots_blocks_whole_site(self):
        robots = FakeResponse(SITE + "robots.txt", "User-agent: *\nDisallow: /\n")
        client = FakeClient({**PAGES, SITE + "robots.txt": robots})
        self.assertEqual(partners.discover_pages(client, SITE), [])
        self.assertEqual(client.requested, [SITE + "robots.txt"])

    def test_report_only_pages_with_thanks(self):
        pages = ["理事長的話\n今年很辛苦", "財務報表\n收入 100", "感謝以下單位支持\n好鄰居股份有限公司", "合作夥伴\n示範協會"]
        self.assertEqual(partners.partner_page_text(pages), "感謝以下單位支持\n好鄰居股份有限公司\n合作夥伴\n示範協會")

    def test_unreadable_pdf_gives_no_pages(self):
        self.assertEqual(partners.pdf_page_texts(b"%PDF-1.4 broken"), [])


class CleanTests(unittest.TestCase):
    def setUp(self):
        self.sources = sources()
        self.result = partners.clean_result(answer(), self.sources, resolver, org_name="示範協會", org_ubn="99999999")
        self.page = self.result["sources"][SITE + "partners"]
        self.thanks = self.result["sources"][SITE + "thanks"]

    def test_matched_partners_kept_with_registry_name(self):
        names = [p["name"] for p in self.page["partners"]]
        self.assertEqual(names, ["台積電", "台積電文教基金會", "好鄰居股份有限公司"])
        tsmc = self.page["partners"][0]
        self.assertEqual((tsmc["matched_name"], tsmc["matched_ubn"], tsmc["matched_kind"]),
                         ("台灣積體電路製造股份有限公司", "22099131", "company"))
        self.assertEqual(tsmc["relation"], "partner")
        self.assertIsNone(tsmc["amount"])

    def test_amount_kept_when_quote_is_in_text(self):
        fdn = self.page["partners"][1]
        self.assertEqual((fdn["amount"], fdn["amount_text"], fdn["year"], fdn["relation"]), (5_000_000, "500 萬元", 2024, "donor"))

    def test_wrong_page_url_fixed(self):
        # 模型說在感謝名單頁，其實在企業夥伴頁
        self.assertEqual(self.page["partners"][2]["relation"], "sponsor")
        self.assertEqual(self.thanks["partners"], [])

    def test_made_up_name_dropped(self):
        self.assertEqual(self.result["counts"]["not_in_text"], 1)

    def test_people_leave_no_trace(self):
        self.assertEqual(self.result["counts"]["person"], 3)
        dumped = json.dumps(self.result, ensure_ascii=False)
        for person in ("王小明", "王大同", "善心人士", "林小姐", "陳美麗"):
            self.assertNotIn(person, dumped)

    def test_company_like_but_unmatched_only_name(self):
        self.assertEqual(self.thanks["unmatched"], ["阿土伯咖啡工作室"])
        self.assertEqual(self.result["counts"]["unmatched"], 1)

    def test_made_up_quote_drops_amount_not_partner(self):
        raw = {"partners": [{"name": "台積電", "relation": "贊助", "year": "2024", "amount_text": "1,000 萬元",
                             "quote": "台積電贊助 1,000 萬元", "page_url": SITE + "partners"}]}
        got = partners.clean_result(raw, self.sources, resolver)["sources"][SITE + "partners"]["partners"]
        self.assertEqual(len(got), 1)
        self.assertIsNone(got[0]["amount"])
        self.assertEqual(got[0]["amount_text"], "")

    def test_quote_without_amount_number_drops_amount(self):
        raw = {"partners": [{"name": "台積電文教基金會", "relation": "捐贈", "year": "2024", "amount_text": "800 萬元",
                             "quote": "2024 年台積電文教基金會捐贈 500 萬元支持偏鄉數位學習", "page_url": SITE + "partners"}]}
        got = partners.clean_result(raw, self.sources, resolver)["sources"][SITE + "partners"]["partners"]
        self.assertIsNone(got[0]["amount"])

    def test_year_not_in_text_is_dropped(self):
        raw = {"partners": [{"name": "台積電", "relation": "合作", "year": "2019", "amount_text": "", "quote": "",
                             "page_url": SITE + "partners"}]}
        got = partners.clean_result(raw, self.sources, resolver)["sources"][SITE + "partners"]["partners"]
        self.assertIsNone(got[0]["year"])

    def test_report_year_used_when_model_gives_none(self):
        doc = partners.Source("https://npo.example.org/r.pdf", "感謝以下單位\n好鄰居股份有限公司", "document", "113 年年報", 2024)
        raw = {"partners": [{"name": "好鄰居股份有限公司", "relation": "合作", "year": "", "amount_text": "", "quote": "",
                             "page_url": doc.url}]}
        got = partners.clean_result(raw, [doc], resolver)["sources"][doc.url]["partners"]
        self.assertEqual(got[0]["year"], 2024)

    def test_org_itself_not_a_partner(self):
        src = partners.Source(SITE + "x", "合作夥伴\n示範協會\n好鄰居股份有限公司")
        raw = {"partners": [{"name": "示範協會", "relation": "合作", "year": "", "amount_text": "", "quote": "", "page_url": src.url}]}
        got = partners.clean_result(raw, [src], resolver, org_name="示範協會", org_ubn="99999999")
        self.assertEqual(got["sources"][src.url]["partners"], [])
        self.assertEqual(got["counts"]["person"], 0)

    def test_same_partner_twice_in_one_source_kept_once(self):
        raw = answer(more=[{"name": "台積電", "relation": "贊助", "year": "", "amount_text": "", "quote": "",
                            "page_url": SITE + "partners"}])
        got = partners.clean_result(raw, self.sources, resolver)["sources"][SITE + "partners"]["partners"]
        self.assertEqual([p["name"] for p in got].count("台積電"), 1)

    def test_no_resolver_keeps_nothing_public(self):
        got = partners.clean_result(answer(), self.sources, None)
        self.assertTrue(all(not v["partners"] for v in got["sources"].values()))

    def test_garbage_answer(self):
        got = partners.clean_result({"partners": ["x", None, {"name": ""}]}, self.sources, resolver)
        self.assertTrue(all(not v["partners"] for v in got["sources"].values()))


class FakeExtractor:
    model = "fake-model"

    def __init__(self, raw=None, max_calls=None):
        self.raw = raw if raw is not None else answer()
        self.calls = []
        self.max_calls = max_calls

    @property
    def exhausted(self):
        return self.max_calls is not None and len(self.calls) >= self.max_calls

    def __call__(self, name, srcs):
        self.calls.append((name, [s.url for s in srcs]))
        return self.raw


class FetchTests(unittest.TestCase):
    def run_fetch(self, targets, **kw):
        client = kw.pop("client", None) or FakeClient(PAGES)
        counts = {}
        items = list(partners.fetch(client, partner_targets=targets, partner_counts=counts, partner_resolver=resolver, **kw))
        return items, counts, client

    def test_without_extractor_only_counts(self):
        items, counts, client = self.run_fetch([("99999999", "示範協會", SITE, [])])
        self.assertEqual((items, counts["skipped"], client.requested), ([], 1, []))

    def test_items_per_source(self):
        ext = FakeExtractor()
        items, counts, _ = self.run_fetch([("99999999", "示範協會", SITE, [])], partner_extractor=ext)
        self.assertEqual([i.source_url for i in items], [SITE + "partners", SITE + "thanks"])
        self.assertEqual(items[0].kind, "partner")
        self.assertEqual(items[0].data["model"], "fake-model")
        self.assertEqual(counts["partners"], 3)
        self.assertEqual(counts["sources"], 2)
        dumped = json.dumps([i.data for i in items], ensure_ascii=False)
        self.assertNotIn("王小明", dumped)
        self.assertNotIn("王大同", dumped)
        self.assertNotIn("quote", dumped)  # 原文那一句只拿來比對，不保存

    def test_unchanged_pages_not_sent_again(self):
        first, _, _ = self.run_fetch([("99999999", "示範協會", SITE, [])], partner_extractor=FakeExtractor())
        seen = {"99999999": {i.source_url: i.data["text_hash"] for i in first}}
        ext = FakeExtractor()
        items, _, _ = self.run_fetch([("99999999", "示範協會", SITE, [])], partner_extractor=ext, partner_seen=seen)
        self.assertEqual((items, ext.calls), ([], []))

    def test_reports_read_once_and_empty_reports_remembered(self):
        docs = [partners.Doc("https://npo.example.org/a.pdf", "113 年年報", 113),
                partners.Doc("https://npo.example.org/b.pdf", "112 年年報", 112)]
        texts = {"https://npo.example.org/a.pdf": ["感謝以下單位支持\n好鄰居股份有限公司"],
                 "https://npo.example.org/b.pdf": ["理事長的話"]}
        raw = {"partners": [{"name": "好鄰居股份有限公司", "relation": "合作", "year": "", "amount_text": "", "quote": "",
                             "page_url": "https://npo.example.org/a.pdf"}]}
        with mock.patch.object(partners, "download_pdf", side_effect=lambda c, url: url.encode()), \
             mock.patch.object(partners, "pdf_page_texts", side_effect=lambda b: texts[b.decode()]):
            items, _, _ = self.run_fetch([("99999999", "示範協會", "", docs)], partner_extractor=FakeExtractor(raw))
        by_url = {i.source_url: i.data for i in items}
        self.assertEqual(by_url["https://npo.example.org/b.pdf"]["partners"], [])
        got = by_url["https://npo.example.org/a.pdf"]["partners"]
        self.assertEqual((got[0]["matched_ubn"], got[0]["year"]), ("22222222", 2024))
        self.assertEqual(by_url["https://npo.example.org/a.pdf"]["source_kind"], "document")
        # 讀過的報告下次不再下載
        seen = {"99999999": {u: p["text_hash"] for u, p in by_url.items()}}
        with mock.patch.object(partners, "download_pdf") as dl:
            self.run_fetch([("99999999", "示範協會", "", docs)], partner_extractor=FakeExtractor(raw), partner_seen=seen)
        dl.assert_not_called()

    def test_limit_counts_orgs_and_exhausted_stops(self):
        targets = [("99999999", "示範協會", SITE, []), ("88888888", "別的協會", SITE, []), ("77777777", "第三協會", SITE, [])]
        ext = FakeExtractor(max_calls=1)
        self.run_fetch(targets, partner_extractor=ext, limit=2)
        self.assertEqual(len(ext.calls), 1)

    def test_site_down_does_not_stop_others(self):
        client = FakeClient({})
        items, _, _ = self.run_fetch([("99999999", "示範協會", SITE, [])], partner_extractor=FakeExtractor(), client=client)
        self.assertEqual(items, [])

    def test_extractor_failure_writes_nothing(self):
        class Broken(FakeExtractor):
            def __call__(self, name, srcs):
                return None
        items, counts, _ = self.run_fetch([("99999999", "示範協會", SITE, [])], partner_extractor=Broken())
        self.assertEqual((items, counts["sources"]), ([], 0))


class ExtractorTests(unittest.TestCase):
    def test_runs_claude_code_without_tools_or_api_key(self):
        calls = []

        def run(args, **kw):
            calls.append((args, kw))
            out = {"is_error": False, "structured_output": {"partners": []}}
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(out), stderr="")

        ext = partners.ClaudeCodePartnerExtractor("claude", run=run, max_calls=1)
        self.assertEqual(ext("示範協會", sources()), {"partners": []})
        args, kw = calls[0]
        self.assertEqual(args[:2], ["claude", "-p"])
        self.assertEqual(args[args.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", args)
        self.assertIn("個人一律不要列", kw["input"])
        self.assertIn(SITE + "partners", kw["input"])
        self.assertTrue(ext.exhausted)
        self.assertIsNone(ext("示範協會", sources()))

    def test_error_and_timeout_give_none(self):
        def err(args, **kw):
            return subprocess.CompletedProcess(args, 1, stdout=json.dumps({"is_error": True, "result": "limit"}), stderr="")

        def timeout(args, **kw):
            raise subprocess.TimeoutExpired(args, 1)

        self.assertIsNone(partners.ClaudeCodePartnerExtractor(run=err)("x", sources()))
        self.assertIsNone(partners.ClaudeCodePartnerExtractor(run=timeout)("x", sources()))

    def test_falls_back_to_result_text(self):
        def run(args, **kw):
            out = {"is_error": False, "result": '```json\n{"partners": [{"name": "台積電"}]}\n```'}
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(out), stderr="")

        self.assertEqual(partners.ClaudeCodePartnerExtractor(run=run)("x", sources())["partners"][0]["name"], "台積電")


class GcisTests(unittest.TestCase):
    def test_only_company_names_looked_up_once(self):
        found = {"ubn": "33333333", "registered_name": "新夥伴股份有限公司"}
        with mock.patch.object(partners.gcis, "lookup", return_value=found) as lookup:
            resolve = partners.with_gcis(object(), resolver, max_lookups=5)
            self.assertEqual(resolve("台積電")["ubn"], "22099131")  # 名冊先
            self.assertIsNone(resolve("某某協會之友"))                # 沒有「公司」不查
            self.assertEqual(resolve("新夥伴股份有限公司")["via"], "gcis")
            resolve("新夥伴股份有限公司")
        self.assertEqual(lookup.call_count, 1)

    def test_lookup_budget(self):
        with mock.patch.object(partners.gcis, "lookup", return_value=None) as lookup:
            resolve = partners.with_gcis(object(), None, max_lookups=1)
            resolve("甲股份有限公司")
            resolve("乙股份有限公司")
        self.assertEqual(lookup.call_count, 1)


if __name__ == "__main__":
    unittest.main()
