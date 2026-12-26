"""官網標誌來源（orgsite_logo，LK-68）的參數：要找哪些組織。

LK-121：改成每天跑，但同一家一週只找一次（官網換了網址的隔天就找）；同時找好幾個網站（LOGO_WORKERS）。"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

from django.conf import settings

from django.db.models import F, OuterRef, Q, Subquery
from django.utils import timezone
from npofile_crawler import orgsite

from orgs.models import Organization, OrgLogo

from . import site_watch
from .models import CrawlerSource, OrgLogoCheck


RECHECK_DAYS = 7


def targets(only: list[str] | None = None) -> Iterator[tuple[str, str, str]]:
    """有官網的組織；管理員換過圖、標成「不再抓取」（申請移除）的跳過。
    從沒找過的先、再來是最久沒找的。爬蟲拿走一個就記一次時間（拿走才記，沒跑到的下次優先）。
    一週內找過、而且官網網址沒換的不再找（每天跑也不會一直重抓同一家，LK-121）。
    only：只看這幾個統編（crawl --ubn，LK-83），排序照舊、也不管一週內找過沒。"""
    check = OrgLogoCheck.objects.filter(ubn=OuterRef("ubn"))
    last = check.values("checked_at")[:1]
    last_site = check.values("website")[:1]
    skip = OrgLogo.objects.filter(Q(manual=True) | Q(status=OrgLogo.Status.BLOCKED)).values("organization_id")
    qs = (
        Organization.objects.exclude(website="")
        .exclude(id__in=site_watch.held_ids())  # 官網疑似換人的先不讀（LK-317）
        .exclude(id__in=skip)
        .annotate(last_checked=Subquery(last), last_site=Subquery(last_site))
        # 沒找過的（NULL）排最前面：PostgreSQL 預設把 NULL 排最後、SQLite 排最前，要明講
        .order_by(F("last_checked").asc(nulls_first=True), "-disclosure_level", "ubn")
        .values_list("ubn", "name", "website")
    )
    if only:
        qs = qs.filter(ubn__in=only)
    else:
        due = timezone.now() - timedelta(days=RECHECK_DAYS)
        qs = qs.filter(Q(last_checked__isnull=True) | Q(last_checked__lt=due) | ~Q(last_site=F("website")))
    for ubn, name, website in qs.iterator():
        if not orgsite.is_crawlable_site(website):
            continue
        OrgLogoCheck.objects.update_or_create(ubn=ubn, defaults={"website": website[:500], "checked_at": timezone.now()})
        yield ubn, name, website


def _counted(it: Iterator[tuple[str, str, str]], count: list[int]) -> Iterator[tuple[str, str, str]]:
    for row in it:
        count[0] += 1
        yield row


def options(source: CrawlerSource, only: list[str] | None = None) -> dict:
    """logo_count：爬蟲實際拿走幾家候選（跑完才準）。0 家＝今天沒有到期該找的組織，不算來源改版（LK-300）。"""
    count = [0]
    return {"logo_targets": _counted(targets(only), count), "workers": settings.LOGO_WORKERS, "logo_count": count}


NOTHING_DUE_NOTE = "今天沒有到期該找的組織"


def nothing_due(values: dict) -> bool:
    """這次一家候選都沒有（一週內都找過了）：抓到 0 筆是正常的（LK-300）。"""
    count = values.get("logo_count")
    return count is not None and count[0] == 0
