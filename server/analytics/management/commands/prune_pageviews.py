from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from analytics.models import PageView, SearchQuery

KEEP_DAYS = 400


class Command(BaseCommand):
    help = "刪掉超過 400 天的瀏覽紀錄與搜尋紀錄（LK-94、LK-182；每天 05:30 跟著清舊資料一起跑）"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=KEEP_DAYS)

    def handle(self, *args, days, **opts):
        cutoff = timezone.now() - timedelta(days=days)
        deleted, _ = PageView.objects.filter(created_at__lt=cutoff).delete()
        self.stdout.write(f"瀏覽紀錄：刪掉 {deleted} 筆 {days} 天以前的")
        deleted, _ = SearchQuery.objects.filter(created_at__lt=cutoff).delete()
        self.stdout.write(f"搜尋紀錄：刪掉 {deleted} 筆 {days} 天以前的")
