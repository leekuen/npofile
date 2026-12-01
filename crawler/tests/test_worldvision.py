"""LK-118：台灣世界展望會公開徵信。回應格式照 2026-12-01 實測（data＝[{donor_name, total_amount}]、meta.last_page）縮小；
名字都是虛構的。重點：個人與對不到名冊的列不出現在送出的資料裡、每秒最多 1 次請求、對方出錯或變慢就停。"""

import json
import time
import unittest
from datetime import date
from unittest import mock

import httpx

from npofile_crawler import worldvision as wv
from npofile_crawler.http import PoliteClient
from npofile_crawler.items import _json_default

ORGS = [(wv.ORG_UBN, "財團法人台灣世界展望會"), ("11111111", "財團法人範例兒童福利基金會"), ("22222222", "社團法人範例關懷協會")]
PAGE1 = [("王小明", "700"), ("範例科技股份有限公司", "50000"), ("林志行", "300"), ("藍天冷凍冷氣行", "700")]
PAGE2 = [("範例兒童福利基金會", "10000"), ("陳美麗", "1000"), ("不存在的國際股份有限公司", "2000"), ("王○明", "500"),
         ("便利商店門市捐款", "8000"), ("無名商行", "600")]
PERSONAL = ("王小明", "林志行", "陳美麗", "王○明", "不存在的國際股份有限公司", "無名商行", "便利商店門市捐款")


def body(rows, last=2, page=1):
    return {"data": [{"donor_name": n, "total_amount": a} for n, a in rows],
            "meta": {"current_page": page, "last_page": last, "per_page": wv.PER_PAGE, "total": 999}, "links": []}


class FakeClient:
    min_interval = 0.0
    retries = 2

    def __init__(self, responses):
        self.responses = responses  # url 片段 → body（dict）或狀態碼（int）
        self.urls = []

    def get(self, url, **kw):
        self.urls.append(url)
        for frag, value in self.responses.items():
            if frag in url:
                req = httpx.Request("GET", url)
                if isinstance(value, int):
                    raise httpx.HTTPStatusError("x", request=req, response=httpx.Response(value, request=req))
                return httpx.Response(200, json=value, request=req)
        raise AssertionError(url)


def registry(keys):
    known = {"範例科技股份有限公司": {"33333333"}, "藍天冷凍冷氣行": {"44444444", "55555555"}}
    return {k: v for k, v in known.items() if k in keys}


RESPONSES = {"[year]=2026&filter[month]=11&": 422, "[month]=10&limit=100&page=1": body(PAGE1),
             "[month]=10&limit=100&page=2": body(PAGE2, page=2)}


class LegalLookingTests(unittest.TestCase):
    def test_words_and_suffixes(self):
        for name in ("範例科技股份有限公司", "藍天冷凍冷氣行", "範例兒童福利基金會", "慈雲山寺", "範例商店", "範例銀行"):
            self.assertTrue(wv.legal_looking(name), name)
        for name in ("王小明", "林志行", "陳宮", "王○明", "", "Mary Wang"):
            self.assertFalse(wv.legal_looking(name), name)

    def test_month_end_and_months_back(self):
        self.assertEqual(wv.month_end(2026, 2), date(2026, 2, 28))
        self.assertEqual(wv.month_end(2026, 12), date(2026, 12, 31))
        self.assertEqual(list(wv.months_back(date(2026, 1, 5), 2)), [(2025, 12), (2025, 11)])


class FetchTests(unittest.TestCase):
    def run_fetch(self, client, **kw):
        stats = wv.new_stats()
        listed = [0]
        items = list(wv.fetch(client, orgs=ORGS, today=date(2026, 12, 1), registry=registry, stats=stats, listed=listed, **kw))
        return items, stats, listed

    def test_keeps_only_legal_names_matched_to_orgs_or_registry(self):
        client = FakeClient(dict(RESPONSES))
        items, stats, listed = self.run_fetch(client)
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual((item.ubn, item.external_id, item.kind), (wv.ORG_UBN, "2026-10", "monthly_donations"))
        self.assertEqual(item.data["donated_on"], date(2026, 10, 31))
        self.assertTrue(item.data["complete"])
        rows = {r["name"]: r for r in item.data["rows"]}
        self.assertEqual(sorted(rows), ["範例兒童福利基金會", "範例科技股份有限公司", "藍天冷凍冷氣行"])
        self.assertEqual((rows["範例科技股份有限公司"]["ubn"], rows["範例科技股份有限公司"]["kind"]), ("33333333", "company"))
        self.assertEqual(rows["藍天冷凍冷氣行"]["ubn"], "")  # 名冊裡有兩家同名商號：確定是商號，但不認統編
        self.assertEqual((rows["範例兒童福利基金會"]["ubn"], rows["範例兒童福利基金會"]["matched"]), ("11111111", "org"))
        # 個人、遮名、通路、對不到名冊的：送出的資料裡連一個字都沒有
        dumped = json.dumps(item.data, ensure_ascii=False, default=_json_default)
        for name in PERSONAL:
            self.assertNotIn(name, dumped)
        self.assertEqual(stats, {"month": "2026-10", "pages_total": 2, "pages_read": 2, "total_rows": 10,
                                 "legal_looking": 5, "kept": 3, "dropped": 7})
        self.assertEqual(listed, [1])
        self.assertEqual((client.min_interval, client.retries), (1.0, 0))  # 每秒最多 1 次、出錯不重試

    def test_sample_pages_marked_partial(self):
        items, stats, _ = self.run_fetch(FakeClient(dict(RESPONSES)), limit=1)
        self.assertEqual(items[0].external_id, "2026-10-partial")
        self.assertFalse(items[0].data["complete"])
        self.assertEqual((stats["pages_read"], stats["pages_total"]), (1, 2))

    def test_latest_month_already_stored_makes_no_request(self):
        client = FakeClient({})
        items, _, listed = self.run_fetch(client, have={"2026-11"})
        self.assertEqual((items, client.urls, listed), ([], [], [1]))
        client = FakeClient({"[month]=11&": 422})
        items, _, _ = self.run_fetch(client, have={"2026-10"})
        self.assertEqual((items, len(client.urls)), ([], 1))

    def test_error_stops_without_partial_month(self):
        responses = dict(RESPONSES)
        responses["[month]=10&limit=100&page=2"] = 503
        with self.assertRaises(wv.SourceStopped) as ctx:
            self.run_fetch(FakeClient(responses))
        self.assertIn("第 2 頁對方回 503", str(ctx.exception))
        for name in PERSONAL:  # 錯誤訊息只有頁碼與狀態碼
            self.assertNotIn(name, str(ctx.exception))

    def test_slow_response_stops(self):
        ticks = iter([0.0, 1.0, 1.5, 2.0, 40.0])  # 11 月未公布；10 月第 1 頁 0.5 秒、第 2 頁 38 秒
        with mock.patch.object(wv.time, "monotonic", lambda: next(ticks)):
            with self.assertRaises(wv.SourceStopped) as ctx:
                self.run_fetch(FakeClient(dict(RESPONSES)))
        self.assertIn("變慢", str(ctx.exception))

    def test_unpublished_months_all_skipped(self):
        client = FakeClient({"api/public-donations": 422})
        items, _, listed = self.run_fetch(client)
        self.assertEqual((items, len(client.urls), listed), ([], wv.LOOKBACK_MONTHS, [0]))


class RateTests(unittest.TestCase):
    def test_real_client_waits_at_least_one_second_between_requests(self):
        """後端給的 client 就算設得比較快（0 秒），這個來源也拉回每秒最多 1 次。"""
        stamps = []

        def handler(request):
            stamps.append(time.monotonic())
            if request.url.params.get("filter[month]") == "11":
                return httpx.Response(422, json={"message": "search range has been exceeded"})
            page = int(request.url.params["page"])
            return httpx.Response(200, json=body(PAGE1 if page == 1 else PAGE2, last=2, page=page))

        client = PoliteClient(min_interval=0.0)
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        items = list(wv.fetch(client, orgs=ORGS, today=date(2026, 12, 1), registry=registry))
        self.assertEqual(len(items), 1)
        self.assertEqual(len(stamps), 3)
        gaps = [b - a for a, b in zip(stamps, stamps[1:])]
        self.assertTrue(all(g >= 0.99 for g in gaps), gaps)


if __name__ == "__main__":
    unittest.main()
