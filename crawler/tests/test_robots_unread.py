"""這次讀不到網站的規則檔（LK-338，RFC 9309 第 2.3.1 節）：先不打開、下次再看；已經收錄的都不受影響。不連網。"""

import socket
import ssl
import unittest
from unittest import mock

import httpcore
import httpx

from npofile_crawler import bank_gifts, donor_list_urls, orgsite, sitewatch

from test_off_limits import PDF, ROBOTS, SITE, Reader, doc, page
from test_orgsite import ErrorClient, ProbeClient, http_error

OPEN, SHUT = "User-agent: *\nDisallow: /private/\n", "User-agent: *\nDisallow: /files/\n"
UNREAD = {"500": http_error(ROBOTS, 500), "503": http_error(ROBOTS, 503), "連不上": httpx.ConnectError("x"),
          "逾時": httpx.ReadTimeout("x"), "其他意外": ValueError("x")}
NO_RULES = {"404": http_error(ROBOTS, 404), "403": http_error(ROBOTS, 403), "轉址沒寫去哪": http_error(ROBOTS, 302),
            "一直轉圈": httpx.TooManyRedirects("x")}
F114 = SITE + "files/f114.pdf"


class RobotsTests(unittest.TestCase):
    def test_no_rules_file_is_allowed(self):
        for name, exc in NO_RULES.items():
            robots = orgsite._RobotsByHost(ErrorClient({ROBOTS: exc}))
            self.assertEqual((robots.file_allowed(F114), robots.error(F114)), (True, None), name)

    def test_unread_is_not_allowed_and_keeps_the_error(self):
        for name, exc in UNREAD.items():
            robots = orgsite._RobotsByHost(ErrorClient({ROBOTS: exc}))
            self.assertEqual((robots.allowed(F114), robots.file_allowed(F114)), (False, False), name)
            self.assertIs(robots.error(F114), exc)

    def test_rules_that_were_read(self):
        for rules, allowed in ((OPEN, True), (SHUT, False)):
            robots = orgsite._RobotsByHost(ErrorClient({ROBOTS: rules}))
            self.assertEqual((robots.file_allowed(F114), robots.error(F114)), (allowed, None))

    def test_one_host_does_not_affect_another_and_pasted_opens(self):
        robots = orgsite._RobotsByHost(ErrorClient({ROBOTS: UNREAD["逾時"]}), pasted={F114})
        self.assertEqual((robots.file_allowed(F114), robots.error(F114)), (True, None))
        self.assertFalse(robots.file_allowed(SITE + "files/other.pdf"))
        self.assertTrue(robots.file_allowed("https://other.example.org/a.pdf"))


class FetchTests(unittest.TestCase):
    def crawl(self, pages, robots=None, client=None, **kw):
        self.client = client or ErrorClient({ROBOTS: robots or OPEN, **pages})
        self.reader, self.asked, self.stats = Reader(kw.pop("quota", None)), [], orgsite.new_read_stats()
        self.items = list(orgsite.fetch(self.client, since_roc=111, extractor=self.reader, read_stats=self.stats,
                                        on_read=lambda *a: self.asked.append(a), **kw))

    def opened(self):
        return [u for u in self.client.requested if "/files/" in u or "export=download" in u]

    def test_whole_site_down_reads_nothing(self):
        """官網的規則檔讀不到：首頁也不讀，這次什麼都沒有，也不請人看。"""
        for name, exc in UNREAD.items():
            self.crawl({SITE: page(("files/f114.pdf", "114年度財務報告"))}, robots=exc, targets=[("1", SITE)])
            self.assertEqual((self.items, self.asked, self.client.requested), ([], [], [ROBOTS]), name)

    def test_backlog_waits_until_the_site_is_back(self):
        """斷線一晚：先不打開、不請人看、不算下載失敗；恢復後就讀。"""
        backlog, pages = [("1", doc(114, "files/f114.pdf"))], {F114: PDF}
        for name, exc in UNREAD.items():
            self.crawl(pages, robots=exc, backlog=backlog)
            self.assertEqual((self.items, self.asked, self.opened()), ([], [], []), name)
            self.assertEqual(self.stats, {**orgsite.new_read_stats(), "later": 1}, name)
        for name, ok in {**NO_RULES, "准": OPEN}.items():
            self.crawl(pages, robots=ok, backlog=backlog)
            self.assertEqual((self.stats["found"], self.stats["later"], self.asked), (1, 0, []), name)

    def test_same_year_is_not_replaced_by_another_report(self):
        """財報放在別的主機、那裡的規則檔讀不到：不能改讀同一年的工作報告，數字會被換掉。"""
        other = "https://files.example.org/"
        links = (f'<a href="{other}files/f114.pdf">114年度財務報告</a><a href="/open/w114.pdf">114年度工作報告</a>'
                 '<a href="/open/f113.pdf">113年度財務報告</a>')
        pages = {SITE: f"<html>{links}</html>", SITE + "open/w114.pdf": PDF, SITE + "open/f113.pdf": PDF,
                 other + "files/f114.pdf": PDF, other + "robots.txt": UNREAD["逾時"]}
        fin = orgsite.DocLink(114, "financial", "114年度財務報告", other + "files/f114.pdf", SITE)
        for kw in ({"targets": [("1", SITE)]}, {"backlog": [("1", fin), ("1", doc(114, "open/w114.pdf", "work")), ("1", doc(113, "open/f113.pdf"))]}):
            self.crawl(pages, **kw)
            self.assertEqual((self.reader.read, self.asked, self.stats["later"]), (["113年度財務報告"], [], 1), kw)
        self.crawl(pages, targets=[("1", SITE)], backlog=[("1", fin)])
        self.assertEqual(self.stats["later"], 1)  # 同一份只算一次
        self.crawl(pages, targets=[("1", SITE)])
        self.assertEqual(sorted(i.data["title"] for i in self.items if i.kind == "document"),  # 照列標題和連結
                         ["113年度財務報告", "114年度工作報告", "114年度財務報告"])

    def test_same_year_off_limits_is_not_asked_either(self):
        """同一年另有一份不准的：這一年下次就會讀，先不請人看。"""
        other = "https://files.example.org/"
        fin = orgsite.DocLink(114, "financial", "114年度財務報告", other + "f.pdf", SITE)
        self.crawl({other + "robots.txt": UNREAD["500"]}, robots=SHUT, backlog=[("1", fin), ("1", doc(114, "files/a.pdf", "annual"))])
        self.assertEqual((self.asked, self.stats["later"]), ([], 1))

    def test_quota_not_used_up(self):
        other = "https://files.example.org/"
        many = [(str(i), orgsite.DocLink(114, "financial", "114年度財務報告", f"{other}{i}.pdf", SITE)) for i in range(40)]
        self.crawl({other + "robots.txt": UNREAD["逾時"], SITE + "open/ok.pdf": PDF}, quota=1,
                   backlog=[*many, ("99", doc(113, "open/ok.pdf"))])
        self.assertEqual((self.reader.read, self.stats["later"]), (["113年度財務報告"], 40))
        self.assertEqual(self.client.requested.count(other + "robots.txt"), 1)

    def test_many_hosts_down_stops_the_backlog(self):
        """很多主機都連不上（例如自己的網路壞了）：不逐一等到逾時，試到上限就停，接著爬官網。"""
        n = orgsite.MAX_BACKLOG_DOWNLOAD_FAILS
        hosts = [f"https://h{i}.example.org/" for i in range(n + 5)]
        docs = [(str(i), orgsite.DocLink(114, "financial", "114年度財務報告", h + "f.pdf", h)) for i, h in enumerate(hosts)]
        self.crawl({h + "robots.txt": UNREAD["逾時"] for h in hosts} | {SITE: page()}, backlog=docs, targets=[("99", SITE)])
        self.assertEqual((sum(u.startswith("https://h") for u in self.client.requested), self.stats["later"]), (n, n))
        self.assertIn(SITE, self.client.requested)

    def test_already_read_is_not_counted(self):
        self.crawl({}, robots=UNREAD["500"], backlog=[("1", doc(114, "files/f114.pdf"))], seen_docs={F114})
        self.assertEqual(self.stats["later"], 0)

    def test_drive_down_does_not_flood_the_list(self):
        """雲端硬碟的規則檔逾時一次，影響整晚：一份都不能列給人工看。"""
        ids = [f"1PCjZCfi01ZCTmwDKlndQJ4fAbIWNWH{i:02}" for i in range(20)]
        docs = [(str(i), orgsite.DocLink(114, "financial", "114年度財務報告", f"https://drive.google.com/open?id={x}", SITE))
                for i, x in enumerate(ids)]
        self.crawl({"https://drive.google.com/robots.txt": UNREAD["逾時"]}, backlog=docs)
        self.assertEqual((self.asked, self.opened(), self.stats["later"]), ([], [], 20))

    def test_donor_list_waits(self):
        other = "https://files.example.org/"
        self.crawl({SITE: f'<a href="{other}files/113list.pdf">113年度接受捐贈名單清冊</a>', other + "robots.txt": UNREAD["500"]},
                   targets=[("1", SITE)])
        self.assertEqual((self.items, self.asked, self.opened()), ([], [], []))

    def test_unconfirmed_download_links_are_not_opened(self):
        """不是 .pdf 結尾的下載網址：不連過去；跟連過去卻連不上的結果一樣。"""
        other = "https://files.example.org/"
        html = f'<a href="{other}download/1">114年度財務報表</a>'
        down = httpx.ConnectError("x")
        unread = ProbeClient({ROBOTS: OPEN, SITE: html})
        unread.get = ErrorClient({ROBOTS: OPEN, SITE: html, other + "robots.txt": down}).get
        failed = ProbeClient({ROBOTS: OPEN, SITE: html})
        a, b = orgsite.discover(unread, SITE), orgsite.discover(failed, SITE)
        self.assertEqual([u for u in unread.requested if "download/1" in u], [])
        self.assertTrue([u for u in failed.requested if "download/1" in u])
        self.assertEqual([(d.url, d.year, d.is_file) for d in a], [(d.url, d.year, d.is_file) for d in b])


class StartPageTests(unittest.TestCase):
    """組織頁的提示：規則檔連不上是「連不上」，不是「擋自動讀取」。"""

    def test_reason(self):
        for robots, reason in (*((exc, orgsite.UNREACHABLE) for exc in UNREAD.values()),
                               ("User-agent: *\nDisallow: /", orgsite.BLOCKED), (NO_RULES["404"], "")):
            status = {}
            orgsite.discover(ErrorClient({ROBOTS: robots, SITE: page()}), SITE, status=status)
            self.assertEqual(status["unreadable"], reason)


class SiteWatchTests(unittest.TestCase):
    def missing(self):
        try:
            try:
                raise socket.gaierror(socket.EAI_NONAME, "x")
            except socket.gaierror as e:
                raise httpcore.ConnectError("x") from e
        except httpcore.ConnectError as e:
            err = httpx.ConnectError("x", request=httpx.Request("GET", ROBOTS))
            err.__cause__ = e
            return err

    def test_missing_domain_is_still_found(self):
        p = sitewatch.read_home(ErrorClient({ROBOTS: self.missing()}), SITE)
        q = sitewatch.read_home(ErrorClient({SITE: self.missing()}), SITE)  # 規則檔 404、首頁查不到網域：以前的走法
        self.assertEqual((p.error, p.final_url), (q.error, q.final_url))
        self.assertNotEqual(p.error, sitewatch.UNREADABLE)

    def test_bad_certificate_is_read_again(self):
        made = []

        class Client:
            def __init__(self, verify_tls=True, **kw):
                self.verify = verify_tls
                made.append(verify_tls)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def get(self, url, **kw):
                if self.verify:
                    raise httpx.ConnectError("x") from ssl.SSLCertVerificationError("self-signed")
                return httpx.Response(200, text="", request=httpx.Request("GET", url))

        with mock.patch.object(sitewatch, "PoliteClient", Client):
            [(_, p)] = sitewatch.read_all([SITE])
        self.assertEqual((made, p.status), ([True, False], 200))

    def test_server_error_does_not_open_home(self):
        client = ErrorClient({ROBOTS: http_error(ROBOTS, 500), SITE: "<title>別的公司</title>"})
        p = sitewatch.read_home(client, SITE)
        self.assertEqual((p.status, p.error, p.final_url, p.note), (500, sitewatch.UNREADABLE, ROBOTS, "規則檔讀不到（500）"))
        self.assertNotIn(SITE, client.requested)


class OtherCrawlersTests(unittest.TestCase):
    def test_bank_page(self):
        client, url = ErrorClient({ROBOTS: UNREAD["500"], SITE + "gifts": "x"}), SITE + "gifts"
        with self.assertRaisesRegex(bank_gifts.Blocked, orgsite.ROBOTS_UNREAD):
            bank_gifts._get(client, orgsite._Robots(client, url), url)
        self.assertEqual(client.requested, [ROBOTS])

    def test_registered_list_page(self):
        client = ErrorClient({ROBOTS: UNREAD["逾時"], SITE + "lists": page(("open/112.pdf", "112年度接受捐贈名單清冊"))})
        with self.assertLogs("npofile_crawler", "INFO") as logs:
            self.assertEqual(list(donor_list_urls.fetch(client, list_urls=[("1", SITE + "lists")])), [])
        self.assertEqual(client.requested, [ROBOTS])
        self.assertTrue(any("robots.txt unreadable 1" in line for line in logs.output))


if __name__ == "__main__":
    unittest.main()
