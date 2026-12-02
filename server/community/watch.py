"""關注組織的通知信（LK-187）。

每天排程（`manage.py send_watch_notifications`，排在夜間爬取與重算之後）做兩件事：
1. scan()：看各種資料從上次比對之後新進的幾筆（id 比 WatchCursor 大），屬於「有人關注」的組織就記成 WatchEvent。
   第一次跑只記下現在的最大 id，不補發舊資料。
2. send()：照每個人的頻率寄信——重大裁罰當天寄（每週、每日都是），其餘每日或每週（預設週一）彙整一封；
   沒有新事不寄；寄過的記 WatchDelivery，重跑不重寄。設「不寄信」的人什麼都不寄。

只寄站上本來就公開的資料；信只寄給關注者本人。寄信沿用 LK-99 的 SMTP：沒設 EMAIL_HOST 就不寄（事件留著），
一次最多寄 WATCH_NOTIFY_MAX_PER_RUN 封（不把 Gmail 每日額度用光、管理員的資料回報信照常寄得出去），沒寄完的下次再寄。
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from orgs.models import AnnualDonorList, OrgDocument, Penalty, Project

from .models import Follow, FollowSetting, WatchCursor, WatchDelivery, WatchEvent

logger = logging.getLogger(__name__)

UNSUBSCRIBE_SALT = "community.watch.unsubscribe"
# 週一封＋寬限：改回寄信時不把關掉期間累積的舊事件一次寄出
EVENT_WINDOW = timedelta(days=8)
EVENT_KEEP = timedelta(days=90)
# 一封信裡每個組織最多列幾筆，其餘寫「還有 N 筆」
ITEMS_PER_ORG = 5

TAB_FOR_KIND = {
    WatchEvent.Kind.PENALTY: "penalties",
    WatchEvent.Kind.ANNUAL_LIST: "donations",
    WatchEvent.Kind.DOCUMENT: "finance",
    WatchEvent.Kind.PERMIT: "projects",
}


# ── 誰收得到信 ──────────────────────────────────────────────


def notify_email(user) -> str:
    """寄到哪：Google 登入時的 Email 優先，沒有才用帳號本身的 Email；都沒有就是空字串（不能關注）。"""
    google = getattr(user, "google_account", None)
    return (google.email if google else "") or (user.email or "")


def frequency_of(user) -> str:
    setting = FollowSetting.objects.filter(user=user).first()
    return setting.frequency if setting else FollowSetting.Frequency.WEEKLY


# ── 一鍵取消 ────────────────────────────────────────────────


def unsubscribe_token(user_id: int, ubn: str = "") -> str:
    """信裡的一鍵取消：有 ubn＝取消關注那個組織；沒有＝所有關注都不再寄信。不過期（信可能很久以後才點）。"""
    return signing.dumps({"u": user_id, "o": ubn}, salt=UNSUBSCRIBE_SALT, compress=True)


def apply_unsubscribe(token: str) -> dict | None:
    """回傳 {"scope": "org", "name": 組織名} 或 {"scope": "all"}；token 不對回傳 None。重複點也安全。"""
    try:
        data = signing.loads(token or "", salt=UNSUBSCRIBE_SALT)
    except signing.BadSignature:
        return None
    user_id, ubn = data.get("u"), data.get("o") or ""
    if not isinstance(user_id, int):
        return None
    if ubn:
        follow = Follow.objects.filter(user_id=user_id, organization__ubn=ubn).select_related("organization").first()
        name = follow.organization.name if follow else ""
        Follow.objects.filter(user_id=user_id, organization__ubn=ubn).delete()
        if not name:
            from orgs.models import Organization

            name = Organization.objects.filter(ubn=ubn).values_list("name", flat=True).first() or ""
        return {"scope": "org", "name": name}
    from django.contrib.auth import get_user_model

    if not get_user_model().objects.filter(pk=user_id).exists():
        return None
    FollowSetting.objects.update_or_create(user_id=user_id, defaults={"frequency": FollowSetting.Frequency.OFF})
    return {"scope": "all"}


# ── 比對新資料 ──────────────────────────────────────────────


def _penalty_title(p: Penalty) -> str:
    when = f"{p.decided_on.year - 1911}/{p.decided_on.month}/{p.decided_on.day}" if p.decided_on else "處分日期未載"
    level = p.get_level_display()
    what = p.level_note if p.level == Penalty.Level.MAJOR and p.level_note else (p.content or "").strip()
    what = re.sub(r"\s+", " ", what)[:80]
    return f"{level}・{p.get_category_display()}｜{p.authority or '處分機關未載'}（{when}）{what}"


def _permit_key(p: Project) -> str:
    # 地方核准與衛福部是同一檔時（LK-170）許可文號的號碼相同，用號碼當識別，不重複通知
    m = re.search(r"\d{9,12}", p.permit_no or "")
    return f"permit:{m.group(0)}" if m else f"id:{p.pk}"


SOURCES = (
    # (cursor 名稱, queryset, 轉成 (kind, key, title, major))
    (
        "penalty",
        lambda: Penalty.objects.all(),
        lambda p: (WatchEvent.Kind.PENALTY, f"id:{p.pk}", _penalty_title(p), p.level == Penalty.Level.MAJOR),
    ),
    (
        "annual_list",
        lambda: AnnualDonorList.objects.all(),
        lambda x: (WatchEvent.Kind.ANNUAL_LIST, f"id:{x.pk}",
                   f"{x.year} 年度捐贈名單清冊（{x.get_direction_display()}）", False),
    ),
    (
        "document",
        lambda: OrgDocument.objects.all(),
        lambda d: (WatchEvent.Kind.DOCUMENT, f"id:{d.pk}", f"{d.year} 年度{d.get_kind_display()}：{d.title}", False),
    ),
    (
        "permit",
        lambda: Project.objects.filter(channel=Project.Channel.PERMIT),
        lambda p: (WatchEvent.Kind.PERMIT, _permit_key(p),
                   f"勸募活動：{p.name}" + (f"（{p.permit_no}）" if p.permit_no else ""), False),
    ),
)


def scan() -> dict[str, int]:
    """把上次比對之後新進的資料記成事件（只記有人關注的組織）。回傳 {種類: 新事件數}。"""
    followed = set(Follow.objects.values_list("organization_id", flat=True).distinct())
    counts: dict[str, int] = {}
    for name, queryset, describe in SOURCES:
        with transaction.atomic():
            cursor, created = WatchCursor.objects.select_for_update().get_or_create(name=name)
            model_qs = queryset()
            top = model_qs.model.objects.aggregate(m=Max("pk"))["m"] or 0
            if created:  # 第一次：只記下現況，不補發
                cursor.last_id = top
                cursor.save(update_fields=["last_id"])
                counts[name] = 0
                continue
            new = 0
            if followed and top > cursor.last_id:
                rows = model_qs.filter(pk__gt=cursor.last_id, pk__lte=top, organization_id__in=followed)
                for obj in rows.iterator():
                    kind, key, title, major = describe(obj)
                    _, made = WatchEvent.objects.get_or_create(
                        organization_id=obj.organization_id, kind=kind, key=key[:100],
                        defaults={"title": title[:300], "major": major},
                    )
                    new += made
            cursor.last_id = max(cursor.last_id, top)
            cursor.save(update_fields=["last_id"])
            counts[name] = new
    WatchEvent.objects.filter(created_at__lt=timezone.now() - EVENT_KEEP).delete()
    return counts


# ── 寄信 ───────────────────────────────────────────────────


@dataclass
class Pending:
    user: object
    email: str
    frequency: str
    events: list = field(default_factory=list)


def _pending(now) -> list[Pending]:
    """每個要收信的人還沒寄過的事件（只算關注之後才出現、在 EVENT_WINDOW 內的）。"""
    since = now - EVENT_WINDOW
    follows = (
        Follow.objects.select_related("user__google_account", "user__follow_setting", "organization")
        .filter(user__is_active=True)
        .order_by("user_id", "organization__name")
    )
    by_user: dict[int, Pending] = {}
    follow_at: dict[tuple[int, int], object] = {}
    for f in follows:
        setting = getattr(f.user, "follow_setting", None)
        freq = setting.frequency if setting else FollowSetting.Frequency.WEEKLY
        email = notify_email(f.user)
        if freq == FollowSetting.Frequency.OFF or not email:
            continue
        by_user.setdefault(f.user_id, Pending(f.user, email, freq))
        follow_at[(f.user_id, f.organization_id)] = f.created_at
    if not by_user:
        return []
    org_ids = {org for _, org in follow_at}
    events = list(
        WatchEvent.objects.filter(organization_id__in=org_ids, created_at__gte=since)
        .select_related("organization")
        .order_by("organization__name", "-major", "created_at")
    )
    sent = set(
        WatchDelivery.objects.filter(user_id__in=by_user, event__in=events).values_list("user_id", "event_id")
    )
    for ev in events:
        for uid, p in by_user.items():
            at = follow_at.get((uid, ev.organization_id))
            if at is not None and ev.created_at >= at and (uid, ev.pk) not in sent:
                p.events.append(ev)
    return [p for p in by_user.values() if p.events]


def _org_url(ubn: str, kind: str) -> str:
    site = settings.SITE_URL.rstrip("/")
    return f"{site}/orgs/{ubn}?tab={TAB_FOR_KIND.get(kind, 'overview')}"


def watch_email(p: Pending, events: list, major_only: bool) -> EmailMessage:
    site = settings.SITE_URL.rstrip("/")
    by_org: dict[int, list] = defaultdict(list)
    for ev in events:
        by_org[ev.organization_id].append(ev)
    orgs = [evs[0].organization for evs in by_org.values()]
    if major_only:
        subject = f"[NPOFile] 重大裁罰：{orgs[0].name}" + (f" 等 {len(orgs)} 個組織" if len(orgs) > 1 else "")
        intro = "你關注的組織有新的重大裁罰紀錄："
    else:
        lead = "重大裁罰與新資料" if any(ev.major for ev in events) else "你關注的組織有新資料"
        subject = f"[NPOFile] {lead}：{orgs[0].name}" + (f" 等 {len(orgs)} 個組織" if len(orgs) > 1 else "")
        intro = "你關注的組織有新資料："
    lines = [intro, ""]
    for evs in by_org.values():
        org = evs[0].organization
        lines.append(f"■ {org.name}")
        for ev in evs[:ITEMS_PER_ORG]:
            lines.append(f"  ・{ev.get_kind_display()}：{ev.title}")
            lines.append(f"    {_org_url(org.ubn, ev.kind)}")
        if len(evs) > ITEMS_PER_ORG:
            lines.append(f"  ・還有 {len(evs) - ITEMS_PER_ORG} 筆，到組織頁看：{site}/orgs/{org.ubn}")
        lines.append(f"  不再關注這個組織：{site}/watch/unsubscribe?token={unsubscribe_token(p.user.pk, org.ubn)}")
        lines.append("")
    all_off = f"{site}/watch/unsubscribe?token={unsubscribe_token(p.user.pk)}"
    lines += [
        "資料來自政府與組織公開的資料，詳細內容與出處以組織頁為準。",
        f"調整關注與寄信頻率：{site}/watch",
        f"所有關注都不再寄信：{all_off}",
    ]
    return EmailMessage(
        subject=subject,
        body="\n".join(lines),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[p.email],
        headers={
            # 信箱的「取消訂閱」按鈕（RFC 8058 一鍵取消）：POST 到後端，不需要登入
            "List-Unsubscribe": f"<{site}/api/watch/unsubscribe?token={unsubscribe_token(p.user.pk)}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )


def _digest_due(frequency: str, now) -> bool:
    if frequency == FollowSetting.Frequency.DAILY:
        return True
    return timezone.localtime(now).weekday() == settings.WATCH_WEEKLY_WEEKDAY


def send(now=None) -> dict[str, int]:
    """寄出該寄的信。回傳 {"sent": 封數, "failed": 封數, "left": 額度用完還沒寄的人數}。"""
    now = now or timezone.now()
    result = {"sent": 0, "failed": 0, "left": 0}
    if not settings.EMAIL_HOST:
        return result
    budget = settings.WATCH_NOTIFY_MAX_PER_RUN
    for p in _pending(now):
        if _digest_due(p.frequency, now):
            batches = [(p.events, False)]
        else:
            majors = [ev for ev in p.events if ev.major]
            batches = [(majors, True)] if majors else []
        for events, major_only in batches:
            if budget <= 0:
                result["left"] += 1
                continue
            budget -= 1
            try:
                watch_email(p, events, major_only).send()
            except Exception:  # 一個人寄不出去不影響其他人；下次排程再寄
                logger.exception("關注通知寄不出去（使用者 #%s）", p.user.pk)
                result["failed"] += 1
                continue
            with transaction.atomic():
                WatchDelivery.objects.bulk_create(
                    [WatchDelivery(user=p.user, event=ev) for ev in events], ignore_conflicts=True
                )
                Follow.objects.filter(user=p.user, organization_id__in={ev.organization_id for ev in events}).update(
                    last_notified_at=now
                )
            result["sent"] += 1
    return result
