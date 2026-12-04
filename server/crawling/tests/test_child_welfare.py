"""LK-172 社家署兒少法裁罰專區：附設機構對回母法人上架、對不上進「對不上組織」、人名不存、已抓的不重抓、
類別與等級、API、既有裁罰不受影響、對不上的事後建了組織能重新對上。"""

from datetime import date
from pathlib import Path

from django.test import TestCase
from npofile_crawler import child_welfare
from npofile_crawler.sources import SOURCES

from crawling import ingest
from crawling.ingest import ensure_sources, rematch_pending_penalties, run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs.models import Organization, Penalty

FX = Path(__file__).resolve().parents[3] / "crawler" / "tests" / "fixtures" / "child_welfare"
FAKE_NAMES = ("王大明", "李小華", "陳美玲", "林志強", "張雅婷", "黃俊傑", "吳淑芬", "劉建國", "周文雄")


def page(name):
    return (FX / name).read_text(encoding="utf-8")


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeClient:
    def __init__(self):
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        if "/Sanction" in url:
            return FakeResponse(page("list.html"))
        return FakeResponse(page(f"detail-{url.rsplit('/', 1)[-1]}.html"))

    def close(self):
        pass


class ChildWelfareIngestTests(TestCase):
    def setUp(self):
        ingest._org_matchers.clear()  # 名稱對組織的快取只看組織數，測試之間數目一樣會拿到別的測試的名冊
        ensure_sources()
        self.source = CrawlerSource.objects.get(key=child_welfare.KEY)
        self.org = Organization.objects.create(ubn="00985373", name="財團法人基督教更生團契")
        self.labor_org = Organization.objects.create(ubn="72856004", name="財團法人某某基金會")
        self.labor = Penalty.objects.create(organization=self.labor_org, category="labor", decided_on=date(2025, 1, 2),
                                            content="勞動基準法第24條；延長工時未給加班費", source_name="勞動部")

    def run_once(self, client=None):
        return run_source(self.source, client=client or FakeClient(), min_interval=0)

    def test_source_settings(self):
        self.assertTrue(self.source.auto_approve)
        self.assertEqual(self.source.name, child_welfare.SOURCE_NAME)
        self.assertEqual(SOURCES[child_welfare.KEY].every_days, 0)  # 每天跑（crawl all）

    def test_attached_matched_unmatched_pending(self):
        run = self.run_once()
        # 9 列：2 列列表上就看得出是個人（不讀詳情）、1 筆讀了才知道不收 → 6 筆；更生團契附設學園對上，其餘 5 筆對不上
        self.assertEqual((run.fetched, run.created, run.applied, run.pending), (6, 6, 1, 5))
        self.assertIn("不收", run.note)
        p = Penalty.objects.get(organization=self.org)
        self.assertEqual(p.category, "child_welfare")
        self.assertEqual(p.authority, "花蓮縣政府")
        self.assertEqual(p.decided_on, date(2025, 8, 5))
        self.assertEqual(p.content, "機構評鑑複評未通過且未能聘足專業人力")
        self.assertEqual(p.law, "兒童及少年福利與權益保障法第108條第1項（違反第84條第3項：經評鑑丙等或丁等，拒不遵從停辦或停辦屆滿未改）")
        self.assertEqual(p.level, "general")  # 第 108 條第 1 項、評鑑丙等未改善
        self.assertEqual(p.source_url, "https://crc.sfaa.gov.tw/ChildYoungLaw/Detail/9950")
        names = set(CrawlRecord.objects.filter(source=self.source, status=CrawlRecord.Status.PENDING)
                    .values_list("payload__org_name", flat=True))
        self.assertIn("屏東縣私立天使心托嬰中心", names)
        self.assertIn("財團法人佛教私立禪光育幼院", names)

    def test_no_person_names_stored(self):
        self.run_once()
        blobs = [repr(r.payload) for r in CrawlRecord.objects.filter(source=self.source)]
        blobs += [repr(p) for p in Penalty.objects.filter(category="child_welfare").values()]
        for name in FAKE_NAMES:
            for blob in blobs:
                self.assertNotIn(name, blob)

    def test_rerun_does_not_refetch(self):
        self.run_once()
        client = FakeClient()
        run = self.run_once(client)
        self.assertEqual(run.created, 0)
        # 收過的 6 筆不再讀詳情；只剩讀了才知道不收的那 1 筆（2674）
        self.assertEqual([u for u in client.calls if "/Detail/" in u], [child_welfare.DETAIL_URL.format(id="2674")])
        self.assertEqual(Penalty.objects.filter(category="child_welfare").count(), 1)

    def test_major_level_for_abuse(self):
        self.run_once()
        rec = CrawlRecord.objects.get(source=self.source, payload__org_name="屏東縣私立天使心托嬰中心")
        org = Organization.objects.create(ubn="11112222", name="屏東縣私立天使心托嬰中心")
        found, applied = rematch_pending_penalties()
        self.assertEqual((found, applied), (1, 1))
        p = Penalty.objects.get(organization=org)
        self.assertEqual(p.level, "major")
        self.assertEqual(p.level_note, "虐待或妨害兒少身心健康（兒少權益法第 107 條）")
        self.assertTrue(rec.pk)

    def test_rematch_attached_to_parent(self):
        """母法人後來才建：「某某團契附設…」的待審紀錄重新對時也歸母法人。"""
        self.org.delete()
        self.run_once()
        self.assertFalse(Penalty.objects.filter(category="child_welfare").exists())
        parent = Organization.objects.create(ubn="00985373", name="財團法人基督教更生團契")
        rematch_pending_penalties()
        self.assertTrue(Penalty.objects.filter(organization=parent, category="child_welfare").exists())

    def test_api_and_existing_penalties_unchanged(self):
        before = self.client.get(f"/api/orgs/{self.labor_org.ubn}").json()["penalties"]
        self.run_once()
        after = self.client.get(f"/api/orgs/{self.labor_org.ubn}").json()["penalties"]
        self.assertEqual(before, after)  # W1：既有勞動裁罰不變
        body = self.client.get(f"/api/orgs/{self.org.ubn}").json()
        rows = [p for p in body["penalties"] if p["category"] == "child_welfare"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["authority"], "花蓮縣政府")
        self.assertTrue(rows[0]["shown"])  # 一般、近 5 年：直接顯示
