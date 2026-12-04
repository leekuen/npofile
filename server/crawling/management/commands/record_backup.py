"""記下一次資料庫備份的結果（LK-161）：deploy/backup-db.sh 跑完呼叫，後台「爬蟲執行紀錄」選來源「資料庫備份」就看得到。

異地上傳失敗也會記成「失敗」，不用登進主機看紀錄檔；有設 HEALTHCHECKS_PING_KEY 的話 run-job.sh 另外會寄信。
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from crawling.models import CrawlerSource, CrawlRun

SOURCE_KEY = "db_backup"
SOURCE_NAME = "資料庫備份"


def source() -> CrawlerSource:
    src, _ = CrawlerSource.objects.get_or_create(
        key=SOURCE_KEY,
        defaults={
            "name": SOURCE_NAME, "auto_approve": False, "enabled": False,
            "description": "不是爬蟲：每天 02:00 的資料庫備份（本機＋加密異地）跑完記一筆（LK-161），"
                           "失敗會寫在哪一步。不進每晚的 crawl all，這裡的啟用與試跑都沒有作用。",
        },
    )
    return src


class Command(BaseCommand):
    help = "記下一次資料庫備份的結果（給 deploy/backup-db.sh 呼叫）"

    def add_arguments(self, parser):
        parser.add_argument("--status", choices=("success", "failed"), required=True)
        parser.add_argument("--note", default="")

    def handle(self, *args, status, note, **opts):
        src = source()
        ok = status == "success"
        CrawlRun.objects.create(
            source=src, finished_at=timezone.now(), status=CrawlRun.Status.SUCCESS if ok else CrawlRun.Status.FAILED,
            fetched=1 if ok else 0, failed=0 if ok else 1, note=note[:300], error="" if ok else note,
        )
        CrawlerSource.objects.filter(pk=src.pk).update(last_run_at=timezone.now())
