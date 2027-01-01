"""官網疑似換人（LK-317）：每週檢查的結果怎麼記、哪些組織要先停止顯示官網與抓取、管理員的三個動作。

讀官網的程式都用 held_ids() 排除；公開輸出用 public_website()、public_donate_url()；組織認領用 claim_doubt()。
要不要停在查詢時比對「檢查的網址＝現在的官網」，不靠存檔訊號：名冊匯入走 bulk_update，不會發訊號。
"""

from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q, QuerySet
from django.utils import timezone
from npofile_crawler import orgsite, sitewatch

from orgs import scoring
from orgs.models import OrgDocument, Organization, OrgLogo, OrgMetric, OrgMission, OrgPartner, OrgProgram

from .models import CrawlRecord, OrgSiteWatch

Kind, State = OrgSiteWatch.Kind, OrgSiteWatch.State

DNS_MISSES = 2  # 連續幾次查不到網域才停（使用者 2026-12-25 同意）
# 兩次要隔這麼久才算兩次：手動重跑不會湊成兩次；比一週短一點，排程早幾分鐘跑也算
DNS_GAP = timedelta(days=6)


def held() -> QuerySet[OrgSiteWatch]:
    """先不顯示官網、停止抓取的：疑似換人或網域連續查不到，管理員還沒決定。
    已確認換人的也算：之後若有人解除鎖定、名冊又把同一個網址填回來，照樣不顯示。"""
    return OrgSiteWatch.objects.filter(website=F("organization__website")).exclude(website="").filter(
        Q(state=State.OPEN, kind__in=[Kind.SUSPECT, Kind.DNS]) | Q(state=State.CONFIRMED))


def held_ids() -> QuerySet:
    return held().values("organization_id")


def is_held(org: Organization) -> bool:
    return bool(org.website) and held().filter(organization_id=org.pk).exists()


def public_website(org: Organization) -> str:
    return "" if is_held(org) else org.website


def public_donate_url(org: Organization) -> str:
    """捐款頁跟暫停中的官網是同一個網站時也不給，否則「去官網捐款」照樣連過去。"""
    if org.donate_url and is_held(org) and _same_site(org.donate_url, org.website):
        return ""
    return org.donate_url


def _same_site(url: str, website: str) -> bool:
    if orgsite._host(website) == orgsite.GOOGLE_SITES_HOST:
        return orgsite.same_site(website, url)
    return orgsite._same_org_site(url, website)


def claim_doubt(org: Organization) -> str:
    """組織認領要暫停的原因（LK-319）；沒問題回空字串。原因只給管理員看。

    查不到網域的第一次就算，不等隱藏官網的連續兩次；檢查恢復正常就恢復（使用者 2026-12-25 決定）。
    「確認換人」之後官網清空的也暫停，補上不同網域的新官網才恢復（使用者 2027-01-01 決定）。
    只比網域，官網從 http 改成 https 不影響。org 要是剛讀的：檢查結果會跟著 org 快取。"""
    row = getattr(org, "site_watch", None)
    if row is None:
        return ""
    same = orgsite._host(row.website) == orgsite._host(org.website)
    if row.state == State.CONFIRMED and (same or not org.website):
        return State.CONFIRMED.label
    if not same:
        return ""
    if row.state == State.OPEN:
        return f"{row.get_kind_display()}，{State.OPEN.label}"
    if row.state == State.CLEARED:
        return "按過「沒問題」，之後又查不到網域" if _missed_since_cleared(row) else ""
    return Kind.DNS.label if row.kind == Kind.DNS else ""


def _missed_since_cleared(row: OrgSiteWatch) -> bool:
    """管理員按過「沒問題」之後又查不到網域，而且檢查還沒恢復正常（LK-319）。"""
    return row.state == State.CLEARED and row.last_miss_at is not None and row.last_miss_at > row.decided_at


# ── 每週檢查 ──


def checkable() -> QuerySet[Organization]:
    """營運中、有官網的組織；社群網址由呼叫端用 is_crawlable_site 排除。"""
    return Organization.objects.filter(status=Organization.Status.ACTIVE).exclude(website="")


@transaction.atomic
def apply_result(org_id: int, website: str, v: sitewatch.Verdict, now=None) -> OrgSiteWatch | None:
    """記下一個組織這次的結果。檢查期間官網被改掉的不記（回 None）。"""
    now = now or timezone.now()
    org = Organization.objects.select_for_update().filter(pk=org_id, website=website).first()
    if org is None:
        return None
    row = OrgSiteWatch.objects.select_for_update().filter(organization=org).first() or OrgSiteWatch(organization=org)
    first = row.website != website
    if first:  # 官網換過了：以前的結果與決定都不算數
        row.website, row.kind, row.state = website, Kind.OK, State.NONE
        row.reason = row.title = row.final_url = ""
        row.dns_misses, row.last_miss_at, row.found_at = 0, None, None
        row.decided_at, row.decided_by, row.snapshot = None, None, {}
    row.checked_at = now
    was_held = (row.state == State.OPEN and row.kind in (Kind.SUSPECT, Kind.DNS)) or row.state == State.CONFIRMED
    kind, reason = v.kind, v.reason

    if kind == sitewatch.UNREADABLE:  # 看不出來：維持上一次的判斷
        if first:
            row.kind, row.reason = Kind.UNREADABLE, reason[:300]
        if v.final_url:  # 網站有回應，網域是在的：「連續查不到」重新算。已經停掉的照樣停
            row.dns_misses = 0
        row.save()
        return row
    if kind == sitewatch.DNS:
        if row.last_miss_at is None or not row.dns_misses or now - row.last_miss_at >= DNS_GAP:
            row.dns_misses = min(row.dns_misses + 1, 999)
            row.last_miss_at = now
        reason = f"{reason}（連續 {row.dns_misses} 次）"
        if row.dns_misses < DNS_MISSES or (was_held and row.kind == Kind.SUSPECT):
            if row.state == State.NONE:
                row.kind, row.reason = Kind.DNS, reason[:300]
            row.save()
            return row
    else:
        row.dns_misses = 0
        if kind == sitewatch.OK:  # 只有正常才清掉時間：_missed_since_cleared() 要看
            row.last_miss_at = None
        if kind == sitewatch.REVIEW and was_held and not v.named:
            # 網域恢復了卻找不到組織名稱，很像剛被別人買走；停放頁換成別的內容也一樣：繼續停（使用者 2026-12-25 同意）
            kind, reason = sitewatch.SUSPECT, f"之前已停止顯示，現在{reason}"

    # 按過「沒問題」的不再列，除非從別的類別變成疑似換人，或之後網域連續查不到——過期的網域最容易被別人買走
    # （使用者 2026-12-25 同意）。按「沒問題」時就是同一類的不重列
    relist = row.state != State.CLEARED or (kind in (sitewatch.SUSPECT, sitewatch.DNS) and row.kind != kind)
    row.kind, row.reason, row.title, row.final_url = kind, reason[:300], v.title[:200], v.final_url[:1000]
    if relist:
        if kind == sitewatch.OK:
            row.state, row.found_at = State.NONE, None
        elif row.state != State.OPEN:
            row.state, row.found_at = State.OPEN, now
            row.decided_at, row.decided_by = None, None
    row.save()
    return row


# ── 管理員的動作：回傳不能做的原因，成功回空字串 ──

SOCIAL_FIELDS = ("facebook_url", "instagram_url", "youtube_url", "youtube_channel_id")
MISSION_FIELDS = ("text", "summary", "intro", "origin", "summary_method", "source_name", "source_url")


def _note(when) -> str:
    return f"{timezone.localdate(when):%Y-%m-%d}：官網網域已被別人使用，內容不是這個組織的"


class _Site:
    """網址是不是從這個官網來的：登記的網址，或它轉去的那個網站。"""

    def __init__(self, row: OrgSiteWatch):
        self.sites = [row.website]
        if row.final_url and orgsite.is_crawlable_site(row.final_url):
            self.sites.append(row.final_url)

    def owns(self, *urls: str) -> bool:
        return any(u and _same_site(u, s) for u in urls for s in self.sites)


def _pending(org: Organization, site: _Site) -> list[CrawlRecord]:
    rows = CrawlRecord.objects.filter(ubn=org.ubn, status=CrawlRecord.Status.PENDING, source__key__startswith="orgsite")
    return [r for r in rows if site.owns(r.source_url, str((r.payload or {}).get("page_url") or ""))]


def leftovers(row: OrgSiteWatch) -> dict[str, int]:
    """從這個官網收來、確認換人時不會自動移除的資料筆數：多半是換人之前收的，由管理員自己看。"""
    site, org = _Site(row), row.organization_id
    if not row.website:
        return {}
    out = {"年報與財報": sum(site.owns(u) for u in OrgDocument.objects.filter(organization=org).values_list("url", flat=True))}
    for label, model in (("服務計畫", OrgProgram), ("成果數字", OrgMetric), ("合作夥伴", OrgPartner)):
        out[label] = sum(site.owns(u) for u in model.objects.filter(organization=org, hidden=False).values_list("source_url", flat=True))
    return {k: n for k, n in out.items() if n}


@transaction.atomic
def confirm(row: OrgSiteWatch, user=None) -> str:
    """確認換人：清空並鎖定官網，移除從那個網站抓來的標誌、文章、社群連結與介紹；原值存在 snapshot，可以復原。"""
    from updates.models import OrgPost, OrgSocial

    org = Organization.objects.select_for_update().get(pk=row.organization_id)
    row = OrgSiteWatch.objects.select_for_update().get(pk=row.pk)
    if row.state != State.OPEN:
        return "不是「等你決定」的"
    if org.website != row.website:
        return "官網已經改過，下次檢查會重新判斷"
    now, site = timezone.now(), _Site(row)
    note = _note(now)
    snap: dict = {"note": note, "website": org.website, "locked": "website" in (org.locked_fields or [])}
    fields = ["website", "locked_fields", "updated_at"]
    if org.donate_url and site.owns(org.donate_url):
        snap["donate_url"], org.donate_url = org.donate_url, ""
        fields.append("donate_url")
    org.website = ""
    org.locked_fields = sorted(set(org.locked_fields or []) | {"website"})
    org.save(update_fields=fields)

    logo = OrgLogo.objects.filter(organization=org, manual=False, status=OrgLogo.Status.SHOWN).first()
    if logo and site.owns(logo.page_url, logo.image_url):
        snap["logo"] = {"id": logo.pk, "note": logo.note}
        logo.status, logo.note = OrgLogo.Status.HIDDEN, note
        logo.save(update_fields=["status", "note", "updated_at"])

    posts = [p for p in OrgPost.objects.filter(organization=org, hidden=False) if site.owns(p.found_on, p.url)]
    if posts:
        snap["posts"] = [p.pk for p in posts]
        OrgPost.objects.filter(pk__in=snap["posts"]).update(hidden=True, hidden_note=note)

    social = OrgSocial.objects.filter(organization=org, locked=False).first()
    if social and social.has_links and site.owns(social.website):
        snap["social"] = {f: getattr(social, f) for f in SOCIAL_FIELDS}
        for f in SOCIAL_FIELDS:
            setattr(social, f, "")
        social.save()

    mission = OrgMission.objects.filter(organization=org, origin=OrgMission.Origin.WEBSITE, locked=False).first()
    if mission and site.owns(mission.source_url):
        snap["mission"] = {f: getattr(mission, f) for f in MISSION_FIELDS}
        snap["mission"]["fetched_on"] = mission.fetched_on.isoformat() if mission.fetched_on else None
        mission.delete()

    records = _pending(org, site)
    if records:
        snap["records"] = [r.pk for r in records]
        CrawlRecord.objects.filter(pk__in=snap["records"]).update(
            status=CrawlRecord.Status.REJECTED, review_note=note, reviewed_at=now, reviewed_by=user)

    row.state, row.decided_at, row.decided_by, row.snapshot = State.CONFIRMED, now, user, snap
    row.save()
    scoring.recompute(Organization.objects.filter(pk=org.pk))
    return ""


@transaction.atomic
def clear(row: OrgSiteWatch, user=None) -> str:
    """沒問題：恢復顯示與抓取。按過之後又查不到網域的可以再按一次，組織認領才會恢復（LK-319）。"""
    row = OrgSiteWatch.objects.select_for_update().get(pk=row.pk)
    if row.state != State.OPEN and not _missed_since_cleared(row):
        return "不是「等你決定」的"
    row.state, row.decided_at, row.decided_by = State.CLEARED, timezone.now(), user
    row.save()
    return ""


@transaction.atomic
def restore(row: OrgSiteWatch, user=None) -> str:
    """復原「確認換人」：只還原現在仍是處理後的值的，之後被改過的不動。回到「等你決定」，官網照樣先不顯示。"""
    from updates.models import OrgPost, OrgSocial

    org = Organization.objects.select_for_update().get(pk=row.organization_id)
    row = OrgSiteWatch.objects.select_for_update().get(pk=row.pk)
    snap = row.snapshot
    if row.state != State.CONFIRMED or not snap:
        return "不是「已確認換人」的"
    if org.website:
        return "官網已經重新填過，請到組織頁手動處理"
    note, fields = snap["note"], ["website", "locked_fields", "updated_at"]
    org.website = snap["website"]
    if not snap["locked"]:
        org.locked_fields = [f for f in org.locked_fields or [] if f != "website"]
    if snap.get("donate_url") and not org.donate_url:
        org.donate_url = snap["donate_url"]
        fields.append("donate_url")
    org.save(update_fields=fields)
    if "logo" in snap:
        OrgLogo.objects.filter(pk=snap["logo"]["id"], status=OrgLogo.Status.HIDDEN, note=note).update(
            status=OrgLogo.Status.SHOWN, note=snap["logo"]["note"])
    OrgPost.objects.filter(pk__in=snap.get("posts", []), hidden=True, hidden_note=note).update(hidden=False, hidden_note="")
    if "social" in snap:
        social = OrgSocial.objects.filter(organization=org, locked=False).first()
        if social and not social.has_links:
            for f, value in snap["social"].items():
                setattr(social, f, value)
            social.save()
    if "mission" in snap:
        OrgMission.objects.get_or_create(organization=org, defaults=snap["mission"])
    CrawlRecord.objects.filter(pk__in=snap.get("records", []), status=CrawlRecord.Status.REJECTED, review_note=note).update(
        status=CrawlRecord.Status.PENDING, review_note="", reviewed_at=None, reviewed_by=None)
    row.state, row.decided_at, row.decided_by, row.snapshot = State.OPEN, None, None, {}
    row.save()
    scoring.recompute(Organization.objects.filter(pk=org.pk))
    return ""
