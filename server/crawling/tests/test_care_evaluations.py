"""LK-174 兒少安置機構評鑑：存檔、對不到也存、附設歸母法人、重跑不重複、管理員指定不被蓋、
不進裁罰也不動揭露指數、組織頁 API、後台列得出對不到的。"""

from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase
from npofile_crawler import care_evaluations as ce
from npofile_crawler.grants import OrgMatcher

from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRun
from orgs import scoring
from orgs.care_eval import rematch
from orgs.models import CareEvaluation, Organization, Penalty

FX = Path(__file__).resolve().parents[3] / "crawler" / "tests" / "fixtures" / "care_evaluations"


def items(orgs, grade_override=None):
    """107 年度 CSV 樣本（6 家）＋111 年度一覽表第 2 頁（序號 19～36，18 家）→ Item。"""
    m = OrgMatcher(orgs)
    out = []
    for row in ce.parse_csv((FX / "eval107.csv").read_bytes()):
        out.append(ce.to_item(row, m, ce.DATASET_107, ce.CSV_107))
    for row in ce.parse_pdf((FX / "eval111-page2.pdf").read_bytes(), 111, start=19):
        if grade_override and row.seq in grade_override:
            row.grade = grade_override[row.seq]
        out.append(ce.to_item(row, m, ce.KNOWN_NOTICES[111], "https://www.mohw.gov.tw/dl-88162.html"))
    return out


class CareEvaluationIngestTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key=ce.KEY)
        self.org = Organization.objects.create(ubn="72856004", name="財團法人基督教更生團契桃園市私立少年之家", city="桃園市")
        self.parent = Organization.objects.create(ubn="00985373", name="財團法人基督教更生團契", city="臺北市")
        Penalty.objects.create(organization=self.org, content="勞動局處分", authority="桃園市政府勞動局")
        self.orgs = list(Organization.objects.values_list("ubn", "name"))

    def test_auto_apply_unmatched_kept(self):
        self.assertTrue(self.source.auto_approve)
        run = run_source(self.source, items=items(self.orgs))
        self.assertEqual(run.status, CrawlRun.Status.SUCCESS, run.error)
        self.assertEqual((run.created, run.applied, run.failed, run.pending), (24, 24, 0, 0))
        self.assertEqual(CareEvaluation.objects.count(), 24)
        self.assertEqual(CareEvaluation.objects.filter(year=107).count(), 6)
        self.assertEqual(CareEvaluation.objects.filter(year=111).count(), 18)
        self.assertEqual(
            list(self.org.care_evaluations.order_by("year").values_list("year", "grade")), [(107, "甲"), (111, "乙")]
        )
        # 附設機構歸給母法人
        hl = CareEvaluation.objects.get(year=107, name__contains="信望愛少年學園")
        self.assertEqual(hl.organization, self.parent)
        self.assertEqual((hl.grade, hl.recheck, hl.recheck_passed), ("丙", True, True))
        self.assertEqual(CareEvaluation.objects.filter(organization__isnull=True).count(), 21)

    def test_not_a_penalty_and_scores_unchanged(self):
        self.org.refresh_from_db()
        before = (self.org.disclosure_level, scoring.levels(self.org), Penalty.objects.count())
        run_source(self.source, items=items(self.orgs))
        self.org.refresh_from_db()
        self.assertEqual((self.org.disclosure_level, scoring.levels(self.org), Penalty.objects.count()), before)

    def test_rerun_updates_same_row(self):
        run_source(self.source, items=items(self.orgs))
        run = run_source(self.source, items=items(self.orgs, {19: "甲"}))
        self.assertEqual(run.created, 1)  # 只有內容變了的那一筆是新紀錄
        self.assertEqual(CareEvaluation.objects.count(), 24)
        self.assertEqual(self.org.care_evaluations.get(year=111).grade, "甲")

    def test_admin_assignment_survives_recrawl_and_rematch(self):
        run_source(self.source, items=items(self.orgs))
        other = Organization.objects.create(ubn="33333333", name="財團法人勵馨社會福利事業基金會")
        ev = CareEvaluation.objects.get(year=107, name__contains="少年之家")
        ev.organization, ev.org_manual = other, True
        ev.save()
        run_source(self.source, items=items(self.orgs, {19: "丙"}))
        rematch()
        ev.refresh_from_db()
        self.assertEqual(ev.organization, other)

    def test_rematch_picks_up_new_org(self):
        run_source(self.source, items=items(self.orgs))
        Organization.objects.create(ubn="44444444", name="財團法人台灣兒童暨家庭扶助基金會")
        self.assertEqual(rematch(), 0)  # 樣本裡沒有家扶附設的機構
        Organization.objects.create(ubn="55555555", name="財團法人天主教善牧社會福利基金會")
        self.assertEqual(rematch(), 1)  # 111-29 善牧附設台南嬰兒之家
        self.assertEqual(CareEvaluation.objects.get(organization__ubn="55555555").year, 111)

    def test_org_api(self):
        run_source(self.source, items=items(self.orgs))
        data = self.client.get("/api/orgs/72856004").json()
        evals = data["care_evaluations"]
        self.assertEqual([(e["year"], e["grade"], e["grade_label"]) for e in evals], [(111, "乙", "乙等"), (107, "甲", "甲等")])
        self.assertEqual(evals[0]["source_url"], "https://www.mohw.gov.tw/cp-18-78203-1.html")
        self.assertEqual(evals[1]["source_url"], ce.DATASET_107)
        self.assertEqual(len(data["penalties"]), 1)  # 裁罰不受影響
        parent = self.client.get("/api/orgs/00985373").json()["care_evaluations"]
        # 樣本的 111 年度只有一覽表第 2 頁，信望愛少年學園（序號 74）不在裡面
        self.assertEqual([(e["year"], e["name"], e["recheck_passed"]) for e in parent],
                         [(107, "財團法人基督教更生團契附設花蓮縣私立信望愛少年學園", True)])


class AdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@example.com", "pw")
        self.client.force_login(self.admin)
        run_source(CrawlerSource.objects.get(key=ce.KEY), items=items([]))

    def test_changelist_unmatched(self):
        url = "/admin/orgs/careevaluation/"
        self.assertEqual(self.client.get(url).status_code, 200)
        resp = self.client.get(url + "?matched=no")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "臺北市選擇家園")

    def test_manual_assign_sets_flag(self):
        org = Organization.objects.create(ubn="55555555", name="財團法人手動指定基金會")
        ev = CareEvaluation.objects.first()
        url = f"/admin/orgs/careevaluation/{ev.pk}/change/"
        self.assertEqual(self.client.get(url).status_code, 200)
        resp = self.client.post(url, {"organization": org.pk})
        self.assertEqual(resp.status_code, 302, resp.content[:2000])
        ev.refresh_from_db()
        self.assertEqual(ev.organization, org)
        self.assertTrue(ev.org_manual)
