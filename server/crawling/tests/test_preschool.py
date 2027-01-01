"""LK-349 教保資訊網裁罰：對得到的上架、對不上進審核清單、人名不存、重抓不重複、頁面變了不存壞資料、
既有裁罰不受影響、審核清單重新比對也不會掛錯承辦單位。"""

from datetime import date
from pathlib import Path
from unittest import mock

from django.test import TestCase
from npofile_crawler import preschool as p

from crawling.ingest import ensure_sources, rematch_pending_penalties, run_source
from crawling.models import CrawlerSource, CrawlRecord, CrawlRun
from orgs.models import Organization, Penalty

FX = Path(__file__).resolve().parents[3] / "crawler" / "tests" / "fixtures" / "preschool"
FAKE_NAMES = ("王大明", "李小華", "陳美玲", "林志強", "張雅婷", "黃俊傑", "吳淑芬", "劉建國", "周文雄", "鄭家豪", "許雅文", "蔡明哲", "謝佩君", "郭柏翰")


class FakeClient:
    def __init__(self, replace=()):
        self.replace = replace

    def _reply(self, name):
        body = (FX / name).read_text(encoding="utf-8")
        for old, new in self.replace:
            body = body.replace(old, new)
        return mock.Mock(text=body)

    def get(self, url, **kwargs):
        return self._reply(f"detail-{url.split('sch=')[1][0]}.html" if "sch=" in url else "list-1.html")

    def post(self, url, data, **kwargs):
        return self._reply("list-2.html" if "__EVENTTARGET" in data else "list-1.html")

    def close(self):
        pass


class PreschoolIngestTests(TestCase):
    def setUp(self):
        ensure_sources()
        self.source = CrawlerSource.objects.get(key=p.KEY)
        self.then = Organization.objects.create(ubn="03724606", name="財團法人實踐大學")
        self.now = Organization.objects.create(ubn="18485020", name="財團法人中華民國唐氏症基金會")
        self.ymca = Organization.objects.create(ubn="03734601", name="財團法人台北市中華基督教青年會")
        self.labor = Penalty.objects.create(organization=self.ymca, category="labor", decided_on=date(2025, 1, 2),
                                            content="勞動基準法第24條；延長工時未給加班費", source_name="勞動部")

    def run_once(self, replace=()):
        return run_source(self.source, client=FakeClient(replace), min_interval=0)

    def rows(self):
        return Penalty.objects.filter(category="preschool")

    def test_matched_shown_unmatched_pending(self):
        run = self.run_once()
        self.assertEqual((run.status, run.fetched, run.applied, run.pending), (CrawlRun.Status.SUCCESS, 6, 3, 3))
        row = self.rows().get(organization=self.then)
        self.assertEqual((row.decided_on, row.authority, row.fine_text, row.level, row.level_note),
                         (date(2024, 2, 1), "臺北市政府", "罰鍰新臺幣 60,000 元", "major", "園所人員不當對待幼兒"))
        self.assertFalse(self.rows().filter(organization=self.now).exists())  # 現在的承辦單位沒有被掛上
        self.assertEqual(set(self.rows().filter(organization=self.ymca).values_list("level", flat=True)), {"general"})
        body = self.client.get(f"/api/orgs/{self.then.ubn}").json()
        self.assertEqual([x["shown"] for x in body["penalties"]], [True])

    def test_no_person_names_stored(self):
        self.run_once()
        blob = repr([*CrawlRecord.objects.filter(source=self.source).values(), *self.rows().values()])
        for name in FAKE_NAMES:
            self.assertNotIn(name, blob)

    def test_rerun_and_correction_do_not_duplicate(self):
        self.run_once()
        self.assertEqual(self.run_once().created, 0)
        self.run_once([("60,000", "90,000")])
        self.assertEqual(self.rows().count(), 3)
        self.assertEqual(self.rows().get(organization=self.then).fine_text, "罰鍰新臺幣 90,000 元")

    def test_page_change_fails_without_names(self):
        run = self.run_once([("處分依據", "依據")])
        self.assertEqual(run.status, CrawlRun.Status.FAILED)
        self.assertFalse(self.rows().exists())
        self.assertFalse(any(n in run.error for n in FAKE_NAMES))

    def test_existing_penalties_unchanged(self):
        before = Penalty.objects.filter(pk=self.labor.pk).values().get()
        self.run_once()
        self.assertEqual(before, Penalty.objects.filter(pk=self.labor.pk).values().get())

    def test_rematch_uses_the_same_rule(self):
        """後來站上多了「沒寫承辦單位的同一個園」：分不出是哪一手，照舊留著；多了當時的承辦單位才上架。"""
        self.run_once()
        Organization.objects.create(ubn="11111111", name="臺北市瑠公非營利幼兒園")
        self.assertEqual(rematch_pending_penalties(), (0, 0))
        Organization.objects.create(ubn="22222222", name="社團法人中華音樂舞蹈暨表演藝術教育協會")
        self.assertEqual(rematch_pending_penalties(), (2, 2))
        self.assertEqual(self.rows().filter(organization__ubn="22222222").count(), 2)
