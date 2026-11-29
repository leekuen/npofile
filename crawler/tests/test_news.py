import unittest
from datetime import datetime, timezone
from unittest import mock

from npofile_crawler import news

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>測試</title>
<item><title>臺灣世界展望會發起冬季募集</title><link>https://example.com/a1</link>
<pubDate>Sat, 28 Nov 2026 17:01:56 +0800</pubDate><description><![CDATA[（記者台北28日電）<b>內文</b>前言]]></description></item>
<item><title><![CDATA[志工到偏鄉]]></title><link>https://example.com/a2</link>
<pubDate>不是日期</pubDate><description><![CDATA[財團法人看見齊柏林基金會今天表示…]]></description></item>
<item><title>沒有連結</title></item>
<item><title>壞連結</title><link>javascript:alert(1)</link></item>
</channel></rss>""".encode()


def index(targets, others=()):
    return news.build_index(targets, [n for _, n in targets] + list(others))


class ParseFeedTest(unittest.TestCase):
    def test_parses_title_link_date_and_keeps_summary_for_matching(self):
        entries = news.parse_feed(RSS, news.CNA)
        self.assertEqual([e.url for e in entries], ["https://example.com/a1", "https://example.com/a2"])
        first = entries[0]
        self.assertEqual(first.title, "臺灣世界展望會發起冬季募集")
        self.assertEqual(first.media, "中央通訊社")
        self.assertEqual(first.published, datetime(2026, 11, 28, 9, 1, 56, tzinfo=timezone.utc))
        self.assertEqual(first.summary, "（記者台北28日電） 內文 前言")
        self.assertIsNone(entries[1].published)

    def test_broken_or_entity_feed_is_empty(self):
        self.assertEqual(news.parse_feed(b"<rss><channel><item>", news.LTN), [])
        bomb = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel><item><title>&a;</title></item></channel></rss>'
        self.assertEqual(news.parse_feed(bomb, news.LTN), [])

    def test_fetch_entries_dedupes_links_and_reports_failed_feeds(self):
        client = mock.Mock()
        ok = mock.Mock(content=RSS)
        client.get.side_effect = [ok, RuntimeError("boom"), ok]
        feeds = [news.Feed(news.CNA, "https://a"), news.Feed(news.LTN, "https://b"), news.Feed(news.LTN, "https://c")]
        entries, failed = news.fetch_entries(client, feeds)
        self.assertEqual(len(entries), 2)
        self.assertEqual(failed, ["https://b"])
        self.assertEqual(entries[0].media, news.CNA)


class NameIndexTest(unittest.TestCase):
    def test_search_key_drops_legal_prefix_and_notes(self):
        self.assertEqual(news.search_key("財團法人臺灣世界展望會"), "台灣世界展望會")
        self.assertEqual(news.search_key("財團法人宜蘭縣私立力麗樂活老人長期照顧中心（養護型）"), "宜蘭縣私立力麗樂活老人長期照顧中心")
        self.assertEqual(news.search_key("財團法人看見・齊柏林基金會"), "看見齊柏林基金會")

    def test_short_generic_and_same_name_orgs_are_not_searched(self):
        idx = index(
            [("1", "財團法人和美基金會"), ("2", "財團法人中華社會福利基金會"), ("3", "社團法人台灣動物保護協進會"),
             ("4", "財團法人臺灣世界展望會")],
            others=["台灣動物保護協進會"],
        )
        self.assertEqual(idx.skipped, {"1": news.TOO_SHORT, "2": news.TOO_GENERIC, "3": news.SAME_NAME})
        self.assertEqual(idx.keys, {"台灣世界展望會": "4"})

    def test_match_title_or_summary_ignoring_tai_and_dots(self):
        idx = index([("4", "財團法人臺灣世界展望會"), ("5", "財團法人看見・齊柏林基金會")])
        entries = news.parse_feed(RSS, news.CNA)
        got = [(ubn, key, e.url) for ubn, key, e in news.matches(entries, idx)]
        self.assertEqual(got, [("4", "台灣世界展望會", "https://example.com/a1"),
                               ("5", "看見齊柏林基金會", "https://example.com/a2")])

    def test_longer_name_of_another_org_wins(self):
        idx = index([("6", "台灣基督長老教會"), ("7", "社團法人台灣世界展望會之友協會"), ("4", "財團法人臺灣世界展望會")],
                    others=["台灣基督長老教會原美教會"])
        self.assertEqual(idx.match("台灣基督長老教會原美教會辦活動"), {})
        self.assertEqual(idx.match("台灣基督長老教會總會今天"), {"6": "台灣基督長老教會"})
        self.assertEqual(idx.match("台灣世界展望會之友協會捐物資"), {"7": "台灣世界展望會之友協會"})
        self.assertEqual(idx.match("台灣世界展望會與台灣世界展望會之友協會"),
                         {"4": "台灣世界展望會", "7": "台灣世界展望會之友協會"})


if __name__ == "__main__":
    unittest.main()
