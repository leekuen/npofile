"""政府機關不算捐款人：沒有捐款人頁、不進排行與搜尋；錢另外寫一行，明細照列機關名稱。名稱都是虛構的。"""

import json

from django.core.cache import cache
from django.test import TestCase
from npofile_crawler.donors import identity_key, is_agency
from rest_framework.test import APIClient

from orgs import donor_rules, home, period
from orgs.management.commands.indexnow_ping import collect_paths
from orgs.models import Donation, Donor, DonorListSummary, Organization, OrgCategory, Project

MINISTRY = "測試縣政府"
BUREAU = "測試市政府 水利局"  # 名稱裡有空白
HOUSEHOLD = "測試市測試戶政事務所"  # 名稱有「事務所」，被分成企業
AGENCIES = {MINISTRY: Donor.Kind.GROUP, BUREAU: Donor.Kind.GROUP, HOUSEHOLD: Donor.Kind.COMPANY}
COMPANY = "正常股份有限公司"
GROUP = "範例教育基金會"
# 名稱看起來像機關、但是真的捐款人
LOOKALIKES = ("範例書局", "範例郵局", "範例藥局", "範例俱樂部", "範例小吃部", "範例供銷部", "範例會計師事務所",
              "測試縣政府教育處、範例股份有限公司", "測試市政府員工消費合作社")
AGENCY_NAMES = (
    "總統府", "行政院", "外交部", "中華民國外交部", "行政院環境部", "交通部測試局", "內政部測試署", "測試部測試署測試分署",
    "測試縣政府", "測試市政府水利局", "測試市政府　交通局", "測試縣政府文化觀光處", "測試市教育局", "測試縣環境保護局", "測試縣警察局",
    "測試市政府警察局測試分局測試派出所", "測試市政府消防局第二大隊", "財政部測試國稅局測試稽徵所", "測試縣議會",
    "測試縣測試鄉民代表會", "日本國測試縣測試町議會", "測試市測試區公所", "測試市測試區測試里辦公處", "測試里長辦公室",
    "測試市測試戶政事務所", "臺灣測試地方法院", "台灣測試地方法院", "臺灣高等法院測試分院", "陸軍第零測試指揮部", "海軍司令部",
    "測○部測試署測試分署",
)
NOT_AGENCY_NAMES = (
    *LOOKALIKES, "測試市測試郵局", "測試水電設計局", "測試股份有限公司營業部", "測試公司營運指揮部", "測試大學學務處",
    "測試縣議員服務處", "測試地政士事務所", "測試縣警察之友會", "測試縣義勇消防總隊", "測試市立測試國民小學", "衛生福利部測試醫院",
    "測試律師聯合合署", COMPANY, GROUP,
)


class AgencyRuleTests(TestCase):
    def test_database_agrees_with_python(self):
        """資料庫的條件（agency_q）要跟爬蟲的 is_agency 一樣，不然頁面關了、排行還在。"""
        for name in (*AGENCY_NAMES, *NOT_AGENCY_NAMES):
            Donor.objects.get_or_create(name_key=identity_key(name), defaults={"name": name, "kind": Donor.Kind.GROUP})
        found = set(Donor.objects.filter(donor_rules.agency_q("name_key")).values_list("name_key", flat=True))
        self.assertEqual(found, {identity_key(n) for n in AGENCY_NAMES})
        for donor in Donor.objects.all():
            self.assertEqual(is_agency(donor.name), donor.name_key in found, donor.name)
            self.assertEqual(donor.is_public, donor.name_key not in found, donor.name)


class AgenciesAreNotDonorsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = APIClient()
        self.on = period.today().replace(month=1, day=1)
        self.org = Organization.objects.create(ubn="11111111", name="甲社會福利基金會")
        OrgCategory.objects.create(organization=self.org, code="welfare", source=OrgCategory.Source.INFERRED)
        self.project = Project.objects.create(organization=self.org, name="募款", start_date=self.on)
        DonorListSummary.objects.create(
            project=self.project, total_rows=20, total_amount=5_000_000, small_individual_count=3,
            small_individual_amount=3_600, anonymous_rows=1, anonymous_amount=500, threshold=100_000,
        )
        self.donors = {}
        for name, kind in {**AGENCIES, COMPANY: Donor.Kind.COMPANY, GROUP: Donor.Kind.GROUP}.items():
            self.give(name, kind, 2_000_000 if name in AGENCIES else 1_000_000)

    def give(self, name, kind, amount=1_000, **extra):
        donor = self.donors.get(name) or Donor.objects.create(name=name, kind=kind)
        self.donors[name] = donor
        values = {"organization": self.org, "donor": donor, "donor_name": name, "amount": amount, "donated_on": self.on,
                  "project": self.project, **extra}
        return Donation.objects.create(**values)

    def detail(self, org=None):
        return self.api.get(f"/api/orgs/{(org or self.org).ubn}").json()

    def test_no_donor_page(self):
        for name in AGENCIES:
            pk = self.donors[name].pk
            for url in (f"/api/donors/{pk}", f"/api/donors/{pk}/exists", f"/api/v1/donors/{pk}"):
                self.assertEqual(self.api.get(url).status_code, 404, url)
        for name in (COMPANY, GROUP):
            self.assertEqual(self.api.get(f"/api/donors/{self.donors[name].pk}").status_code, 200, name)

    def test_not_listed_anywhere_donors_are_listed(self):
        for url in ("/api/donors", "/api/donors?policy=1", "/api/donors?kind=group", "/api/donors?kind=company",
                    "/api/home/discover", "/api/categories/welfare", f"/api/v1/orgs/{self.org.ubn}/donors", "/api/v1/donors"):
            r = self.api.get(url)
            self.assertEqual(r.status_code, 200, url)
            text = json.dumps(r.json(), ensure_ascii=False)
            for name in AGENCIES:
                self.assertNotIn(name, text, url)
        for q in ("測試縣", "水利局", "戶政"):
            for url in ("/api/donors", "/api/v1/donors"):
                self.assertEqual(self.api.get(url, {"q": q}).json()["count"], 0, (url, q))
        agencies = {self.donors[n].pk for n in AGENCIES}
        self.assertFalse(agencies & {r["id"] for r in self.api.get("/api/sitemap/donors").json()["results"]})
        self.assertFalse({f"/donors/{pk}" for pk in agencies} & set(collect_paths(full=True, hours=1)))
        self.assertEqual([g["donor_name"] for g in home.recent_company_gifts()], [COMPANY])

    def test_counts_and_rank_skip_agencies(self):
        self.assertEqual(self.api.get("/api/v1/stats").json()["data"]["public_donors"], 2)
        overview = self.api.get(f"/api/donors/{self.donors[GROUP].pk}").json()["overview"]
        self.assertEqual((overview["rank"], overview["rank_of"]), (1, 1))

    def test_org_page_ranking_moves_agencies_to_their_own_line(self):
        r = self.detail()
        self.assertEqual({d["name"] for d in r["corporate_donors"]}, {COMPANY, GROUP})
        self.assertEqual(r["agency_donations"], {"count": 3, "amount": 6_000_000})

    def test_org_page_rows_keep_the_agency_name_without_a_link(self):
        rows = {d["donor_name"]: d["donor_id"] for d in self.detail()["donations"]}
        for name in AGENCIES:
            self.assertIn(name, rows)
            self.assertIsNone(rows[name])
        self.assertEqual(rows[COMPANY], self.donors[COMPANY].pk)
        self.assertNotIn("個人", rows)

    def test_list_total_individuals_and_anonymous_do_not_change(self):
        r = self.detail()
        self.assertEqual((r["donor_summary"]["total_rows"], r["donor_summary"]["total_amount"]), (20, 5_000_000))
        self.assertEqual((r["donor_summary"]["anonymous_rows"], r["donor_summary"]["anonymous_amount"]), (1, 500))
        self.assertEqual(r["individual_donations"], {"count": 3, "amount": 3_600})

    def test_the_line_counts_each_gift_once(self):
        """夾著個人姓名的算在個人、隱藏的算在匿名、匿名捐的與 5 年以前的都不算進機關那一行。"""
        self.give("測試縣測試市測試里里長王測試辦公處", Donor.Kind.GROUP, 10)
        self.give("測試鎮公所", Donor.Kind.GROUP, 20)
        Donor.objects.filter(name="測試鎮公所").update(hidden=True)
        self.give(MINISTRY, Donor.Kind.GROUP, 30, is_anonymous=True)
        self.give(MINISTRY, Donor.Kind.GROUP, 40, donated_on=self.on.replace(year=self.on.year - 9), project=None)
        self.give(MINISTRY, Donor.Kind.GROUP, 50, duplicate=True)
        self.assertEqual(self.detail()["agency_donations"], {"count": 3, "amount": 6_000_000})

    def test_person_in_an_agency_name_counts_as_a_person(self):
        name = "王測試/測試縣測試市測試里辦公處"
        self.assertTrue(is_agency(name) and donor_rules.names_a_person(name))
        self.give(name, Donor.Kind.GROUP, 10)
        r = self.detail()
        self.assertEqual(r["individual_donations"], {"count": 4, "amount": 3_610})
        self.assertEqual(r["agency_donations"], {"count": 3, "amount": 6_000_000})
        self.assertNotIn("王測試", json.dumps(r, ensure_ascii=False))

    def test_org_without_agencies_has_null(self):
        org = Organization.objects.create(ubn="99999999", name="丙協會")
        self.assertIsNone(self.detail(org)["agency_donations"])

    def test_org_with_only_agencies(self):
        org = Organization.objects.create(ubn="88888888", name="乙協會")
        self.give(MINISTRY, Donor.Kind.GROUP, 700, organization=org, project=None)
        r = self.detail(org)
        self.assertEqual((r["corporate_donors"], r["agency_donations"]), ([], {"count": 1, "amount": 700}))

    def test_donors_that_only_look_like_agencies_stay(self):
        for name in LOOKALIKES:
            self.give(name, Donor.Kind.GROUP)
            self.assertEqual(self.api.get(f"/api/donors/{self.donors[name].pk}").status_code, 200, name)
            self.assertEqual(self.api.get("/api/donors", {"q": name}).json()["count"], 1, name)
        self.assertLessEqual(set(LOOKALIKES), {d["name"] for d in self.detail()["corporate_donors"]})

    def test_masked_agency_counts_once_as_agency(self):
        """名稱被遮住的機關算機關，不再算進「名稱被遮住」那一行（LK-332）；明細寫「名稱被遮住」。"""
        org = Organization.objects.create(ubn="10000009", name="財團法人遮名測試基金會")
        every = ((COMPANY, 100), ("測○部測試署測試分署", 20), ("範○股份有限公司", 3))
        for name, amount in every:
            self.give(name, Donor.Kind.COMPANY, amount, organization=org)
        page = self.detail(org)
        self.assertEqual(page["agency_donations"], {"count": 1, "amount": 20})
        self.assertEqual(page["masked_donations"], {"count": 1, "amount": 3})
        self.assertEqual([(d["name"], d["total"]) for d in page["corporate_donors"]], [(COMPANY, 100)])
        self.assertEqual({(d["donor_name"], d["amount"]) for d in page["donations"]},
                         {(COMPANY, 100), ("名稱被遮住", 20), ("名稱被遮住", 3)})
