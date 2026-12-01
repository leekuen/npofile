"""從公開名冊補官網（LK-121）：對組織、驗證首頁寫著名稱、只替沒官網的找。"""

import unittest
from unittest import mock

from npofile_crawler import websites as W
from npofile_crawler.grants import OrgMatcher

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

    def test_snapshot_has_no_personal_columns(self):
        from pathlib import Path

        head = (Path(W.__file__).parent / "data" / "sic_168969.csv").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(head, "組織名稱,組織類型,統一編號,官方網站,電子信箱網域")


class FetchTests(unittest.TestCase):
    def client(self, pages):
        c = mock.Mock()

        def get(url, **kw):
            if url == W.WIKIDATA_ENDPOINT:
                return Resp(url, data={"results": {"bindings": []}})
            if url.endswith("robots.txt"):
                raise RuntimeError("404")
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
        items = list(W.fetch(self.client(pages), orgs=ORGS, website_needed={"11111111", "33333333"}))
        self.assertEqual([(i.ubn, i.data["website"]) for i in items], [("11111111", "http://www.ctcitw.org.tw")])
        self.assertIn("中華太極館", items[0].data["evidence"])
        items = list(W.fetch(self.client(pages), orgs=ORGS, website_needed={"33333333"}))
        self.assertEqual(items, [])
