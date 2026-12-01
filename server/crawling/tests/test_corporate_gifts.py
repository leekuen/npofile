"""企業依法公開的捐贈（LK-49）：重大訊息、保險業捐贈情形表 → 捐款紀錄；去重、對不到組織、範圍金額、前台。"""

from datetime import date, timedelta

from django.test import TestCase
from npofile_crawler import corporate_gifts
from npofile_crawler.items import Item
from rest_framework.test import APIClient

from crawling.ingest import apply_records, run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs import period
from orgs.models import CompanyESG, Donation, Donor, Organization

ORG = "00000041"  # 財團法人範例企業基金會
INSURER_UBN = "03374707"


def recent(days=30) -> date:
    return period.today() - timedelta(days=days)


def mops(ubn, recipient="財團法人範例企業基金會", amount=30_000_000, amount_text="", on=None, code="2327", short="範例",
         subsidiary="", ext="m1"):
    return Item("gift", ubn, {
        "recipient": recipient, "party": False, "donor_name": subsidiary or short, "company_code": code,
        "company_short": short, "subsidiary": subsidiary, "donor_ubn": "", "donated_on": on or recent(),
        "amount": amount, "amount_text": amount_text, "purpose": "推動公益", "relation": "關係人", "subject": "公告捐贈",
        "category": "", "note": "",
    }, source_url=corporate_gifts.MOPS_PAGE, external_id=ext)


def insurer(ubn, recipient="財團法人範例企業基金會", amount=30_000_000, on=None, party=False, ext="i1"):
    return Item("gift", ubn, {
        "recipient": recipient, "party": party, "donor_name": "範例人壽保險股份有限公司", "company_code": "",
        "company_short": "", "subsidiary": "", "donor_ubn": INSURER_UBN, "donated_on": on or recent(), "amount": amount,
        "amount_text": "", "purpose": "", "relation": "", "subject": "", "category": "公益團體", "note": "",
    }, source_url=corporate_gifts.INS_PAGE.format(uid=INSURER_UBN), external_id=ext)


class CorporateGiftTests(TestCase):
    def setUp(self):
        self.mops = CrawlerSource.objects.get(key="mops_donations")
        self.ins = CrawlerSource.objects.get(key="insurer_donations")
        self.org = Organization.objects.create(ubn=ORG, name="財團法人範例企業基金會")
        CompanyESG.objects.create(market="listed", code="2327", name="範例電子股份有限公司", short_name="範例",
                                  ubn="12345678", report_year=113)
        self.api = APIClient()

    def counted(self):
        return Donation.objects.filter(period.donation_q(), organization=self.org)

    def test_matched_announcement_becomes_company_donation(self):
        run = run_source(self.mops, items=[mops(ORG)])
        self.assertEqual(run.applied, 1)
        d = self.counted().get()
        self.assertEqual((d.amount, d.donor.name, d.donor.ubn, d.donor.kind), (30_000_000, "範例電子股份有限公司", "12345678", "company"))
        self.assertEqual(d.source_name, corporate_gifts.MOPS_SOURCE_NAME)
        donor = self.api.get(f"/api/donors/{d.donor_id}").json()
        self.assertEqual(donor["donations"][0]["org_ubn"], ORG)

    def test_republished_announcement_counts_once(self):
        run_source(self.mops, items=[mops(ORG, ext="m1"), mops(ORG, ext="m1")])
        run_source(self.mops, items=[mops(ORG, ext="m1")])
        self.assertEqual(self.counted().count(), 1)

    def test_same_gift_in_insurer_table_and_mops_counts_once(self):
        # 金控代子公司（保險公司）發重大訊息，保險業捐贈情形表也列同一筆
        on = recent()
        run_source(self.mops, items=[mops(ORG, on=on, subsidiary="範例人壽保險股份有限公司", code="2888")])
        run_source(self.ins, items=[insurer(ORG, on=on)])
        self.assertEqual(self.counted().count(), 1)
        rec = CrawlRecord.objects.get(source=self.ins)
        self.assertIn("已經從", rec.review_note)
        self.assertEqual(Donor.objects.get(name="範例人壽保險股份有限公司").ubn, INSURER_UBN)

    def test_range_amount_shows_text_and_is_not_summed(self):
        run_source(self.mops, items=[mops(ORG, amount=None, amount_text="新台幣20-30萬元(以實際名冊為準)")])
        d = self.counted().get()
        self.assertEqual((d.amount, d.amount_note), (0, "新台幣20-30萬元(以實際名冊為準)"))
        donor = self.api.get(f"/api/donors/{d.donor_id}").json()
        self.assertEqual(donor["donations"][0]["amount_note"], "新台幣20-30萬元(以實際名冊為準)")

    def test_unmatched_and_party_stay_in_review_queue(self):
        run = run_source(self.ins, items=[insurer("", recipient="某某球隊", ext="i2"),
                                          insurer("", recipient="某某黨", party=True, ext="i3")])
        self.assertEqual((run.applied, run.pending), (0, 2))
        self.assertFalse(Donation.objects.exists())
        # 管理員指定組織後核准：前台出現
        rec = CrawlRecord.objects.get(source=self.ins, external_id="i2")
        rec.organization = self.org
        rec.save()
        apply_records([rec], CrawlRecord.Status.APPROVED)
        self.assertEqual(self.counted().count(), 1)

    def test_old_gift_outside_window_not_counted(self):
        run_source(self.ins, items=[insurer(ORG, on=date(period.since_roc_year() + 1911 - 2, 6, 1))])
        self.assertEqual(Donation.objects.count(), 1)
        self.assertEqual(self.counted().count(), 0)

    def test_same_row_twice_in_one_table_counts_twice(self):
        on = recent()
        run_source(self.ins, items=[insurer(ORG, on=on, amount=15_488, ext="i9"), insurer(ORG, on=on, amount=15_488, ext="i9-2")])
        self.assertEqual(self.counted().count(), 2)


class RematchPendingGiftsTests(TestCase):
    """LK-58：審核清單裡對不到組織的公告，名稱只是少了「財團法人」的，重新對一次就上架。"""

    def setUp(self):
        self.mops = CrawlerSource.objects.get(key="mops_donations")
        self.org = Organization.objects.create(ubn=ORG, name="財團法人範例企業基金會")
        Organization.objects.create(ubn="00000042", name="財團法人同名協會")
        Organization.objects.create(ubn="00000043", name="社團法人同名協會")
        from crawling import ingest
        ingest._org_matchers.clear()  # 比對器依組織數快取：別的測試剛好也是 3 個組織時會拿到舊的

    def test_bare_name_is_matched_and_applied(self):
        from crawling.ingest import rematch_pending_gifts

        run_source(self.mops, items=[mops("", recipient="範例企業基金會", ext="m1"),
                                     mops("", recipient="同名協會", ext="m2")])
        self.assertEqual(CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING).count(), 2)
        self.assertEqual(rematch_pending_gifts(dry_run=True), (1, 0))
        self.assertEqual(Donation.objects.count(), 0)
        self.assertEqual(rematch_pending_gifts(), (1, 1))
        d = Donation.objects.get()
        self.assertEqual(d.organization, self.org)
        rec = CrawlRecord.objects.get(external_id="m1")
        self.assertEqual((rec.status, rec.ubn), (CrawlRecord.Status.AUTO, ORG))
        # 財團法人／社團法人都有同名的：不猜，留在審核清單
        self.assertEqual(CrawlRecord.objects.get(external_id="m2").status, CrawlRecord.Status.PENDING)
        self.assertEqual(rematch_pending_gifts(), (0, 0))


class SoeGiftTests(TestCase):
    """LK-109：國營與公股事業的捐助明細 → 企業捐款（捐款者用事業統編建企業）；跟別的來源同一筆不重複；讀不到的檔寫進紀錄。"""

    def setUp(self):
        self.org = Organization.objects.create(ubn=ORG, name="財團法人範例企業基金會")
        self.cpc = CrawlerSource.objects.get(key="cpc_donations")
        self.ins = CrawlerSource.objects.get(key="insurer_donations")
        self.spec = next(s for s in corporate_gifts.SOE_SPECS if s.key == "cpc_donations")

    def soe(self, recipient="財團法人範例企業基金會", on=None, amount=200_000):
        rows = [{"recipient": recipient, "purpose": "睦鄰活動", "approved_on": on or recent(), "amount": amount,
                 "county": "高雄市", "year": period.today().year - 1911}]
        f = corporate_gifts.grants.GrantFile(0, 4, "CSV", "x", self.spec.dataset.id)
        return list(corporate_gifts.soe_items(self.spec, f, rows, corporate_gifts.OrgMatcher([(ORG, self.org.name)])))

    def test_soe_sources_seeded(self):
        for s in corporate_gifts.SOE_SPECS:
            src = CrawlerSource.objects.get(key=s.key)
            self.assertTrue(src.auto_approve, s.key)
            self.assertEqual(src.url, f"https://data.gov.tw/dataset/{s.dataset.id}")

    def test_becomes_company_donation_with_soe_ubn(self):
        run = run_source(self.cpc, items=self.soe())
        self.assertEqual(run.applied, 1)
        d = Donation.objects.get(organization=self.org)
        self.assertEqual((d.donor.name, d.donor.ubn, d.donor.kind, d.amount),
                         ("台灣中油股份有限公司", "03707901", "company", 200_000))
        self.assertEqual(d.year, period.today().year - 1911)
        self.assertEqual(d.source_name, "國營與公股事業補(捐)助明細（台灣中油股份有限公司）")

    def test_same_gift_from_other_source_counts_once(self):
        on = recent()
        Donor.objects.create(name="台灣中油股份有限公司", ubn="03707901", kind=Donor.Kind.COMPANY)
        run_source(self.cpc, items=self.soe(on=on))
        item = insurer(ORG, on=on, amount=200_000)
        item.data.update(donor_name="台灣中油股份有限公司", donor_ubn="03707901")
        run_source(self.ins, items=[item])
        self.assertEqual(Donation.objects.filter(organization=self.org).count(), 1)

    def test_unmatched_school_is_auto_rejected(self):
        run = run_source(self.cpc, items=self.soe(recipient="高雄市立某某國民小學"))
        self.assertEqual((run.applied, run.pending), (0, 0))
        self.assertEqual(CrawlRecord.objects.get(source=self.cpc).status, CrawlRecord.Status.REJECTED)

    def test_skipped_files_written_to_run_note(self):
        from unittest import mock

        from npofile_crawler import sources

        def fake(client, limit=None, *, since_roc=None, orgs=(), skipped=None):
            skipped.append("114 年第 4 季的檔下載到的是網頁不是表格")
            return iter(())

        src = sources.SOURCES["bot_donations"]
        with mock.patch.dict(sources.SOURCES, {"bot_donations": src.__class__(**{**src.__dict__, "fetch": fake})}):
            run = run_source(CrawlerSource.objects.get(key="bot_donations"))
        self.assertEqual(run.status, "success")
        self.assertIn("略過：114 年第 4 季的檔下載到的是網頁不是表格", run.note)
