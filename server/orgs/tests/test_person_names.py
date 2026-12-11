"""LK-281：個人捐款人的姓名任何地方都不對外輸出；資料照存。"""

import json

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from news import gifts as news_gifts
from news.models import NewsGift
from orgs import donor_rules, home, period
from orgs.models import Donation, Donor, DonorListSummary, Organization, OrgCategory, OrgPartner, Project

PERSON = "王大明"
MIXED = "範例貿易股份有限公司+馮大國先生"  # 被分成企業，但名稱夾著個人
SLASH = "吳大區/大來食品行"
MANUAL = "手動輸入的陳小華"  # 管理員手動輸入、沒連到捐款人
FOUNDATION = "財團法人蔡大清先生教育基金會"  # 名稱帶「先生」的基金會，照列
COMPANY = "正常股份有限公司"
SECRETS = (PERSON, "馮大國", "吳大區", MANUAL)


class PersonNameRuleTests(TestCase):
    def test_names_that_carry_a_person(self):
        for name in (
            MIXED, SLASH, "亞聯扶輪社陳大政先生", "02月29日 亞聯扶輪社陳大政先生 漂白水2箱", "林小美小姐",
            "張大華夫婦", "大明股份有限公司/王小明", "王小明&大明企業社",
            "大明企業社/王小明/王大華(24089)", "王小明(大明銀行000/0000)",
        ):
            self.assertTrue(donor_rules.names_a_person(name), name)

    def test_organization_names_are_left_alone(self):
        for name in (
            FOUNDATION, COMPANY, "阿和師薑母鴨(南港店)、關聖商行", "旺矽科技股份有限公司-P/C營運中心",
            "鍾慶貿易股份有限公司 魔法小餅藍(莓餡餅/南瓜派)各包5", "台北元貞宮", "關埔國小201、204、208班",
            "王道銀行(大明分行)", "台灣第一文創股份有限公司/鄭合興本舖",
        ):
            self.assertFalse(donor_rules.names_a_person(name), name)


class AccountNumberRuleTests(TestCase):
    def test_names_with_account_numbers(self):
        for name in ("不具名捐贈(大明銀行000/0000000000000000)", "不具名捐贈(大明銀行000/000000000000)", "大明商行 帳號:00000000"):
            self.assertTrue(donor_rules.has_account_number(name), name)

    def test_tax_ids_and_dates_are_not_accounts(self):
        for name in ("大明營造有限公司/24681765", "中國信託商業銀行股份有限公司111/10/02", "2023/12/3124305684大明工作室有限公司"):
            self.assertFalse(donor_rules.has_account_number(name), name)


class PersonNamesNeverPublicTests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = APIClient()
        self.year = period.today().year - 1911
        self.on = period.today().replace(month=1, day=1)
        self.org = self.make_org("11111111", "甲社會福利基金會")
        self.peers = [self.make_org(f"2222222{i}", f"乙{i}社會福利基金會") for i in range(6)]
        self.project = Project.objects.create(organization=self.org, name="募款", start_date=self.on)
        DonorListSummary.objects.create(
            project=self.project, total_rows=20, total_amount=5_000_000, small_individual_count=3,
            small_individual_amount=3_600, anonymous_rows=1, anonymous_amount=500, threshold=100_000,
        )
        self.donors = {
            name: Donor.objects.create(name=name, kind=kind)
            for name, kind in (
                (PERSON, Donor.Kind.INDIVIDUAL), (MIXED, Donor.Kind.COMPANY), (SLASH, Donor.Kind.COMPANY),
                (FOUNDATION, Donor.Kind.GROUP), (COMPANY, Donor.Kind.COMPANY),
            )
        }
        for org in (self.org, *self.peers):
            for i, donor in enumerate(self.donors.values()):
                Donation.objects.create(
                    organization=org, donor=donor, donor_name=donor.name, amount=1_000_000 - i * 1000,
                    donated_on=self.on, project=self.project if org == self.org else None,
                )
        Donation.objects.create(organization=self.org, donor_name=MANUAL, amount=700, donated_on=self.on)
        # 同一位在同一個活動的第二筆：人次不重複算
        Donation.objects.create(
            organization=self.org, donor=self.donors[PERSON], donor_name=PERSON, amount=100, donated_on=self.on,
            project=self.project,
        )

    def make_org(self, ubn, name):
        org = Organization.objects.create(ubn=ubn, name=name)
        OrgCategory.objects.create(organization=org, code="welfare", source=OrgCategory.Source.INFERRED)
        return org

    def body(self, url) -> str:
        r = self.api.get(url)
        self.assertEqual(r.status_code, 200, url)
        return json.dumps(r.json(), ensure_ascii=False)

    def assert_no_person(self, text, where):
        for secret in SECRETS:
            self.assertNotIn(secret, text, where)

    def test_every_public_response_leaves_people_out(self):
        ubn = self.org.ubn
        company = self.donors[COMPANY].pk
        for url in (
            f"/api/orgs/{ubn}", f"/api/orgs/{ubn}/peer-funders", f"/api/orgs/{ubn}/share", "/api/donors",
            f"/api/donors/{company}", "/api/sitemap/donors", "/api/home/discover", "/api/categories/welfare",
            f"/api/v1/orgs/{ubn}", f"/api/v1/orgs/{ubn}/donors", "/api/v1/donors",
        ):
            self.assert_no_person(self.body(url), url)

    def test_account_numbers_are_never_public(self):
        number = "9876543210123456"
        name = f"不具名捐贈(大明銀行000/{number})"
        donor = Donor.objects.create(name=name, kind=Donor.Kind.COMPANY)
        for org in (self.org, *self.peers):
            Donation.objects.create(organization=org, donor=donor, donor_name=name, amount=2_000_000, donated_on=self.on)
        ubn = self.org.ubn
        for url in (
            f"/api/orgs/{ubn}", f"/api/orgs/{ubn}/peer-funders", f"/api/orgs/{ubn}/share", "/api/donors",
            "/api/donors?q=大明銀行", "/api/sitemap/donors", "/api/home/discover", "/api/categories/welfare",
            f"/api/v1/orgs/{ubn}", f"/api/v1/orgs/{ubn}/donors", "/api/v1/donors",
        ):
            self.assertNotIn(number, self.body(url), url)
        self.assertEqual(self.api.get(f"/api/donors/{donor.pk}").status_code, 404)
        # 組織頁明細那一列照留：寫匿名、金額在、沒有連結
        row = next(d for d in self.api.get(f"/api/orgs/{ubn}").json()["donations"] if d["amount"] == 2_000_000)
        self.assertEqual((row["donor_name"], row["donor_id"], row["donor_kind"]), ("匿名", None, None))

    def test_organizations_still_listed(self):
        r = self.api.get(f"/api/orgs/{self.org.ubn}").json()
        self.assertEqual({d["name"] for d in r["corporate_donors"]}, {COMPANY, FOUNDATION})
        self.assertEqual({d["donor_name"] for d in r["donations"]}, {COMPANY, FOUNDATION})
        self.assertIn(FOUNDATION, self.body("/api/donors"))
        self.assertIn(COMPANY, self.body(f"/api/orgs/{self.org.ubn}/peer-funders"))

    def test_individuals_become_count_and_amount_and_list_total_is_unchanged(self):
        r = self.api.get(f"/api/orgs/{self.org.ubn}").json()
        self.assertNotIn("individual_donors", r)
        # 小額 3 人次＋個人、兩個夾個人名的、手動輸入的各 1 人次（王大明兩筆算一次）
        self.assertEqual(r["individual_donations"], {"count": 3 + 4, "amount": 3_600 + 1_000_000 + 999_000 + 998_000 + 700 + 100})
        self.assertEqual((r["donor_summary"]["total_rows"], r["donor_summary"]["total_amount"]), (20, 5_000_000))

    def test_org_without_individuals_has_null(self):
        org = self.make_org("99999999", "丙協會")
        self.assertIsNone(self.api.get(f"/api/orgs/{org.ubn}").json()["individual_donations"])

    def test_no_donor_page_for_people(self):
        for name in (PERSON, MIXED, SLASH):
            pk = self.donors[name].pk
            for url in (f"/api/donors/{pk}", f"/api/donors/{pk}/exists", f"/api/v1/donors/{pk}"):
                self.assertEqual(self.api.get(url).status_code, 404, url)
        ids = {row["id"] for row in self.api.get("/api/sitemap/donors").json()["results"]}
        self.assertEqual(ids, {self.donors[COMPANY].pk, self.donors[FOUNDATION].pk})

    def test_search_by_name_finds_nothing(self):
        for q in (PERSON, "馮大國", "吳大區", MANUAL):
            self.assertEqual(self.api.get("/api/donors", {"q": q}).json()["count"], 0, q)
            self.assertEqual(self.api.get("/api/orgs", {"q": q}).json()["count"], 0, q)

    def test_home_gifts_partners_and_news(self):
        for name in (MIXED, SLASH):
            OrgPartner.objects.create(
                organization=self.org, donor=self.donors[name], name=name, display_name=name, kind=Donor.Kind.COMPANY,
                source_url="https://example.org/p",
            )
            NewsGift.objects.create(
                organization=self.org, recipient_name=self.org.name, donor_name=name, donor=self.donors[name],
                url="https://example.org/n", published_at=period.timezone.now(),
            )
        self.assert_no_person(json.dumps(home.recent_company_gifts(), ensure_ascii=False, default=str), "首頁")
        self.assertIsNone(donor_rules.org_partners(self.org))
        self.assertEqual(news_gifts.for_org(self.org), [])

    def test_data_is_kept(self):
        self.assertEqual(Donor.objects.get(pk=self.donors[PERSON].pk).name, PERSON)
        d = Donation.objects.get(donor_name=MANUAL)
        self.assertIn(MANUAL, str(d))  # 後台看得到
        self.assertEqual(d.public_donor_name, "個人")
