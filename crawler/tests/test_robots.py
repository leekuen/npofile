"""看懂規則檔 robots.txt（LK-329）。"""

import time
import unittest

from npofile_crawler.robots import Rules

SITE = "https://npo.example.org"


def allowed(text, path):
    return Rules(text).allowed(SITE + path)


class RobotsRulesTests(unittest.TestCase):
    def check(self, text, yes=(), no=()):
        for path in yes:
            self.assertTrue(allowed(text, path), f"應該准：{path}")
        for path in no:
            self.assertFalse(allowed(text, path), f"應該不准：{path}")

    # ---- 三種指定的寫法 ----

    def test_normal(self):
        """正常寫法"""
        text = "User-agent: *\nDisallow: /private/\nDisallow: /tmp\n"
        self.check(text, yes=["/", "/files/113.pdf", "/privately.html"], no=["/private/a.pdf", "/tmp/x", "/tmpfile"])

    def test_blank_line_after_user_agent(self):
        """User-agent 後面空一行：後面的規則照樣算數"""
        self.check("User-agent: *\n\nDisallow: /upload/\n", yes=["/about"], no=["/upload/113.pdf"])
        self.check("\r\nUser-agent: *\r\n\r\n\r\nDisallow: /upload/\r\n\r\nDisallow: /admin/\r\n",
                   yes=["/about"], no=["/upload/113.pdf", "/admin/"])

    def test_hidden_characters(self):
        """開頭有隱藏字元：第一行照樣認得"""
        for mark in ("\ufeff", "ï»¿", "\u200b\ufeff"):  # BOM、BOM 被當成別的編碼讀出來的樣子、零寬字元
            self.check(mark + "User-agent: *\nDisallow: /upload/\n", yes=["/about"], no=["/upload/113.pdf"])
        self.check("User-agent: *\n\ufeffDisallow: /upload/\n", no=["/upload/113.pdf"])

    # ---- 其他寫法 ----

    def test_longest_rule_wins(self):
        """好幾條都符合時，寫得最長的算數，跟先後無關"""
        self.check("User-agent: *\nAllow: /\nDisallow: /upload/\n", yes=["/", "/about"], no=["/upload/113.pdf"])
        self.check("User-agent: *\nDisallow: /files/\nAllow: /files/public/\n",
                   yes=["/files/public/113.pdf"], no=["/files/113.pdf"])
        self.check("User-agent: *\nDisallow: /page\nAllow: /page\n", yes=["/page/1"])  # 一樣長：准的算數

    def test_star_and_dollar(self):
        self.check("User-agent: *\nDisallow: /*.pdf$\n", yes=["/a/113.pdf?v=2", "/pdf"], no=["/113.pdf", "/a/b/113.pdf"])
        self.check("User-agent: *\nDisallow: /*/download/\n", yes=["/download/1"], no=["/zh/download/1", "/a/b/download/"])
        self.check("User-agent: *\nDisallow: /home$\n", yes=["/home/a", "/homes"], no=["/home"])
        self.check("User-agent: *\nDisallow: /a*b*c$\n", yes=["/abc/d", "/acb"], no=["/abc", "/a1b2c", "/abcabc"])
        self.check("User-agent: *\nDisallow: *\n", no=["/", "/a"])

    def test_query_string(self):
        self.check("User-agent: *\nDisallow: /*?\n", yes=["/file.php"], no=["/file.php?id=3"])
        self.check("User-agent: *\nDisallow: /download.php?type=2\n",
                   yes=["/download.php?type=1"], no=["/download.php?type=2&id=9"])

    def test_chinese_and_escaped_paths_are_the_same(self):
        escaped = "/%E8%B2%A1%E5%A0%B1/"  # 「財報」
        for rule in ("/財報/", escaped, escaped.lower()):
            self.check(f"User-agent: *\nDisallow: {rule}\n", yes=["/年報/113.pdf"],
                       no=["/財報/113.pdf", escaped + "113.pdf", escaped.lower() + "113.pdf"])
        self.check("User-agent: *\nDisallow: /~files/\n", no=["/%7Efiles/113.pdf"])  # 不必編碼的字編碼了也一樣
        self.check("User-agent: *\nDisallow: /a/b\n", yes=["/a%2Fb"])  # 斜線編碼過就不是同一個路徑

    def test_groups(self):
        """別的爬蟲的規則不算；連著寫的對象共用一組；同一個對象分開寫的合在一起看；Sitemap 不會切斷一組"""
        self.check("User-agent: otherbot\nDisallow: /\n\nUser-agent: *\nDisallow: /tmp/\n", yes=["/a"], no=["/tmp/a"])
        self.check("User-agent: otherbot\nUser-agent: *\nDisallow: /tmp/\n", yes=["/a"], no=["/tmp/a"])
        self.check("User-agent: *\nDisallow: /a/\n\nUser-agent: otherbot\nDisallow: /\n\nUser-agent: *\nDisallow: /b/\n",
                   yes=["/c/"], no=["/a/1", "/b/1"])
        self.check("User-agent: *\nSitemap: https://npo.example.org/sitemap.xml\nCrawl-delay: 5\nDisallow: /b/\n", no=["/b/1"])
        self.check("User-agent: otherbot\nDisallow: /\n", yes=["/a"])

    def test_our_own_group_beats_star(self):
        text = "User-agent: *\nDisallow: /\n\nUser-agent: NPOFile-crawler\nDisallow: /private/\n"
        self.check(text, yes=["/a.pdf"], no=["/private/a.pdf"])
        self.check("User-agent: *\nDisallow:\n\nUser-agent: npofile\nDisallow: /\n", no=["/a.pdf"])

    def test_empty_disallow_comments_and_broken_lines(self):
        self.check("User-agent: *\nDisallow:\n", yes=["/", "/a"])
        self.check("# 說明\nuser-agent:*   # 全部\n  DISALLOW : /b/  # 不開放\n亂寫的一行\nDisallow /c/\n", yes=["/c/1"], no=["/b/1"])
        self.check("Disallow: /\n", yes=["/a"])  # 沒寫對象的規則不算
        self.check("", yes=["/a"])

    def test_web_page_instead_of_rules(self):
        """有些網站沒有規則檔，打開是一般網頁：沒有任何規則，就是准"""
        self.check("<!DOCTYPE html>\n<html><head><style>a:hover{color:red}</style></head>\n<body>User: guest</body></html>",
                   yes=["/", "/113.pdf"])

    def test_examples_in_the_standard(self):
        """RFC 9309 第 5 節的例子"""
        text = ("User-Agent: *\nDisallow: *.gif$\nDisallow: /example/\nAllow: /publications/\n\n"
                "User-Agent: foobot\nDisallow:/\nAllow:/example/page.html\nAllow:/example/allowed.gif\n")
        self.check(text, yes=["/publications/1", "/a.gif?x"], no=["/example/page.html", "/a.gif"])
        self.check("User-Agent: *\nAllow: /example/page/\nDisallow: /example/page/disallowed.gif\n",
                   yes=["/example/page/a.gif"], no=["/example/page/disallowed.gif"])

    def test_many_stars_do_not_hang(self):
        """別人的規則檔寫了一長串 *，也要馬上比完"""
        start = time.monotonic()
        self.check("User-agent: *\nDisallow: /" + "a*" * 60 + "b$\n", yes=["/" + "a" * 3000])
        self.assertLess(time.monotonic() - start, 1)


if __name__ == "__main__":
    unittest.main()
