"""從公開名冊補官網（LK-121）：對組織、驗證首頁寫著名稱、只替沒官網的找。"""

import unittest
from unittest import mock

import httpx

from npofile_crawler import moe_foundations as M
from npofile_crawler import websites as W
from npofile_crawler.grants import OrgMatcher

from http_fakes import http_error

ORGS = [("11111111", "財團法人中華太極館"), ("22222222", "社團法人台灣自立生活復能協會"), ("33333333", "財團法人青年和平團")]


class Resp:
    def __init__(self, url, text="", content=b"", ctype="text/html", data=None):
        self.url, self.text, self.content, self.headers, self._data = url, text, content, {"content-type": ctype}, data

    def json(self):
        return self._data


class NameTests(unittest.TestCase):
    def test_variants(self):
        self.assertEqual(W.name_variants("財團法人中華太極館"), ["財團法人中華太極館", "中華太極館"])
        self.assertIn("門諾基金會", W.name_variants("財團法人門諾社會福利慈善事業基金會"))

    def test_page_mentions_title_or_text_tai_folded(self):
        html = "<html><head><title>首頁｜臺灣自立生活復能協會</title></head><body>歡迎</body></html>"
        self.assertEqual(W.page_mentions(html, "社團法人台灣自立生活復能協會"), "臺灣自立生活復能協會")
        self.assertEqual(W.page_mentions("<title>食物銀行</title>", "財團法人青年和平團"), "")

    def test_script_text_does_not_count(self):
        self.assertEqual(W.page_mentions("<script>var n='中華太極館'</script><p>x</p>", "財團法人中華太極館"), "")


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.m = OrgMatcher(ORGS)
        self.known = {u for u, _ in ORGS}

    def test_ubn_first_then_exact_name(self):
        rows = [{"組織名稱": "別的名字", "統一編號": "22222222", "官方網站": "www.a.org.tw", "電子信箱Email": ""},
                {"組織名稱": "財團法人中華太極館", "統一編號": "", "官方網站": "", "電子信箱Email": "s@ctci.org.tw"},
                {"組織名稱": "不認識的會", "統一編號": "", "官方網站": "https://x.org", "電子信箱Email": ""}]
        got = list(W.list_candidates(W.LISTS[0], rows, self.m, self.known))
        self.assertEqual([(c.ubn, c.website, c.how) for c in got],
                         [("22222222", "http://www.a.org.tw", "官網欄"), ("11111111", "https://ctci.org.tw/", "email 網域")])

    def test_free_mail_and_facebook_skipped(self):
        rows = [{"組織名稱": "財團法人中華太極館", "統一編號": "", "官方網站": "https://www.facebook.com/x", "電子信箱Email": "a@gmail.com"}]
        self.assertEqual(list(W.list_candidates(W.LISTS[0], rows, self.m, self.known)), [])

    def test_web_inside_address(self):
        self.assertEqual(W.web_from_text("登記地址：新北市\n網址：https://epf.org.tw/"), "https://epf.org.tw/")

    def test_parent_gov_and_school_mail_not_used(self):
        """LK-219：基金會聯絡人用學校或機關信箱，網域是上層單位的，不推網址。"""
        spec = next(x for x in W.LISTS if x.key == "moe_edu")
        rows = [{"基金會名稱": "財團法人中華太極館", "聯絡人電子郵件": "a@mail.cpu.edu.tw"},
                {"基金會名稱": "財團法人青年和平團", "聯絡人電子郵件": "b@ntuh.gov.tw"},
                {"基金會名稱": "財團法人中華太極館", "聯絡人電子郵件": "c@ms43.hinet.net"}]
        self.assertEqual(list(W.list_candidates(spec, rows, self.m, self.known)), [])
        rows = [{"基金會名稱": "財團法人中華太極館", "聯絡人電子郵件": "c@cref.org.tw"}]
        self.assertEqual([c.website for c in W.list_candidates(spec, rows, self.m, self.known)], ["https://cref.org.tw/"])

    def test_snapshot_has_no_personal_columns(self):
        from pathlib import Path

        head = (Path(W.__file__).parent / "data" / "sic_168969.csv").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(head, "組織名稱,組織類型,統一編號,官方網站,電子信箱網域")
        head = (Path(W.__file__).parent / "data" / "nstc_7612.csv").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(head, "標題,連結網址")  # LK-219：只留名稱與網址


NOSLEEP = {"sleep": lambda s: None}


def moe_get(url, kw, rows_by_year, details):
    """教育部平台的假回應：年度清單、各年度列表、明細（dataId → 明細）。不是平台的網址回 None。"""
    if url == M.PAGE:
        return Resp(url, text="<html></html>")
    if url == M.YEARS_API:
        return Resp(url, data=[str(y) for y in rows_by_year])
    for year, rows in rows_by_year.items():
        if url == f"{M.PAGE}/{year}":
            return Resp(url, data=rows)
        if url == f"{M.PAGE}/{year}/Detail":
            d = details[kw["params"]["hash"]]
            if isinstance(d, Exception):
                raise d
            return Resp(url, data=d)
    return None


class MoeTests(unittest.TestCase):
    """LK-219：教育部教育基金會資訊網上基金會自己填的官網。"""

    def setUp(self):
        self.m = OrgMatcher(ORGS)
        pub = {"publicCondition": M.PUBLIC}
        self.rows = {
            115: [{"foundationName": "財團法人中華太極館", "acceptSubsidy": {**pub, "dataId": "a115"}},
                  {"foundationName": "財團法人青年和平團", "acceptSubsidy": {"publicCondition": M.NOT_PUBLIC, "dataId": "x"},
                   "grantsPayment": {**pub, "dataId": "y115"}},
                  {"foundationName": "不認識的基金會", "acceptSubsidy": {**pub, "dataId": "z"}}],
            114: [{"foundationName": "財團法人中華太極館", "acceptSubsidy": {**pub, "dataId": "a114"}}],
        }
        self.details = {"a115": {"publicMethod": ["2"], "offcialWebsite": "www.ctcitw.org.tw"},
                        "a114": {"publicMethod": ["2"], "offcialWebsite": "http://old.example.org"},
                        "y115": {"publicMethod": ["3"]}}
        self.calls = []

    def client(self):
        c = mock.Mock()
        c.min_interval = 0.0

        def get(url, **kw):
            self.calls.append((url, (kw.get("params") or {}).get("hash")))
            return moe_get(url, kw, self.rows, self.details)

        c.get.side_effect = get
        return c

    def test_latest_year_only_needed_and_filled(self):
        got = list(W.moe_candidates(self.client(), self.m, {"11111111", "33333333"}, lambda s: None))
        self.assertEqual([(c.ubn, c.website, c.how, c.list_name) for c in got],
                         [("11111111", "http://www.ctcitw.org.tw", "官網欄", W.MOE_LIST_NAME)])
        details = [h for u, h in self.calls if u.endswith("/Detail")]
        self.assertEqual(details, ["a115", "y115"])  # 每家只查最近一年一份；不公開的那份不查

    def test_not_needed_not_queried(self):
        got = list(W.moe_candidates(self.client(), self.m, {"33333333"}, lambda s: None))
        self.assertEqual(got, [])
        self.assertEqual([h for u, h in self.calls if u.endswith("/Detail")], ["y115"])

    def test_rate_limited_stops(self):
        resp = httpx.Response(429, request=httpx.Request("GET", M.PAGE))
        self.details["a115"] = httpx.HTTPStatusError("429", request=resp.request, response=resp)
        got = list(W.moe_candidates(self.client(), self.m, {"11111111", "33333333"}, lambda s: None))
        self.assertEqual(got, [])
        self.assertEqual(sum(1 for u, h in self.calls if h == "y115"), 0)  # 被擋就停，後面的不查

    def test_platform_down_is_skipped(self):
        c = mock.Mock()
        c.min_interval = 0.0
        c.get.side_effect = RuntimeError("down")
        self.assertEqual(list(W.moe_candidates(c, self.m, {"11111111"}, lambda s: None)), [])


class FetchTests(unittest.TestCase):
    def client(self, pages, moe=None):
        c = mock.Mock()
        c.min_interval = 0.0

        def get(url, **kw):
            if moe and (r := moe_get(url, kw, *moe)) is not None:
                return r
            if url == W.WIKIDATA_ENDPOINT:
                return Resp(url, data={"results": {"bindings": []}})
            if url.endswith("robots.txt"):
                raise http_error(url)
            for spec in W.LISTS:
                if url == spec.url:
                    body = "名稱,網站\n財團法人中華太極館,http://www.ctcitw.org.tw\n" if spec.key == "sports" else ""
                    if spec.key == "yda":
                        body = "基金會名稱,基金會網址\n財團法人青年和平團,http://www.foodbank.org.tw/\n"
                    return Resp(url, content=body.encode("utf-8"))
            return Resp(url, text=pages.get(url, ""))

        c.get.side_effect = get
        return c

    def test_only_verified_and_only_needed(self):
        pages = {"http://www.ctcitw.org.tw": "<title>財團法人中華太極館</title>",
                 "http://www.foodbank.org.tw/": "<title>食物銀行</title>"}  # 名冊填錯：不是青年和平團
        items = list(W.fetch(self.client(pages), orgs=ORGS, website_needed={"11111111", "33333333"}, **NOSLEEP))
        self.assertEqual([(i.ubn, i.data["website"]) for i in items], [("11111111", "http://www.ctcitw.org.tw")])
        self.assertIn("中華太極館", items[0].data["evidence"])
        items = list(W.fetch(self.client(pages), orgs=ORGS, website_needed={"33333333"}, **NOSLEEP))
        self.assertEqual(items, [])

    def test_moe_platform_site_verified_and_listed(self):
        """LK-219：平台上基金會填的官網，一樣要首頁寫著名稱才收；來源記教育部平台。"""
        moe = ({115: [{"foundationName": "財團法人青年和平團",
                       "acceptSubsidy": {"publicCondition": M.PUBLIC, "dataId": "p"}}]},
               {"p": {"publicMethod": ["2"], "offcialWebsite": "https://ypc.example.org.tw"}})
        pages = {"https://ypc.example.org.tw": "<title>青年和平團 首頁</title>"}
        items = list(W.fetch(self.client(pages, moe), orgs=ORGS, website_needed={"33333333"}, **NOSLEEP))
        self.assertEqual([(i.ubn, i.data["website"], i.data["list_name"]) for i in items],
                         [("33333333", "https://ypc.example.org.tw", W.MOE_LIST_NAME)])
        pages = {"https://ypc.example.org.tw": "<title>別的單位</title>"}
        self.assertEqual(list(W.fetch(self.client(pages, moe), orgs=ORGS, website_needed={"33333333"}, **NOSLEEP)), [])
