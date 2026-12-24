"""組織近期動態（LK-69）：到有資料、有官網的組織官網，讀社群帳號連結與「最新消息」列表的文章標題。

排程：每週六 07:00（docker/crontab、deploy/crontab），不放進每晚的 crawl all；每次最多跑 --minutes 分鐘，
從最久沒找的組織開始，下次接著找。一個組織約 3～5 個請求（首頁、robots.txt、最多兩個列表頁、聯絡頁、YouTube 頻道頁一次）。

寫入規則：
- 社群帳號：管理員改過（locked）的不覆蓋；官網打不開的這次不動，只記找過的時間。
- 文章：只留近 12 個月、最多 5 則；官網列表上已經沒有的刪掉；管理員隱藏的不會再冒出來。
"""

import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F, OuterRef, Subquery
from django.utils import timezone
from npofile_crawler import orgposts
from npofile_crawler.http import PoliteClient
from npofile_crawler.orgsite import is_crawlable_site

from crawling import site_watch
from orgs.models import Organization
from updates import services
from updates.models import OrgPost, OrgSocial


def targets(ubn: str | None = None):
    """有資料（has_data）、有官網的組織：從沒找過的先，再來最久沒找的，同樣久的揭露層級高的先。"""
    qs = Organization.objects.exclude(website="").exclude(id__in=site_watch.held_ids())  # 官網疑似換人的先不讀（LK-317）
    if ubn:
        return qs.filter(ubn=ubn)
    last = OrgSocial.objects.filter(organization=OuterRef("pk")).values("checked_at")[:1]
    return (qs.filter(has_data=True).annotate(last_checked=Subquery(last))
            .order_by(F("last_checked").asc(nulls_first=True), "-disclosure_level", "ubn"))


@transaction.atomic
def save(org: Organization, website: str, result: orgposts.Result | None) -> int:
    """寫入一個組織這次找到的；回傳新增幾則文章。"""
    social, _ = OrgSocial.objects.select_for_update().get_or_create(organization=org)
    social.website = website[:500]
    social.checked_at = timezone.now()
    if result is not None and not social.locked:
        social.facebook_url = result.social.get("facebook", "")[:300]
        social.instagram_url = result.social.get("instagram", "")[:300]
        social.youtube_url = result.social.get("youtube", "")[:300]
        social.youtube_channel_id = result.youtube_channel_id[:40]
    social.save()
    if result is None:
        return 0
    hidden = set(OrgPost.objects.filter(organization=org, hidden=True).values_list("url", flat=True))
    keep, created = [], 0
    for p in result.posts:  # 新到舊的候補：跳過隱藏的，留滿 5 則
        if p.url in hidden or len(p.url) > 500:
            continue
        if len(keep) >= services.MAX_POSTS:
            break
        _, new = OrgPost.objects.update_or_create(
            organization=org, url=p.url,
            defaults={"title": p.title[:150], "published_on": p.published_on, "summary": p.summary[:80],
                      "found_on": p.found_on[:500]},
        )
        created += new
        keep.append(p.url)
    # 官網列表上已經沒有的（下架、改網址、超過 12 個月）
    OrgPost.objects.filter(organization=org, hidden=False).exclude(url__in=keep).delete()
    return created


def prune() -> int:
    """超過 12 個月的文章刪掉（隱藏的也刪：舊文章不會再被收進來）。"""
    return OrgPost.objects.filter(published_on__lt=services.since()).delete()[0]


class Command(BaseCommand):
    help = "找組織近期動態：讀官網上的社群帳號連結與「最新消息」的文章標題（不存圖片、不讀臉書與 IG）"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None, help="最多找幾個組織")
        parser.add_argument("--minutes", type=int, default=120, help="最多跑幾分鐘（到了就停，下次接著找）")
        parser.add_argument("--ubn", help="只找這個統編的組織（不管有沒有資料）")
        parser.add_argument("--dry-run", action="store_true", help="只印出找到什麼，不寫資料庫")

    def handle(self, *args, limit, minutes, ubn, dry_run, **opts):
        deadline = time.monotonic() + minutes * 60
        today = timezone.localdate()
        done = unreachable = with_social = with_posts = created = failed = 0
        with PoliteClient(min_interval=max(1.0, settings.CRAWLER_MIN_INTERVAL)) as client:
            for org in targets(ubn).iterator():
                if limit is not None and done >= limit:
                    break
                if time.monotonic() > deadline:
                    self.stdout.write(f"跑滿 {minutes} 分鐘，下次接著找")
                    break
                if not is_crawlable_site(org.website):
                    continue
                done += 1
                try:
                    result = orgposts.collect(client, org.website, today)
                except Exception as exc:  # 某個網站整個掛掉不影響其他組織
                    self.stderr.write(f"{org.ubn} {org.website}：{type(exc).__name__} {exc}")
                    result = None
                if result is None:
                    unreachable += 1
                else:
                    with_social += bool(result.social)
                    with_posts += bool(result.posts)
                if dry_run:
                    self.stdout.write(f"{org.ubn} {org.name}：{result.social if result else '讀不到'}")
                    for p in result.posts if result else []:
                        self.stdout.write(f"  {p.published_on} {p.title}｜{p.url}")
                    continue
                try:
                    created += save(org, org.website, result)
                except Exception as exc:  # 一個組織存不進去（資料庫拒收的字之類）不影響其他組織；save 整筆退回
                    failed += 1
                    self.stderr.write(f"{org.ubn} 存不進去：{type(exc).__name__} {exc}")
        removed = 0 if dry_run else prune()
        self.stdout.write(
            f"找了 {done} 個組織（讀不到 {unreachable} 個）：有社群帳號 {with_social} 個、有近 12 個月文章 {with_posts} 個；"
            f"新增文章 {created} 則、清掉舊文章 {removed} 則" + (f"；存不進去 {failed} 個" if failed else "")
            + ("（試跑，沒寫入）" if dry_run else "")
        )
