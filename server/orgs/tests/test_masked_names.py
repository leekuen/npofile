"""LK-332：清冊上被遮住的企業與團體名稱不再公開；金額與筆數照算，真名稱照常公開。名稱都是虛構的。"""

import json
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from crawling import ingest
from crawling.models import CrawlRecord
from orgs import donor_rules, home, peer_funders, period
from orgs.models import Donation, Donor, DonorListSummary, Organization, OrgCategory, Project

COMPANY = "正常股份有限公司"
PLACEHOLDER = "名稱被遮住"
# 完整的寫法清單在爬蟲套件的 test_donors（MaskedNameTests）；這裡每一種遮法放一個，逐一打公開網址
MASKED = {
    "中間一個": "華○工業有限公司",
    "連續": "甲OO乙股份有限公司",
    "全形、連續": "丙ＯＯ丁股份有限公司",
    "開頭": "OO投資有限公司",
    "結尾": "測試實業OO",
    "整串": "OOOOOOOO",
    "用 □ 遮": "測□試□局",
    "用 * 遮": "戊**己商行",
    "用 X 遮": "庚XX辛商行",
    "用 0 遮": "測0人壽保險股份有限公司",
    "看不出是人還是宮廟": "顏○宮",
}
REAL = (
    "OSIM測試股份有限公司", "測試O.K.商店", "XO醬食品行", "甲品牌×乙品牌", "三六0度測試有限公司", "五000宮",
    "測試工業股份有限公司O 12345678", "測試4*4車隊協會", "測試基金會捐款美金$60-手續費2=58*32.005匯率=1856",
)


class MaskedNamesNeverPublicTests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = APIClient()
        self.on = period.today().replace(month=1, day=1)
        self.org = self.make_org("11111111", "甲社會福利基金會")
        self.peers = [self.make_org(f"2222222{i}", f"乙{'一二三四五六'[i]}社會福利基金會") for i in range(6)]
        self.project = Project.objects.create(organization=self.org, name="募款", start_date=self.on)
        DonorListSummary.objects.create(
            project=self.project, total_rows=20, total_amount=5_000_000, small_individual_count=3,
            small_individual_amount=3_600, anonymous_rows=1, anonymous_amount=500, threshold=100_000,
        )
        self.company = self.donate(COMPANY, 1_000)

    def make_org(self, ubn, name):
        org = Organization.objects.create(ubn=ubn, name=name)
        OrgCategory.objects.create(organization=org, code="welfare", source=OrgCategory.Source.INFERRED)
        return org

    def donate(self, name, amount, kind=Donor.Kind.COMPANY, orgs=None, **extra) -> Donor:
        donor = Donor.objects.create(name=name, kind=kind)
        for org in orgs or (self.org, *self.peers):
            Donation.objects.create(
                organization=org, donor=donor, donor_name=donor.name, amount=amount, donated_on=self.on,
                project=self.project if org == self.org else None, **extra,
            )
        return donor

    def detail(self, org=None) -> dict:
        return self.api.get(f"/api/orgs/{(org or self.org).ubn}").json()

    def test_every_way_of_masking_is_hidden_everywhere(self):
        before = self.detail()
        donors = {name: self.donate(name, 2_000_000 + i) for i, name in enumerate(MASKED.values())}
        cache.clear()
        ubn = self.org.ubn
        for url in (
            f"/api/orgs/{ubn}", f"/api/orgs/{ubn}/peer-funders", f"/api/orgs/{ubn}/share", "/api/donors", "/api/donors?policy=1",
            "/api/sitemap/donors", "/api/home/discover", "/api/categories/welfare", f"/api/v1/orgs/{ubn}",
            f"/api/v1/orgs/{ubn}/donors", "/api/v1/donors", f"/api/donors/{self.company.pk}",
        ):
            r = self.api.get(url)
            self.assertEqual(r.status_code, 200, url)
            text = json.dumps(r.json(), ensure_ascii=False)
            for donor in donors.values():
                self.assertNotIn(donor.name, text, url)
        listed = {row["id"] for row in self.api.get("/api/sitemap/donors").json()["results"]}
        for label, name in MASKED.items():
            donor = donors[name]
            with self.subTest(label, name=name):
                for url in (f"/api/donors/{donor.pk}", f"/api/donors/{donor.pk}/exists", f"/api/v1/donors/{donor.pk}"):
                    self.assertEqual(self.api.get(url).status_code, 404, url)
                self.assertEqual(self.api.get("/api/donors", {"q": donor.name}).json()["count"], 0)
                self.assertNotIn(donor.pk, listed)

        after = self.detail()
        amounts = sorted(2_000_000 + i for i in range(len(MASKED)))
        # 明細那幾列照留：日期、金額、類型都在，只有名稱換掉、沒有連結
        rows = [d for d in after["donations"] if d["donor_name"] == PLACEHOLDER]
        self.assertEqual(sorted(d["amount"] for d in rows), amounts)
        self.assertEqual({(d["donor_id"], d["donor_kind"], d["donated_on"]) for d in rows}, {(None, "company", str(self.on))})
        self.assertEqual(len(after["donations"]), len(before["donations"]) + len(MASKED))
        # 排行不列，另外交代筆數與合計；清冊合計、個人人次不變
        self.assertEqual(after["corporate_donors"], before["corporate_donors"])
        self.assertIsNone(before["masked_donations"])
        self.assertEqual(after["masked_donations"], {"count": len(MASKED), "amount": sum(amounts)})
        self.assertEqual(after["individual_donations"], before["individual_donations"])
        self.assertEqual(after["donor_summary"], before["donor_summary"])

    def test_real_names_stay_public(self):
        for name in REAL:
            donor = self.donate(name, 2_000_000)
            with self.subTest(name=name):
                self.assertFalse(donor.name_masked)
                self.assertEqual(self.api.get(f"/api/donors/{donor.pk}").json()["name"], donor.name)
        after = self.detail()
        self.assertNotIn(PLACEHOLDER, {d["donor_name"] for d in after["donations"]})
        self.assertEqual(len(after["corporate_donors"]), len(REAL) + 1)
        self.assertIsNone(after["masked_donations"])

    def test_each_masked_row_is_counted_once(self):
        """遮過的個人仍算個人；夾著個人的算個人；匿名、被隱藏、帶帳號的算匿名——都不能再算進「名稱被遮住」。"""
        before = self.detail()["individual_donations"]
        self.donate("王○明", 100, Donor.Kind.INDIVIDUAL, [self.org])
        self.donate("範例股份有限公司-王○試", 200, orgs=[self.org])
        self.donate("顏○堂", 300, Donor.Kind.GROUP, [self.org])
        self.donate("甲OO乙有限公司", 400, orgs=[self.org], is_anonymous=True)
        self.donate("範例○○(測試銀行000/9876543210123456)", 500, orgs=[self.org])
        hidden = self.donate("丙OO丁有限公司", 600, orgs=[self.org])
        Donor.objects.filter(pk=hidden.pk).update(hidden=True)
        self.assertIsNone(self.detail()["masked_donations"])
        self.donate("戊OO己有限公司", 700, orgs=[self.org])
        after = self.detail()
        self.assertEqual(after["masked_donations"], {"count": 1, "amount": 700})
        self.assertEqual(after["individual_donations"], {"count": before["count"] + 3, "amount": before["amount"] + 600})
        names = {d["amount"]: d["donor_name"] for d in after["donations"]}
        self.assertEqual({k: names.get(k) for k in (100, 200, 300, 400, 500, 600, 700)}, {
            100: None, 200: None, 300: None, 400: "匿名", 500: "匿名", 600: None, 700: PLACEHOLDER,
        })

    def test_only_the_last_five_years_count(self):
        old = Donor.objects.create(name="甲OO乙有限公司", kind=Donor.Kind.COMPANY)
        Donation.objects.create(organization=self.org, donor=old, donor_name=old.name, amount=900,
                                donated_on=self.on - timedelta(days=366 * 6))
        self.assertIsNone(self.detail()["masked_donations"])

    def test_org_with_nothing_but_masked_names(self):
        org = self.make_org("33333333", "丙社會福利基金會")
        self.donate("甲OO乙有限公司", 700, orgs=[org])
        body = self.detail(org)
        self.assertEqual(body["corporate_donors"], [])
        self.assertEqual(body["masked_donations"], {"count": 1, "amount": 700})

    def test_home_page(self):
        self.donate("甲OO乙有限公司", 9_000_000)
        self.assertNotIn("甲OO乙", json.dumps(home.recent_company_gifts(), ensure_ascii=False, default=str))

    def test_funder_list_cached_before_this_ticket_is_not_reused(self):
        self.assertNotIn(peer_funders.CACHE_VERSION, {f"v{i}" for i in range(1, 10)})  # v9 是 LK-328

    def test_funder_list_follows_the_daily_repair(self):
        """欄位寫錯時先算好的同類名單（留一天的快取），每天重算修好欄位後不能再拿出來用。"""
        self.donate("甲OO乙有限公司", 700)
        Donor.objects.update(name_masked=False)
        url = f"/api/orgs/{self.org.ubn}/peer-funders"
        self.assertIn("甲OO乙", json.dumps(self.api.get(url).json(), ensure_ascii=False))
        donor_rules.refresh_name_masked(Donor)
        cache.delete(f"peer_funders:stamp:{peer_funders.CACHE_VERSION}")  # 資料摘要自己只留 5 分鐘
        self.assertNotIn("甲OO乙", json.dumps(self.api.get(url).json(), ensure_ascii=False))


class NameMaskedFieldTests(TestCase):
    """排行與搜尋靠資料庫欄位篩，所以每一條寫入名稱的路都要把欄位寫對。"""

    ROWS = [
        {"name": "甲ＯＯ乙有限公司", "kind": "company", "amount": 200_000, "donated_on": "2026-01-05"},
        {"name": "測試4＊4車隊協會", "kind": "group", "amount": 200_000, "donated_on": "2026-01-05"},
    ]

    def flags(self) -> dict[str, bool]:
        return dict(Donor.objects.values_list("name", "name_masked"))

    def test_saving_and_renaming(self):
        donor = Donor.objects.create(name="甲OO乙有限公司", kind=Donor.Kind.COMPANY)
        self.assertTrue(donor.name_masked)
        donor.name = "甲測試乙有限公司"
        donor.save(update_fields=["name"])  # 只存名稱也要一起改
        donor.refresh_from_db()
        self.assertFalse(donor.name_masked)
        donor.name = "甲□乙有限公司"
        donor.save()
        donor.refresh_from_db()
        self.assertTrue(donor.name_masked)

    def test_importing_an_activity_list(self):
        org = Organization.objects.create(ubn="11111111", name="甲協會")
        rec = CrawlRecord(kind="donor_list", external_id="A1", ubn=org.ubn, source_url="https://example.org",
                          payload={"project_name": "募款", "rows": self.ROWS, "summary": {}})
        ingest._apply_donor_list(rec, org, "測試來源")
        self.assertEqual(self.flags(), {"甲OO乙有限公司": True, "測試4*4車隊協會": False})
        self.assertEqual(Donation.objects.count(), 2)

    def test_importing_an_annual_list(self):
        ingest._donors_for(self.ROWS)
        self.assertEqual(self.flags(), {"甲OO乙有限公司": True, "測試4*4車隊協會": False})

    def test_daily_job_repairs_wrong_values(self):
        """規則改了，或換版當下舊程式還在匯入：每天重算會修好；已經對的不寫。"""
        Donor.objects.create(name="甲OO乙有限公司", kind=Donor.Kind.COMPANY)
        Donor.objects.create(name="正常有限公司", kind=Donor.Kind.COMPANY)
        Donor.objects.update(name_masked=False)
        Donor.objects.filter(name="正常有限公司").update(name_masked=True)
        call_command("recompute_scores", stdout=mock.Mock())
        self.assertEqual(self.flags(), {"甲OO乙有限公司": True, "正常有限公司": False})
        with self.assertNumQueries(1):  # 只讀一次，沒有要改的就不寫
            self.assertEqual(donor_rules.refresh_name_masked(Donor), 0)

    def test_old_code_can_still_insert_during_a_release(self):
        """換版時舊排程可能還在匯入：它不知道這個欄位，資料庫要自己補預設值。"""
        from django.db import connection

        with connection.cursor() as c:
            c.execute("INSERT INTO orgs_donor (name, name_key, kind, kind_manual, hidden, ubn, registered_name, representative, address)"
                      " VALUES ('甲', '甲', 'company', %s, %s, '', '', '', '')", [False, False])
        self.assertFalse(Donor.objects.get(name="甲").name_masked)
