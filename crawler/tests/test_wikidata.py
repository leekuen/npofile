"""LK-238：Wikidata SPARQL 結果解析。

fixture 是 2026-12-06 從 query.wikidata.org 公開 SPARQL 抓的真實結果節錄（慈濟 Q717899、台灣世界展望會 Q10915300、
一個帶 12 個統編的項目 Q15906317 與跟它共用統編的 Q65059983），另外手加一筆統編格式錯的 Q1。
"""

import json
import unittest
from pathlib import Path

import httpx

from npofile_crawler import wikidata
from npofile_crawler.http import PoliteClient

FX = json.loads((Path(__file__).parent / "fixtures" / "wikidata_sample.json").read_text(encoding="utf-8"))


class ParseTests(unittest.TestCase):
    def test_gui_numbers(self):
        pairs = wikidata.parse_gui_numbers(FX["gui"])
        self.assertIn(("Q717899", "94800552"), pairs)
        self.assertIn(("Q65059983", "53558413"), pairs)
        # 統編格式錯的那筆跳過
        self.assertNotIn("Q1", {q for q, _ in pairs})
        self.assertEqual(len(pairs), 14)

    def test_npo_names(self):
        items = {q: (names, has_gui) for q, names, has_gui in wikidata.parse_npo_names(FX["npo"])}
        names, has_gui = items["Q717899"]
        self.assertIn("財團法人中華民國佛教慈濟慈善事業基金會", names)
        self.assertTrue(has_gui)
        self.assertEqual(items["Q10915300"], (["台灣世界展望會", "台灣世界展望會"], False))

    def test_qid_from_uri(self):
        self.assertEqual(wikidata.qid_from_uri("http://www.wikidata.org/entity/Q717899"), "Q717899")
        self.assertEqual(wikidata.qid_from_uri("http://www.wikidata.org/entity/P7729"), "")
        self.assertEqual(wikidata.qid_from_uri("http://www.wikidata.org/entity/Q0"), "")


class FetchTests(unittest.TestCase):
    def test_query_sends_contact_user_agent(self):
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["ua"] = request.headers["user-agent"]
            seen["query"] = request.url.params["query"]
            return httpx.Response(200, json=FX["gui"])

        client = PoliteClient(min_interval=0, retries=0)
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        pairs = wikidata.fetch_gui_numbers(client)
        self.assertEqual(len(pairs), 14)
        # Wikimedia 機器人規則：User-Agent 要帶聯絡網址，否則 403
        self.assertIn("https://npofile.leekuen.com/about", seen["ua"])
        self.assertEqual(seen["query"], wikidata.GUI_QUERY)

    def test_http_error_raises(self):
        client = PoliteClient(min_interval=0, retries=0)
        client._client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403)))
        with self.assertRaises(httpx.HTTPError):
            wikidata.fetch_gui_numbers(client)


if __name__ == "__main__":
    unittest.main()
