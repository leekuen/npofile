from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from analytics.models import ActionEvent, CspReport, PageView, SearchQuery, SearchTermReview

KEEP_DAYS = 400
CSP_KEEP_DAYS = 90  # CSP 違規回報只拿來決定能不能改正式擋（LK-202），留 90 天就夠


class Command(BaseCommand):
    help = "刪掉超過 400 天的瀏覽紀錄、搜尋紀錄與關鍵動作、超過 90 天的 CSP 違規回報（LK-94、LK-182、LK-207、LK-202；每天 05:30 跟著清舊資料一起跑）"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=KEEP_DAYS)

    def handle(self, *args, days, **opts):
        cutoff = timezone.now() - timedelta(days=days)
        deleted, _ = PageView.objects.filter(created_at__lt=cutoff).delete()
        self.stdout.write(f"瀏覽紀錄：刪掉 {deleted} 筆 {days} 天以前的")
        deleted, _ = SearchQuery.objects.filter(created_at__lt=cutoff).delete()
        self.stdout.write(f"搜尋紀錄：刪掉 {deleted} 筆 {days} 天以前的")
        # 沒對到組織的判讀（可能有人名）跟搜尋紀錄留一樣久；對到組織的留著，退回、撤回過的才不會又被判一次（LK-316）
        S = SearchTermReview.Status
        deleted, _ = SearchTermReview.objects.filter(
            judged_at__lt=cutoff, status__in=[S.NOT_ORG, S.NOT_FOUND, S.FAILED]).delete()
        self.stdout.write(f"搜不到的字判讀：刪掉 {deleted} 筆 {days} 天以前、沒對到組織的")
        deleted, _ = ActionEvent.objects.filter(created_at__lt=cutoff).delete()
        self.stdout.write(f"關鍵動作：刪掉 {deleted} 筆 {days} 天以前的")
        deleted, _ = CspReport.objects.filter(day__lt=timezone.localdate() - timedelta(days=CSP_KEEP_DAYS)).delete()
        self.stdout.write(f"CSP 違規回報：刪掉 {deleted} 筆 {CSP_KEEP_DAYS} 天以前的")
