"""LK-240：地方政府人民團體與社區發展協會名冊。fixtures 照 2026-12-06 下載的檔的格式造的，電話、地址、理事長、電子郵件換成假資料。"""

from __future__ import annotations

import json
import unittest
from datetime import date
from pathlib import Path

import httpx

from npofile_crawler import local_groups as lg
from npofile_crawler.http import PoliteClient

FX = Path(__file__).parent / "fixtures"
TAICHUNG = lg.Spec(159899, "臺中市", "臺中市政府社會局", ("單位名稱",), type_col=("單位類型",))
TAIPEI = lg.Spec(121302, "臺北市", "臺北市政府社會局", ("機構名稱",), lg.COMMUNITY, founded_col=("成立日期",),
                 permit_col=("立案字號",))
KAOHSIUNG = lg.Spec(128182, "高雄市", "高雄市政府社會局", ("org_name",), "宗親會")
NANTOU = lg.Spec(94910, "南投縣", "南投縣政府", ("團體名稱",), lg.COMMUNITY, founded_col=("成立日期",),
                 status_col=("運作情形",))
PERSONAL = ("測試理事長", "00000", "測試路", "test@example.com", "0900-")


def rows(spec: lg.Spec, name: str) -> list[dict]:
    return list(lg.parse(spec, lg.decode((FX / name).read_bytes())))


def all_rows() -> list[dict]:
    return [*rows(TAICHUNG, "groups_taichung_groups.csv"), *rows(TAIPEI, "groups_taipei_community.csv"),
            *rows(KAOHSIUNG, "groups_kaohsiung_clan.csv"), *rows(NANTOU, "groups_nantou_community.csv")]


class ParseTests(unittest.TestCase):
    def test_taichung(self):
        r = rows(TAICHUNG, "groups_taichung_groups.csv")
        self.assertEqual(len(r), 5)  # 名稱空白的列不收
        self.assertEqual(r[0], {"authority": "臺中市政府社會局", "county": "臺中市", "name": "臺中市濟陽柯蔡宗親會",
                                "group_type": "宗親會", "founded_on": None, "permit_no": "", "status": "",
                                "dataset": 159899})

    def test_taipei_community_has_permit_and_roc_date(self):
        r = rows(TAIPEI, "groups_taipei_community.csv")
        self.assertEqual((r[0]["group_type"], r[0]["permit_no"], r[0]["founded_on"]),
                         ("社區發展協會", "北市社七字第00001號", date(1996, 10, 4)))
        self.assertIsNone(r[1]["founded_on"])

    def test_nantou_big5_western_date_and_status(self):
        r = rows(NANTOU, "groups_nantou_community.csv")
        self.assertEqual((r[0]["name"], r[0]["founded_on"], r[0]["status"]),
                         ("南投縣中寮鄉和興社區發展協會", date(1993, 3, 12), "逾期改選"))

    def test_new_taipei_composed_name(self):
        spec = next(x for x in lg.SPECS if x.dataset == 124618)
        text = ("seqno,county,countycode,area,area code,title,person_in_charge,sex,tel_localcallservice,address\n"
                "1,新北市,65000,板橋區,65000010,仁愛,測試理事長,女,(02)00000000,測試路1號\n"
                "2,新北市,65000,板橋區,65000010,,測試理事長,女,(02)00000001,測試路2號\n")
        r = list(lg.parse(spec, text))
        self.assertEqual([x["name"] for x in r], ["新北市板橋區仁愛社區發展協會"])  # 名稱空白的不收
        self.assertNotIn("測試理事長", json.dumps(r, ensure_ascii=False, default=str))

    def test_founded(self):
        self.assertEqual(lg.founded("370314"), date(1948, 3, 14))
        self.assertEqual(lg.founded("90.10.20"), date(2001, 10, 20))
        for bad in ("", "abc", "19931332"):
            self.assertIsNone(lg.founded(bad))

    def test_no_personal_data(self):
        blob = json.dumps(all_rows(), ensure_ascii=False, default=str)
        for value in PERSONAL:
            self.assertNotIn(value, blob)


class MatchTests(unittest.TestCase):
    def items(self, orgs_city):
        return {i.data["name"]: i for i in lg.items(all_rows(), orgs_city, {159899: date(2026, 10, 27)})}

    def test_exact_name_same_county(self):
        items = self.items([("11111111", "臺中市濟陽柯蔡宗親會", "台中市")])
        item = items["臺中市濟陽柯蔡宗親會"]
        self.assertEqual((item.ubn, item.kind, item.data["matched_via"]), ("11111111", "registry", "name"))
        self.assertEqual(item.source_url, "https://data.gov.tw/dataset/159899")
        self.assertEqual(item.data["data_date"], date(2026, 10, 27))
        self.assertNotIn("dataset", item.data)

    def test_other_county_not_linked(self):
        items = self.items([("11111111", "臺中市濟陽柯蔡宗親會", "臺北市")])
        self.assertEqual(items["臺中市濟陽柯蔡宗親會"].ubn, "")

    def test_bare_name_matches_prefixed_org_only_if_unique(self):
        items = self.items([("22222222", "社團法人臺中市關懷協會", "臺中市")])
        self.assertEqual(items["臺中市關懷協會"].ubn, "22222222")
        items = self.items([("22222222", "社團法人臺中市關懷協會", "臺中市"), ("33333333", "財團法人臺中市關懷協會", "臺中市")])
        self.assertEqual(items["臺中市關懷協會"].ubn, "")

    def test_registry_name_with_prefix_needs_same_prefix(self):
        items = self.items([("44444444", "財團法人高雄市黃氏宗親會", "高雄市")])
        self.assertEqual(items["社團法人高雄市黃氏宗親會"].ubn, "")

    def test_duplicate_rows_in_one_list_not_linked_and_stored_once(self):
        all_items = list(lg.items(all_rows(), [("55555555", "臺中市婦女會", "臺中市")], {}))
        women = [i for i in all_items if i.data["name"] == "臺中市婦女會"]
        self.assertEqual(len(women), 1)
        self.assertEqual(women[0].ubn, "")

    def test_same_group_in_two_lists_of_same_county(self):
        extra = dict(rows(TAICHUNG, "groups_taichung_groups.csv")[0], dataset=91949, group_type=lg.COMMUNITY)
        r = [*all_rows(), extra]
        items = [i for i in lg.items(r, [("11111111", "臺中市濟陽柯蔡宗親會", "臺中市")], {})
                 if i.data["name"] == "臺中市濟陽柯蔡宗親會"]
        self.assertEqual([i.ubn for i in items], ["11111111"])  # 兩份名冊各一列：同一個團體，只收一次


class FetchTests(unittest.TestCase):
    def test_fetch_reads_every_spec(self):
        files = {159899: "groups_taichung_groups.csv", 121302: "groups_taipei_community.csv"}
        specs = (TAICHUNG, TAIPEI)

        def handler(request):
            url = str(request.url)
            if "api/v2" in url:
                ds = int(url.rsplit("/", 1)[1])
                return httpx.Response(200, json={"result": {"modifiedDate": "2026-10-27 08:00:00", "distribution": [
                    {"resourceFormat": "CSV", "resourceDownloadUrl": f"https://example.gov.tw/{ds}.csv"}]}})
            ds = int(url.rsplit("/", 1)[1].split(".")[0])
            return httpx.Response(200, content=(FX / files[ds]).read_bytes())

        client = PoliteClient(min_interval=0, public_only=False)
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        original = lg.SPECS
        lg.SPECS = specs
        try:
            items = list(lg.fetch(client, orgs_city=[("66666666", "臺北市大安區錦華社區發展協會", "臺北市")]))
        finally:
            lg.SPECS = original
        self.assertEqual(len(items), 5 - 1 + 2)  # 臺中 5 列裡婦女會重複只收一次
        linked = [i for i in items if i.ubn]
        self.assertEqual([i.data["name"] for i in linked], ["臺北市大安區錦華社區發展協會"])
        self.assertEqual(linked[0].data["data_date"], date(2026, 10, 27))

    def test_one_broken_list_is_skipped(self):
        def handler(request):
            url = str(request.url)
            if url.endswith("/121302"):
                return httpx.Response(400)
            if "api/v2" in url:
                return httpx.Response(200, json={"result": {"modifiedDate": "2026-10-27 08:00:00", "distribution": [
                    {"resourceFormat": "CSV", "resourceDownloadUrl": "https://example.gov.tw/159899.csv"}]}})
            return httpx.Response(200, content=(FX / "groups_taichung_groups.csv").read_bytes())

        client = PoliteClient(min_interval=0, retries=0, public_only=False)
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        original, lg.SPECS = lg.SPECS, (TAICHUNG, TAIPEI)
        skipped: list[str] = []
        try:
            items = list(lg.fetch(client, skipped=skipped))
            self.assertEqual(len(items), 4)
            self.assertEqual(skipped, ["臺北市 121302（HTTPStatusError）"])
            lg.SPECS = (TAIPEI,)
            with self.assertRaises(RuntimeError):
                list(lg.fetch(client))
        finally:
            lg.SPECS = original

    def test_specs_cover_announced_counties(self):
        counties = {s.county for s in lg.SPECS}
        self.assertEqual(counties, {"臺中市", "高雄市", "臺北市", "新北市", "南投縣", "屏東縣"})
        self.assertEqual(len({s.dataset for s in lg.SPECS}), len(lg.SPECS))
