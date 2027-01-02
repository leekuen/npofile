"""LK-357 捐款都記在子公司名下的母公司：企業頁改成說明、搜尋找得到，但不進排行、家數、總額與網站地圖。名稱都是虛構的。"""

from datetime import timedelta

from npofile_crawler.corporate_gifts import INS_SOURCE_NAME, MOPS_SOURCE_NAME

from orgs import annual_lists, corrections, credited, cross_source, donor_merge, period
from orgs.models import (
    CompanyESG, Donation, DonationCorrection, Donor, DonorMergeCandidate, DuplicateReview,
)
from orgs.tests.test_cross_source import Base

ACTION = DonationCorrection.Action


class CreditedTests(Base):
    def setUp(self):
        super().setUp()
        self.turn_on()
        self.parent = self.donor("範例投資控股股份有限公司", "12345678")
        self.sub = self.donor("範例半導體股份有限公司", "00000099")
        CompanyESG.objects.create(market="listed", code="2327", name=self.parent.name, short_name="範例KY", ubn="12345678",
                                  report_year=113)
        self.give(self.parent, 1_000_000)
        self.other = self.donor("路人企業股份有限公司", "00000098")
        self.give(self.other, 500)

    def give(self, donor, amount, on=None, source=MOPS_SOURCE_NAME):
        on = on or self.day
        return Donation.objects.create(
            organization=self.org, donor=donor, donor_name=donor.name, amount=amount, donated_on=on, source_name=source,
            external_id=corrections.gift_key(donor.pk, self.org.pk, on, amount))

    def fix(self, to=None, subs=(), amount=1_000_000, donor=None, on=None):
        c = DonationCorrection(
            organization=self.org, from_donor=donor or self.parent, to_donor=to, donated_on=on or self.day, amount=amount,
            source_name=MOPS_SOURCE_NAME, reason="內部原因不外露", action=ACTION.DONOR if to else ACTION.EXCLUDE)
        corrections.apply(c)
        c.subsidiaries.set(subs)
        annual_lists.mark_duplicates({self.org.pk})
        return c

    def page(self, donor=None):
        pk = (donor or self.parent).pk
        return self.client.get(f"/api/donors/{pk}"), self.client.get(f"/api/donors/{pk}/exists").status_code

    def assertExplained(self, *subs):
        res, exists = self.page()
        self.assertEqual((res.status_code, exists), (200, 204))
        self.assertEqual(res.json(), {"credited_to": {
            "id": self.parent.pk, "name": self.parent.name, "kind_label": "企業", "ubn": "12345678",
            "subsidiaries": [{"id": s.pk, "name": s.name} for s in subs]}})
        for s in subs:
            self.assertIn("total", self.page(s)[0].json())  # 連到的子公司頁一定打得開

    def assertMissing(self, donor=None):
        donor = donor or self.parent
        res, exists = self.page(donor)
        self.assertEqual((res.status_code, exists), (404, 404))
        self.assertNotIn(donor.name, res.content.decode())
        found = self.client.get("/api/donors", {"q": donor.name})
        self.assertEqual((found.json()["count"], found.json()["credited"]), (0, []))

    def search(self, q, **params):
        return [x["id"] for x in self.client.get("/api/donors", {"q": q, **params}).json()["credited"]]

    def test_moved_to_subsidiary(self):
        self.fix(self.sub, [self.sub])
        self.assertExplained(self.sub)

    def test_same_money_as_two_subsidiaries(self):
        bank = self.donor("範例商業銀行股份有限公司", "00000097")
        self.give(self.sub, 300_000)
        self.give(bank, 700_000)
        self.fix(None, [self.sub, bank])
        self.assertExplained(bank, self.sub)

    def test_ranking_totals_and_sitemap_do_not_change(self):
        self.fix(self.sub, [self.sub])
        data = self.client.get("/api/donors").json()
        self.assertEqual([x["id"] for x in data["results"]], [self.sub.pk, self.other.pk])
        self.assertEqual(data["count"], 2)
        self.assertNotIn("credited", data)
        self.assertNotIn(self.parent.pk, [x["id"] for x in self.client.get("/api/sitemap/donors").json()["results"]])
        self.assertEqual(self.client.get(f"/api/v1/donors/{self.parent.pk}").status_code, 404)

    def test_search_by_usual_names(self):
        self.fix(self.sub, [self.sub])
        for q in ("範例投資控股", "範例投控", "範例KY", "範例ky", "12345678", "範例"):
            self.assertEqual(self.search(q), [self.parent.pk], q)
        res = self.client.get("/api/donors", {"q": "範例投控"}).json()
        self.assertEqual((res["count"], res["results"]), (0, []))
        self.assertEqual(self.search("路人"), [])
        self.assertEqual(self.search("範例投控", kind="group"), [])
        self.assertEqual(self.search("範例投控", kind="company"), [self.parent.pk])

    def test_financial_holding_short_name(self):
        d = self.donor("甲乙金融控股股份有限公司", "00000096")
        self.give(d, 2_000)
        self.fix(self.sub, [self.sub], amount=2_000, donor=d)
        self.assertEqual(self.search("甲乙金控"), [d.pk])

    def test_reason_is_never_sent_out(self):
        self.fix(self.sub, [self.sub])
        for res in (self.page()[0], self.client.get("/api/donors", {"q": "範例"})):
            self.assertNotIn("內部原因", res.content.decode())

    def test_zero_for_other_reasons_stays_missing(self):
        self.fix(None)  # 後來終止捐贈：沒有子公司可寫
        self.assertMissing()

    def test_moved_to_someone_who_is_not_a_subsidiary_stays_missing(self):
        self.fix(self.sub)
        self.assertMissing()

    def test_private_or_hidden_stays_missing(self):
        self.fix(self.sub, [self.sub])
        for change in ({"hidden": True}, {"kind": "individual"}, {"name_masked": True}):
            with self.subTest(change):
                Donor.objects.filter(pk=self.parent.pk).update(**change)
                self.assertMissing()
                Donor.objects.filter(pk=self.parent.pk).update(hidden=False, kind="company", name_masked=False)
        self.assertExplained(self.sub)

    def test_person_in_company_name_stays_missing(self):
        name = "範例企業有限公司-王小明"
        d = self.donor(name, "00000095")
        self.give(d, 3_000)
        self.fix(self.sub, [self.sub], amount=3_000, donor=d)
        self.assertMissing(d)

    def test_agency_stays_missing(self):
        d = self.donor("範例市政府社會局", "")
        self.give(d, 4_000)
        self.fix(self.sub, [self.sub], amount=4_000, donor=d)
        self.assertEqual(self.page(d)[0].status_code, 404)

    def test_unknown_id_stays_missing(self):
        res = self.client.get("/api/donors/99999999")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(self.client.get("/api/donors/99999999/exists").status_code, 404)

    def test_undone_or_too_old_stays_missing(self):
        c = self.fix(self.sub, [self.sub])
        DonationCorrection.objects.filter(pk=c.pk).update(active=False)
        self.assertMissing()
        DonationCorrection.objects.filter(pk=c.pk).update(active=True, donated_on=period.window_start() - timedelta(days=1))
        self.assertMissing()

    def test_undo_brings_the_normal_page_back(self):
        c = self.fix(self.sub, [self.sub])
        corrections.undo(c)
        annual_lists.mark_duplicates({self.org.pk})
        self.assertEqual(self.page()[0].json()["total"], 1_000_000)

    def test_only_links_to_pages_that_open(self):
        bank = self.donor("範例商業銀行股份有限公司", "00000097")  # 沒有任何捐款，頁面打不開
        self.give(self.sub, 1_000_000)
        self.fix(None, [self.sub, bank])
        self.assertExplained(self.sub)
        Donor.objects.filter(pk=self.sub.pk).update(hidden=True)
        self.assertMissing()

    def test_parent_with_other_gifts_keeps_its_page(self):
        self.give(self.parent, 30_000)
        self.fix(self.sub, [self.sub])
        res, exists = self.page()
        self.assertEqual((res.json()["total"], exists), (30_000, 204))
        self.assertEqual(self.search("範例投控"), [])

    def test_link_follows_a_merged_subsidiary(self):
        self.fix(self.sub, [self.sub])
        keep = self.donor("範例半導體製造股份有限公司", "00000094")
        cand = DonorMergeCandidate.objects.create(source=self.sub, source_old_id=self.sub.pk, source_name=self.sub.name,
                                                  target=keep, rule="測試")
        donor_merge.merge_candidate(cand)
        self.assertExplained(keep)

    def test_link_follows_merge_of_spellings(self):
        self.fix(self.sub, [self.sub])
        twin = self.donor("別的公司", kind_manual=True)
        Donor.objects.filter(pk=twin.pk).update(name="範例 半導體股份有限公司")  # 舊資料：名稱是同一家的另一種寫法
        donor_merge.merge_donors(Donor, Donation)
        twin.refresh_from_db()
        self.assertFalse(Donor.objects.filter(pk=self.sub.pk).exists())
        self.assertEqual([s.pk for s in credited.find(self.parent.pk)[1]], [twin.pk])


class DuplicateReviewTests(Base):
    """控股公司公告、保險子公司也列同額，標成重複之後。"""

    def setUp(self):
        super().setUp()
        self.turn_on()
        self.sub = self.donor("範例人壽保險股份有限公司", "00000099")

    def mark(self, parent_name, rule):
        parent = self.donor(parent_name, "12345678")
        a, b = self.gift(parent, 1_000_000, MOPS_SOURCE_NAME), self.gift(self.sub, 1_000_000, INS_SOURCE_NAME)
        Donation.objects.filter(pk=a.pk).update(duplicate=True)
        DuplicateReview.objects.create(organization=self.org, key="k", level="review", rule=rule, donor_name=parent.name,
                                       amount=1_000_000, marked_ids=[a.pk], kept_ids=[b.pk], verdict="dup", applied=True)
        return parent

    def test_holding_company_gets_the_page(self):
        parent = self.mark("範例金融控股股份有限公司", cross_source.RULE_HOLDING)
        self.assertEqual([s.pk for s in credited.find(parent.pk)[1]], [self.sub.pk])

    def test_not_applied_or_sister_company_does_not(self):
        parent = self.mark("範例金融控股股份有限公司", cross_source.RULE_HOLDING)
        DuplicateReview.objects.update(applied=False)
        self.assertIsNone(credited.find(parent.pk))

    def test_same_group_but_not_holding_does_not(self):
        self.assertIsNone(credited.find(self.mark("範例商業銀行股份有限公司", cross_source.RULE_HOLDING).pk))

    def test_other_rules_do_not(self):
        self.assertIsNone(credited.find(self.mark("範例金融控股股份有限公司", "名稱相近的兩個單位、同額，可能是同一筆").pk))
