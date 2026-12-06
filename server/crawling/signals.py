"""組織官網換了或清空（管理員修改、爬蟲補官網），舊網址的「官網無法自動讀取」標記就不算數（LK-169）。
申請收錄核准建立新組織後，排一筆單一組織抓取（LK-224）。"""

import logging

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from community.signals import org_application_approved
from orgs.models import Organization

from .models import CrawlerSource, CrawlRequest, OrgSiteCheck

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Organization)
def _website_changed(sender, instance, created=False, raw=False, update_fields=None, **kwargs):
    if raw or created or (update_fields is not None and "website" not in update_fields):
        return
    # OrgSiteCheck.website 是爬的當下存的網址：跟現在的不同＝官網換過了
    (OrgSiteCheck.objects.filter(ubn=instance.ubn).exclude(unreadable="")
     .exclude(website=instance.website[:500]).update(unreadable="", unreadable_at=None))


# ── 申請收錄核准後補抓資料（LK-224）──
ORGSITE_KEYS = ("orgsite", "orgsite_mission", "orgsite_impact", "orgsite_logo")


@receiver(org_application_approved)
def _queue_new_org_crawl(sender, application=None, organization=None, created=False, **kwargs):
    """核准建立新組織（created=True）：排一筆單一組織抓取——有官網跑官網四種，都會把名稱或別名對得上的待審核紀錄重新對一次。
    只排入、不在核准的請求裡跑；排程每分鐘跑 run_crawl_requests。出錯只記 log，不能讓核准失敗。"""
    if not created or organization is None:
        return
    try:
        with transaction.atomic():  # 核准可能包在交易裡：這裡出錯只退回自己這段，不弄壞外層
            queue_single_org(organization, requested_by=getattr(application, "decided_by", None))
    except Exception:
        logger.exception("申請收錄核准後排入抓取失敗：%s", getattr(organization, "ubn", "?"))


def queue_single_org(org: Organization, requested_by=None) -> CrawlRequest:
    from .ingest import ensure_sources

    req = CrawlRequest.objects.create(ubn=org.ubn, requested_by=requested_by)
    if org.website:
        ensure_sources()
        req.sources.set(CrawlerSource.objects.filter(key__in=ORGSITE_KEYS, enabled=True))
    return req
