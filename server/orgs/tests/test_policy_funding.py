"""LK-144：捐款企業排行把政策性捐助（信用保證基金等）分開算，同一家公司被拆成兩筆時列候選、管理員確認才合。"""

from datetime import date
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from orgs import donor_merge, period
from orgs.management.commands.match_companies import registry_name
from orgs.models import DisasterDonation, Donation, Donor, DonorMergeCandidate, Organization, OrgPartner


def this_year():
    return date(period.today().year, 3, 1)


class PolicyFundingRankingTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.fund = Organization.objects.create(ubn="04125988", name="財團法人中小企業信用保證基金", policy_funding=True)
        self.charity = Organization.objects.create(ubn="11111111", name="甲協會")
        self.bank = self.donor("合作金庫商業銀行股份有限公司", ubn="70799128")  # 只捐信保基金
        self.give(self.bank, self.fund, 5_000_000_000)
        self.mixed = self.donor("兆豐國際商業銀行股份有限公司", ubn="03705903")  # 兩種都有
        self.give(self.mixed, self.fund, 900_000_000)
        self.give(self.mixed, self.charity, 3_000_000)
        self.tsmc = self.donor("台灣積體電路製造股份有限公司", ubn="22099131")
        self.give(self.tsmc, self.charity, 100_000_000)

    def donor(self, name, **kw):
        return Donor.objects.create(name=name, kind=Donor.Kind.COMPANY, **kw)

    def give(self, donor, org, amount):
        return Donation.objects.create(organization=org, donor=donor, donor_name=donor.name, amount=amount, donated_on=this_year())

    def ranking(self, **params):
        r = self.api.get("/api/donors", params)
        self.assertEqual(r.status_code, 200)
        return {row["name"]: row for row in r.json()["results"]}

    def test_default_ranking_leaves_out_policy_funding(self):
        rows = self.ranking()
        self.assertNotIn(self.bank.name, rows)  # 只捐信保基金：預設不在排行
        self.assertEqual(list(rows)[0], self.tsmc.name)
        mixed = rows[self.mixed.name]
        self.assertEqual((mixed["total"], mixed["org_count"], mixed["donation_count"]), (3_000_000, 1, 1))

    def test_policy_toggle_counts_everything_like_before(self):
        rows = self.ranking(policy="1")
        self.assertEqual(list(rows), [self.bank.name, self.mixed.name, self.tsmc.name])
        self.assertEqual(rows[self.bank.name]["total"], 5_000_000_000)
        self.assertEqual((rows[self.mixed.name]["total"], rows[self.mixed.name]["org_count"]), (903_000_000, 2))

    def test_policy_only_donor_page_still_lists_records_with_label(self):
        r = self.api.get(f"/api/donors/{self.bank.pk}")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(d["total"], 0)
        self.assertEqual(d["policy"], {"total": 5_000_000_000, "count": 1, "label": "政策性捐助"})
        self.assertIsNone(d["overview"]["rank"])
        self.assertEqual([x["policy"] for x in d["donations"]], [True])
        self.assertEqual([(o["ubn"], o["policy"]) for o in d["organizations"]], [("04125988", True)])

    def test_mixed_donor_page_totals_leave_out_policy(self):
        d = self.api.get(f"/api/donors/{self.mixed.pk}").json()
        self.assertEqual(d["total"], 3_000_000)
        self.assertEqual(d["policy"]["total"], 900_000_000)
        self.assertEqual(d["overview"]["max_donation"], 3_000_000)
        self.assertEqual(d["overview"]["rank"], 2)  # 台積電之後；只捐信保基金的銀行不算進排名
        self.assertEqual(d["overview"]["rank_of"], 2)
        self.assertEqual(sum(r["total"] for r in d["fields_breakdown"]), 3_000_000)
        # 捐給哪些組織：一般捐款排前面，政策性捐助排後面（即使金額大）
        self.assertEqual([o["ubn"] for o in d["organizations"]], ["11111111", "04125988"])
        self.assertEqual(len(d["donations"]), 2)

    def test_donor_without_policy_has_null_policy(self):
        self.assertIsNone(self.api.get(f"/api/donors/{self.tsmc.pk}").json()["policy"])

    def test_fund_org_page_still_lists_banks(self):
        # W1：信保基金自己的組織頁，捐款企業照常列出
        r = self.api.get(f"/api/orgs/{self.fund.ubn}")
        self.assertEqual(r.status_code, 200)
        names = [row["name"] for row in r.json()["corporate_donors"]]
        self.assertEqual(names, [self.bank.name, self.mixed.name])

    def test_migration_seed_marks_three_funds(self):
        from orgs import policy_funding

        self.assertEqual(set(policy_funding.SEED), {"04125988", "01008389", "14103317"})


class DonorMergeCandidateTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.org = Organization.objects.create(ubn="11111111", name="甲協會")

    def donor(self, name, ubn="", **kw):
        return Donor.objects.create(name=name, kind=kw.pop("kind", Donor.Kind.COMPANY), ubn=ubn, **kw)

    def give(self, donor, amount):
        return Donation.objects.create(organization=self.org, donor=donor, donor_name=donor.name, amount=amount, donated_on=this_year())

    def found(self):
        return {(s.name, t.name, rule) for s, t, rule in donor_merge.find_candidates(Donor)}

    def test_rules(self):
        fubon = self.donor("富邦人壽保險股份有限公司", "27935073")
        self.donor("富邦人壽")  # 去掉字尾相同
        self.donor("臻鼎科技控股股份有限公司", "26392564")
        self.donor("臻鼎科技")  # 是開頭
        self.donor("富邦")  # 太短：不列
        self.donor("國泰人壽保險股份有限公司", "03374707")
        self.donor("國泰世華商業銀行股份有限公司", "04231910")
        self.donor("國泰")  # 太短
        self.donor("富邦人壽美術館基金會", kind=Donor.Kind.GROUP)  # 不是企業：不列
        self.donor("凱基人壽", hidden=True)
        self.donor("凱基人壽保險股份有限公司", "03434016")  # 被隱藏的不列
        self.assertEqual(self.found(), {
            ("富邦人壽", fubon.name, donor_merge.RULE_SAME),
            ("臻鼎科技", "臻鼎科技控股股份有限公司", donor_merge.RULE_PREFIX),
        })

    def test_prefix_matching_two_companies_is_not_listed(self):
        self.donor("新光醫療器材股份有限公司", "11111112")
        self.donor("新光醫療器材行銷股份有限公司", "11111113")
        self.donor("新光醫療")
        self.assertEqual(self.found(), set())

    def test_same_ubn_pairs_keep_the_one_with_more_donations(self):
        a = self.donor("富邦人壽", "27935073")
        b = self.donor("富邦人壽保險股份有限公司", "27935073")
        self.give(b, 10)
        self.give(b, 10)
        self.give(a, 10)
        self.assertEqual(self.found(), {("富邦人壽", b.name, donor_merge.RULE_UBN)})

    def test_command_lists_once_and_rejected_stay_rejected(self):
        self.donor("富邦人壽保險股份有限公司", "27935073")
        self.donor("富邦人壽")
        out = StringIO()
        call_command("find_donor_merges", stdout=out)
        self.assertIn("新列出 1 組", out.getvalue())
        DonorMergeCandidate.objects.update(status=DonorMergeCandidate.Status.REJECTED)
        call_command("find_donor_merges", stdout=StringIO())
        self.assertEqual(DonorMergeCandidate.objects.count(), 1)
        self.assertEqual(DonorMergeCandidate.objects.get().status, DonorMergeCandidate.Status.REJECTED)

    def test_nothing_merges_without_confirmation(self):
        self.donor("富邦人壽保險股份有限公司", "27935073")
        self.donor("富邦人壽")
        call_command("find_donor_merges", stdout=StringIO())
        self.assertEqual(Donor.objects.count(), 2)

    def test_confirm_moves_everything_and_old_url_moves(self):
        keep = self.donor("富邦人壽保險股份有限公司", "27935073")
        gone = self.donor("富邦人壽")
        self.give(keep, 300)
        self.give(gone, 200)
        DisasterDonation.objects.create(donor=gone, campaign="花蓮地震", amount=50, donated_on=this_year())
        OrgPartner.objects.create(organization=self.org, donor=gone, name="富邦人壽", display_name="富邦人壽",
                                  kind=Donor.Kind.COMPANY, source_url="https://example.org/")
        old_id = gone.pk
        donor_merge.list_candidates(Donor, DonorMergeCandidate)
        c = DonorMergeCandidate.objects.get()
        self.assertTrue(donor_merge.merge_candidate(c))
        self.assertFalse(Donor.objects.filter(pk=old_id).exists())
        self.assertEqual(Donation.objects.filter(donor=keep).count(), 2)  # 沒有刪任何捐款
        self.assertEqual(DisasterDonation.objects.get().donor, keep)
        self.assertEqual(OrgPartner.objects.get().donor, keep)
        rows = self.api.get("/api/donors").json()["results"]
        self.assertEqual([(r["name"], r["total"]) for r in rows], [(keep.name, 500)])
        r = self.api.get(f"/api/donors/{old_id}")
        self.assertEqual((r.status_code, r.json()), (200, {"moved_to": keep.pk}))
        self.assertFalse(donor_merge.merge_candidate(DonorMergeCandidate.objects.get()))  # 再按一次不動

    def test_old_url_follows_a_second_merge(self):
        a = self.donor("甲公司股份有限公司", "11111112")
        b = self.donor("甲公司")
        c = self.donor("乙公司股份有限公司", "11111113")
        for d in (a, b, c):
            self.give(d, 1)
        a_id, b_id = a.pk, b.pk  # 刪掉後 instance 的 pk 會變 None
        first = DonorMergeCandidate.objects.create(source=b, source_old_id=b.pk, source_name=b.name, target=a, rule="x")
        donor_merge.merge_candidate(first)
        second = DonorMergeCandidate.objects.create(source=a, source_old_id=a.pk, source_name=a.name, target=c, rule="x")
        donor_merge.merge_candidate(second)
        self.assertEqual(donor_merge.merged_into(b_id), c.pk)
        self.assertEqual(donor_merge.merged_into(a_id), c.pk)

    def test_unknown_id_is_still_404(self):
        self.assertEqual(self.api.get("/api/donors/999999").status_code, 404)


class RegistryNameTests(TestCase):
    def test_adds_company_suffix_only_when_missing(self):
        self.assertEqual(registry_name("富邦人壽"), "富邦人壽股份有限公司")
        self.assertEqual(registry_name("台灣積體電路製造股份有限公司"), "台灣積體電路製造股份有限公司")

    def test_match_companies_looks_up_names_without_company(self):
        Donor.objects.create(name="富邦人壽", kind=Donor.Kind.COMPANY)
        hit = {"ubn": "27935073", "registered_name": "富邦人壽保險股份有限公司", "representative": "", "capital": None, "address": ""}
        with mock.patch("orgs.management.commands.match_companies.gcis.lookup", return_value=None) as lookup:
            call_command("match_companies", stdout=StringIO())
        lookup.assert_called_once()
        self.assertEqual(lookup.call_args.args[1], "富邦人壽股份有限公司")
        with mock.patch("orgs.management.commands.match_companies.gcis.lookup", return_value=hit):
            call_command("match_companies", "--recheck", stdout=StringIO())
        self.assertEqual(Donor.objects.get().ubn, "27935073")
