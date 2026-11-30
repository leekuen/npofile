"""官網標誌來源（orgsite_logo，LK-68）的參數：要找哪些組織。"""

from __future__ import annotations

from collections.abc import Iterator

from django.db.models import F, OuterRef, Q, Subquery
from django.utils import timezone
from npofile_crawler import orgsite

from orgs.models import Organization, OrgLogo

from .models import CrawlerSource, OrgLogoCheck


def targets(only: list[str] | None = None) -> Iterator[tuple[str, str, str]]:
    """有官網的組織；管理員換過圖、標成「不再抓取」（申請移除）的跳過。
    從沒找過的先、再來是最久沒找的。爬蟲拿走一個就記一次時間（拿走才記，沒跑到的下次優先）。
    only：只看這幾個統編（crawl --ubn，LK-83），排序照舊。"""
    last = OrgLogoCheck.objects.filter(ubn=OuterRef("ubn")).values("checked_at")[:1]
    skip = OrgLogo.objects.filter(Q(manual=True) | Q(status=OrgLogo.Status.BLOCKED)).values("organization_id")
    qs = (
        Organization.objects.exclude(website="")
        .exclude(id__in=skip)
        .annotate(last_checked=Subquery(last))
        # 沒找過的（NULL）排最前面：PostgreSQL 預設把 NULL 排最後、SQLite 排最前，要明講
        .order_by(F("last_checked").asc(nulls_first=True), "-disclosure_level", "ubn")
        .values_list("ubn", "name", "website")
    )
    if only:
        qs = qs.filter(ubn__in=only)
    for ubn, name, website in qs.iterator():
        if not orgsite.is_crawlable_site(website):
            continue
        OrgLogoCheck.objects.update_or_create(ubn=ubn, defaults={"website": website[:500], "checked_at": timezone.now()})
        yield ubn, name, website


def options(source: CrawlerSource, only: list[str] | None = None) -> dict:
    return {"logo_targets": targets(only)}
