"""關注組織的通知信（LK-187）：比對新進的裁罰、清冊、報告、勸募許可，照每個人的頻率寄信。

每天排程跑一次（排在夜間爬取與重算之後）；重跑不會重寄。邏輯在 community/watch.py。

用法：
  python manage.py send_watch_notifications            # 比對＋寄信
  python manage.py send_watch_notifications --scan-only  # 只比對、不寄
"""

import time

from django.core.management.base import BaseCommand

from community import watch


class Command(BaseCommand):
    help = "關注組織：比對新資料並寄通知信（LK-187）"

    def add_arguments(self, parser):
        parser.add_argument("--scan-only", action="store_true", help="只比對新資料，不寄信")

    def handle(self, *args, scan_only=False, **options):
        started = time.monotonic()
        counts = watch.scan()
        self.stdout.write("新事件：" + "、".join(f"{k} {v}" for k, v in counts.items()))
        if not scan_only:
            result = watch.send()
            self.stdout.write(f"寄出 {result['sent']} 封、失敗 {result['failed']} 封、額度用完留到下次 {result['left']} 封")
        self.stdout.write(f"花了 {time.monotonic() - started:.1f} 秒")
