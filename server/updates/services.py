"""前台讀近期動態的口徑（LK-69），唯一出處：組織頁「做了什麼」的近期動態與「基本資料」的社群連結。"""

from datetime import timedelta

from django.db.models import QuerySet
from django.utils import timezone

from .models import OrgPost, OrgSocial

# 只列近 12 個月、每個組織最多 5 則（條件確認 2026-11-30）
WINDOW_DAYS = 365
MAX_POSTS = 5


def since():
    return timezone.localdate() - timedelta(days=WINDOW_DAYS)


def visible() -> QuerySet[OrgPost]:
    """前台看得到的文章：沒被隱藏、近 12 個月。"""
    return OrgPost.objects.filter(hidden=False, published_on__gte=since())


def social_dict(social: OrgSocial | None) -> dict | None:
    if social is None or not social.has_links:
        return None
    return {
        "facebook": social.facebook_url,
        "instagram": social.instagram_url,
        "youtube": social.youtube_url,
        # 只有 YouTube 帳號網址還在時才給頻道 ID（管理員清掉帳號，嵌入也要跟著不見）
        "youtube_channel_id": social.youtube_channel_id if social.youtube_url else "",
    }


def for_org(org) -> dict | None:
    """{social, posts, checked_on}；沒有社群帳號也沒有近期文章回 None。"""
    social = OrgSocial.objects.filter(organization=org).first()
    posts = [
        {"title": p.title, "url": p.url, "published_on": p.published_on, "summary": p.summary}
        for p in visible().filter(organization=org).order_by("-published_on", "-id")[:MAX_POSTS]
    ]
    links = social_dict(social)
    if links is None and not posts:
        return None
    checked = social.checked_at if social and social.checked_at else None
    return {
        "social": links,
        "posts": posts,
        "checked_on": timezone.localtime(checked).date() if checked else None,
    }
