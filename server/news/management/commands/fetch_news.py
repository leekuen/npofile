"""近期新聞（LK-55）：讀媒體 RSS，比對「近 5 年有任何資料」的組織名稱，記下標題、媒體、日期、連結。

排程：每小時一次（00:15、01:15、07:15～23:15；docker/crontab、deploy/crontab，LK-232 起由每 2 小時改每小時），避開 02:00～06:30 的備份、夜間爬取與重算。
RSS 每份只留最近 20～40 則（約半天到一天），所以一天要讀好幾次才不會漏。
夜間爬取還在跑也照讀：新聞只讀媒體 RSS、只寫新聞表，跟爬蟲不搶網站也不寫同一批資料；以前會等爬蟲跑完，
夜間爬取一拖到下午，白天的輪次就全被略過（LK-60）。
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from npofile_crawler import news as feeds
from npofile_crawler.http import PoliteClient

from news import gifts, services
from news.models import NewsArticle
from orgs.models import Organization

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
    help = "抓近期新聞：讀媒體 RSS（npofile_crawler.news.FEEDS），標題或前言提到組織名稱的記下來（只存標題、媒體、日期、連結）"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="只印出會比到哪些，不寫資料庫")
        parser.add_argument("--force", action="store_true", help="（舊參數，現在有爬蟲在跑也照跑，不用加）")

    def handle(self, *args, dry_run, **opts):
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
        found = created = queued = 0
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
            # 有捐贈關鍵字、又提到站上任一組織或名冊上的政治人物（帶身分字）的，放進待整理，
            # 由 extract_news_gifts 另外排程讀（LK-116、LK-232）；不限有資料的組織、也不限上面比到的那幾則
            qindex = gifts.QueueIndex.load()
            why_count = {gifts.QUEUE_ORG: 0, gifts.QUEUE_POLITICIAN: 0}
            for entry in entries:
                published = entry.published or now
                if published < cutoff or published > now + timedelta(days=1):
                    continue
                why = qindex.why(entry)
                if why is None:
                    continue
                if dry_run:
                    self.stdout.write(f"  待整理（{why}）{entry.media}｜{entry.title}｜{entry.url}")
                    queued += 1
                    why_count[why] += 1
                    continue
                if gifts.enqueue(entry, published):
                    queued += 1
                    why_count[why] += 1
            removed = 0 if dry_run else prune()
        self.stdout.write(
            f"讀了 {len(entries)} 則新聞（{len(feeds.FEEDS) - len(failed)}／{len(feeds.FEEDS)} 份 RSS），"
            f"比到 {found} 則、新增 {created} 則、清掉 {removed} 則、待整理捐贈 {queued} 則"
            f"（提到組織 {why_count[gifts.QUEUE_ORG]}、政治人物 {why_count[gifts.QUEUE_POLITICIAN]}）" + ("（試跑，沒寫入）" if dry_run else "")
        )
