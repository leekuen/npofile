"""LK-32 主管機關名冊與發票捐贈碼：匯入、對不上的記下不顯示、管理員指定不被蓋、不動財政部欄位與分類、每月檢查。"""

import json
from dataclasses import replace
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from npofile_crawler import fia, registries
from npofile_crawler.grants import OrgMatcher

from crawling import ingest
from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRecord, CrawlRun
from orgs.models import CRAWLABLE_FIELDS, DonationCode, OrgCategory, Organization, RegistryEntry

FX = Path(__file__).resolve().parents[3] / "crawler" / "tests" / "fixtures"
PERSONAL = ("測試董事長", "測試執行長", "測試聯絡人", "02-0000-0000", "contact@example.test")


def moe_items(orgs):
    rows = registries.parse_moe(registries.decode_moe((FX / "moe_registry_sample.csv").read_bytes()))
    return list(registries.moe_items(rows, OrgMatcher(orgs), timezone.localdate().replace(month=9, day=23)))


def code_items():
    return list(registries.parse_einvoice((FX / "einvoice_codes_sample.csv").read_bytes().decode("utf-8-sig")))


def snapshot(org: Organization) -> dict:
    org.refresh_from_db()
    return {f: getattr(org, f) for f in (*CRAWLABLE_FIELDS, "source_links", "locked_fields")}


class RegistryIngestTests(TestCase):
    def setUp(self):
        self.moe = CrawlerSource.objects.get(key="moe_registry")
        self.codes = CrawlerSource.objects.get(key="einvoice_codes")
        self.org = Organization.objects.create(
            ubn="11111111", name="財團法人主計協進社", org_type="財團法人", representative="財政部名冊上的負責人",
            city="臺北市",
        )
        self.wish = Organization.objects.create(ubn="92000392", name="社團法人台北市喜願協會")
        self.orgs = list(Organization.objects.values_list("ubn", "name"))

    def test_moe_import_keeps_unmatched_hidden(self):
        self.assertTrue(self.moe.auto_approve)
        run = run_source(self.moe, items=moe_items(self.orgs))
        self.assertEqual(run.status, CrawlRun.Status.SUCCESS)
        self.assertEqual((run.created, run.applied, run.failed), (5, 5, 0))
        self.assertEqual(RegistryEntry.objects.count(), 5)  # 對不上的也記下
        matched = RegistryEntry.objects.get(organization=self.org)
        self.assertEqual((matched.authority, matched.status, matched.registered_assets), ("教育部", "正常", 30000000))
        self.assertEqual(RegistryEntry.objects.filter(organization__isnull=True).count(), 4)

    def test_rerun_does_not_duplicate(self):
        run_source(self.moe, items=moe_items(self.orgs))
        run = run_source(self.moe, items=moe_items(self.orgs))
        self.assertEqual(run.created, 0)
        self.assertEqual(RegistryEntry.objects.count(), 5)

    def test_admin_assignment_survives_reimport(self):
        run_source(self.moe, items=moe_items(self.orgs))
        entry = RegistryEntry.objects.get(registry_name="財團法人國防管理學院校友文教基金會")
        target = Organization.objects.create(ubn="22222222", name="財團法人國防管理學院校友文教基金會（舊名）")
        admin = get_user_model().objects.create_superuser("admin", "a@example.test", "pw")
        self.client.force_login(admin)
        url = f"/admin/orgs/registryentry/{entry.pk}/change/"
        form = self.client.get(url).context["adminform"].form
        data = {k: ("" if v is None else v) for k, v in form.initial.items()}
        data.update(organization=target.pk, org_manual="")
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302, getattr(resp, "context", None) and resp.context["adminform"].form.errors)
        entry.refresh_from_db()
        self.assertEqual((entry.organization, entry.org_manual), (target, True))
        # 名冊更新（資產數字變了）重新匯入：數字更新、指定的組織不變
        items = moe_items(list(Organization.objects.values_list("ubn", "name")))
        for i in items:
            i.data["registered_assets"] = (i.data["registered_assets"] or 0) + 1
        run_source(self.moe, items=items)
        entry.refresh_from_db()
        self.assertEqual(entry.organization, target)
        self.assertEqual(entry.registered_assets, 7000001)

    def test_codes_match_by_ubn_at_read_time(self):
        run = run_source(self.codes, items=code_items())
        self.assertEqual((run.created, run.applied, run.failed), (4, 4, 0))
        self.assertEqual(DonationCode.objects.count(), 4)  # 統編不在名冊的也記下
        data = self.client.get("/api/orgs/92000392").json()
        self.assertEqual([(c["code"], c["short_name"]) for c in data["donation_codes"]], [("2718", "喜願協會")])
        # 只在清單上的統編補建成組織（LK-248），捐贈碼照樣讀的時候用統編對
        self.assertEqual(Organization.objects.get(ubn="01031190").name, "財團法人海棠文教基金會")
        self.assertEqual([c["code"] for c in self.client.get("/api/orgs/01031190").json()["donation_codes"]], ["1151"])

    def test_api_only_shows_matched_and_no_personal_data(self):
        run_source(self.moe, items=moe_items(self.orgs))
        run_source(self.codes, items=code_items())
        data = self.client.get("/api/orgs/11111111").json()
        self.assertEqual(len(data["registries"]), 1)
        reg = data["registries"][0]
        self.assertEqual((reg["authority"], reg["status"], reg["registered_assets"]), ("教育部", "正常", 30000000))
        self.assertEqual(data["donation_codes"], [])
        blob = json.dumps(data, ensure_ascii=False)
        for value in PERSONAL:
            self.assertNotIn(value, blob)

    def test_no_personal_data_in_database(self):
        run_source(self.moe, items=moe_items(self.orgs))
        stored = json.dumps(
            [list(CrawlRecord.objects.values_list("payload", flat=True)),
             list(RegistryEntry.objects.values())], ensure_ascii=False, default=str,
        )
        for value in PERSONAL:
            self.assertNotIn(value, stored)

    def test_org_without_registry_data_has_empty_lists(self):
        data = self.client.get("/api/orgs/92000392").json()
        self.assertEqual((data["registries"], data["donation_codes"]), ([], []))

    def test_does_not_touch_fia_fields_or_categories(self):
        OrgCategory.objects.create(organization=self.org, code="education", source=OrgCategory.Source.ADMIN)
        before_org, before_cats = snapshot(self.org), list(self.org.categories.values_list("code", "source", "excluded"))
        score = self.org.disclosure_level
        run_source(self.moe, items=moe_items(self.orgs))
        run_source(self.codes, items=code_items())
        self.assertEqual(snapshot(self.org), before_org)
        self.assertEqual(list(self.org.categories.values_list("code", "source", "excluded")), before_cats)
        self.assertEqual(Organization.objects.get(pk=self.org.pk).disclosure_level, score)

    def test_fia_rerun_keeps_registry(self):
        fia_src = CrawlerSource.objects.get(key="fia")
        fia_items = list(fia.parse_csv((FX / "fia_sample.csv").read_text(encoding="utf-8")))
        run_source(fia_src, items=fia_items)
        orgs = list(Organization.objects.values_list("ubn", "name"))
        run_source(self.moe, items=moe_items(orgs))
        run_source(self.codes, items=code_items())
        fia_orgs = Organization.objects.filter(ubn__in=[i.ubn for i in fia_items])
        before = {o.ubn: snapshot(o) for o in fia_orgs}
        regs = list(RegistryEntry.objects.values_list("external_id", "organization_id"))
        run_source(fia_src, items=list(fia.parse_csv((FX / "fia_sample.csv").read_text(encoding="utf-8"))))
        self.assertEqual({o.ubn: snapshot(o) for o in fia_orgs}, before)
        self.assertEqual(list(RegistryEntry.objects.values_list("external_id", "organization_id")), regs)
        self.assertEqual(DonationCode.objects.count(), 4)

    def test_classify_orgs_unchanged(self):
        """W3：匯入名冊後重跑 classify_orgs，分類結果跟匯入前一樣。"""
        call_command("classify_orgs", stdout=StringIO())
        before = sorted(OrgCategory.objects.values_list("organization_id", "code", "source", "excluded"))
        ids = set(Organization.objects.values_list("pk", flat=True))  # 捐贈碼清單補建的組織（LK-248）不算
        run_source(self.moe, items=moe_items(self.orgs))
        run_source(self.codes, items=code_items())
        call_command("classify_orgs", stdout=StringIO())
        after = OrgCategory.objects.filter(organization_id__in=ids)
        self.assertEqual(sorted(after.values_list("organization_id", "code", "source", "excluded")), before)


MOI_PERSONAL = ("測試負責人", "測試理事長", "02-0000-0000", "測試區測試路")


def temple_items(orgs_city):
    rows = registries.parse_temples((FX / "moi_temples_sample.xml").read_bytes())
    orgs = [(u, n) for u, n, _ in orgs_city]
    cities = {u: c for u, _, c in orgs_city}
    return list(registries.moi_items(rows, OrgMatcher(orgs), registries.TEMPLE_DATASET, None, cities))


def group_items(orgs):
    rows = registries.parse_national_groups((FX / "moi_national_groups_sample.csv").read_bytes().decode("utf-8-sig"))
    return list(registries.moi_items(rows, OrgMatcher(orgs), registries.NATIONAL_GROUP_DATASET, None))


def foundation_items(orgs):
    rows = registries.parse_religious_foundations((FX / "moi_religious_foundations_sample.xml").read_bytes())
    return list(registries.moi_items(rows, OrgMatcher(orgs), registries.RELIGIOUS_FOUNDATION_DATASET, None))


class MoiRegistryTests(TestCase):
    """LK-191：內政部寺廟、宗教基金會、全國性人民團體。只補站上已有的組織，對不上的記下不顯示。"""

    def setUp(self):
        self.temples = CrawlerSource.objects.get(key="moi_temples")
        self.foundations = CrawlerSource.objects.get(key="moi_religious_foundations")
        self.groups = CrawlerSource.objects.get(key="moi_national_groups")
        self.temple = Organization.objects.create(ubn="80893869", name="福德祠", city="臺南市", org_type="寺廟")
        self.ziyun = Organization.objects.create(ubn="22222222", name="紫雲觀", city="臺中市")
        self.meteo = Organization.objects.create(ubn="01005117", name="中華民國氣象學會", city="臺北市")
        self.buddha = Organization.objects.create(ubn="00966431", name="財團法人地藏悲願基金會", city="臺北市")

    def orgs_city(self):
        return list(Organization.objects.values_list("ubn", "name", "city"))

    def orgs(self):
        return list(Organization.objects.values_list("ubn", "name"))

    def run_all(self):
        run_source(self.temples, items=temple_items(self.orgs_city()))
        run_source(self.foundations, items=foundation_items(self.orgs()))
        run_source(self.groups, items=group_items(self.orgs()))

    def test_sources_registered_monthly_auto(self):
        for key in ("moi_temples", "moi_religious_foundations", "moi_national_groups"):
            src = CrawlerSource.objects.get(key=key)
            self.assertTrue(src.auto_approve)
            self.assertEqual(ingest.SOURCES[key].every_days, 30)
        self.assertEqual(ingest.SOURCES["moi_temples"].options, ("orgs_city",))

    def test_import_only_links_existing_orgs(self):
        before = Organization.objects.count()
        self.run_all()
        self.assertEqual(Organization.objects.count(), before)  # 不新增組織
        self.assertEqual(RegistryEntry.objects.count(), 7 + 3 + 5)  # 對不上的也記下（後台看得到）
        linked = dict(RegistryEntry.objects.exclude(organization=None).values_list("registry_name", "organization__ubn"))
        self.assertEqual(linked, {"福德祠": "80893869", "紫雲觀": "22222222", "中華民國氣象學會": "01005117",
                                  "財團法人地藏悲願基金會": "00966431"})
        temple = RegistryEntry.objects.get(organization=self.temple)
        self.assertEqual((temple.authority, temple.religion, temple.registration, temple.founded_on),
                         ("內政部全國宗教資訊系統登錄", "道教", "正式登記", None))
        group = RegistryEntry.objects.get(organization=self.meteo)
        self.assertEqual((group.authority, group.founded_on.isoformat(), group.religion), ("內政部", "1924-10-10", ""))

    def test_api_shows_new_fields_and_no_personal_data(self):
        self.run_all()
        reg = self.client.get("/api/orgs/80893869").json()["registries"]
        self.assertEqual([(r["authority"], r["religion"], r["registration"], r["source_name"]) for r in reg],
                         [("內政部全國宗教資訊系統登錄", "道教", "正式登記", registries.TEMPLE_NAME)])
        reg = self.client.get("/api/orgs/01005117").json()["registries"][0]
        self.assertEqual((reg["founded_on"], reg["religion"], reg["registration"]), ("1924-10-10", "", ""))
        stored = json.dumps(
            [list(CrawlRecord.objects.values_list("payload", flat=True)), list(RegistryEntry.objects.values()),
             self.client.get("/api/orgs/80893869").json()], ensure_ascii=False, default=str,
        )
        for value in MOI_PERSONAL:
            self.assertNotIn(value, stored)

    def test_rerun_does_not_duplicate_and_keeps_admin_assignment(self):
        self.run_all()
        entry = RegistryEntry.objects.get(registry_name="龍山寺")  # 統編不在名冊：沒連
        self.assertIsNone(entry.organization)
        entry.organization, entry.org_manual = self.ziyun, True
        entry.save()
        self.run_all()
        self.assertEqual(RegistryEntry.objects.count(), 15)
        entry.refresh_from_db()
        self.assertEqual(entry.organization, self.ziyun)

    def test_scores_and_categories_unchanged(self):
        """W3：匯入前後揭露層級、有資料、分類都不變。"""
        call_command("classify_orgs", stdout=StringIO())
        call_command("recompute_scores", stdout=StringIO())
        fields = ("ubn", "disclosure_level", "has_data", "public_raised_5y")
        before = (sorted(Organization.objects.values_list(*fields)),
                  sorted(OrgCategory.objects.values_list("organization_id", "code", "source", "excluded")))
        self.run_all()
        call_command("classify_orgs", stdout=StringIO())
        call_command("recompute_scores", stdout=StringIO())
        after = (sorted(Organization.objects.values_list(*fields)),
                 sorted(OrgCategory.objects.values_list("organization_id", "code", "source", "excluded")))
        self.assertEqual(after, before)

    def test_admin_filter_by_source(self):
        self.run_all()
        admin = get_user_model().objects.create_superuser("admin", "a@example.test", "pw")
        self.client.force_login(admin)
        resp = self.client.get("/admin/orgs/registryentry/", {"source_name": registries.TEMPLE_NAME})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["cl"].result_count, 7)
        resp = self.client.get("/admin/orgs/registryentry/", {"source_name": registries.NATIONAL_GROUP_NAME,
                                                              "matched": "no"})
        self.assertEqual(resp.context["cl"].result_count, 4)


class MonthlyCheckTests(TestCase):
    def _crawl(self, *args):
        calls = []

        def fake(client, limit=None, **kw):
            calls.append(1)
            return iter(code_items())

        src = replace(ingest.SOURCES["einvoice_codes"], fetch=fake, options=())
        only = CrawlerSource.objects.exclude(key="einvoice_codes")
        only.update(enabled=False)
        with mock.patch.dict(ingest.SOURCES, {"einvoice_codes": src}):
            call_command("crawl", *args, stdout=StringIO(), stderr=StringIO())
        return len(calls)

    def test_crawl_all_skips_until_30_days(self):
        self.assertEqual(self._crawl("all"), 1)
        self.assertEqual(self._crawl("all"), 0)  # 剛檢查過：略過
        self.assertEqual(self._crawl("einvoice_codes"), 1)  # 指名跑不受限
        CrawlRun.objects.update(started_at=timezone.now() - timedelta(days=31))
        self.assertEqual(self._crawl("all"), 1)

    def test_failed_run_does_not_count(self):
        self._crawl("all")
        CrawlRun.objects.update(status=CrawlRun.Status.FAILED)
        self.assertEqual(self._crawl("all"), 1)


class LocalGroupsTests(TestCase):
    """LK-240：地方政府人民團體與社區發展協會名冊。只補站上已有的組織；團體類別、縣市存進名冊列；個資不存。"""

    def setUp(self):
        from npofile_crawler import local_groups as lg

        self.lg = lg
        self.src = CrawlerSource.objects.get(key="local_groups")
        self.org = Organization.objects.create(ubn="21832000", name="社團法人臺中市關懷協會", city="台中市")
        self.clan = Organization.objects.create(ubn="09306100", name="臺中市濟陽柯蔡宗親會", city="臺中市")

    def items(self):
        spec = self.lg.Spec(159899, "臺中市", "臺中市政府社會局", ("單位名稱",), type_col=("單位類型",))
        rows = list(self.lg.parse(spec, self.lg.decode((FX / "groups_taichung_groups.csv").read_bytes())))
        orgs_city = list(Organization.objects.values_list("ubn", "name", "city"))
        return list(self.lg.items(rows, orgs_city, {}))

    def test_source_registered_monthly_auto(self):
        self.assertTrue(self.src.auto_approve)
        self.assertEqual(ingest.SOURCES["local_groups"].every_days, 30)
        self.assertEqual(ingest.SOURCES["local_groups"].options, ("orgs_city", "skipped"))

    def test_import_links_existing_only_and_shows_group_type(self):
        before = Organization.objects.count()
        run = run_source(self.src, items=self.items())
        self.assertEqual(run.status, CrawlRun.Status.SUCCESS)
        self.assertEqual(Organization.objects.count(), before)  # 名冊匯入不新增組織
        self.assertEqual(RegistryEntry.objects.count(), 4)  # 婦女會兩列只存一次
        linked = dict(RegistryEntry.objects.exclude(organization=None).values_list("registry_name", "organization__ubn"))
        self.assertEqual(linked, {"臺中市關懷協會": "21832000", "臺中市濟陽柯蔡宗親會": "09306100"})
        e = RegistryEntry.objects.get(registry_name="臺中市濟陽柯蔡宗親會")
        self.assertEqual((e.group_type, e.county, e.authority, e.source_name),
                         ("宗親會", "臺中市", "臺中市政府社會局", self.lg.SOURCE_NAME))
        resp = self.client.get("/api/orgs/09306100")
        self.assertEqual(resp.status_code, 200)
        reg = resp.json()["registries"]
        self.assertEqual([(r["group_type"], r["authority"]) for r in reg], [("宗親會", "臺中市政府社會局")])
        blob = json.dumps(resp.json(), ensure_ascii=False)
        for value in ("(04)00000000", "測試路"):
            self.assertNotIn(value, blob)
