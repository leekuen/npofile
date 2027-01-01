"""LK-357 跨來源判重：規則、預設關閉、合併後不加倍也不再長出來、人的決定不被重算蓋掉、付費名單 CSV。名稱都是虛構的。"""

import json
import tempfile
from datetime import date, timedelta
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase
from npofile_crawler.corporate_gifts import INS_PAGE, INS_SOURCE_NAME, MOPS_PAGE, MOPS_SOURCE_NAME

from crawling.ingest import run_source
from crawling.models import CrawlerSource
from crawling.tests.test_corporate_gifts import INSURER_UBN, insurer, mops
from orgs import annual_lists, cross_source, donor_merge, funder_export, period
from orgs.cross_source import INS, MOHW, MOPS, MONTHLY, PAY, RECEIVE, REVIEW, SURE, Row
from orgs.models import (
    AnnualDonorList,
    DedupeSwitch,
    Donation,
    Donor,
    DonorAlias,
    DonorMergeCandidate,
    DuplicateReview,
    Organization,
)

LIFE = "範例人壽保險股份有限公司"
D = date(2025, 6, 10)


class RuleTests(SimpleTestCase):
    """規則本身：不碰資料庫。"""

    def setUp(self):
        self.n = 0
        self.donors = {}

    def row(self, kind, amount, on=D, name=LIFE, year=None, ubn="", duplicate=False):
        self.n += 1
        return Row(id=self.n, donor_id=self.donors.setdefault(name, len(self.donors) + 1), name=name, ubn=ubn,
                   donor_kind="company", amount=amount, on=on, year=year or on.year - 1911, kind=kind, duplicate=duplicate)

    def find(self, *rows):
        cross_source.Entities().fill(list(rows))
        return [(m.level, [r.id for r in m.marked], [r.id for r in m.kept]) for m in cross_source.find_matches(list(rows))]

    def test_short_name_announcement_and_insurer_table_is_one_gift(self):
        a, b = self.row(MOPS, 500, name="範例人壽"), self.row(INS, 500, on=D + timedelta(days=9))
        self.assertEqual(self.find(a, b), [(SURE, [a.id], [b.id])])

    def test_date_gap_boundaries(self):
        for days, want in ((31, [SURE]), (32, [REVIEW]), (186, [REVIEW]), (187, [])):
            with self.subTest(days=days):
                found = self.find(self.row(MOPS, 500), self.row(INS, 500, on=D + timedelta(days=days)))
                self.assertEqual([x[0] for x in found], want)

    def test_group_companies_giving_the_same_amount_are_not_duplicates(self):
        rows = [self.row(kind, 1_000_000, name=name) for name in ("甲乙銀行股份有限公司", "丙丁證券股份有限公司", "戊己投信股份有限公司")
                for kind in (MOPS,)]
        self.assertEqual(self.find(*rows), [])

    def test_two_against_one_only_removes_one(self):
        rows = [self.row(MOPS, 500), self.row(MOPS, 500, on=D + timedelta(days=60)), self.row(INS, 500)]
        sure = [m for m in self.find(*rows) if m[0] == SURE]
        self.assertEqual(sure, [(SURE, [1], [3])])

    def test_same_table_same_day_same_amount_stays_two(self):
        self.assertEqual(self.find(self.row(INS, 500), self.row(INS, 500)), [])

    def test_annual_list_matches_by_year_and_crossing_year_end_needs_a_person(self):
        self.assertEqual([m[0] for m in self.find(self.row(MOPS, 500), self.row(RECEIVE, 500, on=None, year=114))], [SURE])
        late = self.row(MOPS, 700, on=date(2024, 12, 20))
        self.assertEqual([m[0] for m in self.find(late, self.row(RECEIVE, 700, on=None, year=114))], [REVIEW])

    def test_monthly_statement_needs_the_same_month(self):
        end = date(2025, 6, 30)
        self.assertEqual([m[0] for m in self.find(self.row(MONTHLY, 500, on=end), self.row(MOHW, 500))], [SURE])
        self.assertEqual(self.find(self.row(MONTHLY, 500, on=end), self.row(MOHW, 500, on=date(2025, 7, 1))), [])

    def test_installments_adding_up_exactly(self):
        parts = [self.row(MOHW, 300), self.row(MOHW, 200, on=D + timedelta(days=90))]
        whole = self.row(RECEIVE, 500, on=None, year=114)
        self.assertEqual(self.find(*parts, whole), [(SURE, [whole.id], [1, 2])])

    def test_installments_of_an_announcement_need_a_person(self):
        rows = [self.row(INS, 300), self.row(INS, 200, on=D + timedelta(days=90)), self.row(MOPS, 500)]
        self.assertEqual([m[0] for m in self.find(*rows)], [REVIEW])

    def test_partial_overlap_keeps_the_bigger_side(self):
        small, big = self.row(MOHW, 300), self.row(RECEIVE, 900, on=None, year=114)
        self.assertEqual(self.find(small, big), [(REVIEW, [small.id], [big.id])])

    def test_masked_names_are_not_taken_as_the_same_company(self):
        a = self.row(MOPS, 500, name="範OO投資有限公司")
        b = self.row(INS, 500, name="範OO投資股份有限公司")
        self.assertFalse([m for m in self.find(a, b) if m[0] == SURE])

    def test_row_already_marked_by_annual_lists_uses_up_its_twin(self):
        rows = [self.row(RECEIVE, 500, on=None, year=114), self.row(PAY, 500, on=None, year=114, duplicate=True)]
        self.assertEqual(self.find(*rows), [])

    def test_key_survives_new_ids_and_short_names(self):
        def key():
            rows = [self.row(MOPS, 500, name="範例人壽"), self.row(INS, 500)]
            cross_source.Entities().fill(rows)
            return cross_source.find_matches(rows)[0].key

        self.assertEqual(key(), key())


class Base(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn="00000041", name="財團法人範例企業基金會")
        self.day = period.today() - timedelta(days=60)
        self.year = self.day.year - 1911

    def donor(self, name, ubn="", **kw):
        return Donor.objects.create(name=name, kind=kw.pop("kind", Donor.Kind.COMPANY), ubn=ubn, **kw)

    def gift(self, donor, amount, source=MOPS_SOURCE_NAME, days=0, org=None, **kw):
        on = self.day + timedelta(days=days)
        org = org or self.org
        return Donation.objects.create(
            organization=org, donor=donor, donor_name=donor.name, amount=amount, donated_on=on, source_name=source,
            source_url=MOPS_PAGE if source == MOPS_SOURCE_NAME else INS_PAGE.format(uid="1"),
            external_id=f"{donor.pk}|{org.pk}|{on.isoformat()}|{amount}", **kw)

    def listed(self, donor, amount, org=None, direction="receive"):
        org = org or self.org
        lst, _ = AnnualDonorList.objects.get_or_create(
            organization=org, url=f"https://example.org/{direction}.pdf", defaults={"year": self.year, "direction": direction})
        return Donation.objects.create(organization=org, donor=donor, donor_name=donor.name, amount=amount, year=self.year,
                                       annual_list=lst, source_name="年度清冊")

    def pair(self, amount=500_000):
        """同一筆被重大訊息（簡稱）和保險業捐贈表（全名）各收一次。"""
        self.short, self.full = self.donor("範例人壽"), self.donor(LIFE, INSURER_UBN)
        return self.gift(self.short, amount), self.gift(self.full, amount, INS_SOURCE_NAME, days=5)

    def turn_on(self):
        DedupeSwitch.objects.update_or_create(pk=1, defaults={"enabled": True})

    def marked(self):
        return set(Donation.objects.filter(duplicate=True).values_list("pk", flat=True))

    def snapshot(self):
        return [list(m.objects.order_by("pk").values()) for m in
                (Donor, Donation, DuplicateReview, DonorAlias, DonorMergeCandidate, DedupeSwitch)]


class OffByDefaultTests(Base):
    """沒打開之前：部署、每日重算、匯入都不會跨來源標記，也不會合併。"""

    def test_fresh_database_is_off(self):
        self.assertFalse(DedupeSwitch.is_on())
        self.assertFalse(DedupeSwitch.objects.exists())

    def test_daily_recompute_changes_nothing_across_sources(self):
        self.pair()
        before = self.snapshot()
        call_command("recompute_scores", stdout=StringIO())
        annual_lists.mark_duplicates({self.org.pk})
        self.assertEqual(self.snapshot(), before)

    def test_annual_list_dedupe_still_works_and_ignores_other_sources(self):
        full = self.donor(LIFE, INSURER_UBN)
        self.gift(full, 500_000)
        kept, dup = self.listed(full, 500_000), self.listed(full, 500_000, direction="pay")
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), {dup.pk})
        self.assertFalse(DuplicateReview.objects.exists())
        self.assertFalse(Donation.objects.get(pk=kept.pk).duplicate)

    def test_import_does_not_mark_or_use_aliases(self):
        full = self.donor(LIFE, INSURER_UBN)
        DonorAlias.objects.create(name="範例人壽", name_key="範例人壽", donor=full)
        self.gift(full, 700_000, INS_SOURCE_NAME)
        run_source(CrawlerSource.objects.get(key="mops_donations"),
                   items=[mops(self.org.ubn, amount=700_000, on=self.day, subsidiary="範例人壽", code="9999")])
        self.assertTrue(Donor.objects.filter(name="範例人壽").exists())
        self.assertEqual((self.marked(), DuplicateReview.objects.count()), (set(), 0))

    def test_deciding_in_admin_while_off_does_not_mark(self):
        a, _ = self.pair()
        row = DuplicateReview.objects.create(organization=self.org, key="x", level="review", rule="r", donor_name="n", amount=1,
                                             marked_ids=[a.pk], marked_text="", kept_text="")
        user = get_user_model().objects.create_superuser("boss", "boss@example.org", "x")
        self.client.force_login(user)
        self.client.post("/admin/orgs/duplicatereview/", {"action": "same", "_selected_action": [row.pk]})
        row.refresh_from_db()
        self.assertEqual(row.verdict, "dup")
        self.assertEqual(self.marked(), set())


class SwitchedOnTests(Base):
    def setUp(self):
        super().setUp()
        self.turn_on()

    def review(self):
        return DuplicateReview.objects.get(active=True)

    def test_marks_once_and_records_why(self):
        a, b = self.pair()
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), {a.pk})
        row = self.review()
        self.assertEqual((row.marked_ids, row.kept_ids, row.rule, row.applied), ([a.pk], [b.pk], "同額，日期差 5 天", True))
        self.assertIn("重大訊息", row.marked_text)

    def test_recompute_is_stable(self):
        self.pair()
        annual_lists.mark_all_duplicates()
        before = self.snapshot()
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.snapshot(), before)

    def test_mark_is_removed_when_the_other_source_disappears(self):
        _, b = self.pair()
        annual_lists.mark_all_duplicates()
        b.delete()
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), set())
        self.assertFalse(DuplicateReview.objects.filter(active=True).exists())

    def test_people_decide_and_recompute_keeps_it(self):
        a, _ = self.pair()
        annual_lists.mark_all_duplicates()
        for verdict, want in (("diff", set()), ("hold", set()), ("dup", {a.pk})):
            DuplicateReview.objects.update(verdict=verdict)
            annual_lists.mark_all_duplicates()
            self.assertEqual(self.marked(), want, verdict)

    def test_decision_survives_the_list_being_reloaded(self):
        full = self.donor(LIFE, INSURER_UBN)
        self.gift(full, 500_000)
        old = self.listed(full, 500_000)
        annual_lists.mark_all_duplicates()
        DuplicateReview.objects.update(verdict="diff")
        old.delete()  # 清冊重讀：舊的刪掉、重建
        annual_lists.mark_all_duplicates()
        self.listed(full, 500_000)
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), set())
        self.assertEqual(self.review().verdict, "diff")

    def test_review_level_waits_for_a_person(self):
        self.short, self.full = self.donor("範例人壽"), self.donor(LIFE, INSURER_UBN)
        a = self.gift(self.short, 500_000, days=-100)
        self.gift(self.full, 500_000, INS_SOURCE_NAME)
        annual_lists.mark_all_duplicates()
        self.assertEqual((self.review().level, self.marked()), ("review", set()))
        user = get_user_model().objects.create_superuser("boss", "boss@example.org", "x")
        self.client.force_login(user)
        page = self.client.get("/admin/orgs/duplicatereview/")
        self.assertContains(page, "保險業捐贈表")
        self.assertContains(page, f"/admin/orgs/donation/{a.pk}/change/")
        self.assertEqual(self.client.get(f"/admin/orgs/duplicatereview/{self.review().pk}/change/").status_code, 200)
        self.client.post("/admin/orgs/duplicatereview/", {"action": "same", "_selected_action": [self.review().pk]})
        self.assertEqual(self.marked(), {a.pk})
        self.assertEqual(self.review().decided_by, user)

    def test_hidden_donor_is_left_alone(self):
        self.pair()
        Donor.objects.filter(pk=self.short.pk).update(hidden=True)
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), set())

    def test_importing_the_second_source_marks_right_away(self):
        self.short = self.donor("範例人壽")
        a = self.gift(self.short, 600_000)
        run_source(CrawlerSource.objects.get(key="insurer_donations"),
                   items=[insurer(self.org.ubn, amount=600_000, on=self.day + timedelta(days=3))])
        self.assertEqual(self.marked(), {a.pk})

    def test_import_uses_alias_and_rereading_old_announcement_adds_nothing(self):
        source = CrawlerSource.objects.get(key="mops_donations")
        full = self.donor(LIFE, INSURER_UBN)
        item = lambda ext, days=0: mops(self.org.ubn, amount=800_000, on=self.day + timedelta(days=days),  # noqa: E731
                                        subsidiary="範例人壽（舊名）", code="9999", ext=ext)
        run_source(source, items=[item("a")])
        gone = Donor.objects.get(name__startswith="範例人壽(舊名")
        c = DonorMergeCandidate.objects.create(source=gone, source_old_id=gone.pk, source_name=gone.name, target=full, rule="x")
        donor_merge.merge_candidate(c)
        from crawling.ingest import apply_records
        from crawling.models import CrawlRecord

        apply_records(list(CrawlRecord.objects.all()), CrawlRecord.Status.APPROVED)  # 舊公告重讀
        self.assertEqual(Donation.objects.count(), 1)
        run_source(source, items=[item("b", days=-200)])  # 同名的新公告
        self.assertEqual(set(Donation.objects.values_list("donor_id", flat=True)), {full.pk})
        self.assertFalse(Donor.objects.filter(name__startswith="範例人壽(舊名").exists())

    def test_subsidiary_short_name_goes_to_the_only_full_name(self):
        full = self.donor(LIFE, INSURER_UBN)
        run_source(CrawlerSource.objects.get(key="mops_donations"),
                   items=[mops(self.org.ubn, on=self.day, subsidiary="範例人壽", code="9999")])
        self.assertEqual(Donation.objects.get().donor, full)


class AliasSurvivesRenamingTests(Base):
    def test_tidying_names_keeps_the_alias(self):
        """日後名稱規則改了跑 `merge_donors`：被合掉的那位身上的別名要改掛到留下的，不能跟著刪掉。"""
        keep = Donor.objects.create(name="臺灣範例股份有限公司", kind=Donor.Kind.COMPANY, ubn="12345675")
        gone = Donor.objects.create(name="範例暫名", kind=Donor.Kind.COMPANY)
        Donor.objects.filter(pk=gone.pk).update(name="台灣範例(股)公司", name_key="舊規則的比對名稱")
        DonorAlias.objects.create(name="範例舊名", name_key="範例舊名", donor=gone)
        donor_merge.merge_donors(Donor, Donation)
        self.assertFalse(Donor.objects.filter(pk=gone.pk).exists())
        self.assertEqual(DonorAlias.objects.get(name="範例舊名").donor_id, keep.pk)


def expect(marked: int, amount: int) -> dict:
    return {"marked": marked, "amount": amount, "annual_to_mark": 0, "annual_to_unmark": 0}


class ApplyCommandTests(Base):
    def plan(self, **data):
        f = Path(tempfile.mkdtemp()) / "plan.json"
        f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return str(f)

    def simulate(self, **data):
        out = StringIO()
        call_command("apply_dedupe", plan=self.plan(**data), stdout=out)
        return json.loads(out.getvalue())

    def merges(self):
        return [{"source": self.short.pk, "source_name": self.short.name, "target": self.full.pk, "target_name": self.full.name}]

    def test_simulation_writes_nothing(self):
        self.pair()
        before = self.snapshot()
        r = self.simulate(merges=self.merges())
        self.assertEqual((r["marked"], r["amount"]), (1, 500_000))
        self.assertEqual(self.snapshot(), before)

    def test_write_merges_marks_and_turns_on_together(self):
        a, b = self.pair()
        call_command("apply_dedupe", plan=self.plan(merges=self.merges(), expect=expect(1, 500_000)), write=True, stdout=StringIO())
        self.assertTrue(DedupeSwitch.is_on())
        self.assertFalse(Donor.objects.filter(name="範例人壽").exists())
        self.assertEqual(self.marked(), {a.pk})
        self.assertEqual(Donation.objects.filter(donor=self.full).count(), 2)
        self.assertEqual(DonorAlias.objects.get().donor, self.full)
        self.assertEqual(donor_merge.merged_into(DonorMergeCandidate.objects.get().source_old_id), self.full.pk)
        call_command("apply_dedupe", off=True, write=True, stdout=StringIO())
        self.assertEqual((self.marked(), DedupeSwitch.is_on()), (set(), False))

    def test_anything_different_from_the_list_writes_nothing(self):
        self.pair()
        ok = expect(1, 500_000)
        wrong_name = [{**self.merges()[0], "source_name": "別的名稱"}]
        for data in ({"merges": self.merges(), "expect": expect(2, 500_000)}, {"merges": self.merges()},
                     {"merges": wrong_name, "expect": ok}, {"merges": self.merges(), "holds": [[self.org.pk, "沒有這對"]], "expect": ok}):
            before = self.snapshot()
            with self.assertRaises(CommandError):
                call_command("apply_dedupe", plan=self.plan(**data), write=True, stdout=StringIO())
            self.assertEqual(self.snapshot(), before)

    def test_unverified_pairs_are_held(self):
        self.pair()
        key = self.simulate(merges=self.merges())["pairs"][0]["key"]
        call_command("apply_dedupe", write=True, stdout=StringIO(), plan=self.plan(
            merges=self.merges(), holds=[[self.org.pk, key]], expect=expect(0, 0)))
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), set())
        self.assertEqual(DuplicateReview.objects.get().verdict, "hold")

    def test_the_kept_name_becomes_the_registered_one(self):
        """保留的那位原本寫著分公司：合併後改成登記全名，原本的名稱留成別名，總額才不會掛在分公司名下。"""
        self.pair()
        branch = f"{self.full.name}彰化分公司"
        Donor.objects.filter(pk=self.full.pk).update(name=branch, name_key=branch)
        self.full.refresh_from_db()
        renames = [{"donor": self.full.pk, "name": branch, "to": LIFE}]
        result = self.simulate(merges=self.merges(), renames=renames)
        self.assertEqual((result["marked"], result["renames"]), (1, 1))
        call_command("apply_dedupe", plan=self.plan(merges=self.merges(), renames=renames, expect=expect(1, 500_000)), write=True,
                     stdout=StringIO())
        self.full.refresh_from_db()
        self.assertEqual(self.full.name, LIFE)
        self.assertEqual({a.name: a.donor_id for a in DonorAlias.objects.all()},
                         {branch: self.full.pk, "範例人壽": self.full.pk})

    def test_a_name_that_belongs_to_someone_else_is_refused(self):
        self.pair()
        other = Donor.objects.create(name="另一家股份有限公司", kind=Donor.Kind.COMPANY)
        for rename in ({"donor": self.full.pk, "name": self.full.name, "to": other.name},
                       {"donor": self.full.pk, "name": "現在不是這個名稱", "to": "新名稱股份有限公司"},
                       {"donor": other.pk, "name": other.name, "to": "沒有要合併的股份有限公司"}):
            before = self.snapshot()
            with self.assertRaises(CommandError):
                self.simulate(merges=self.merges(), renames=[rename])
            self.assertEqual(self.snapshot(), before)

    def test_two_different_ubns_are_refused(self):
        self.pair()
        Donor.objects.filter(pk=self.short.pk).update(ubn="12345678")
        with self.assertRaises(CommandError):
            self.simulate(merges=self.merges())


class FunderCsvTests(Base):
    """付費名單不收重大訊息與保險業表：留下的剛好是那兩種時，被標掉的清冊那筆要算回來，捐款才不會整個消失。"""

    def test_gift_kept_only_in_an_excluded_source_still_counts_once(self):
        self.turn_on()
        full = self.donor(LIFE, INSURER_UBN)
        self.gift(full, 500_000, INS_SOURCE_NAME)
        listed = self.listed(full, 500_000)
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), {listed.pk})
        self.assertIn(listed.pk, set(funder_export._donations().values_list("pk", flat=True)))

    def test_duplicate_with_a_sellable_twin_stays_out(self):
        self.turn_on()
        full = self.donor(LIFE, INSURER_UBN)
        a = self.gift(full, 500_000)
        self.listed(full, 500_000)
        annual_lists.mark_all_duplicates()
        self.assertEqual(self.marked(), {a.pk})
        self.assertNotIn(a.pk, set(funder_export._donations().values_list("pk", flat=True)))
