from django.core.management.base import BaseCommand

from community import applications


class Command(BaseCommand):
    help = "刪掉退回或撤回超過 180 天的收錄申請（連申請人姓名、信箱一起刪；LK-221 隱私權政策；每天 05:30 跟著清舊資料一起跑）"

    def handle(self, *args, **opts):
        deleted, _ = applications.expired().delete()
        self.stdout.write(f"收錄申請：刪掉 {deleted} 筆退回或撤回超過 180 天的")
