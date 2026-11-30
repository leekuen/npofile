"""後台「網站流量」頁的數字（LK-94）。"""

from datetime import timedelta

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from orgs.models import Organization

from .models import PageView

PERIODS = (7, 30, 90)


def summary(days: int) -> dict:
    today = timezone.localdate()
    start_day = today - timedelta(days=days - 1)
    qs = PageView.objects.filter(created_at__date__gte=start_day)

    views = qs.count()
    # 訪客代號每天換，所以「不重複訪客」＝每天的不重複訪客加總
    by_day = {
        row["day"]: row
        for row in qs.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(views=Count("id"), visitors=Count("visitor", distinct=True))
    }
    daily = []
    for i in range(days):
        day = start_day + timedelta(days=i)
        row = by_day.get(day, {})
        daily.append({"day": day, "views": row.get("views", 0), "visitors": row.get("visitors", 0)})
    visitors = sum(d["visitors"] for d in daily)
    peak = max([d["views"] for d in daily] + [1])
    for d in daily:
        d["pct"] = round(d["views"] * 100 / peak)

    devices = {row["device"]: row["n"] for row in qs.values("device").annotate(n=Count("id"))}
    mobile_share = round(devices.get(PageView.Device.MOBILE, 0) * 100 / views) if views else 0

    top_pages = list(qs.values("path").annotate(n=Count("id")).order_by("-n", "path")[:20])
    top_orgs = list(
        qs.exclude(org_ubn="").values("org_ubn").annotate(n=Count("id")).order_by("-n", "org_ubn")[:20]
    )
    names = dict(
        Organization.objects.filter(ubn__in=[r["org_ubn"] for r in top_orgs]).values_list("ubn", "name")
    )
    for r in top_orgs:
        r["name"] = names.get(r["org_ubn"], "（名冊查無）")
    referrers = list(
        qs.exclude(referrer_host="").values("referrer_host").annotate(n=Count("id")).order_by("-n")[:15]
    )
    direct = qs.filter(referrer_host="").count()

    def share(rows, key):
        for r in rows:
            r["pct"] = round(r["n"] * 100 / views) if views else 0
            r["label"] = r.get(key)
        return rows

    device_rows = share(
        [{"device": label, "n": devices.get(value, 0)} for value, label in PageView.Device.choices],
        "device",
    )
    kind_rows = share(
        [
            {"kind": label, "n": n}
            for value, label in PageView.Kind.choices
            if (n := qs.filter(kind=value).count())
        ],
        "kind",
    )

    return {
        "days": days,
        "start_day": start_day,
        "today": today,
        "views": views,
        "visitors": visitors,
        "per_visitor": round(views / visitors, 1) if visitors else 0,
        "mobile_share": mobile_share,
        "daily": daily,
        "top_pages": top_pages,
        "top_orgs": top_orgs,
        "referrers": referrers,
        "direct": direct,
        "devices": device_rows,
        "kinds": kind_rows,
        "total_all_time": PageView.objects.count(),
        "first_at": PageView.objects.order_by("created_at").values_list("created_at", flat=True).first(),
    }
