"""每分鐘讀組織在工具包貼的報告網址（LK-106）；沒有排隊的就馬上結束。"""

from django.core.management.base import BaseCommand

from community.notify import notify_submission
from crawling import org_submissions


class Command(BaseCommand):
    help = "讀組織提供的報告網址，讀到的報告放進審核佇列（來源「組織提供」），並寄信給管理員"

    def handle(self, *args, **opts):
        for sub in org_submissions.process_queued():
            notify_submission(sub)
            self.stdout.write(f"#{sub.pk} {sub.organization.ubn} {sub.get_status_display()}：{sub.result}")
