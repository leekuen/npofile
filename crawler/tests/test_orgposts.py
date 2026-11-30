"""組織近期動態（LK-69）：社群帳號連結、官網文章列表、近 12 個月。用存下來的真實官網網頁，不連網。"""

import unittest
from datetime import date
from pathlib import Path

from npofile_crawler import orgposts

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 11, 30)


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class FakeResponse:
    def __init__(self, url, text="", ctype="text/html"):
        self.url = url
        self.text = text
        self.headers = {"content-type": ctype}


class FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, **kwargs):
        self.requested.append(url)
        if url not in self.pages:
            raise RuntimeError(f"404 {url}")
        page = self.pages[url]
        return page if isinstance(page, FakeResponse) else FakeResponse(url, text=page)


class SocialLinkTests(unittest.TestCase):
    def test_real_footer_links(self):
        # 喜憨兒基金會首頁（2026-11-30 存）：頁尾三個帳號
        social = orgposts.social_links(fixture("orgposts_careus_home.html"), "https://www.c-are-us.org.tw/")
        self.assertEqual(social, {
            "facebook": "https://www.facebook.com/careus",
            "instagram": "https://www.instagram.com/careus1995/",
            "youtube": "https://www.youtube.com/user/careus1995",
        })

    def test_handle_and_tracking_query_dropped(self):
        social = orgposts.social_links(fixture("orgposts_tfb_home.html"), "https://www.tfb.org.tw/")
        self.assertEqual(social["youtube"], "https://www.youtube.com/@tfbeyelove")
        self.assertEqual(social["instagram"], "https://www.instagram.com/tfb.tw/")  # 原網址帶 ?utm_source=…

    def test_share_buttons_posts_and_videos_are_not_accounts(self):
        for url in (
            "https://www.facebook.com/sharer?u=https://npo.example.org/",
            "https://www.facebook.com/sharer/sharer.php?u=x",
            "https://www.facebook.com/groups/123456",
            "https://www.facebook.com/plugins/page.php?href=x",
            "https://www.facebook.com/",
            "https://www.instagram.com/p/Cabc123/",
            "https://www.instagram.com/reel/Cabc123/",
            "https://www.youtube.com/watch?v=RHQHSN-nHIM",
            "https://www.youtube.com/embed/RHQHSN-nHIM",
            "https://youtu.be/RHQHSN-nHIM",
            "https://twitter.com/npo",
        ):
            self.assertIsNone(orgposts.normalize_social(url), url)

    def test_account_url_forms(self):
        n = orgposts.normalize_social
        self.assertEqual(n("https://m.facebook.com/gohtaiwan/posts/123"), ("facebook", "https://www.facebook.com/gohtaiwan"))
        self.assertEqual(n("https://www.facebook.com/profile.php?id=100064"),
                         ("facebook", "https://www.facebook.com/profile.php?id=100064"))
        self.assertEqual(n("https://www.youtube.com/channel/UC9dF466cRvru87KS77rRWow/videos"),
                         ("youtube", "https://www.youtube.com/channel/UC9dF466cRvru87KS77rRWow"))

    def test_most_frequent_account_wins(self):
        html = """<a href="https://www.facebook.com/someone.else">合作夥伴</a>
        <footer><a href="https://www.facebook.com/npo">臉書</a></footer><a href="https://fb.com/npo/">FB</a>"""
        self.assertEqual(orgposts.social_links(html, "https://npo.example.org/")["facebook"], "https://www.facebook.com/npo")

    def test_channel_id_only_from_channel_url(self):
        self.assertEqual(orgposts.youtube_channel_id("https://www.youtube.com/channel/UC9dF466cRvru87KS77rRWow"),
                         "UC9dF466cRvru87KS77rRWow")
        self.assertEqual(orgposts.youtube_channel_id("https://www.youtube.com/@tfbeyelove"), "")

    def test_resolve_handle_from_canonical(self):
        client = FakeClient({"https://www.youtube.com/@tfbeyelove": '<html><head><link rel="canonical" '
                             'href="https://www.youtube.com/channel/UCkEzOhpBpum5UxKfVFLTJZA"></head></html>'})
        self.assertEqual(orgposts.resolve_youtube_channel(client, "https://www.youtube.com/@tfbeyelove"),
                         "UCkEzOhpBpum5UxKfVFLTJZA")
        self.assertEqual(orgposts.resolve_youtube_channel(FakeClient({}), "https://www.youtube.com/@gone"), "")


class DateTests(unittest.TestCase):
    def test_formats(self):
        for text, want in (
            ("2026-11-10", date(2026, 11, 10)), ("2026/7/3", date(2026, 7, 3)), ("2026.11.16", date(2026, 11, 16)),
            ("2026年11月6日", date(2026, 11, 6)), ("115 年 11 月 16 日", date(2026, 11, 16)),
            ("114-01-02", date(2025, 1, 2)), ("Sep. 30. 2026", date(2026, 9, 30)), ("Nov 19, 2026", date(2026, 11, 19)),
        ):
            self.assertEqual(orgposts.parse_date(text), want, text)

    def test_not_dates(self):
        for text in ("電話 02-2345-6789", "2026-13-40", "第 2026 期"):
            self.assertIsNone(orgposts.parse_date(text), text)


class PostListTests(unittest.TestCase):
    def test_real_news_list(self):
        # 老五老基金會「最新消息」（2026-11-30 存）
        page = "https://www.ofo.org.tw/news"
        html = fixture("orgposts_ofo_news.html")
        posts = orgposts.recent(orgposts.parse_posts(html, page, orgposts.list_links(html, page)), TODAY)
        self.assertEqual(len(posts), 5)
        self.assertEqual(posts[0].title, "【防詐騙宣導】愛心捐款不受騙，謹慎查證保安心")
        self.assertEqual(posts[0].published_on, date(2026, 11, 10))
        self.assertEqual(posts[0].url, "https://www.ofo.org.tw/news/1892")
        self.assertEqual(posts[0].found_on, page)
        self.assertEqual([p.published_on for p in posts], sorted((p.published_on for p in posts), reverse=True))

    def test_english_dates_and_summary_without_date(self):
        # 華山基金會「最新消息」：英文日期、連結把標題和摘要包在一起
        page = "https://www.elder.org.tw/contents/news"
        posts = orgposts.recent(orgposts.parse_posts(fixture("orgposts_elder_news.html"), page), TODAY)
        first = posts[0]
        self.assertEqual(first.published_on, date(2026, 11, 16))
        self.assertTrue(first.title.startswith("【招標結果公告】"), first.title)
        self.assertTrue(first.summary.startswith("本會於 辦理"), first.summary)
        self.assertLessEqual(len(first.summary), orgposts.SUMMARY_LEN)
        self.assertNotIn("115", first.summary[:10])

    def test_read_more_links_take_heading(self):
        # 愛盲基金會首頁：連結文字是「詳細內容」，標題在旁邊的小標
        posts = orgposts.recent(orgposts.parse_posts(fixture("orgposts_tfb_home.html"), "https://www.tfb.org.tw/"), TODAY)
        titles = [p.title for p in posts]
        self.assertIn("視力退化後，一起優雅、自在過生活 家庭日活動", titles)
        self.assertNotIn("詳細內容", titles)

    def test_list_links_skip_article_more_buttons(self):
        html = fixture("orgposts_careus_home.html")
        links = orgposts.list_links(html, "https://www.c-are-us.org.tw/")
        self.assertEqual(links[0], "https://www.c-are-us.org.tw/info/news")
        self.assertFalse(any("/info/news/2026" in u for u in links), links)

    def test_list_wrapper_with_many_links_is_not_one_post(self):
        html = """<ul><li><a href="/news/1">第一則活動</a> 2026-11-01</li>
        <li><a href="/news/2">第二則活動</a> 2026-10-01</li></ul>
        <div>2026-11-20 <a href="/a">甲</a><a href="/b">乙消息標題</a></div>
        <p><a href="/files/report.pdf">年報下載 2026-11-02</a></p>"""
        posts = orgposts.parse_posts(html, "https://npo.example.org/")
        self.assertEqual(sorted(p.url for p in posts), ["https://npo.example.org/news/1", "https://npo.example.org/news/2"])

    def test_no_images_kept(self):
        html = """<div class="item"><a href="/news/9"><img src="/photo.jpg" alt="活動照片">園遊會圓滿落幕</a>
        <span>2026-11-01</span><p>感謝 300 位志工協助，募得 20 萬元。</p></div>"""
        post = orgposts.parse_posts(html, "https://npo.example.org/")[0]
        self.assertEqual(post.title, "園遊會圓滿落幕")
        self.assertEqual(post.summary, "感謝 300 位志工協助，募得 20 萬元。")
        self.assertNotIn("jpg", repr(post.as_dict()))


class RecentTests(unittest.TestCase):
    def post(self, d, url=None):
        return orgposts.Post(f"文章 {d}", url or f"https://npo.example.org/{d}", d)

    def test_older_than_12_months_dropped(self):
        posts = [self.post(date(2025, 11, 29)), self.post(date(2025, 11, 30)), self.post(date(2026, 11, 1))]
        self.assertEqual([p.published_on for p in orgposts.recent(posts, TODAY)], [date(2026, 11, 1), date(2025, 11, 30)])

    def test_future_dates_dropped_and_limit(self):
        posts = [self.post(date(2027, 1, 1))] + [self.post(date(2026, m, 1)) for m in range(1, 11)]
        got = orgposts.recent(posts, TODAY)
        self.assertEqual(len(got), orgposts.MAX_POSTS)
        self.assertEqual(got[0].published_on, date(2026, 10, 1))

    def test_same_url_once(self):
        posts = [self.post(date(2026, 11, 1), "https://npo.example.org/x"), self.post(date(2026, 10, 1), "https://npo.example.org/x")]
        self.assertEqual(len(orgposts.recent(posts, TODAY)), 1)


class CollectTests(unittest.TestCase):
    SITE = "https://npo.example.org/"
    HOME = """<html><body><nav><a href="/news">最新消息</a><a href="/contact">聯絡我們</a></nav>
    <footer><a href="https://www.facebook.com/npo">FB</a><a href="https://www.youtube.com/@npo">YT</a></footer></body></html>"""
    NEWS = """<html><body><ul>
    <li><a href="/news/2">年終成果發表會</a><span>2026-11-20</span></li>
    <li><a href="/news/1">去年的活動</a><span>2024-01-05</span></li></ul></body></html>"""
    CONTACT = '<a href="https://www.instagram.com/npo_tw/">IG</a>'
    YT = '<link rel="canonical" href="https://www.youtube.com/channel/UCkEzOhpBpum5UxKfVFLTJZA">'

    def pages(self, **extra):
        pages = {self.SITE: self.HOME, self.SITE + "news": self.NEWS, self.SITE + "contact": self.CONTACT,
                 "https://www.youtube.com/@npo": self.YT}
        pages.update(extra)
        return pages

    def test_collects_social_posts_and_channel(self):
        client = FakeClient(self.pages())
        r = orgposts.collect(client, self.SITE, TODAY)
        self.assertEqual(r.social, {"facebook": "https://www.facebook.com/npo", "youtube": "https://www.youtube.com/@npo",
                                    "instagram": "https://www.instagram.com/npo_tw/"})
        self.assertEqual(r.youtube_channel_id, "UCkEzOhpBpum5UxKfVFLTJZA")
        self.assertEqual([p.title for p in r.posts], ["年終成果發表會"])
        self.assertFalse(any("facebook.com" in u or "instagram.com" in u for u in client.requested), client.requested)

    def test_robots_disallow(self):
        client = FakeClient(self.pages(**{self.SITE + "robots.txt": "User-agent: *\nDisallow: /\n"}))
        self.assertIsNone(orgposts.collect(client, self.SITE, TODAY))

    def test_social_site_as_website_skipped(self):
        client = FakeClient({})
        self.assertIsNone(orgposts.collect(client, "https://www.facebook.com/npo", TODAY))
        self.assertEqual(client.requested, [])


if __name__ == "__main__":
    unittest.main()
