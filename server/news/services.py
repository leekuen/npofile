"""前台讀新聞的口徑（LK-55）：組織頁與推薦卡（LK-52）共用。"""

from datetime import timedelta

from django.db.models import QuerySet
from django.utils import timezone

from .models import NewsArticle

# 只列近 90 天、每個組織最多 10 則（組織頁先顯示 5 則，可展開到 10 則）
WINDOW_DAYS = 90
MAX_PER_ORG = 10


def since():
    return timezone.now() - timedelta(days=WINDOW_DAYS)


def visible() -> QuerySet[NewsArticle]:
    """前台看得到的：沒被隱藏、近 90 天。"""
    return NewsArticle.objects.filter(hidden=False, published_at__gte=since())


def as_dict(a: NewsArticle) -> dict:
    return {"title": a.title, "media": a.media, "published_at": a.published_at, "url": a.url}


def for_org(org) -> list[dict]:
    """組織頁：新到舊最多 10 則。"""
    return [as_dict(a) for a in visible().filter(organization=org).order_by("-published_at", "-id")[:MAX_PER_ORG]]


def latest_by_org(org_ids) -> dict[int, dict]:
    """推薦卡一行（給 LK-52 接）：{組織 id: 最近一則}，沒有新聞的組織不在裡面。"""
    out: dict[int, dict] = {}
    for a in visible().filter(organization_id__in=list(org_ids)).order_by("organization_id", "-published_at", "-id"):
        out.setdefault(a.organization_id, as_dict(a))
    return out
