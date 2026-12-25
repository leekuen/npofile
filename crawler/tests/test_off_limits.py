"""檔案所在網站的規則檔不准程式打開（LK-329）：只列標題和連結、不打開，數字請管理員自己看。"""

import unittest
from unittest import mock

from npofile_crawler import donor_list_urls, orgsite, partners

from test_orgsite import FakeClient, ProbeClient

SITE = "https://npo.example.org/"
ROBOTS = SITE + "robots.txt"
SHUT = "User-agent: *\n\nDisallow: /files/\n"  # User-agent 後面空一行：以前會誤判成准
PDF = b"%PDF-1"
LABELS = {"financial": "財務報告", "annual": "年報", "work": "工作報告"}


def doc(year, path, kind="financial"):
    return orgsite.DocLink(year, kind, f"{year}年度{LABELS[kind]}", SITE + path, SITE)


def page(*links):
    return "<html>" + "".join(f'<a href="/{path}">{text}</a>' for path, text in links) + "</html>"


class Reader:
    """假的讀報告工具：每份都讀得出數字；quota 是一晚的名額。"""

    def __init__(self, quota=None):
        self.quota, self.read = quota, []

    @property
    def exhausted(self):
        return self.quota is not None and len(self.read) >= self.quota

    def __call__(self, pdf, year, title, org):
        self.read.append(title)
        return {"year": year, "total_revenue": 1}


class OffLimitsTests(unittest.TestCase):
    def crawl(self, pages, rules=SHUT, reader=None, client=None, **kw):
        """爬一次。結果放在 self：items、asked（請人工看的）、stats、client、reader。"""
        self.client = client or FakeClient({ROBOTS: rules, **pages})
        self.reader, self.asked, self.stats = reader or Reader(), [], orgsite.new_read_stats()
        self.items = list(orgsite.fetch(self.client, since_roc=111, extractor=self.reader, read_stats=self.stats,
                                        on_read=lambda *a: self.asked.append(a), **kw))

    def opened(self, part="/files/"):
        return [u for u in self.client.requested if part in u]

    # ---- 列出來、不打開 ----

    def test_listed_but_not_opened(self):
        self.crawl({SITE: page(("files/f114.pdf", "114年度財務報告"), ("files/w114.pdf", "114年度工作報告"))},
                   targets=[("1", SITE)])
        self.assertEqual([(i.kind, i.data["title"], i.data["year"], i.data["doc_kind"], i.data["url"]) for i in self.items],
                         [("document", "114年度財務報告", 114, "financial", SITE + "files/f114.pdf"),
                          ("document", "114年度工作報告", 114, "work", SITE + "files/w114.pdf")])
        self.assertEqual((self.opened(), self.reader.read), ([], []))
        self.assertEqual(self.asked, [("1", SITE + "files/f114.pdf", "robots"), ("1", SITE + "files/w114.pdf", "robots")])
        self.assertEqual(self.stats, orgsite.new_read_stats())  # 不算下載失敗

    def test_hidden_characters_and_normal_rules(self):
        pages = {SITE: page(("files/f114.pdf", "114年度財務報告")), SITE + "files/f114.pdf": PDF}
        self.crawl(pages, rules="\ufeffUser-agent: *\nDisallow: /files/\n", targets=[("1", SITE)])
        self.assertEqual((self.opened(), len(self.asked)), ([], 1))
        self.crawl(pages, rules="User-agent: *\nDisallow: /private/\n", targets=[("1", SITE)])
        self.assertEqual((self.opened(), self.asked, self.stats["found"]), ([SITE + "files/f114.pdf"], [], 1))

    def test_no_rules_file_is_allowed(self):
        client = FakeClient({SITE: page(("files/f114.pdf", "114年度財務報告")), SITE + "files/f114.pdf": PDF})  # 404
        self.crawl({}, client=client, targets=[("1", SITE)])
        self.assertEqual((self.asked, self.stats["found"]), ([], 1))

    def test_without_reader_still_asks_person(self):
        """沒有設讀報告的金鑰：不准的照樣列給人看，不算在「跳過未讀」裡。"""
        client = FakeClient({ROBOTS: SHUT, SITE: page(("files/f114.pdf", "114年度財務報告"), ("open/f113.pdf", "113年度財務報告"))})
        asked, skipped = [], [0]
        list(orgsite.fetch(client, targets=[("1", SITE)], on_read=lambda *a: asked.append(a), skipped_docs=skipped))
        self.assertEqual((asked, skipped), ([("1", SITE + "files/f114.pdf", "robots")], [1]))

    # ---- 挑哪一份、名額 ----

    def test_same_year_reads_the_allowed_one(self):
        pages = {SITE: page(("files/f114.pdf", "114年度財務報告"), ("open/a114.pdf", "114年度年報")), SITE + "open/a114.pdf": PDF}
        self.crawl(pages, targets=[("1", SITE)])
        self.assertEqual((self.reader.read, self.asked, self.opened()), (["114年度年報"], [], []))
        self.crawl(pages, backlog=[("1", doc(114, "files/f114.pdf")), ("1", doc(114, "open/a114.pdf", "annual"))])
        self.assertEqual((self.reader.read, self.asked, self.opened()), (["114年度年報"], [], []))

    def test_work_report_counts_too(self):
        """工作報告也會讀數字：只有它、又不准的，一樣請人看；同一年有准的財報就讀財報。"""
        pages = {SITE: page(("files/w114.pdf", "114年度工作報告")), SITE + "files/w114.pdf": PDF}
        self.crawl(pages, targets=[("1", SITE)])
        self.assertEqual((self.reader.read, self.asked), ([], [("1", SITE + "files/w114.pdf", "robots")]))
        self.crawl(pages, rules="User-agent: *\nDisallow:\n", targets=[("1", SITE)])
        self.assertEqual((self.reader.read, self.asked), (["114年度工作報告"], []))
        self.crawl({SITE: page(("files/w114.pdf", "114年度工作報告"), ("open/f114.pdf", "114年度財務報告")), SITE + "open/f114.pdf": PDF},
                   targets=[("1", SITE)])
        self.assertEqual((self.reader.read, self.asked), (["114年度財務報告"], []))

    def test_same_year_all_off_limits_asks_for_every_file(self):
        self.crawl({}, backlog=[("1", doc(114, "files/f.pdf")), ("1", doc(114, "files/a.pdf", "annual"))])
        self.assertEqual(self.asked, [("1", SITE + "files/f.pdf", "robots"), ("1", SITE + "files/a.pdf", "robots")])

    def test_quota_and_download_failures_not_used_up(self):
        """不准的再多，也不佔一晚的名額，不算下載失敗：排在後面准的照讀。"""
        many = [(str(i), doc(114, f"files/{i}.pdf")) for i in range(orgsite.MAX_BACKLOG_DOWNLOAD_FAILS + 5)]
        self.crawl({SITE + "open/ok.pdf": PDF}, reader=Reader(quota=1), backlog=[*many, ("99", doc(113, "open/ok.pdf"))])
        self.assertEqual(self.reader.read, ["113年度財務報告"])
        self.assertEqual((len(self.asked), self.stats["download_failed"], self.opened()), (len(many), 0, []))

    def test_already_looked_at_is_not_asked_again(self):
        """以前誤判時讀過的（有數字、或讀了不採用），和人看過標「沒有數字」的，都不再請人看。"""
        url = SITE + "files/f114.pdf"
        pages, backlog = {SITE: page(("files/f114.pdf", "114年度財務報告"))}, [("1", doc(114, "files/f114.pdf"))]
        for kw in ({"read_years": {"1": {url: {114}}}}, {"read_years": {"1": {url: set()}}}):
            self.crawl(pages, targets=[("1", SITE)], backlog=backlog, **kw)
            self.assertEqual((self.asked, self.opened()), ([], []), kw)
        self.crawl(pages, targets=[("1", SITE)], empty_docs={url}, seen_docs={url})
        self.assertEqual((self.asked, self.opened()), ([], []))
        self.crawl(pages, targets=[("1", SITE)], settled={("1", 114)})  # 已有政府決算或管理員填的數字
        self.assertEqual(self.asked, [])

    def test_locked_year_without_numbers(self):
        """管理員鎖定了、但沒有數字的年度：准的不讀（讀了也不採用），不准的照樣請人看。"""
        pages = {SITE: page(("files/f114.pdf", "114年度財務報告"), ("open/f113.pdf", "113年度財務報告")), SITE + "open/f113.pdf": PDF}
        for kw in ({"targets": [("1", SITE)]}, {"backlog": [("1", doc(114, "files/f114.pdf")), ("1", doc(113, "open/f113.pdf"))]}):
            self.crawl(pages, blank={("1", 114), ("1", 113)}, **kw)
            self.assertEqual(([a[1] for a in self.asked], self.opened("/open/")), ([SITE + "files/f114.pdf"], []), kw)

    def test_read_once_the_site_allows_it(self):
        """規則檔每次都重看：網站改成准就會讀，之前請人看過也一樣。"""
        pages = {SITE: page(("files/f114.pdf", "114年度財務報告")), SITE + "files/f114.pdf": PDF}
        self.crawl(pages, targets=[("1", SITE)])
        self.assertEqual((len(self.asked), self.stats["found"]), (1, 0))
        self.crawl(pages, rules="User-agent: *\nDisallow:\n", targets=[("1", SITE)])
        self.assertEqual((self.asked, self.stats["found"]), ([], 1))

    def test_rules_read_once_a_night(self):
        other = SITE + "branch/"
        self.crawl({SITE: page(), other: page()}, backlog=[("1", doc(114, "files/f.pdf"))], targets=[("1", SITE), ("2", other)])
        self.assertEqual(self.client.requested.count(ROBOTS), 1)

    # ---- 不是 .pdf 結尾的下載網址 ----

    def test_unconfirmed_download_links(self):
        """不准的不連過去確認；連結字看得出年度和種類的照列，看不出的不列；不佔確認的名額。"""
        shut = [(f"download/shut/{y}", f"{y}年度財務報表") for y in range(104, 104 + orgsite.MAX_PROBE + 1)]
        html = (page(*shut, ("download/open/1", "113年度工作報告"))
                + '<table><tr><td>112年度財務報表</td><td><a href="/download/shut/x">點我</a></td></tr></table>')
        client = ProbeClient({ROBOTS: "User-agent: *\nDisallow: /download/shut/\n", SITE: html},
                             heads={SITE + "download/open/1": "application/pdf"})
        docs = {d.url: d for d in orgsite.discover(client, SITE)}
        self.assertEqual([u for u in client.requested if "/shut/" in u], [])
        self.assertEqual(sorted(d.year for u, d in docs.items() if "/shut/" in u), list(range(104, 115)))
        self.assertTrue(all(d.off_limits and not d.probe and not d.is_file for u, d in docs.items() if "/shut/" in u))
        self.assertNotIn(SITE + "download/shut/x", docs)
        opened = docs[SITE + "download/open/1"]
        self.assertEqual((opened.is_file, opened.off_limits), (True, False))

    def test_unconfirmed_download_link_asks_person(self):
        client = ProbeClient({ROBOTS: "User-agent: *\nDisallow: /download/\n", SITE: page(("download/1", "114年度財務報表"))})
        self.crawl({}, client=client, targets=[("1", SITE)])
        self.assertEqual(self.asked, [("1", SITE + "download/1", "robots")])

    # ---- 其他形式的報告 ----

    def test_file_inside_web_report(self):
        """網頁形式的年報准、頁裡的 PDF 不准：照列網頁，請人看的是那份 PDF。"""
        self.crawl({SITE: page(("report/2025", "2025 年度報告")), SITE + "report/2025": page(("files/full.pdf", "下載"))},
                   targets=[("1", SITE)])
        self.assertEqual([(i.data["url"], i.data["file_url"]) for i in self.items], [(SITE + "report/2025", SITE + "files/full.pdf")])
        self.assertEqual((self.opened(), self.asked), ([], [("1", SITE + "files/full.pdf", "robots")]))

    def test_donor_list_not_opened(self):
        """清冊不打開就沒有內容：不下載、不列。"""
        self.crawl({SITE: page(("files/113list.pdf", "113年度接受捐贈名單清冊"))}, targets=[("1", SITE)])
        self.assertEqual((self.items, self.asked, self.opened()), ([], [], []))

    def test_flipbook_page_not_opened(self):
        book = "https://heyzine.com/flip-book/abc123.html"
        client = FakeClient({SITE: f'<html><script>["{book}"]</script></html>',
                             "https://heyzine.com/robots.txt": "User-agent: *\nDisallow: /flip-book/\n"})
        self.assertEqual(orgsite.discover(client, SITE), [])
        self.assertNotIn(book, client.requested)

    def test_drive_files_judged_by_share_page(self):
        """雲端硬碟看的是組織公開的分享頁，照舊下載。"""
        rules = "User-agent: *\nAllow: /file\nDisallow: /open\nDisallow: /\n"
        file_id = "1PCjZCfi01ZCTmwDKlndQJ4fAbIWNWH4X"
        share, old = f"https://drive.google.com/file/d/{file_id}/view", f"https://drive.google.com/open?id={file_id}"
        pages = {"https://drive.google.com/robots.txt": rules, orgsite.download_url(share): PDF,
                 SITE: f'<html><a href="{share}">114年度財務報告</a></html>'}
        self.crawl(pages, targets=[("1", SITE)])
        self.assertEqual((self.stats["found"], self.asked), (1, []))
        self.crawl(pages, backlog=[("1", orgsite.DocLink(114, "financial", "114年度財務報告", old, SITE))])  # 舊紀錄的寫法
        self.assertEqual((self.stats["found"], self.asked), (1, []))

    # ---- 貼上的網址 ----

    def test_pasted_page_opens_and_its_files_follow_rules(self):
        pasted = SITE + "files/list.html"
        client = FakeClient({ROBOTS: SHUT, pasted: page(("files/f114.pdf", "114年度財務報告"), ("files/more.html", "財務公開")),
                             SITE + "files/more.html": page()})
        docs = orgsite.discover(client, pasted, robots=orgsite._RobotsByHost(client, pasted={pasted}))
        self.assertEqual([(d.url, d.off_limits) for d in docs], [(SITE + "files/f114.pdf", True)])
        self.assertEqual([u for u in client.requested if "/files/" in u], [pasted])
        self.assertEqual(orgsite.discover(client, pasted), [])  # 不是貼上的：整頁都不開

    def test_pasted_drive_link(self):
        client = FakeClient({"https://drive.google.com/robots.txt": "User-agent: *\nDisallow: /\n"})
        link = "https://drive.google.com/open?id=1PCjZCfi01ZCTmwDKlndQJ4fAbIWNWH4X"
        self.assertTrue(orgsite._RobotsByHost(client, pasted={link}).file_allowed(link))
        self.assertFalse(orgsite._RobotsByHost(client).file_allowed(link))


class OtherCrawlersTests(unittest.TestCase):
    """合作夥伴、清冊登記頁也會自己下載檔案。"""

    def test_partner_reports_do_not_use_up_the_slots(self):
        docs = [partners.Doc(SITE + f"files/{y}.pdf", f"{y} 年年報", y) for y in range(114, 114 - partners.MAX_DOCS, -1)]
        docs.append(partners.Doc(SITE + "open/110.pdf", "110 年年報", 110))
        client, extractor = FakeClient({ROBOTS: SHUT}), mock.Mock(return_value={"partners": []}, exhausted=False, model="m")
        with mock.patch.object(partners, "download_pdf", return_value=PDF) as download, \
                mock.patch.object(partners, "pdf_page_texts", return_value=["理事長的話"]):
            items = list(partners.fetch(client, partner_targets=[("1", "示範協會", "", docs)], partner_extractor=extractor))
        self.assertEqual([c.args[1] for c in download.call_args_list], [SITE + "open/110.pdf"])
        self.assertEqual([i.source_url for i in items], [SITE + "open/110.pdf"])

    def test_registered_list_page_and_files(self):
        links = page(("files/113.pdf", "113年度接受捐贈名單清冊"), ("open/112.pdf", "112年度接受捐贈名單清冊"))
        client = FakeClient({ROBOTS: SHUT, SITE + "lists": links, SITE + "files/page": links})
        with mock.patch.object(donor_list_urls, "download", return_value=[]) as download:
            list(donor_list_urls.fetch(client, list_urls=[("1", SITE + "lists"), ("2", SITE + "files/page")]))
        self.assertEqual([c.args[1].url for c in download.call_args_list], [SITE + "open/112.pdf"])
        self.assertNotIn(SITE + "files/page", client.requested)


if __name__ == "__main__":
    unittest.main()
