from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from npofile_crawler.items import Item

from crawling.models import CrawlerSource, CrawlRecord
from orgs.models import FinancialYear, OrgDocument, Organization

DIRTY = "PDF 中華民國114年_年度報告 點選下載 中華民國114年_年度報告 PDF檔案"
CLEAN = "中華民國114年年度報告"


class CleanDocTitlesTests(TestCase):
    """LK-273：報告標題去掉下載按鈕字的一次性指令。"""

    def setUp(self):
        self.org = Organization.objects.create(ubn="99607296", name="台灣數位有聲書推展學會")
        self.dirty = OrgDocument.objects.create(organization=self.org, kind="annual", year=114, title=DIRTY,
                                                url="https://tdtb.org/File/download?fileUUID=1", source_name="組織官網")
        self.ok = OrgDocument.objects.create(organization=self.org, kind="annual", year=113, title="PDF 版年報",
                                             url="https://tdtb.org/File/download?fileUUID=2", source_name="組織官網")
        self.fy = FinancialYear.objects.create(organization=self.org, year=114, document_title=DIRTY)
        self.source = CrawlerSource.objects.get(key="orgsite")
        payload = {"year": 114, "doc_kind": "annual", "title": DIRTY, "url": "https://tdtb.org/File/download?fileUUID=3"}
        self.rec = CrawlRecord.objects.create(
            source=self.source, kind="document", ubn=self.org.ubn, external_id="x3", payload=payload,
            content_hash=Item("document", self.org.ubn, payload, external_id="x3").content_hash(self.source.key))
        self.done = CrawlRecord.objects.create(
            source=self.source, kind="document", ubn=self.org.ubn, external_id="x4", payload={**payload, "url": "u4"},
            content_hash="done", status=CrawlRecord.Status.APPROVED)

    def run_cmd(self, *args):
        out = StringIO()
        call_command("clean_doc_titles", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_lists_and_writes_nothing(self):
        out = self.run_cmd()
        self.assertIn("會改 3 筆", out)
        self.assertIn(f"→\t{CLEAN}", out)
        self.dirty.refresh_from_db()
        self.assertEqual(self.dirty.title, DIRTY)
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.payload["title"], DIRTY)

    def test_apply_then_nothing_left(self):
        self.run_cmd("--apply")
        self.dirty.refresh_from_db()
        self.ok.refresh_from_db()
        self.fy.refresh_from_db()
        self.rec.refresh_from_db()
        self.done.refresh_from_db()
        self.assertEqual((self.dirty.title, self.ok.title, self.fy.document_title), (CLEAN, "PDF 版年報", CLEAN))
        self.assertEqual(self.rec.payload["title"], CLEAN)
        # 雜湊跟著重算：下次重抓同一份（新標題）不會在審核清單多一筆
        self.assertEqual(self.rec.content_hash,
                         Item("document", self.org.ubn, self.rec.payload, external_id="x3").content_hash(self.source.key))
        self.assertEqual(self.done.payload["title"], DIRTY)  # 已審核的紀錄不動
        self.assertIn("會改 0 筆", self.run_cmd())

    def test_locked_financial_year_untouched(self):
        FinancialYear.objects.filter(pk=self.fy.pk).update(locked=True)
        out = self.run_cmd("--apply")
        self.assertIn("1 筆年度財務是管理員鎖定的", out)
        self.fy.refresh_from_db()
        self.assertEqual(self.fy.document_title, DIRTY)
