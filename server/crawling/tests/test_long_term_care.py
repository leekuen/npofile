"""LK-350 長照機構裁處名冊：附設機構歸母法人上架、對不上進審核清單、人名不存、重抓不重複、來源更正就更新同一筆、
版面變了一筆都不存、既有裁罰不受影響。"""

import json
from datetime import date
from pathlib import Path
from unittest import mock

from django.test import TestCase
from npofile_crawler import long_term_care as ltc

from crawling.ingest import ensure_sources, run_source
from crawling.models import CrawlerSource, CrawlRecord, CrawlRun
from orgs.models import Organization, Penalty

FX = Path(__file__).resolve().parents[3] / "crawler" / "tests" / "fixtures" / "long_term_care"
FAKE_NAMES = ("王大明", "李小華", "陳美玲", "林志強", "張雅婷", "黃俊傑", "吳淑芬", "劉建國", "周文雄", "鄭家豪", "許雅文", "蔡明哲", "謝佩君")


def roster(replace=()):
    pages = []
    for page in json.loads((FX / "roster.json").read_text(encoding="utf-8")):
        glyphs = []
        for x0, y, width, text in (run for line in page for run in line):
            for old, new in replace:
                text = text.replace(old, new)
            glyphs += [ltc.Glyph(x0 + i * width, x0 + (i + 1) * width, y, ch) for i, ch in enumerate(text)]
        pages.append(glyphs)
    return pages


class FakeClient:
    def get(self, url, **kwargs):
        return mock.Mock(text=(FX / "notice.html").read_text(encoding="utf-8"), content=b"%PDF")

    def close(self):
        pass


class LongTermCareIngestTests(TestCase):
    def setUp(self):
        ensure_sources()
        self.source = CrawlerSource.objects.get(key=ltc.KEY)
        self.org = Organization.objects.create(ubn="38455085", name="社團法人中華長照協會")
        self.other = Organization.objects.create(ubn="50694012", name="社團法人桃園市溫暖關懷協會")
        self.labor = Penalty.objects.create(organization=self.org, category="labor", decided_on=date(2025, 1, 2),
                                            content="勞動基準法第24條；延長工時未給加班費", source_name="勞動部")

    def run_once(self, pages=None):
        with mock.patch.object(ltc, "read_glyphs", return_value=pages or roster()):
            return run_source(self.source, client=FakeClient(), min_interval=0)

    def rows(self):
        return Penalty.objects.filter(category="long_term_care")

    def test_matched_shown_unmatched_pending(self):
        run = self.run_once()
        self.assertEqual((run.status, run.fetched, run.applied, run.pending), (CrawlRun.Status.SUCCESS, 10, 3, 7))
        p = self.rows().filter(organization=self.org).latest("decided_on")
        self.assertEqual((p.decided_on, p.authority, p.law, p.fine_text, p.level, p.level_note),
                         (date(2026, 1, 9), "桃園市政府", "長期照顧服務法第44條", "罰鍰新臺幣 6 萬元", "major",
                          "沒有妥善照顧或保護服務對象（長期照顧服務法第 44 條）"))
        self.assertIn("永樂居家", p.reason)
        self.assertEqual(self.rows().get(organization=self.other).level, "general")
        body = self.client.get(f"/api/orgs/{self.org.ubn}").json()
        self.assertEqual([x["shown"] for x in body["penalties"] if x["category"] == "long_term_care"], [True, True])

    def test_no_person_names_stored(self):
        self.run_once()
        blob = repr([*CrawlRecord.objects.filter(source=self.source).values(), *self.rows().values()])
        for name in FAKE_NAMES:
            self.assertNotIn(name, blob)

    def test_rerun_and_correction_do_not_duplicate(self):
        self.run_once()
        self.assertEqual(self.run_once().created, 0)
        self.assertEqual(self.rows().count(), 3)
        self.run_once(roster([("機購", "機構"), ("適當之照顧", "妥善之照顧"), ("6", "9")]))
        self.assertEqual(self.rows().filter(organization=self.org).count(), 2)

    def test_layout_change_stores_nothing(self):
        pages = roster()
        pages[1] = [g for g in pages[1] if not 569 <= g.x0 < 597]
        run = self.run_once(pages)
        self.assertEqual(run.status, CrawlRun.Status.FAILED)
        self.assertFalse(self.rows().exists())
        self.assertFalse(any(n in run.error for n in FAKE_NAMES))

    def test_existing_penalties_unchanged(self):
        before = Penalty.objects.filter(pk=self.labor.pk).values().get()
        self.run_once()
        self.assertEqual(before, Penalty.objects.filter(pk=self.labor.pk).values().get())
