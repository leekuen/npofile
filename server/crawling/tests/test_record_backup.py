"""LK-161：備份結果寫進後台「爬蟲執行紀錄」，而且不會被每晚的 crawl all 當成爬蟲跑。"""

from unittest import mock

from django.core.management import call_command
from django.test import TestCase

from crawling.models import CrawlerSource, CrawlRun


class RecordBackupTest(TestCase):
    def test_success_and_failure_are_visible(self):
        call_command("record_backup", "--status", "success", "--note", "本機 45M；機器外：已加密上傳")
        call_command("record_backup", "--status", "failed", "--note", "失敗在「上傳到機器外」（結束碼 1）")
        src = CrawlerSource.objects.get(key="db_backup")
        self.assertEqual(src.name, "資料庫備份")
        self.assertFalse(src.enabled)
        runs = list(CrawlRun.objects.filter(source=src).order_by("id").values_list("status", "note", "error"))
        self.assertEqual(runs[0][:2], ("success", "本機 45M；機器外：已加密上傳"))
        self.assertEqual(runs[1][0], "failed")
        self.assertIn("上傳到機器外", runs[1][2])
        self.assertIsNotNone(CrawlerSource.objects.get(key="db_backup").last_run_at)

    def test_long_note_is_cut_for_list_but_kept_in_error(self):
        call_command("record_backup", "--status", "failed", "--note", "錯" * 400)
        run = CrawlRun.objects.get()
        self.assertEqual(len(run.note), 300)
        self.assertEqual(len(run.error), 400)

    def test_crawl_all_skips_backup_source(self):
        call_command("record_backup", "--status", "success")
        CrawlerSource.objects.exclude(key="db_backup").update(enabled=False)
        CrawlerSource.objects.filter(key="db_backup").update(enabled=True)
        with mock.patch("crawling.management.commands.crawl.run_source") as run:
            call_command("crawl", "all")
        run.assert_not_called()
