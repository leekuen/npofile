"""後台「網站流量」頁的數字（LK-94）。"""

from datetime import timedelta

from django.db.models import Avg, Count, Max
from django.db.models.functions import TruncDate
from django.utils import timezone

from orgs.models import Organization

from .models import PageView, SearchQuery

PERIODS = (7, 30, 90)

# AI 助理與 AI 搜尋的網域（LK-148）：訪客從這些地方點進來，算「AI 助理帶來」。子網域也算（例：www.perplexity.ai）
AI_HOSTS = {
    "chatgpt.com": "ChatGPT",
    "chat.openai.com": "ChatGPT",
    "openai.com": "ChatGPT",
    "perplexity.ai": "Perplexity",
    "claude.ai": "Claude",
    "gemini.google.com": "Gemini",
    "bard.google.com": "Gemini",
    "copilot.microsoft.com": "Microsoft Copilot",
    "deepseek.com": "DeepSeek",
    "chat.deepseek.com": "DeepSeek",
    "kimi.moonshot.cn": "Kimi",
    "kimi.com": "Kimi",
    "doubao.com": "豆包",
    "grok.com": "Grok",
    "x.ai": "Grok",
    "meta.ai": "Meta AI",
    "you.com": "You.com",
    "phind.com": "Phind",
    "poe.com": "Poe",
    "felo.ai": "Felo",
    "genspark.ai": "Genspark",
    "mistral.ai": "Mistral Le Chat",
}


def ai_assistant(host: str) -> str:
    """referrer 網域是哪個 AI 助理；不是就回空字串。"""
    host = (host or "").lower()
    for domain, name in AI_HOSTS.items():
        if host == domain or host.endswith("." + domain):
            return name
    return ""


def ai_referrals(qs) -> dict:
    """AI 助理帶來的瀏覽：總數、各家筆數（多到少）。"""
    by_name: dict[str, int] = {}
    for row in qs.exclude(referrer_host="").values("referrer_host").annotate(n=Count("id")):
        name = ai_assistant(row["referrer_host"])
        if name:
            by_name[name] = by_name.get(name, 0) + row["n"]
    rows = sorted(({"name": k, "n": v} for k, v in by_name.items()), key=lambda r: (-r["n"], r["name"]))
    return {"total": sum(r["n"] for r in rows), "rows": rows}

# 揭露徽章程式碼的連結都帶 ?utm_source=npofile-badge（LK-180，web/lib/badge-codes.ts 同一串）
BADGE_UTM = "npofile-badge"


def badge_referrals(qs, limit: int = 10) -> dict:
    """徽章帶來的瀏覽（LK-180）：落地網址 utm_source＝npofile-badge 的筆數，加上前 limit 個來源網站。
    沒有外站來源的（瀏覽器不送 referrer）另算 unknown，仍在合計裡。"""
    badge = qs.filter(utm_source=BADGE_UTM)
    rows = list(
        badge.exclude(referrer_host="").values("referrer_host").annotate(n=Count("id")).order_by("-n", "referrer_host")[:limit]
    )
    return {"total": badge.count(), "rows": rows, "unknown": badge.filter(referrer_host="").count()}


def utm_sources(qs, limit: int = 15) -> list:
    """utm 來源（LK-201）：落地網址帶的 utm_source 依值分組，前 limit 名（空白不列）。
    例：IG 貼文逐篇的 ig-devlog-01、個人主頁連結、徽章的 npofile-badge。"""
    return list(
        qs.exclude(utm_source="").values("utm_source").annotate(n=Count("id")).order_by("-n", "utm_source")[:limit]
    )


COUNTRY_NAMES = {
    "TW": "台灣", "HK": "香港", "MO": "澳門", "CN": "中國", "JP": "日本", "KR": "韓國",
    "SG": "新加坡", "MY": "馬來西亞", "TH": "泰國", "VN": "越南", "PH": "菲律賓", "ID": "印尼",
    "IN": "印度", "AU": "澳洲", "NZ": "紐西蘭", "US": "美國", "CA": "加拿大", "GB": "英國",
    "DE": "德國", "FR": "法國", "NL": "荷蘭", "IE": "愛爾蘭", "SE": "瑞典", "FI": "芬蘭",
}


def country_name(code: str) -> str:
    """後台顯示用：常見國家給中文名，其餘顯示代碼；空白＝未知（含 LK-134 之前的舊紀錄）。"""
    if not code:
        return "未知"
    return COUNTRY_NAMES.get(code, code)


def search_terms(start_day, limit: int = 30) -> dict:
    """搜尋字（LK-182）：熱門（次數、平均結果數）與零結果（次數、最後一次時間），各前 limit 個。
    一筆＝一位訪客一天搜一次這個字（翻頁、換篩選不重複算）。"""
    qs = SearchQuery.objects.filter(day__gte=start_day)
    top = list(
        qs.values("query").annotate(n=Count("id"), avg=Avg("result_count")).order_by("-n", "query")[:limit]
    )
    for r in top:
        r["avg"] = round(r["avg"] or 0)
    zero = list(
        qs.filter(result_count=0)
        .values("query")
        .annotate(n=Count("id"), last=Max("created_at"))
        .order_by("-n", "-last", "query")[:limit]
    )
    return {
        "total": qs.count(),
        "zero_total": qs.filter(result_count=0).count(),
        "top": top,
        "zero": zero,
    }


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
    ai = ai_referrals(qs)
    badge = badge_referrals(qs)
    utm = utm_sources(qs)

    # LK-134 訪客地區：國家按瀏覽數；城市連同國家一起列（同名城市不混）
    countries = list(
        qs.values("country").annotate(n=Count("id"), v=Count("visitor", distinct=True)).order_by("-n", "country")
    )
    for r in countries:
        r["name"] = country_name(r["country"])
        r["pct"] = round(r["n"] * 100 / views) if views else 0
    cities = list(
        qs.exclude(city="").values("country", "city").annotate(n=Count("id")).order_by("-n", "city")[:15]
    )
    for r in cities:
        r["country_name"] = country_name(r["country"])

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
        "ai": ai,
        "badge": badge,
        "utm": utm,
        "search": search_terms(start_day),
        "visitors": visitors,
        "per_visitor": round(views / visitors, 1) if visitors else 0,
        "mobile_share": mobile_share,
        "daily": daily,
        "top_pages": top_pages,
        "top_orgs": top_orgs,
        "referrers": referrers,
        "direct": direct,
        "countries": countries,
        "cities": cities,
        "devices": device_rows,
        "kinds": kind_rows,
        "total_all_time": PageView.objects.count(),
        "first_at": PageView.objects.order_by("created_at").values_list("created_at", flat=True).first(),
    }
