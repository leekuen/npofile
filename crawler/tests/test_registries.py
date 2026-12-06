"""LK-32：教育部財團法人名冊（cp950）與電子發票捐贈碼（UTF-8 BOM）的解析。

fixtures 是 2026-11-27 下載的真實檔前幾列；董事長、執行長、聯絡人欄換成假資料（測試資料也不留真名）。
"""

import json
import unittest
from datetime import date
from pathlib import Path

import httpx

from npofile_crawler import registries
from npofile_crawler.grants import OrgMatcher
from npofile_crawler.http import PoliteClient

FX = Path(__file__).parent / "fixtures"
MOE = FX / "moe_registry_sample.csv"
CODES = FX / "einvoice_codes_sample.csv"
PERSONAL = ("測試董事長", "測試執行長", "測試聯絡人", "02-0000-0000", "contact@example.test")


class MoeParseTests(unittest.TestCase):
    def setUp(self):
        raw = MOE.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        with self.assertRaises(UnicodeDecodeError):  # 真的是 Big5，不是 UTF-8
            raw.decode("utf-8")
        self.rows = list(registries.parse_moe(registries.decode_moe(raw)))

    def test_fields(self):
        self.assertEqual(len(self.rows), 5)
        first = self.rows[0]
        self.assertEqual(first["name"], "財團法人主計協進社")
        self.assertEqual(first["authority"], "教育部")
        self.assertEqual(first["permit_no"], "台(51)高3888號")
        self.assertEqual(first["founded_on"], date(1962, 5, 3))
        self.assertEqual(first["permitted_assets"], 600000)
        self.assertEqual(first["registered_assets"], 30000000)
        self.assertEqual(first["status"], "正常")
        self.assertIn("青少年", first["service_targets"])
        self.assertIn("獎助學金", first["business_category"])
        self.assertTrue(first["purpose"])
        self.assertTrue(first["main_business"])
        self.assertEqual(self.rows[3]["status"], "解散")
        self.assertEqual(self.rows[4]["permit_no"], "")

    def test_no_personal_names_or_contacts(self):
        blob = json.dumps(self.rows, ensure_ascii=False, default=str)
        for value in PERSONAL:
            self.assertNotIn(value, blob)
        keys = set(self.rows[0])
        self.assertFalse(keys & {"chair", "ceo", "contact", "phone", "email", "address"})

    def test_items_match_by_exact_unique_name(self):
        matcher = OrgMatcher([
            ("11111111", "財團法人主計協進社"),
            ("22222222", "財團法人國防管理學院校友文教基金會"),
            ("33333333", "財團法人國防管理學院校友文教基金會"),  # 同名兩個：不連
        ])
        items = list(registries.moe_items(self.rows, matcher, date(2026, 9, 23)))
        self.assertEqual(len(items), 5)  # 對不上的也回傳（統編留空），後端記下不顯示
        self.assertEqual([i.ubn for i in items[:3]], ["11111111", "", ""])
        self.assertTrue(all(i.kind == "registry" for i in items))
        self.assertEqual(items[0].data["data_date"], date(2026, 9, 23))
        self.assertEqual(items[0].external_id, registries.registry_id("教育部", "財團法人主計協進社"))
        # 台／臺、全形括號不同仍是同一個編號
        self.assertEqual(registries.registry_id("教育部", "財團法人臺灣（測試）基金會"),
                         registries.registry_id("教育部", "財團法人台灣(測試)基金會"))
        self.assertLessEqual(len(items[0].external_id), 50)


class EinvoiceParseTests(unittest.TestCase):
    def test_utf8_bom_and_fields(self):
        raw = CODES.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        items = list(registries.parse_einvoice(raw.decode("utf-8-sig")))
        self.assertEqual(len(items), 4)
        first = items[0]
        self.assertEqual((first.kind, first.ubn, first.external_id), ("einvoice", "92000392", "2718"))
        self.assertEqual(first.data, {"code": "2718", "name": "社團法人台北市喜願協會", "short_name": "喜願協會",
                                      "county": "臺北市"})
        # 統編開頭的 0 保留；簡稱只有空白的存成空字串
        self.assertEqual(items[2].ubn, "01051934")
        self.assertEqual(items[2].data["short_name"], "")

    def test_bom_left_in_text_still_finds_header(self):
        text = CODES.read_bytes().decode("utf-8")  # 沒拿掉 BOM
        self.assertEqual(len(list(registries.parse_einvoice(text))), 4)


class FetchTests(unittest.TestCase):
    def _client(self, dataset, csv_bytes, modified="2026-09-23 15:12:45"):
        def handler(request: httpx.Request) -> httpx.Response:
            if "/api/v2/rest/dataset/" in str(request.url):
                return httpx.Response(200, json={"result": {"modifiedDate": modified, "distribution": [
                    {"resourceFormat": "CSV", "resourceDownloadUrl": "https://example.test/file.csv"}]}})
            return httpx.Response(200, content=csv_bytes)

        client = PoliteClient(min_interval=0)
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        return client

    def test_fetch_moe_uses_dataset_date(self):
        client = self._client(registries.MOE_DATASET, MOE.read_bytes())
        items = list(registries.fetch_moe(client, orgs=[("11111111", "財團法人主計協進社")]))
        self.assertEqual(len(items), 5)
        self.assertEqual(items[0].ubn, "11111111")
        self.assertEqual(items[0].data["data_date"], date(2026, 9, 23))
        self.assertEqual(len(list(registries.fetch_moe(client, limit=2))), 2)

    def test_fetch_einvoice(self):
        client = self._client(registries.EINVOICE_DATASET, CODES.read_bytes())
        self.assertEqual([i.external_id for i in registries.fetch_einvoice(client)], ["2718", "1151", "17520", "9199"])


TEMPLES = FX / "moi_temples_sample.xml"
FOUNDATIONS = FX / "moi_religious_foundations_sample.xml"
GROUPS = FX / "moi_national_groups_sample.csv"
MOI_PERSONAL = ("測試負責人", "測試理事長", "02-0000-0000", "測試區測試路")


class MoiParseTests(unittest.TestCase):
    """LK-191：內政部寺廟、宗教基金會、全國性人民團體。fixtures 照 2026-12-05 下載的檔的格式造的，負責人、電話、地址換成假資料。"""

    def test_temples(self):
        rows = list(registries.parse_temples(TEMPLES.read_bytes()))
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[1], {"authority": "內政部全國宗教資訊系統登錄", "name": "福德祠", "temple_no": "1746805",
                                   "religion": "道教", "registration": "正式登記", "ubn": "80893869", "county": "臺南市"})
        self.assertEqual(rows[0]["ubn"], "")
        self.assertEqual(rows[4]["ubn"], "07886034")  # 名冊上少了開頭的 0

    def test_religious_foundations(self):
        rows = list(registries.parse_religious_foundations(FOUNDATIONS.read_bytes()))
        self.assertEqual(rows[0], {"authority": "內政部", "name": "財團法人中華基督福音基金會"})
        self.assertEqual(len(rows), 3)

    def test_national_groups(self):
        rows = list(registries.parse_national_groups(GROUPS.read_bytes().decode("utf-8-sig")))
        self.assertEqual([r["name"] for r in rows][:2], ["中華民國氣象學會", "中國統計學社"])  # 中文欄名那列不是資料
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["founded_on"], date(1924, 10, 10))  # 民國 13 年
        self.assertEqual(rows[3]["founded_on"], date(2015, 4, 12))  # 7 碼
        self.assertIsNone(rows[4]["founded_on"])  # 13 月：不是日期
        self.assertEqual(set(rows[0]), {"authority", "name", "founded_on"})

    def test_roc_date(self):
        self.assertEqual(registries.roc_date("820319"), date(1993, 3, 19))
        for bad in ("", "1040", "abc1234", "10404310"):
            self.assertIsNone(registries.roc_date(bad))

    def test_no_personal_data(self):
        rows = [*registries.parse_temples(TEMPLES.read_bytes()),
                *registries.parse_religious_foundations(FOUNDATIONS.read_bytes()),
                *registries.parse_national_groups(GROUPS.read_bytes().decode("utf-8-sig"))]
        items = list(registries.moi_items(rows, OrgMatcher([]), 1, None))
        blob = json.dumps([i.data for i in items], ensure_ascii=False, default=str)
        for value in MOI_PERSONAL:
            self.assertNotIn(value, blob)
        # 行政區（縣市）LK-240 起留著給政治人物受贈方核對縣市；它是縣市名，不是地址
        self.assertEqual({i.data.get("county") for i in items if i.external_id.startswith("temple-")} - {""},
                         {r["county"] for r in rows if r.get("temple_no")} - {""})


class MoiMatchTests(unittest.TestCase):
    def setUp(self):
        self.rows = list(registries.parse_temples(TEMPLES.read_bytes()))

    def items(self, orgs, cities=None):
        return {i.external_id: i for i in registries.moi_items(self.rows, OrgMatcher(orgs), 8203, date(2026, 1, 23), cities)}

    def test_ubn_rows_only_match_by_ubn(self):
        items = self.items([("80893869", "某某宮"), ("11111111", "龍山寺")])
        self.assertEqual(items["temple-1746805"].ubn, "80893869")  # 名稱不同也認統編
        self.assertEqual(items["temple-1746805"].data["matched_via"], "ubn")
        # 名冊上有統編、但統編不在組織名冊：不退回去比名稱（站上同名的龍山寺不連）
        self.assertEqual(items["temple-1746809"].ubn, "")
        self.assertEqual(items["temple-1746809"].data["registry_ubn"], "11223344")

    def test_name_must_be_unique_in_whole_file(self):
        orgs = [("22222222", "紫雲觀"), ("33333333", "福德祠"), ("44444444", "竹圍仔福德祠")]
        items = self.items(orgs)
        self.assertEqual(items["temple-1746806"].ubn, "22222222")
        self.assertEqual(items["temple-1746804"].ubn, "44444444")
        # 名冊上有兩間福德祠（一間有統編）：沒統編的那間不連，即使站上只有一個福德祠
        self.assertEqual(items["temple-1746807"].ubn, "")

    def test_name_match_needs_same_county(self):
        orgs = [("22222222", "紫雲觀"), ("55555555", "清水宮")]
        items = self.items(orgs, {"22222222": "台中市", "55555555": "臺北市"})
        self.assertEqual(items["temple-1746806"].ubn, "22222222")  # 台／臺 視為相同
        self.assertEqual(items["temple-1746810"].ubn, "")  # 名冊在新北市、組織在臺北市

    def test_items_fields(self):
        item = self.items([("80893869", "福德祠")])["temple-1746805"]
        self.assertEqual(item.kind, "registry")
        self.assertEqual(item.source_url, "https://data.gov.tw/dataset/8203")
        self.assertEqual(item.data["data_date"], date(2026, 1, 23))
        self.assertEqual((item.data["religion"], item.data["registration"]), ("道教", "正式登記"))
        self.assertNotIn("temple_no", item.data)

    def test_groups_use_name_id(self):
        rows = list(registries.parse_national_groups(GROUPS.read_bytes().decode("utf-8-sig")))
        items = list(registries.moi_items(rows, OrgMatcher([("01005117", "中華民國氣象學會")]), 13603, None))
        self.assertEqual(items[0].ubn, "01005117")
        self.assertEqual(items[0].external_id, registries.registry_id("內政部", "中華民國氣象學會"))
        self.assertEqual(len({i.external_id for i in items}), 5)


class MoiFetchTests(unittest.TestCase):
    def _xml_client(self, payload, fmt="XML"):
        def handler(request: httpx.Request) -> httpx.Response:
            if "/api/v2/rest/dataset/" in str(request.url):
                return httpx.Response(200, json={"result": {"modifiedDate": "2026-01-23 10:12:01", "distribution": [
                    {"resourceFormat": fmt, "resourceDownloadUrl": "https://example.test/file"}]}})
            return httpx.Response(200, content=payload)

        client = PoliteClient(min_interval=0)
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        return client

    def test_fetch_temples(self):
        client = self._xml_client(TEMPLES.read_bytes())
        items = list(registries.fetch_temples(client, orgs_city=[("22222222", "紫雲觀", "臺中市")]))
        self.assertEqual(len(items), 7)
        self.assertEqual([i.ubn for i in items if i.ubn], ["22222222"])
        self.assertEqual(items[0].data["data_date"], date(2026, 1, 23))
        self.assertEqual(len(list(registries.fetch_temples(client, limit=2))), 2)

    def test_fetch_foundations_and_groups(self):
        client = self._xml_client(FOUNDATIONS.read_bytes())
        items = list(registries.fetch_religious_foundations(client, orgs=[("00966431", "財團法人地藏悲願基金會")]))
        self.assertEqual([i.ubn for i in items], ["", "", "00966431"])
        client = self._xml_client(GROUPS.read_bytes(), fmt="CSV")
        self.assertEqual(len(list(registries.fetch_national_groups(client))), 5)


if __name__ == "__main__":
    unittest.main()


class NationalGroupLoosePrefixTests(unittest.TestCase):
    """LK-240：全國性人民團體名冊多半沒寫「社團法人」，加上法人字樣後全站唯一也算對到。"""

    def rows(self):
        return list(registries.parse_national_groups(GROUPS.read_bytes().decode("utf-8-sig")))

    def test_bare_registry_name_matches_prefixed_org(self):
        orgs = [("01005117", "社團法人中華民國氣象學會"), ("22222222", "中國統計學社")]
        items = {i.data["name"]: i for i in registries.moi_items(self.rows(), OrgMatcher(orgs, loose_prefix=True), 13603, None)}
        self.assertEqual(items["中華民國氣象學會"].ubn, "01005117")
        self.assertEqual(items["中國統計學社"].ubn, "22222222")  # 完全相同的照舊

    def test_prefix_match_must_be_unique(self):
        orgs = [("01005117", "社團法人中華民國氣象學會"), ("33333333", "財團法人中華民國氣象學會")]
        items = {i.data["name"]: i for i in registries.moi_items(self.rows(), OrgMatcher(orgs, loose_prefix=True), 13603, None)}
        self.assertEqual(items["中華民國氣象學會"].ubn, "")  # 社團法人、財團法人都有：分不出是哪個

    def test_fetch_national_groups_uses_loose_prefix(self):
        def handler(request):
            if "api/v2" in str(request.url):
                return httpx.Response(200, json={"result": {"modifiedDate": "2025-12-16 10:00:00", "distribution": [
                    {"resourceFormat": "CSV", "resourceDownloadUrl": "https://example.gov.tw/groups.csv"}]}})
            return httpx.Response(200, content=GROUPS.read_bytes())
        client = PoliteClient(min_interval=0)
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        items = list(registries.fetch_national_groups(client, orgs=[("01005117", "社團法人中華民國氣象學會")]))
        self.assertEqual([i.ubn for i in items if i.ubn], ["01005117"])
