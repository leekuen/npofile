"""新聞提到的捐贈（LK-116）：把 fetch_news 放進待整理的新聞交給 Claude 讀，對到名冊的存成「新聞提到的捐贈」。

排程：每天一次（docker/crontab、deploy/crontab），排在最後一輪 fetch_news 之後；跟 fetch_news 分開跑，不拖慢讀新聞。
沒有 ANTHROPIC_API_KEY／CLAUDE_CODE_OAUTH_TOKEN 或找不到 claude 指令：只報待整理幾則就結束（不算失敗），待整理的留到下次（最多留 7 天）。

--from-articles：把已收的新聞（NewsArticle，只有標題，前言當初沒存）裡有關鍵字的也放進待整理；試跑舊資料用。
"""

from django.conf import settings
from django.core.management.base import BaseCommand
from npofile_crawler import news_gifts as ng

from news import gifts
from news.models import NewsArticle, NewsGiftPending


class Command(BaseCommand):
    help = "整理新聞提到的捐贈：待整理的新聞交給 Claude 讀，捐款方與受贈方都對得到名冊才存"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None, help="最多讀幾則（預設 NEWS_GIFTS_MAX_PER_RUN）")
        parser.add_argument("--dry-run", action="store_true", help="只印出讀到什麼，不寫資料庫、不刪待整理")
        parser.add_argument("--from-articles", action="store_true", help="已收的新聞標題有關鍵字的也放進待整理")

    def handle(self, *args, limit, dry_run, from_articles, **opts):
        if from_articles:
            self.from_articles()
        pending = NewsGiftPending.objects.count()
        reader = gifts.reader_from_settings()
        if reader is None:
            self.stdout.write(f"待整理 {pending} 則；沒有 ANTHROPIC_API_KEY／CLAUDE_CODE_OAUTH_TOKEN 或 claude 指令，這次不讀")
            return
        limit = limit if limit is not None else (settings.NEWS_GIFTS_MAX_PER_RUN or None)

        def line(p, g):
            what = g.amount_text or g.goods
            self.stdout.write(f"  {g.donor} → {g.recipient}｜{what}｜{g.gift_date or ''}｜{p.media}｜{p.url}")

        stats = gifts.process(reader, limit=limit, dry_run=dry_run, log_line=line)
        drops = "、".join(f"{label} {stats[k]} 筆" for k, label in gifts.DROP_LABELS.items() if stats[k])
        self.stdout.write(
            f"待整理 {pending} 則，讀了 {stats['read']} 則（讀失敗 {stats['failed']} 則），"
            f"留下 {stats['gifts']} 筆、新存 {stats['saved']} 筆；丟掉：{drops or '無'}"
            + (f"；過期刪掉 {stats['expired']} 則" if stats["expired"] else "")
            + ("（試跑，沒寫入）" if dry_run else "")
        )

    def from_articles(self):
        seen: dict[str, NewsArticle] = {}
        for a in NewsArticle.objects.order_by("published_at"):
            seen.setdefault(a.url, a)
        hits = [a for a in seen.values() if ng.has_keyword(a.title)]
        added = 0
        for a in hits:
            _, created = NewsGiftPending.objects.get_or_create(
                url=a.url, defaults={"title": a.title, "media": a.media, "published_at": a.published_at})
            added += created
        self.stdout.write(f"已收新聞 {len(seen)} 則（不同網址），標題有捐贈關鍵字 {len(hits)} 則，放進待整理 {added} 則")
