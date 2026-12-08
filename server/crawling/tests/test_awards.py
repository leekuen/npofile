"""LK-260 獲獎紀錄：存檔、對不到也存、重跑不重複、管理員指定不被蓋、不動揭露指數、組織頁 API、後台列得出對不到的。"""

from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase
from npofile_crawler import awards as aw
from npofile_crawler.grants import OrgMatcher

from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRun
from orgs import scoring
from orgs.awards import rematch
from orgs.models import Organization, OrgAward

FX = Path(__file__).resolve().parents[3] / "crawler" / "tests" / "fixtures" / "awards"


def items(orgs, level_override=None):
    """104 年樣本 3 列（台灣農學會、中華民國農民團體幹部聯合訓練協會、臺灣建築學會）＋112 年 3 列（水中運動協會、自閉症總會、紅十字會）＋人工名單 2 列 → Item。"""
    m = OrgMatcher(orgs, loose_prefix=True)
    rows = aw.parse_social_csv((FX / "social104.csv").read_bytes(), None, aw.DATASET_PAGE.format(id=45434), "https://x/104")
    rows += aw.parse_social_csv((FX / "social112.csv").read_bytes(), 112, aw.DATASET_PAGE.format(id=170198), "https://x/112")
    rows += aw.parse_curated((FX / "curated.csv").read_text(encoding="utf-8"))
    if level_override:
        for r in rows:
            r.award_name = level_override.get(r.name, r.award_name)
    return [aw.to_item(r, m) for r in rows]


class AwardIngestTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key=aw.KEY)
        self.org = Organization.objects.create(ubn="33333333", name="財團法人罕見疾病基金會", city="臺北市")
        self.trail = Organization.objects.create(ubn="44444444", name="社團法人台灣千里步道協會", city="臺北市")
        self.orgs = list(Organization.objects.values_list("ubn", "name"))

    def test_auto_apply_unmatched_kept(self):
        self.assertTrue(self.source.auto_approve)
        run = run_source(self.source, items=items(self.orgs))
        self.assertEqual(run.status, CrawlRun.Status.SUCCESS, run.error)
        self.assertEqual((run.created, run.applied, run.failed, run.pending), (8, 8, 0, 0))
        self.assertEqual(OrgAward.objects.count(), 8)
        self.assertEqual(OrgAward.objects.filter(award=aw.SOCIAL_AWARD, year=112).count(), 3)
        self.assertEqual(list(self.org.awards.values_list("award", "year")), [("chuanshan", 113)])
        # 名單沒寫「社團法人」也對得到（只有一家）
        self.assertEqual(self.trail.awards.get().level, "非營利組織組 大型")
        self.assertEqual(OrgAward.objects.filter(organization__isnull=True).count(), 6)

    def test_scores_unchanged(self):
        self.org.refresh_from_db()
        before = (self.org.disclosure_level, scoring.levels(self.org))
        run_source(self.source, items=items(self.orgs))
        self.org.refresh_from_db()
        self.assertEqual((self.org.disclosure_level, scoring.levels(self.org)), before)

    def test_rerun_updates_same_row(self):
        run_source(self.source, items=items(self.orgs))
        run = run_source(self.source, items=items(self.orgs, {"財團法人罕見疾病基金會": "第十屆傳善獎（更正）"}))
        self.assertEqual(run.created, 1)
        self.assertEqual(OrgAward.objects.count(), 8)
        self.assertEqual(self.org.awards.get().award_name, "第十屆傳善獎（更正）")

    def test_admin_assignment_survives_recrawl_and_rematch(self):
        run_source(self.source, items=items(self.orgs))
        a = OrgAward.objects.get(organization=self.org)
        a.organization, a.org_manual = self.trail, True
        a.save()
        run_source(self.source, items=items(self.orgs, {"財團法人罕見疾病基金會": "改名"}))
        rematch()
        a.refresh_from_db()
        self.assertEqual(a.organization, self.trail)

    def test_rematch_picks_up_new_org(self):
        run_source(self.source, items=items(self.orgs))
        Organization.objects.create(ubn="55555555", name="社團法人臺灣建築學會")
        self.assertEqual(rematch(), 1)  # 104 年優等
        self.assertEqual(OrgAward.objects.get(organization__ubn="55555555").year, 104)

    def test_rematch_same_name_cancelled_skipped(self):
        run_source(self.source, items=items(self.orgs))
        dead = Organization.objects.create(ubn="66666666", name="財團法人罕見疾病基金會", status=Organization.Status.CANCELLED)
        self.assertEqual(rematch(), 0)  # 同名另一家已註銷：仍掛營運中那家
        dead.status = Organization.Status.ACTIVE
        dead.save()
        self.assertEqual(rematch(), 1)  # 兩家都營運中：分不出來，拿掉
        self.assertFalse(OrgAward.objects.filter(award="chuanshan", organization__isnull=False).exists())

    def test_org_api(self):
        run_source(self.source, items=items(self.orgs))
        data = self.client.get("/api/orgs/33333333").json()
        self.assertEqual([(x["year"], x["award_name"], x["level"]) for x in data["awards"]],
                         [(113, "第十屆傳善獎", "得獎")])
        self.assertEqual(data["awards"][0]["source_url"], "https://example.org/chuanshan-10")
        self.assertEqual(self.client.get("/api/orgs/44444444").json()["awards"][0]["name"], "台灣千里步道協會")


class AdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@example.com", "pw")
        self.client.force_login(self.admin)
        run_source(CrawlerSource.objects.get(key=aw.KEY), items=items([]))

    def test_changelist_unmatched(self):
        url = "/admin/orgs/orgaward/"
        self.assertEqual(self.client.get(url).status_code, 200)
        resp = self.client.get(url + "?matched=no")
        self.assertContains(resp, "臺灣建築學會")

    def test_manual_assign_sets_flag(self):
        org = Organization.objects.create(ubn="55555555", name="財團法人手動指定基金會")
        a = OrgAward.objects.first()
        url = f"/admin/orgs/orgaward/{a.pk}/change/"
        self.assertEqual(self.client.get(url).status_code, 200)
        resp = self.client.post(url, {"organization": org.pk})
        self.assertEqual(resp.status_code, 302, resp.content[:2000])
        a.refresh_from_db()
        self.assertEqual(a.organization, org)
        self.assertTrue(a.org_manual)
