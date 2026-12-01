"""政府賑災專戶的法人捐款（LK-113）→ 企業頁「災害捐款」；不掛組織、不併進捐款總額與排行。"""

from datetime import date, timedelta

from django.test import TestCase
from npofile_crawler import relief
from npofile_crawler.items import Item
from rest_framework.test import APIClient

from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs import period
from orgs.models import CompanyESG, DisasterDonation, Donation, Donor, Organization

DL = "https://www.mohw.gov.tw/dl-87666-68102e45-73ed-49f6-bc7d-2a814b3062f5.html"


def recent(days=30) -> date:
    return period.today() - timedelta(days=days)


def item(name, amount=100_000, ubn="", kind="company", campaign="土耳其震災專案", on=None, ext=None):
    return Item("relief", "", {
        "donor_name": name, "donor_ubn": ubn, "donor_kind": kind, "donated_on": on or recent(), "amount": amount,
        "campaign": campaign, "recipient": relief.RECIPIENT,
    }, source_url=DL, external_id=ext or relief.relief_id(name, str(amount), campaign))


class ReliefTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="mohw_relief")
        self.org = Organization.objects.create(ubn="00000113", name="財團法人範例兒童福利基金會")
        # 已經在站上的企業捐款人：清冊捐給組織 50 萬
        self.company = Donor.objects.create(name="範例實業股份有限公司", kind=Donor.Kind.COMPANY, ubn="11300001")
        Donation.objects.create(organization=self.org, donor=self.company, donor_name=self.company.name, amount=500_000,
                                donated_on=recent(60), source_name="衛福部公益勸募")
        self.other = Donor.objects.create(name="範例第二股份有限公司", kind=Donor.Kind.COMPANY)
        Donation.objects.create(organization=self.org, donor=self.other, donor_name=self.other.name, amount=400_000,
                                donated_on=recent(60), source_name="衛福部公益勸募")
        self.api = APIClient()

    def ranking(self):
        return [(r["id"], r["total"]) for r in self.api.get("/api/donors?ordering=total").json()["results"]]

    def test_disaster_donation_listed_on_company_page_only(self):
        before_list = self.ranking()
        before = self.api.get(f"/api/donors/{self.company.pk}").json()
        run = run_source(self.source, items=[
            item("範例實業股份有限公司", 3_000_000),
            item("範例實業股份有限公司", 1_000_000, campaign="一般捐款", ext="r2"),
        ])
        self.assertEqual((run.applied, run.pending, run.failed), (2, 0, 0))
        self.assertEqual(CrawlRecord.objects.filter(kind="relief", status=CrawlRecord.Status.AUTO).count(), 2)
        self.assertEqual(DisasterDonation.objects.filter(donor=self.company).count(), 2)
        # 不掛組織：組織沒有多出捐款紀錄
        self.assertEqual(Donation.objects.count(), 2)
        after = self.api.get(f"/api/donors/{self.company.pk}").json()
        # W1：原本的捐款總額、筆數、組織數、概況不變；另有一段災害捐款
        for key in ("total", "donation_count", "org_count", "overview", "organizations", "donations"):
            self.assertEqual(after[key], before[key], key)
        self.assertIsNone(before["disasters"])
        dis = after["disasters"]
        self.assertEqual((dis["total"], dis["count"]), (4_000_000, 2))
        self.assertEqual([(c["campaign"], c["recipient"], c["total"]) for c in dis["campaigns"]],
                         [("土耳其震災專案", "衛生福利部賑災專戶", 3_000_000), ("一般捐款", "衛生福利部賑災專戶", 1_000_000)])
        self.assertEqual(dis["sources"], [{"name": relief.SOURCE_NAME, "url": relief.INDEX}])
        # W2：企業排行（排序與金額）不變——災害捐款比 50 萬多也不會把這家往前推
        self.assertEqual(self.ranking(), before_list)

    def test_donor_matched_by_ubn_esg_and_name(self):
        CompanyESG.objects.create(market="listed", code="9999", name="範例電子股份有限公司", short_name="範例電",
                                  ubn="11300002", report_year=113)
        esg_donor = Donor.objects.create(name="範例電子(股)公司", kind=Donor.Kind.COMPANY, ubn="11300002")
        run_source(self.source, items=[
            item("範例實業有限公司", ubn="11300001", ext="a"),  # 名稱寫法不同，統編對到既有捐款人
            item("範例電子股份有限公司", ext="b"),  # 上市櫃公司名冊對到統編
            item("範例第二股份有限公司", ext="c"),  # 名稱對到
            item("全新範例有限公司", ext="d"),  # 都沒有：新建企業捐款人
            item("財團法人範例兒童福利基金會", kind="group", ext="e"),  # 站上組織對到統編，建成團體
        ])
        by = {d.external_id: d.donor for d in DisasterDonation.objects.select_related("donor")}
        self.assertEqual(by["a"], self.company)
        self.assertEqual(by["b"], esg_donor)
        self.assertEqual(by["c"], self.other)
        self.assertEqual((by["d"].name, by["d"].kind, by["d"].ubn), ("全新範例有限公司", "company", ""))
        self.assertEqual((by["e"].kind, by["e"].ubn), ("group", "00000113"))

    def test_donor_with_only_disaster_donations_not_in_list(self):
        run_source(self.source, items=[item("只捐專戶有限公司", 9_000_000)])
        donor = Donor.objects.get(name="只捐專戶有限公司")
        ids = [r[0] for r in self.ranking()]
        self.assertNotIn(donor.pk, ids)  # 排行與搜尋不多出人
        self.assertEqual(self.api.get(f"/api/donors/{donor.pk}").status_code, 404)  # 預設：沒有一般捐款就沒有企業頁

    def test_old_and_hidden(self):
        run_source(self.source, items=[item("範例實業股份有限公司", on=date(period.window_start().year - 1, 6, 1))])
        self.assertIsNone(self.api.get(f"/api/donors/{self.company.pk}").json()["disasters"])  # 5 年以前不顯示
        run_source(self.source, items=[item("範例實業股份有限公司", ext="new")])
        self.company.hidden = True
        self.company.save()
        self.assertEqual(self.api.get(f"/api/donors/{self.company.pk}").status_code, 404)

    def test_rerun_updates_same_record(self):
        run_source(self.source, items=[item("範例實業股份有限公司", 1_000, ext="same")])
        run_source(self.source, items=[item("範例實業股份有限公司", 2_000, ext="same")])
        self.assertEqual(list(DisasterDonation.objects.values_list("amount", flat=True)), [2_000])
