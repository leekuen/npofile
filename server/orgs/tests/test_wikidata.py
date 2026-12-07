"""LK-238：統編 → Wikidata 對照。三條已確認的條件：統編相同自動加、名稱相同只列候選、重複對照不加；
Wikidata 查不到時既有對照不動；API 帶出 wikidata_qid。"""

import csv
import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

import httpx
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from npofile_crawler import wikidata as wd
from rest_framework.test import APIClient

from orgs import wikidata
from orgs.models import Organization

FX = json.loads(
    (Path(wd.__file__).resolve().parents[1] / "tests" / "fixtures" / "wikidata_sample.json").read_text(encoding="utf-8")
)
AUTO = wd.parse_gui_numbers(FX["gui"])
ITEMS = wd.parse_npo_names(FX["npo"])


def org(ubn, name, has_data=False, **kw):
    o = Organization.objects.create(ubn=ubn, name=name, **kw)
    if has_data:  # has_data 由 signal 依紀錄重算，測試直接改欄位
        Organization.objects.filter(pk=o.pk).update(has_data=True)
    return o


class BuildMappingTests(TestCase):
    def test_unique_ubn_is_mapped(self):
        m = wikidata.build_mapping(AUTO, [])
        self.assertEqual(m.by_ubn["94800552"], "Q717899")

    def test_conflicts_are_dropped(self):
        m = wikidata.build_mapping(AUTO, [])
        # 53558413 掛在兩個項目上；Q15906317 帶 12 個統編 → 全部不加
        self.assertNotIn("53558413", m.by_ubn)
        self.assertEqual(m.conflicts["53558413"], ["Q15906317", "Q65059983"])
        self.assertNotIn("42754199", m.by_ubn)
        self.assertIn("42754199", m.conflicts)
        self.assertEqual(set(m.by_ubn), {"94800552"})

    def test_manual_adds_and_same_pair_not_conflict(self):
        m = wikidata.build_mapping(AUTO, [("04124664", "Q10915300"), ("94800552", "Q717899")])
        self.assertEqual(m.by_ubn["04124664"], "Q10915300")
        self.assertEqual(m.by_ubn["94800552"], "Q717899")

    def test_manual_disagreeing_with_wikidata_is_conflict(self):
        m = wikidata.build_mapping(AUTO, [("94800552", "Q999")])
        self.assertNotIn("94800552", m.by_ubn)
        self.assertEqual(m.conflicts["94800552"], ["Q717899", "Q999"])

    def test_read_manual_skips_bad_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.csv"
            p.write_text("ubn,qid,org_name,wikidata_name,checked_on\n04124664,Q10915300,展望會,,\n123,Q1,,,\n04124664,X1,,,\n",
                         encoding="utf-8")
            self.assertEqual(wikidata.read_manual(p), [("04124664", "Q10915300")])

    def test_repo_manual_file_parses(self):
        wikidata.read_manual()  # 站長改壞格式時這裡先紅燈


class ApplyTests(TestCase):
    def test_sets_changes_and_clears(self):
        org("94800552", "財團法人中華民國佛教慈濟慈善事業基金會")
        org("53558413", "衝突組織", wikidata_qid="Q15906317")  # 之前有、這次變衝突 → 清掉
        org("00000001", "沒對照")
        changed, cleared = wikidata.apply(wikidata.build_mapping(AUTO, []))
        self.assertEqual((changed, cleared), (1, 1))
        self.assertEqual(Organization.objects.get(ubn="94800552").wikidata_qid, "Q717899")
        self.assertEqual(Organization.objects.get(ubn="53558413").wikidata_qid, "")
        # 再跑一次沒有變化
        self.assertEqual(wikidata.apply(wikidata.build_mapping(AUTO, [])), (0, 0))


class CandidateTests(TestCase):
    def test_same_name_only_listed_not_applied(self):
        org("04124664", "財團法人台灣世界展望會", has_data=True)
        org("94800552", "財團法人中華民國佛教慈濟慈善事業基金會")
        m = wikidata.build_mapping(AUTO, [])
        wikidata.apply(m)
        rows = wikidata.name_candidates(ITEMS, m)
        self.assertEqual([(r["ubn"], r["qid"], r["has_data"]) for r in rows], [("04124664", "Q10915300", "有")])
        # 只是候選，不寫進組織
        self.assertEqual(Organization.objects.get(ubn="04124664").wikidata_qid, "")

    def test_core_key(self):
        self.assertEqual(wikidata.core_key("財團法人台灣世界展望會"), wikidata.core_key("台灣世界展望會"))
        self.assertEqual(wikidata.core_key("社團法人中華民國紅十字會"), wikidata.core_key("紅十字會"))
        # 縣市不去掉
        self.assertNotEqual(wikidata.core_key("臺北市生命線協會"), wikidata.core_key("生命線協會"))


class CommandTests(TestCase):
    def run_cmd(self, handler, *args):
        def fake_client(*a, **kw):
            from npofile_crawler.http import PoliteClient

            c = PoliteClient(min_interval=0, retries=0)
            c._client = httpx.Client(transport=httpx.MockTransport(handler))
            return c

        out = StringIO()
        with mock.patch("orgs.management.commands.sync_wikidata.PoliteClient", fake_client):
            call_command("sync_wikidata", *args, stdout=out)
        return out.getvalue()

    @staticmethod
    def ok(request):
        q = request.url.params["query"]
        if q == wd.GUI_QUERY:
            return httpx.Response(200, json=FX["gui"])
        if "schema:version" in q:
            return httpx.Response(200, json={"results": {"bindings": []}})
        return httpx.Response(200, json=FX["npo"])

    def test_writes_and_reports_conflicts(self):
        org("94800552", "財團法人中華民國佛教慈濟慈善事業基金會")
        out = self.run_cmd(self.ok)
        self.assertEqual(Organization.objects.get(ubn="94800552").wikidata_qid, "Q717899")
        self.assertIn("重複對照不加", out)
        self.assertIn("53558413 → Q15906317、Q65059983", out)

    def test_failure_keeps_existing(self):
        org("94800552", "慈濟", wikidata_qid="Q717899")
        with self.assertRaises(CommandError):
            self.run_cmd(lambda r: httpx.Response(503))
        self.assertEqual(Organization.objects.get(ubn="94800552").wikidata_qid, "Q717899")

    def test_empty_result_keeps_existing(self):
        org("94800552", "慈濟", wikidata_qid="Q717899")
        with self.assertRaises(CommandError):
            self.run_cmd(lambda r: httpx.Response(200, json={"results": {"bindings": []}}))
        self.assertEqual(Organization.objects.get(ubn="94800552").wikidata_qid, "Q717899")

    def test_candidates_csv_and_dead_manual_warning(self):
        org("04124664", "財團法人台灣世界展望會", has_data=True)
        with tempfile.TemporaryDirectory() as d:
            manual = Path(d) / "manual.csv"
            manual.write_text("ubn,qid,org_name,wikidata_name,checked_on\n00000002,Q404,,,\n", encoding="utf-8")
            target = Path(d) / "cand.csv"
            with mock.patch.object(wikidata, "MANUAL_CSV", manual):
                out = self.run_cmd(self.ok, "--candidates", str(target), "--dry-run")
            with target.open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual([r["qid"] for r in rows], ["Q10915300"])
        self.assertIn("Q404：Wikidata 上已不存在或已轉址", out)


class ApiTests(TestCase):
    def test_detail_has_wikidata_qid(self):
        org("94800552", "慈濟", wikidata_qid="Q717899")
        org("00000001", "沒對照")
        c = APIClient()
        self.assertEqual(c.get("/api/orgs/94800552").json()["wikidata_qid"], "Q717899")
        self.assertEqual(c.get("/api/orgs/00000001").json()["wikidata_qid"], "")
