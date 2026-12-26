from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from sponsor.models import SponsorCheckout

KEEP_DAYS = 730  # 最後一筆付款後 2 年（LK-295 條件確認）


class Command(BaseCommand):
    help = "清掉最後一筆付款超過 2 年的贊助者 Email（LK-295；每天 05:30 跟著清舊資料一起跑）。金額、方案、時間留著對帳。"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=KEEP_DAYS)

    def handle(self, *args, days, **opts):
        cutoff = timezone.now() - timedelta(days=days)
        stale = Q(last_paid_at__lt=cutoff) | Q(last_paid_at__isnull=True, created_at__lt=cutoff)
        cleared = SponsorCheckout.objects.exclude(email="").filter(stale).update(email="")
        self.stdout.write(f"贊助者 Email：清掉 {cleared} 筆 {days} 天前最後付款的")
