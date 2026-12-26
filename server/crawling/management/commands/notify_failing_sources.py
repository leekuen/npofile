from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from crawling import health


class Command(BaseCommand):
    help = "檢查有沒有資料來源連續失敗，有才寄一封信給管理員（每週一排程，LK-342）"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="只印出信的內容，不寄")

    def handle(self, *args, dry_run, **opts):
        sources = health.alerts()
        if not sources:
            self.stdout.write("沒有連續失敗的資料來源，不寄信")
            return
        mail = health.alert_email(sources)
        self.stdout.write(f"主旨：{mail.subject}\n\n{mail.body}\n")
        if dry_run:
            self.stdout.write("（只印出來，沒有寄）")
            return
        if not (settings.REPORT_NOTIFY_EMAIL and settings.EMAIL_HOST):
            self.stdout.write("沒有設定 REPORT_NOTIFY_EMAIL 或 EMAIL_HOST，沒有寄")
            return
        try:
            mail.send()
        except Exception as exc:  # 寄不出去要讓排程紀錄看得到，不能當成功
            raise CommandError(f"提醒信寄不出去：{type(exc).__name__}") from exc
        self.stdout.write(f"已寄給 {len(settings.REPORT_NOTIFY_EMAIL)} 個信箱")
