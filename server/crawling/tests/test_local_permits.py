"""LK-170：地方政府核准的勸募活動（臺北市社會局）。"""

from datetime import date

from django.test import TestCase
from npofile_crawler.items import Item

from crawling.ingest import rematch_pending, run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs import scoring
from orgs.models import AnnualFundraising, Organization, Project

AUTH = "臺北市政府社會局"


def roc_now():
    return scoring.today().year - 1911


def ad(roc, month=1, day=1):
    return date(roc + 1911, month, day)


def local_item(ubn, digits, name="無盡之愛", start=None, end=None, raised=None, org_name="國際人道建築與教育協會", **kw):
    y = roc_now() - 1
    data = {"org_name": org_name, "name": name, "permit_no": f"北市社團字第{digits}號",
            "start_date": start or ad(y, 2, 1), "end_date": end or ad(y, 11, 30), "raised": raised,
            "authority": AUTH, "channel": "permit", **kw}
    return Item(kind="project", ubn=ubn, external_id=f"tpe-{digits}", source_url="https://dosw.gov.taipei/x", data=data)


class LocalPermitIngestTests(TestCase):
    def setUp(self):
        self.src = CrawlerSource.objects.get(key="tpe_permits")
        self.org = Organization.objects.create(ubn="88198702", name="社團法人國際人道建築與教育協會", org_type="社團法人",
                                               registered_address="臺北市", phone="02", purposes="人道援助")

    def test_local_activity_is_stored_and_counted(self):
        run_source(self.src, items=[local_item("88198702", "1123169168", raised=11_373_188),
                                    local_item("88198702", "1133180607", name="無盡之愛II", raised=None)])
        p = Project.objects.get(external_id="tpe-1123169168")
        self.assertEqual((p.authority, p.permit_no, p.raised), (AUTH, "北市社團字第1123169168號", 11_373_188))
        self.assertIsNone(Project.objects.get(external_id="tpe-1133180607").raised)  # 0／空白＝未提供
        self.org.refresh_from_db()
        self.assertEqual(self.org.public_raised_5y, 11_373_188)  # 未提供的不算
        lv = scoring.levels(self.org)
        checks = {c["key"]: c for c in lv["layers"][1]["checks"]}
        self.assertTrue(checks["activity"]["met"])
        self.assertTrue(checks["results_filed"]["met"])  # 地方活動沒有備查資訊，不拿來扣

    def test_local_raised_adds_to_mohw_annual_and_trend(self):
        y = roc_now() - 1
        AnnualFundraising.objects.create(organization=self.org, year=y, raised=1000, source_name="衛福部")
        run_source(self.src, items=[local_item("88198702", "1123169168", raised=500)])
        self.org.refresh_from_db()
        self.assertEqual(self.org.public_raised_5y, 1500)
        trend = scoring.donation_trend(list(self.org.annual_records.all()), list(self.org.projects.all()), [])
        self.assertEqual(next(r for r in trend if r["year"] == y)["permit"], 1500)

    def test_same_activity_already_in_mohw_is_skipped(self):
        y = roc_now() - 1
        Project.objects.create(organization=self.org, name="「無盡之愛」", source_name="衛生福利部公益勸募管理系統",
                               external_id="9", start_date=ad(y, 2, 1), end_date=ad(y, 11, 30), raised=800)
        Project.objects.create(organization=self.org, name="別的名字", source_name="衛生福利部公益勸募管理系統",
                               external_id="10", permit_no="臺北市政府社會局北市社團字第1133180607號")
        run_source(self.src, items=[local_item("88198702", "1123169168"),  # 同期間同名
                                    local_item("88198702", "1133180607", name="無盡之愛II"),  # 同文號
                                    local_item("88198702", "1113147642", name="愛無國界")])
        self.assertEqual(list(Project.objects.exclude(authority="").values_list("external_id", flat=True)), ["tpe-1113147642"])
        notes = CrawlRecord.objects.filter(source=self.src, review_note__contains="重複").count()
        self.assertEqual(notes, 2)

    def test_unmatched_name_waits_then_rematches(self):
        run_source(self.src, items=[local_item("", "1123000001", org_name="台北市自閉症家長協會")])
        rec = CrawlRecord.objects.get(source=self.src)
        self.assertEqual((rec.status, rec.ubn), (CrawlRecord.Status.PENDING, ""))
        self.assertFalse(Project.objects.filter(external_id="tpe-1123000001").exists())
        Organization.objects.create(ubn="11112222", name="社團法人台北市自閉症家長協會")
        self.assertEqual(rematch_pending()["project"], (1, 1))
        self.assertTrue(Project.objects.filter(organization__ubn="11112222", external_id="tpe-1123000001").exists())


class SameActivityTests(TestCase):
    def setUp(self):
        self.src = CrawlerSource.objects.get(key="tpe_permits")
        self.org = Organization.objects.create(ubn="77791847", name="社團法人台灣運動好事協會")
        y = roc_now() - 1
        Project.objects.create(organization=self.org, name="運動做好事，Empower Youth Through Sports！",
                               source_name="衛生福利部公益勸募管理系統", external_id="1", permit_no="北市社團字第1133217666號",
                               start_date=ad(y, 1, 1), end_date=ad(y, 12, 31), raised=690232)

    def run_one(self, **kw):
        y = roc_now() - 1
        run_source(self.src, items=[local_item("77791847", "1133179659", start=ad(y, 1, 1), end=ad(y, 12, 31), **kw)])
        return Project.objects.filter(external_id="tpe-1133179659").exists()

    def test_name_with_year_prefix_is_same(self):
        self.assertFalse(self.run_one(name="114年度「運動做好事，Empower Youth Through Sports！」"))

    def test_same_raised_same_period_is_same(self):
        self.assertFalse(self.run_one(name="完全不同的名字", raised=690232))

    def test_different_activity_same_period_is_kept(self):
        self.assertTrue(self.run_one(name="完全不同的名字", raised=1000))

    def test_mohw_listing_later_removes_local_twin(self):
        self.assertTrue(self.run_one(name="完全不同的名字", raised=1000))
        mohw = CrawlerSource.objects.get(key="mohw_activities")
        y = roc_now() - 1
        run_source(mohw, items=[Item(kind="project", ubn="77791847", external_id="99", data={
            "name": "後來衛福部也收了", "permit_no": "臺北市政府社會局北市社團字第1133179659號",
            "start_date": ad(y, 1, 1), "end_date": ad(y, 12, 31), "raised": 1000})])
        self.assertFalse(Project.objects.filter(external_id="tpe-1133179659").exists())
        self.assertTrue(Project.objects.filter(external_id="99").exists())
