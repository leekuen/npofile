"""LK-67 衛福部違規停止補助名單：對得上自動上架、對不上進審核、診所不收、重跑不重複、類別與等級、API、每 30 天一次。"""

from datetime import date
from pathlib import Path

from django.test import TestCase
from npofile_crawler import subsidy_stop

from crawling.ingest import ensure_sources, run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs.models import Organization, Penalty

FX = Path(__file__).resolve().parents[3] / "crawler" / "tests" / "fixtures" / "subsidy_stop"


def page(name):
    return (FX / name).read_text(encoding="utf-8")


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeClient:
    def get(self, url, **kwargs):
        if url == subsidy_stop.INDEX_URL:
            return FakeResponse(page("index.html"))
        return FakeResponse(page(f"view-{url.rsplit('/', 1)[-1]}.html"))

    def post(self, url, **kwargs):
        return FakeResponse(page("search.html"))

    def close(self):
        pass


class SubsidyStopIngestTests(TestCase):
    def setUp(self):
        ensure_sources()
        self.source = CrawlerSource.objects.get(key="mohw_subsidy_stop")
        self.org = Organization.objects.create(ubn="81290866", name="社團法人臺南市繻愛希望教育關懷協會")

    def run_once(self):
        return run_source(self.source, client=FakeClient(), min_interval=0)

    def test_source_settings(self):
        self.assertTrue(self.source.auto_approve)
        self.assertEqual(subsidy_stop.SOURCE_NAME, self.source.name)

    def test_matched_applied_unmatched_pending(self):
        run = self.run_once()
        # 3 筆：協會（對得上）、診所（不收）、財團法人（對不上 → 審核清單）
        self.assertEqual((run.fetched, run.created, run.applied, run.pending), (2, 2, 1, 1))
        p = Penalty.objects.get(organization=self.org)
        self.assertEqual(p.category, "subsidy_stop")
        self.assertEqual(p.level, "major")
        self.assertEqual(p.level_note, "薪資未全額給付，被停止政府補助（至 2025-04-26）")
        self.assertEqual(p.decided_on, date(2023, 4, 27))
        self.assertEqual(p.authority, "衛生福利部社會及家庭署")
        self.assertEqual(p.source_url, subsidy_stop.VIEW_URL.format(id="1487855"))
        self.assertEqual(p.fine_text, "")
        pending = CrawlRecord.objects.get(source=self.source, status=CrawlRecord.Status.PENDING)
        self.assertEqual(pending.payload["org_name"], "財團法人苗栗縣私立海青老人養護中心")
        self.assertFalse(CrawlRecord.objects.filter(payload__org_name="旅行心理治療所").exists())

    def test_rerun_no_duplicates(self):
        self.run_once()
        run = self.run_once()
        self.assertEqual(run.created, 0)
        self.assertEqual(Penalty.objects.count(), 1)

    def test_api_category_and_shown(self):
        self.run_once()
        body = self.client.get(f"/api/orgs/{self.org.ubn}").json()
        rows = [p for p in body["penalties"] if p["category"] == "subsidy_stop"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["level"], "major")
        self.assertTrue(rows[0]["shown"])  # 重大：停補期間已過、年份久也直接顯示
        self.assertIn("停止補助期間 112/04/27～114/04/26", rows[0]["content"])

    def test_every_30_days(self):
        from npofile_crawler.sources import SOURCES

        self.assertEqual(SOURCES["mohw_subsidy_stop"].every_days, 30)
