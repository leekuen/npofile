"""LK-357 單筆捐款的更正與人工決定的保存：重讀來源、來源多列幾筆、捐款人合併之後都要還在，也都改得回來。名稱都是虛構的。"""

import json
import tempfile
from datetime import date, timedelta
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from npofile_crawler.corporate_gifts import INS_SOURCE_NAME, MOPS_SOURCE_NAME

from crawling.ingest import apply_records, run_source
from crawling.models import CrawlerSource, CrawlRecord
from crawling.tests.test_corporate_gifts import INSURER_UBN, insurer, mops
from orgs import annual_lists, corrections, donor_merge
from orgs.models import CompanyESG, Donation, DonationCorrection, Donor, DonorMergeCandidate, DuplicateReview, Project
from orgs.tests.test_cross_source import LIFE, Base

ACTION = DonationCorrection.Action


class CorrectionBase(Base):
    def setUp(self):
        super().setUp()
        self.turn_on()
        CompanyESG.objects.create(market="listed", code="2327", name="範例金融控股股份有限公司", short_name="範例", ubn="12345678",
                                  report_year=113)
        self.source = CrawlerSource.objects.get(key="mops_donations")
        self.read()
        self.d = Donation.objects.get()
        self.holding = self.d.donor
        self.sub = self.donor("範例票券金融股份有限公司", "00000099")

    def read(self, amount=1_000_000):
        run_source(self.source, items=[mops(self.org.ubn, amount=amount, on=self.day)])

    def reread_all(self):
        apply_records(list(CrawlRecord.objects.all()), CrawlRecord.Status.APPROVED)
        annual_lists.mark_all_duplicates()

    def correction(self, to=None):
        c = DonationCorrection(organization=self.org, from_donor=self.holding, to_donor=to, donated_on=self.day, amount=1_000_000,
                               source_name=MOPS_SOURCE_NAME, reason="公告寫明", action=ACTION.DONOR if to else ACTION.EXCLUDE)
        corrections.apply(c)
        annual_lists.mark_duplicates({self.org.pk})
        return c

    def state(self):
        return list(Donation.objects.order_by("pk").values_list("donor_id", "amount", "duplicate"))


class DonorCorrectionTests(CorrectionBase):
    def test_rereading_keeps_the_real_donor_and_adds_nothing(self):
        self.correction(self.sub)
        want = [(self.sub.pk, 1_000_000, False)]
        self.assertEqual(self.state(), want)
        self.reread_all()
        self.assertEqual(self.state(), want)
        self.read()
        self.assertEqual(self.state(), want)

    def test_survives_the_row_being_deleted_and_rebuilt(self):
        self.correction(self.sub)
        Donation.objects.all().delete()
        self.reread_all()
        self.assertEqual(self.state(), [(self.sub.pk, 1_000_000, False)])

    def test_other_amounts_from_the_same_company_are_untouched(self):
        self.correction(self.sub)
        self.read(amount=2_000_000)
        self.assertEqual(Donation.objects.get(amount=2_000_000).donor, self.holding)

    def test_undo_goes_back_and_rereading_keeps_it_back(self):
        c = self.correction(self.sub)
        corrections.undo(c)
        want = [(self.holding.pk, 1_000_000, False)]
        self.assertEqual(self.state(), want)
        self.reread_all()
        self.assertEqual(self.state(), want)
        corrections.apply(c)
        self.assertEqual(self.state(), [(self.sub.pk, 1_000_000, False)])

    def test_refuses_when_the_real_donor_already_has_it(self):
        self.gift(self.sub, 1_000_000, INS_SOURCE_NAME)
        before = self.state()
        with self.assertRaises(corrections.CorrectionError):
            self.correction(self.sub)
        self.assertEqual(self.state(), before)
        self.assertFalse(DonationCorrection.objects.exists())

    def test_merging_either_donor_keeps_the_correction(self):
        self.correction(self.sub)
        for old in (self.sub, self.holding):
            new = self.donor(f"{old.name}（新）")
            c = DonorMergeCandidate.objects.create(source=old, source_old_id=old.pk, source_name=old.name, target=new, rule="x")
            donor_merge.merge_candidate(c)
        fix = DonationCorrection.objects.get()
        self.assertEqual(self.state(), [(fix.to_donor_id, 1_000_000, False)])
        CompanyESG.objects.update(ubn="")
        self.reread_all()
        self.assertEqual(self.state(), [(fix.to_donor_id, 1_000_000, False)])

    def test_tidying_names_keeps_the_correction(self):
        self.correction(self.sub)
        twin = self.donor("範例票券金融 股份有限公司x")
        Donor.objects.filter(pk=twin.pk).update(name="範例票券金融 股份有限公司", kind_manual=True)
        donor_merge.merge_donors(Donor, Donation)
        self.assertEqual(DonationCorrection.objects.get().to_donor_id, twin.pk)


class ExcludeTests(CorrectionBase):
    def test_not_counted_after_recompute_and_rereading(self):
        c = self.correction()
        want = [(self.holding.pk, 1_000_000, True)]
        self.assertEqual(self.state(), want)
        self.reread_all()
        self.assertEqual(self.state(), want)
        Donation.objects.all().delete()
        self.reread_all()
        self.assertEqual(self.state(), want)
        corrections.undo(c)
        self.reread_all()
        self.assertEqual(self.state(), [(self.holding.pk, 1_000_000, False)])

    def test_twin_marked_against_it_stays_marked(self):
        """後來又公告一次（暫緩）的那則標成重複，留下的那則不計入：兩則都不算。"""
        later = self.gift(self.holding, 1_000_000, days=19)
        annual_lists.mark_duplicates({self.org.pk})
        DuplicateReview.objects.update(verdict="dup")
        self.correction()
        self.reread_all()
        self.assertEqual(self.marked(), {self.d.pk, later.pk})

    def test_admin_says_why_and_can_undo(self):
        c = self.correction()
        self.client.force_login(get_user_model().objects.create_superuser("boss", "boss@example.org", "x"))
        self.assertContains(self.client.get(f"/admin/orgs/donation/{self.d.pk}/change/"), "不計入總額：公告寫明")
        self.assertContains(self.client.get("/admin/orgs/donationcorrection/"), "不計入總額")
        self.assertEqual(self.client.get(f"/admin/orgs/donationcorrection/{c.pk}/change/").status_code, 200)
        self.client.post("/admin/orgs/donationcorrection/", {"action": "undo_selected", "_selected_action": [c.pk]})
        self.assertEqual(self.marked(), set())
        self.client.post("/admin/orgs/donationcorrection/", {"action": "apply_selected", "_selected_action": [c.pk]})
        self.assertEqual(self.marked(), {self.d.pk})


class DecisionSurvivesTests(Base):
    """「一邊包含另一邊」由人決定之後，來源又多列了幾筆。"""

    def setUp(self):
        super().setUp()
        self.turn_on()
        self.who = self.donor("範例展覽股份有限公司")
        self.project = Project.objects.create(organization=self.org, name="範例勸募", period_year=self.year)
        self.end = date(self.day.year, self.day.month, 28)

    def receipt(self, amount, on):
        return Donation.objects.create(organization=self.org, donor=self.who, donor_name=self.who.name, amount=amount,
                                       donated_on=on, project=self.project, source_name="勸募")

    def month(self, amount, on):
        return Donation.objects.create(organization=self.org, donor=self.who, donor_name=self.who.name, amount=amount,
                                       donated_on=on, month_only=True, source_name="徵信")

    def decide(self):
        annual_lists.mark_all_duplicates()
        self.assertEqual(DuplicateReview.objects.filter(active=True).update(verdict="dup"), 1)
        annual_lists.mark_all_duplicates()

    def test_next_month_does_not_undo_this_month(self):
        rows = [self.receipt(a, self.end - timedelta(days=9)) for a in (2000, 200_000)]
        self.month(212_000, self.end)
        self.decide()
        want = {r.pk for r in rows}
        self.assertEqual(self.marked(), want)
        nxt = (self.end + timedelta(days=10)).replace(day=20)
        self.receipt(5000, nxt)
        self.month(7000, nxt)
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), want)

    def test_a_late_receipt_does_not_undo_the_decision(self):
        rows = [self.receipt(a, self.end - timedelta(days=9)) for a in (2000, 200_000)]
        self.month(212_000, self.end)
        self.decide()
        late = self.receipt(300, self.end - timedelta(days=2))
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), {r.pk for r in rows})
        self.assertNotIn(late.pk, self.marked())
        before = self.snapshot()
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.snapshot(), before)

    def test_changed_amount_goes_back_to_a_person(self):
        self.receipt(2000, self.end - timedelta(days=9))
        whole = self.month(212_000, self.end)
        self.decide()
        Donation.objects.filter(pk=whole.pk).update(amount=100_000)
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), set())
        self.assertTrue(DuplicateReview.objects.filter(active=True, verdict="").exists())


class CommandTests(CorrectionBase):
    def setUp(self):
        super().setUp()
        self.later = self.gift(self.holding, 1_000_000, days=19)
        annual_lists.mark_all_duplicates()
        row = DuplicateReview.objects.get(active=True)
        self.plan = {
            "verdicts": [{"org": self.org.pk, "key": row.key, "amount": row.amount, "verdict": "dup"}],
            "corrections": [{"donation": self.d.pk, "org": self.org.pk, "from": self.holding.pk, "amount": 1_000_000,
                             "on": self.day.isoformat(), "reason": "公告要終止"}],
            "expect": {"marked": 2, "unmarked": 0, "amount": 2_000_000},
        }

    def run_plan(self, *args):
        out = StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps(self.plan), encoding="utf-8")
            call_command("apply_corrections", "--plan", str(path), *args, stdout=out)
        return json.loads(out.getvalue())

    def everything(self):
        return self.snapshot(), list(DonationCorrection.objects.values())

    def test_dry_run_writes_nothing_then_write_matches(self):
        before = self.everything()
        dry = self.run_plan()
        self.assertEqual((dry["marked"], dry["unmarked"], dry["amount"]), (2, 0, 2_000_000))
        self.assertEqual(self.everything(), before)
        self.run_plan("--write")
        self.assertEqual(self.marked(), {self.d.pk, self.later.pk})
        with self.assertRaises(CommandError):  # 做過的不會再做一次
            self.run_plan("--write")

    def test_anything_different_writes_nothing(self):
        before = self.everything()
        for change in (lambda p: p["expect"].update(amount=1), lambda p: p["verdicts"][0].update(amount=5),
                       lambda p: p["corrections"][0].update(amount=5), lambda p: p["corrections"][0].update(reason=""),
                       lambda p: p["corrections"][0].update(to=self.sub.pk, to_name="別家"),
                       lambda p: p["verdicts"][0].update(verdict="hold")):
            good = json.dumps(self.plan)
            change(self.plan)
            with self.assertRaises(CommandError):
                self.run_plan("--write")
            self.plan = json.loads(good)
            self.assertEqual(self.everything(), before)

    def test_moving_to_the_real_donor_keeps_the_total(self):
        self.plan["corrections"][0].update(to=self.sub.pk, to_name=self.sub.name)
        self.plan["verdicts"] = []
        self.plan["expect"] = {"marked": 0, "unmarked": 0, "amount": 0}
        self.run_plan("--write")
        self.assertEqual(self.state(), [(self.sub.pk, 1_000_000, False), (self.holding.pk, 1_000_000, False)])
        self.assertFalse(DuplicateReview.objects.filter(active=True).exists())  # 不同公司，不再當成重發

    def test_confirmed_company_is_not_paired_with_a_sister_company(self):
        """改到投信名下之後，不再跟同集團產險、同一天前後、同金額的那筆配成「要看」。"""
        sister, real = self.donor("範例產物保險股份有限公司"), self.donor("範例投信股份有限公司")
        self.gift(sister, 1_000_000, INS_SOURCE_NAME, days=1)
        self.later.delete()
        self.plan["corrections"][0].update(to=real.pk, to_name=real.name)
        self.plan["verdicts"], self.plan["expect"] = [], {"marked": 0, "unmarked": 0, "amount": 0}
        self.run_plan("--write")
        self.assertFalse(DuplicateReview.objects.filter(active=True).exists())

    def test_second_source_of_the_real_donor_is_marked_later(self):
        """先改到實際捐款人名下，之後另一個來源也列到同一筆：照規則只算一次。"""
        life = self.donor(LIFE, INSURER_UBN)
        self.plan["corrections"][0].update(to=life.pk, to_name=life.name)
        self.plan["verdicts"], self.plan["expect"] = [], {"marked": 0, "unmarked": 0, "amount": 0}
        self.run_plan("--write")
        run_source(CrawlerSource.objects.get(key="insurer_donations"),
                   items=[insurer(self.org.ubn, amount=1_000_000, on=self.day + timedelta(days=9))])
        self.assertEqual(self.marked(), {self.d.pk})


class PlanExtrasTests(CorrectionBase):
    """第三批：新建捐款公司、補回被併掉的公告、合併捐款人，都在同一個交易裡。"""

    def plan(self, data, write=False):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            out = StringIO()
            call_command("apply_corrections", plan=str(path), write=write, stdout=out)
        return json.loads(out.getvalue())

    def fix(self, name):
        return {"donation": self.d.pk, "org": self.org.pk, "from": self.holding.pk, "amount": 1_000_000, "on": self.day.isoformat(),
                "to_name": name, "reason": "公告寫明"}

    def test_new_company_and_the_swallowed_notice(self):
        """兩家子公司同一天、同金額，以前只記成母公司一筆：一筆改到第一家，另一家補一筆。"""
        names = ["甲例證券股份有限公司", "乙例票券股份有限公司"]
        rec = CrawlRecord.objects.get()
        CrawlRecord.objects.filter(pk=rec.pk).update(payload={**rec.payload, "subject": f"代本公司之子公司{names[0]}公告捐贈"})
        other = CrawlRecord.objects.create(
            source=self.source, run=rec.run, kind="gift", ubn=rec.ubn, organization=self.org, external_id=rec.external_id,
            payload={**rec.payload, "subject": f"代本公司之子公司{names[1]}公告捐贈"}, source_url=rec.source_url,
            content_hash="second", status=CrawlRecord.Status.AUTO)
        data = {"new_donors": names, "corrections": [self.fix(names[0])],
                "reread": [{"record": other.pk, "org": self.org.pk, "donor": names[1], "amount": 1_000_000, "on": self.day.isoformat()}]}
        got = self.plan(data)
        self.assertEqual((got["marked"], got["unmarked"], got["amount"], got["created"]), (0, 0, 0, 1))
        self.assertFalse(Donor.objects.filter(name__in=names).exists())  # 試算不留東西
        self.plan(data | {"expect": {"marked": 0, "unmarked": 0, "amount": 0, "created": 1}}, write=True)
        want = [(names[1], 1_000_000), (names[0], 1_000_000)]
        self.assertEqual(sorted(Donation.objects.values_list("donor__name", "amount")), sorted(want))
        self.reread_all()
        self.assertEqual(sorted(Donation.objects.values_list("donor__name", "amount")), sorted(want))

    def test_merge_carries_the_human_decision_and_the_exclusion(self):
        """合併成正式名稱後，核對表的識別碼會變：「是同一筆」與「不計入」都要還在。"""
        later = self.gift(self.holding, 1_000_000, days=19)
        annual_lists.mark_duplicates({self.org.pk})
        DuplicateReview.objects.update(verdict="dup")
        self.correction()
        self.assertEqual(self.marked(), {self.d.pk, later.pk})
        CompanyESG.objects.all().delete()
        Donor.objects.filter(pk=self.holding.pk).update(ubn="")
        new = self.donor("臺灣範例控股商業銀行股份有限公司")
        data = {"merges": [{"source": self.holding.pk, "source_name": self.holding.name, "target": new.pk, "target_name": new.name}],
                "expect": {"marked": 0, "unmarked": 0, "amount": 0, "created": 0}}
        self.plan(data, write=True)
        self.assertEqual(self.marked(), {self.d.pk, later.pk})
        review = DuplicateReview.objects.get(verdict="dup")
        self.assertTrue(review.active and review.applied)
        self.assertEqual(DonationCorrection.objects.get().from_donor, new)
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), {self.d.pk, later.pk})

    def test_refuses_a_new_company_that_is_already_there(self):
        with self.assertRaises(CommandError):
            self.plan({"new_donors": [self.sub.name]})

    def test_subsidiaries_for_the_explanation_page(self):
        """不計入的寫明記在哪幾家；已經套用的更正可以補填，不動任何捐款。"""
        expect = {"expect": {"marked": 1, "unmarked": 0, "amount": 1_000_000, "created": 0}}
        fix = {k: v for k, v in self.fix("").items() if k != "to_name"}
        self.plan({"corrections": [fix], **expect}, write=True)
        c = DonationCorrection.objects.get()
        self.assertEqual(c.subsidiaries.count(), 0)
        before = self.state()
        row = {"correction": c.pk, "amount": 1_000_000, "subsidiaries": [self.sub.name]}
        zero = {"expect": {"marked": 0, "unmarked": 0, "amount": 0, "created": 0}}
        self.plan({"credited": [row]})
        self.assertEqual(c.subsidiaries.count(), 0)  # 試算不留東西
        self.plan({"credited": [row], **zero}, write=True)
        self.assertEqual(list(c.subsidiaries.all()), [self.sub])
        self.assertEqual(self.state(), before)
        for wrong in ({"amount": 5}, {"subsidiaries": ["沒有這家"]}, {"subsidiaries": [self.holding.name]}):
            with self.subTest(wrong), self.assertRaises(CommandError):
                self.plan({"credited": [row | wrong], **zero}, write=True)
        self.assertEqual(list(c.subsidiaries.all()), [self.sub])

    def test_subsidiary_must_be_the_company_it_moved_to(self):
        other = self.donor("別家公司股份有限公司")
        fix = self.fix(self.sub.name) | {"to": self.sub.pk}
        with self.assertRaises(CommandError):
            self.plan({"corrections": [fix | {"subsidiaries": [other.name]}]})
        self.plan({"corrections": [fix | {"subsidiaries": [self.sub.name]}],
                   "expect": {"marked": 0, "unmarked": 0, "amount": 0, "created": 0}}, write=True)
        self.assertEqual(list(DonationCorrection.objects.get().subsidiaries.all()), [self.sub])
