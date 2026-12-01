"""LK-19 政府補助：官方來源自動上架、跨季累計金額更新同一筆、近 5 年、清舊資料、API。"""

from pathlib import Path

from django.core.management import call_command
from django.test import TestCase
from npofile_crawler import grants

from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRun
from orgs import period
from orgs.models import Grant, Organization

FX = Path(__file__).resolve().parents[3] / "crawler" / "tests" / "fixtures"


def sample_items(year: int, orgs):
    f = grants.GrantFile(year, 4, "CSV", "x")
    rows = grants.rows_from_table(grants.csv_table((FX / "grants_sample.csv").read_bytes()))
    return list(grants.to_items(f, rows, grants.OrgMatcher(orgs)))


class GrantIngestTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="mohw_grants")
        self.maria = Organization.objects.create(ubn="05557110", name="財團法人瑪利亞社會福利基金會")
        self.garden = Organization.objects.create(ubn="01234567", name="財團法人勵馨社會福利事業基金會")
        self.orgs = list(Organization.objects.values_list("ubn", "name"))
        self.year = period.since_roc_year() + 3

    def test_official_source_auto_applies(self):
        self.assertTrue(self.source.auto_approve)
        run = run_source(self.source, items=sample_items(self.year, self.orgs))
        self.assertEqual(run.status, CrawlRun.Status.SUCCESS)
        self.assertEqual((run.created, run.applied, run.pending), (5, 5, 0))
        self.assertEqual(Grant.objects.filter(organization=self.maria).count(), 3)
        attached = Grant.objects.get(organization=self.garden, facility="台北市私立少女中途之家")
        self.assertEqual(attached.amount, 350000)
        self.assertEqual(attached.agency, "社會及家庭署")

    def test_next_quarter_updates_same_grant(self):
        run_source(self.source, items=sample_items(self.year, self.orgs))
        items = sample_items(self.year, self.orgs)
        items[0].data["amount"] = 1_500_000
        items[0].data["quarter"] = 4
        run = run_source(self.source, items=items)
        self.assertEqual(run.created, 1)  # 只有金額變了的那筆是新紀錄
        self.assertEqual(Grant.objects.count(), 5)
        self.assertEqual(Grant.objects.get(external_id=items[0].external_id).amount, 1_500_000)

    def test_api_lists_window_only_and_score_unchanged(self):
        before = Organization.objects.get(pk=self.maria.pk).disclosure_level
        run_source(self.source, items=sample_items(self.year, self.orgs) + sample_items(period.since_roc_year() - 1, self.orgs))
        data = self.client.get("/api/orgs/05557110").json()
        self.assertEqual({g["year"] for g in data["grants"]}, {self.year})
        self.assertEqual(len(data["grants"]), 3)
        self.assertEqual(data["grants"][0]["amount"], 2_400_000)  # 金額大的在前
        self.assertEqual(Organization.objects.get(pk=self.maria.pk).disclosure_level, before)

    def test_prune_removes_old_grants(self):
        run_source(self.source, items=sample_items(self.year, self.orgs) + sample_items(period.since_roc_year() - 1, self.orgs))
        self.assertEqual(Grant.objects.count(), 10)
        call_command("prune_old_records")
        self.assertEqual(Grant.objects.count(), 5)
        self.assertFalse(Grant.objects.filter(year__lt=period.since_roc_year()).exists())


class MoreAgenciesTests(TestCase):
    """LK-30：更多部會的補助來源（設定同衛福部）；勞發署跟就業安定基金重複列的只算一筆。"""

    def setUp(self):
        self.maria = Organization.objects.create(ubn="05557110", name="財團法人瑪利亞社會福利基金會")
        self.union = Organization.objects.create(ubn="10000002", name="社團法人中華民國全國中小企業總會")
        self.orgs = list(Organization.objects.values_list("ubn", "name"))
        self.year = period.since_roc_year() + 4

    def wda_items(self):
        f = grants.GrantFile(self.year, 3, "CSV", "x", grants.WDA.id)
        rows = grants.rows_from_table(grants.csv_table((FX / "grants_wda_115q3.csv").read_bytes()))
        return list(grants.to_items(f, rows, grants.OrgMatcher(self.orgs), grants.WDA.agency, grants.WDA.prefix_re))

    def test_new_sources_seeded_as_official(self):
        for key in ("k12ea_grants", "wda_grants", "nidf_grants", "oac_grants"):
            source = CrawlerSource.objects.get(key=key)
            self.assertTrue(source.auto_approve, key)
            self.assertTrue(source.url.startswith("https://data.gov.tw/dataset/"), key)

    def test_wda_ingest_and_agency_from_branch(self):
        run = run_source(CrawlerSource.objects.get(key="wda_grants"), items=self.wda_items())
        self.assertEqual((run.created, run.applied), (2, 2))
        g = Grant.objects.get(organization=self.union)
        self.assertEqual(g.agency, "北基宜花金馬分署")
        self.assertEqual(g.recipient, "社團法人中華民國全國中小企業總會")
        self.assertEqual(g.source_url, "https://data.gov.tw/dataset/143623")

    def test_same_grant_in_wda_and_esf_counts_once(self):
        run_source(CrawlerSource.objects.get(key="wda_grants"), items=self.wda_items())
        # 就業安定基金的表也列了瑪利亞同一筆（名稱、事項、核准日、金額都相同，只是機關寫法不同）
        dup = Grant.objects.get(organization=self.maria)
        esf = CrawlerSource.objects.get(key="esf_grants")
        Grant.objects.create(organization=self.maria, source_name=esf.name, external_id="esf-1", year=dup.year,
                             agency="勞動部", recipient="財團法人瑪利亞社會福利基金會", purpose=dup.purpose,
                             approved_on=dup.approved_on, amount=dup.amount)
        # 金額不同的是另一筆
        Grant.objects.create(organization=self.maria, source_name=esf.name, external_id="esf-3", year=dup.year,
                             agency="勞動部", recipient="財團法人瑪利亞社會福利基金會", purpose=dup.purpose,
                             approved_on=dup.approved_on, amount=dup.amount + 1)
        data = self.client.get("/api/orgs/05557110").json()["grants"]
        self.assertEqual(sorted((g["amount"], g["source_name"]) for g in data),
                         [(dup.amount, dup.source_name), (dup.amount + 1, esf.name)])

    def test_identical_rows_within_one_source_are_two_grants(self):
        run_source(CrawlerSource.objects.get(key="wda_grants"), items=self.wda_items())
        dup = Grant.objects.get(organization=self.maria)
        Grant.objects.create(organization=self.maria, source_name=dup.source_name, external_id=dup.external_id + "-2",
                             year=dup.year, agency=dup.agency, recipient=dup.recipient, purpose=dup.purpose,
                             approved_on=dup.approved_on, amount=dup.amount)
        self.assertEqual(len(self.client.get("/api/orgs/05557110").json()["grants"]), 2)


class LK108SourcesTests(TestCase):
    """LK-108：文化部（整份 XML）、水利署（統編）進既有的政府補助紀錄，直接上架。"""

    def setUp(self):
        self.fubon = Organization.objects.create(ubn="88394232", name="財團法人富邦人壽美術館基金會")
        self.modo = Organization.objects.create(ubn="95092633", name="社團法人台灣MODO關懷動物協會")
        self.orgs = list(Organization.objects.values_list("ubn", "name"))

    def items(self, spec, fixture, parse):
        f = grants.GrantFile(0, 4, spec.whole, "x", spec.id)
        rows = [{**r, "year": r.get("year") or r["approved_on"].year - 1911}
                for r in grants.rows_from_table(parse((FX / fixture).read_bytes()), spec.columns)]
        rows = [r for r in rows if r["year"] >= period.since_roc_year()]
        return list(grants.to_items(f, rows, grants.OrgMatcher(self.orgs), spec.agency))

    def test_new_sources_seeded_and_applied(self):
        for key in ("moc_grants", "hakka_grants", "wra_grants", "mdf_grants"):
            self.assertTrue(CrawlerSource.objects.get(key=key).auto_approve, key)
        run = run_source(CrawlerSource.objects.get(key="moc_grants"),
                         items=self.items(grants.MOC, "grants_moc_sample.xml", grants.xml_table))
        self.assertEqual((run.created, run.applied), (1, 1))
        g = Grant.objects.get(organization=self.fubon)
        self.assertEqual((g.source_name, g.agency, g.amount), ("文化部 獎補助已結案核銷案件", "文化部-藝術發展司", 1980000))
        run = run_source(CrawlerSource.objects.get(key="wra_grants"),
                         items=self.items(grants.WRA, "grants_wra_sample.csv", grants.csv_table))
        self.assertEqual(run.applied, 1)
        self.assertEqual(Grant.objects.get(organization=self.modo).recipient, "台灣MO DO關懷動物協會")


class LK117SourcesTests(TestCase):
    """LK-117：公彩核定表與地方政府補助進既有的政府補助紀錄，直接上架；來源名稱照原表。"""

    def test_lottery_ingest(self):
        org = Organization.objects.create(ubn="20000006", name="財團法人天主教白永恩神父社會福利基金會")
        url = grants.LOTTERY_FILES[-1][1]

        class Client:
            def get(self, u, **kwargs):
                import httpx
                return httpx.Response(200, content=(FX / "lottery_mohw_115_p2-3.pdf").read_bytes(), request=httpx.Request("GET", u))

        items = list(grants.fetch_lottery(Client(), since_roc=period.since_roc_year(),
                                          orgs=list(Organization.objects.values_list("ubn", "name"))))
        source = CrawlerSource.objects.get(key="lottery_grants")
        self.assertEqual(source.url, url)
        run = run_source(source, items=items)
        self.assertEqual((run.created, run.applied), (1, 1))
        g = Grant.objects.get(organization=org)
        self.assertEqual((g.source_name, g.agency, g.amount, g.year),
                         ("公益彩券回饋金（衛福部核定）", "衛生福利部（公益彩券回饋金）", 412000, 115))
        for key in ("tpe_env_grants", "tpe_mil_grants", "tnn_tour_grants", "tnn_env_grants", "tao_tour_grants"):
            self.assertTrue(CrawlerSource.objects.get(key=key).auto_approve, key)
