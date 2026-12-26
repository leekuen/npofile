"""後台首頁（LK-345）：上半「等你決定」、下半「儀表板」。

每一張待辦卡的筆數要等於點進去那個清單看到的筆數：這裡的條件跟各 admin 清單的預設條件是同一套，
改清單的預設條件時要一起改（tests/test_admin_home.py 會拿兩邊的筆數對）。
沒有該資料檢視權限的管理員：不查詢、也不顯示。只讀，不寫任何資料。
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from django.contrib import admin
from django.db.models import Count, Min
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

from analytics.models import PageView, SearchTermReview
from community.models import Comment, DataReport, DonationSubmission, DonorProfile, OrgApplication, OrgClaim
from crawling import health
from crawling.models import CrawlerSource, CrawlRecord, OrgSiteWatch
from orgs.models import DonorMergeCandidate, Organization

CHART_DAYS = 30

# (群組, 名稱, 要你做什麼, model, 查詢條件, 不含, 清單網址參數, 開始等待的時間欄位)
QUEUES = (
    ("waiting", "組織收錄申請", "核准收錄或退回", OrgApplication,
     {"status": OrgApplication.Status.PENDING}, {}, "", "created_at"),
    ("waiting", "組織認領", "確認申請人是不是這個組織的人", OrgClaim,
     {"status": OrgClaim.Status.PENDING_REVIEW}, {}, "?status__exact=pending_review", "created_at"),
    ("waiting", "資料有誤回報", "查證、改好後勾「處理完了」", DataReport,
     {"handled": False}, {}, "?handled__exact=0", "created_at"),
    ("waiting", "捐贈資料送件", "對照佐證網址，核准上架或退回", DonationSubmission,
     {"status": DonationSubmission.Status.PENDING}, {}, "", "created_at"),
    ("waiting", "留言", "核准公開或退回", Comment,
     {"status": Comment.Status.PENDING}, {}, "", "created_at"),
    ("check", "爬蟲資料審核", "自動檢查沒過的資料：核准上架或退回", CrawlRecord,
     {"status": CrawlRecord.Status.PENDING}, {"ubn": ""}, "", "created_at"),
    ("check", "官網疑似換人", "判斷官網是不是已經不屬於這個組織", OrgSiteWatch,
     {"state": OrgSiteWatch.State.OPEN}, {}, "", "found_at"),
    ("check", "搜不到的字", "同意設為別名或退回", SearchTermReview,
     {"status": SearchTermReview.Status.PENDING}, {}, "?status__exact=pending", "judged_at"),
    ("check", "捐款人合併", "確認是不是同一家公司", DonorMergeCandidate,
     {"status": DonorMergeCandidate.Status.PENDING}, {}, "?status__exact=pending", "created_at"),
)

GROUPS = (("waiting", "有人在等你回覆"), ("check", "資料要你判斷"))


def _can_view(request, model) -> bool:
    model_admin = admin.site._registry.get(model)
    return bool(model_admin) and model_admin.has_view_permission(request)


def _url(model, query: str = "") -> str:
    return reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist") + query


def _waited(since, today) -> str:
    if since is None:
        return ""
    days = (today - timezone.localtime(since).date()).days
    return "今天進來的" if days <= 0 else f"最久的已等 {days} 天"


def decisions(request) -> dict:
    """等你決定的事。groups 只放筆數大於 0 的；clear 是目前沒有事的項目名稱。"""
    today = timezone.localdate()
    found = {key: [] for key, _ in GROUPS}
    clear, checked = [], 0
    for group, name, action, model, only, skip, query, since_field in QUEUES:
        if not _can_view(request, model):
            continue
        checked += 1
        qs = model.objects.filter(**only)
        if skip:
            qs = qs.exclude(**skip)
        row = qs.order_by().aggregate(n=Count("pk"), since=Min(since_field))
        if not row["n"]:
            clear.append(name)
            continue
        found[group].append({"name": name, "action": action, "count": row["n"], "url": _url(model, query),
                             "waited": _waited(row["since"], today)})
    groups = [{"title": title, "items": found[key]} for key, title in GROUPS if found[key]]
    total = sum(i["count"] for g in groups for i in g["items"])
    return {"groups": groups, "total": total, "clear": clear, "checked": checked}


def traffic() -> dict:
    """最近 30 天每日瀏覽，加上最近 7 個完整天與再前 7 天的比較。「不重複訪客」＝每天不重複訪客的加總（同 analytics/stats）。

    比較不含今天：今天還沒過完，算進去會一直偏低。所以這兩個數字跟「網站流量」頁的「最近 7 天」（含今天）不同。
    """
    today = timezone.localdate()
    start = today - timedelta(days=CHART_DAYS - 1)
    since = timezone.make_aware(datetime.combine(start, time.min))
    rows = (PageView.objects.filter(created_at__gte=since).annotate(day=TruncDate("created_at"))
            .values("day").annotate(views=Count("id"), visitors=Count("visitor", distinct=True)).order_by())
    by_day = {r["day"]: r for r in rows}
    daily = []
    for i in range(CHART_DAYS):
        day = start + timedelta(days=i)
        row = by_day.get(day, {})
        daily.append({"day": day, "views": row.get("views", 0), "visitors": row.get("visitors", 0)})
    peak = max([d["views"] for d in daily] + [1])
    for d in daily:
        d["pct"] = round(d["views"] * 100 / peak)

    def card(label: str, key: str) -> dict:
        now = sum(d[key] for d in daily[-8:-1])
        before = sum(d[key] for d in daily[-15:-8])
        if before:
            change = round((now - before) * 100 / before)
            note = f"比再前 7 天{'多' if change > 0 else '少'} {abs(change)}%" if change else "和再前 7 天差不多"
        else:
            note = "再前 7 天沒有資料"
        return {"label": label, "value": now, "note": note}

    return {"cards": [card("前 7 天瀏覽頁數（不含今天）", "views"), card("前 7 天訪客人次（不含今天）", "visitors")], "daily": daily,
            "start": start, "today": today, "url": _url(PageView)}


def dashboard(request) -> dict:
    out = {"cards": [], "traffic": None, "sources": None}
    if _can_view(request, PageView):
        out["traffic"] = traffic()
        out["cards"] += out["traffic"]["cards"]
    week_ago = timezone.now() - timedelta(days=7)
    if _can_view(request, Organization):
        new = Organization.objects.filter(created_at__gte=week_ago).count()
        out["cards"].append({"label": "收錄組織", "value": Organization.objects.count(), "note": f"近 7 天新增 {new:,}"})
    if _can_view(request, DonorProfile):
        new = DonorProfile.objects.filter(user__date_joined__gte=week_ago).count()
        out["cards"].append({"label": "註冊帳號", "value": DonorProfile.objects.count(), "note": f"近 7 天新增 {new:,}"})
    if _can_view(request, CrawlerSource):
        items = [{"name": s.name, "streak": health.streak_text(s), "reason": health.plain_reason(s.last_error),
                  "url": reverse("admin:crawling_crawlrun_changelist") + f"?source__id__exact={s.pk}"}
                 for s in health.alerts()]
        out["sources"] = {"items": items, "url": _url(CrawlerSource)}
    return out
