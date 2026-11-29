"""近期新聞（LK-55）：讀媒體 RSS，比對「近 5 年有任何資料」的組織名稱，記下標題、媒體、日期、連結。

排程：白天每 2 小時一次（docker/crontab、deploy/crontab），避開 02:00～06:30 的備份、夜間爬取與重算。
RSS 每份只留最近 20～40 則（約半天到一天），所以一天要讀好幾次才不會漏。
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from npofile_crawler import news as feeds
from npofile_crawler.http import PoliteClient

from crawling.models import CrawlRun
from news import services
from news.models import NewsArticle
from orgs.models import Organization

# 夜間爬取（LK-44）超過這麼久還標「執行中」的，當成上次中斷留下的紀錄，不擋新聞
RUNNING_STALE_HOURS = 12


def crawl_running() -> bool:
    cutoff = timezone.now() - timedelta(hours=RUNNING_STALE_HOURS)
    return CrawlRun.objects.filter(status=CrawlRun.Status.RUNNING, started_at__gte=cutoff).exists()


def prune() -> int:
    """刪掉 90 天以前的；每個組織只留最新 10 則看得到的（隱藏的留著，之後再抓到才不會又冒出來）。"""
    deleted, _ = NewsArticle.objects.filter(published_at__lt=services.since()).delete()
    over = []
    seen: dict[int, int] = {}
    for pk, org_id in NewsArticle.objects.filter(hidden=False).order_by(
        "organization_id", "-published_at", "-id"
    ).values_list("pk", "organization_id"):
        seen[org_id] = seen.get(org_id, 0) + 1
        if seen[org_id] > services.MAX_PER_ORG:
            over.append(pk)
    if over:
        deleted += NewsArticle.objects.filter(pk__in=over).delete()[0]
    return deleted


class Command(BaseCommand):
    help = "抓近期新聞：讀中央社、自由時報 RSS，標題或前言提到組織名稱的記下來（只存標題、媒體、日期、連結）"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="只印出會比到哪些，不寫資料庫")
        parser.add_argument("--force", action="store_true", help="有爬蟲在跑也照跑")

    def handle(self, *args, dry_run, force, **opts):
        if not force and crawl_running():
            self.stdout.write("略過：爬蟲還在跑（夜間爬取或後台排入的完整爬取），下一輪再抓")
            return

        targets = list(Organization.objects.filter(has_data=True).values_list("ubn", "name"))
        index = feeds.build_index(targets, Organization.objects.values_list("name", flat=True).iterator())
        reasons = {r: 0 for r in feeds.SKIP_LABELS}
        for r in index.skipped.values():
            reasons[r] += 1
        self.stdout.write(
            f"有資料的組織 {len(targets)} 個，找新聞 {len(index.keys)} 個；不找："
            + "、".join(f"{feeds.SKIP_LABELS[r]} {n} 個" for r, n in reasons.items())
        )

        with PoliteClient(min_interval=max(1.0, settings.CRAWLER_MIN_INTERVAL)) as client:
            entries, failed = feeds.fetch_entries(client)
        for url in failed:
            self.stdout.write(f"讀不到：{url}")
        if failed and len(failed) == len(feeds.FEEDS):
            raise CommandError("所有 RSS 都讀不到")

        now = timezone.now()
        cutoff = services.since()
        org_ids = dict(Organization.objects.filter(ubn__in=set(index.keys.values())).values_list("ubn", "pk"))
        found = created = 0
        with transaction.atomic():
            for ubn, key, entry in feeds.matches(entries, index):
                published = entry.published or now
                if published < cutoff or published > now + timedelta(days=1):
                    continue
                found += 1
                if dry_run:
                    self.stdout.write(f"  {ubn}「{key}」{entry.media}｜{entry.title}｜{entry.url}")
                    continue
                _, new = NewsArticle.objects.get_or_create(
                    organization_id=org_ids[ubn], url=entry.url,
                    defaults={"title": entry.title, "media": entry.media, "published_at": published,
                              "matched_name": key[:200]},
                )
                created += new
            removed = 0 if dry_run else prune()
        self.stdout.write(
            f"讀了 {len(entries)} 則新聞（{len(feeds.FEEDS) - len(failed)}／{len(feeds.FEEDS)} 份 RSS），"
            f"比到 {found} 則、新增 {created} 則、清掉 {removed} 則" + ("（試跑，沒寫入）" if dry_run else "")
        )
