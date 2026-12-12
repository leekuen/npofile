"""後台「網站流量」頁的數字（LK-94）。"""

from datetime import timedelta

from django.db.models import Avg, Count, Max, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from orgs import name_search, search_suggest
from orgs.models import Organization

from .models import ActionEvent, PageView, SearchQuery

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
        .annotate(n=Count("id"), last=Max("created_at"), filtered=Count("id", filter=Q(filtered=True)))
        .order_by("-n", "-last", "query")[:limit]
    )
    # LK-252：零結果時點了「你可能在找」幾次（同一段期間、同一個字）
    rescued = dict(
        ActionEvent.objects.filter(
            day__gte=start_day, kind=ActionEvent.Kind.RESCUE_CLICK, detail__in=[r["query"] for r in zero]
        )
        .values("detail")
        .annotate(n=Count("id"))
        .values_list("detail", "n")
    )
    for r in zero:
        r["rescued"] = rescued.get(r["query"], 0)
        r["found"], r["similar"] = current_hits(r["query"])
    # LK-298：現在搜得到的排後面（穩定排序，同一群裡維持次數順序）
    zero.sort(key=lambda r: r["found"] > 0)
    # LK-252：完全符合 0 筆、改列相近結果的字（不算在搜不到裡）
    approx_qs = qs.filter(approximate=True)
    approx = list(
        approx_qs.values("query").annotate(n=Count("id"), last=Max("created_at")).order_by("-n", "-last", "query")[:limit]
    )
    return {
        "total": qs.count(),
        "zero_total": qs.filter(result_count=0).count(),
        "top": top,
        "zero": zero,
        "approx_total": approx_qs.count(),
        "approx": approx,
    }


def current_hits(query: str) -> tuple[int, bool]:
    """這個字現在用查資料庫（不帶篩選）完全符合幾個組織；0 個時另外回報是不是有相近結果（LK-252）可列（LK-298）。"""
    q = name_search.query_of({"q": query})
    if not q:
        return 0, False
    n = name_search.search(Organization.objects.all(), q, synonyms=True).count()
    return n, not n and bool(search_suggest.confident_ids(q))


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
    bots = preview_bots(qs, start_day)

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
        "funnel": funnel(qs, start_day, bots["visitors"]),
        "actions": actions(start_day),
        "unlock": unlock_funnel(today),
        "bots": {"visitors": len(bots["visitors"]), "views": bots["views"]},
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


# ---- 關鍵動作（LK-207） ----

TAB_LABELS = {
    "overview": "總覽",
    "donations": "募款與捐款人",
    "impact": "做了什麼",
    "finance": "財務與年報",
    "projects": "捐款專案",
    "grants": "政府補助",
    "penalties": "受裁罰紀錄",
}
SHARE_LABELS = {"open": "打開推薦小卡", "download": "下載圖片", "share": "手機分享", "copy": "複製連結"}
# 分享視窗（LK-263）：detail 是「管道 頁面路徑」
PAGE_SHARE_LABELS = {
    "line": "LINE",
    "facebook": "Facebook",
    "messenger": "Messenger",
    "threads": "Threads",
    "x": "X",
    "copy": "複製連結",
}
PAGE_SHARE_KINDS = (("/orgs/", "組織頁"), ("/donors/", "捐款企業頁"), ("/categories/", "領域頁"))
RANK_BUCKETS = ((1, 1, "第 1 筆"), (2, 2, "第 2 筆"), (3, 3, "第 3 筆"), (4, 5, "第 4–5 筆"), (6, 10, "第 6–10 筆"), (11, None, "第 11 筆以後"))

# 疑似連結預覽爬蟲：同一頁、前後相隔不超過 PREVIEW_GAP_SECONDS 秒、至少 PREVIEW_MIN_VISITORS 位「當天只看一頁、
# 沒有任何搜尋或關鍵動作」的訪客一起出現。Meta 等分享預覽會從各國機房用一般瀏覽器資訊同時抓同一頁（12/3 實例）。
PREVIEW_GAP_SECONDS = 2
PREVIEW_MIN_VISITORS = 3


def preview_bots(qs, start_day) -> dict:
    """回 {"visitors": {(day, visitor), …}, "views": 筆數}。只標示，不刪資料。"""
    pages = {}
    for row in (
        qs.annotate(day=TruncDate("created_at")).values("day", "visitor").annotate(n=Count("id")).filter(n=1)
    ):
        pages[(row["day"], row["visitor"])] = None
    if not pages:
        return {"visitors": set(), "views": 0}
    active = set(
        ActionEvent.objects.filter(day__gte=start_day).values_list("day", "visitor").distinct()
    ) | set(SearchQuery.objects.filter(day__gte=start_day).values_list("day", "visitor").distinct())
    singles = []
    for pv in qs.filter(visitor__in={v for _, v in pages}).values("visitor", "path", "created_at"):
        key = (timezone.localdate(pv["created_at"]), pv["visitor"])
        if key in pages and key not in active:
            singles.append((pv["path"], pv["created_at"], key))
    singles.sort()
    flagged: set = set()
    group: list = []
    for item in singles + [None]:
        if group and (
            item is None
            or item[0] != group[-1][0]
            or (item[1] - group[-1][1]).total_seconds() > PREVIEW_GAP_SECONDS
        ):
            if len({g[2] for g in group}) >= PREVIEW_MIN_VISITORS:
                flagged |= {g[2] for g in group}
            group = []
        if item is not None:
            group.append(item)
    return {"visitors": flagged, "views": len(flagged)}


def _pairs(qs, day_field="day") -> set:
    if day_field == "created_at":
        qs = qs.annotate(d=TruncDate("created_at"))
        day_field = "d"
    return set(qs.values_list(day_field, "visitor").distinct())


def funnel(qs, start_day, bots: set) -> list:
    """漏斗（當天訪客）：每一步各自算「當天有沒有做到」，不要求順序；分母是來訪（不含疑似爬蟲）。"""
    landing = _pairs(qs, "created_at") - bots
    events = ActionEvent.objects.filter(day__gte=start_day)
    steps = [
        ("來訪", landing),
        (
            "搜尋",
            (_pairs(SearchQuery.objects.filter(day__gte=start_day)) | _pairs(qs.filter(kind=PageView.Kind.SEARCH), "created_at"))
            & landing,
        ),
        ("看組織頁", _pairs(qs.filter(kind=PageView.Kind.ORG), "created_at") & landing),
        ("切換分頁", _pairs(events.filter(kind=ActionEvent.Kind.TAB)) & landing),
        ("去官網捐款", _pairs(events.filter(kind=ActionEvent.Kind.DONATE)) & landing),
    ]
    base = len(landing)
    return [{"label": label, "n": len(s), "pct": round(len(s) * 100 / base) if base else 0} for label, s in steps]


def actions(start_day) -> dict:
    """分頁點擊、去官網捐款最多的組織、其他外連、分享推薦小卡、搜尋結果點擊（LK-207）。"""
    events = ActionEvent.objects.filter(day__gte=start_day)

    tab_rows = {
        r["detail"]: r
        for r in events.filter(kind=ActionEvent.Kind.TAB).values("detail").annotate(n=Count("id"))
    }
    tabs = [
        {"label": label, "n": tab_rows.get(key, {}).get("n", 0)}
        for key, label in TAB_LABELS.items()
    ]
    # 人次＝每天各算的不重複訪客加總
    tab_people = {
        key: len(_pairs(events.filter(kind=ActionEvent.Kind.TAB, detail=key))) for key in TAB_LABELS
    }
    for row, key in zip(tabs, TAB_LABELS):
        row["v"] = tab_people[key]
    tab_peak = max([t["n"] for t in tabs] + [1])
    for t in tabs:
        t["pct"] = round(t["n"] * 100 / tab_peak)

    donate = events.filter(kind=ActionEvent.Kind.DONATE)
    donate_orgs = list(donate.values("org_ubn").annotate(n=Count("id")).order_by("-n", "org_ubn")[:20])
    names = dict(Organization.objects.filter(ubn__in=[r["org_ubn"] for r in donate_orgs]).values_list("ubn", "name"))
    for r in donate_orgs:
        r["name"] = names.get(r["org_ubn"], "（名冊查無）")
        r["v"] = len(_pairs(donate.filter(org_ubn=r["org_ubn"])))

    outbound = list(
        events.filter(kind=ActionEvent.Kind.OUTBOUND).values("detail").annotate(n=Count("id")).order_by("-n", "detail")[:15]
    )

    share_counts = {
        r["detail"]: r["n"] for r in events.filter(kind=ActionEvent.Kind.SHARE).values("detail").annotate(n=Count("id"))
    }
    share = [{"label": label, "n": share_counts.get(key, 0)} for key, label in SHARE_LABELS.items()]

    page_share = page_share_stats(events.filter(kind=ActionEvent.Kind.PAGE_SHARE))

    clicks = events.filter(kind=ActionEvent.Kind.SEARCH_CLICK)
    click_total = clicks.count()
    ranks = []
    for lo, hi, label in RANK_BUCKETS:
        n = clicks.filter(rank__gte=lo, **({"rank__lte": hi} if hi else {})).count()
        ranks.append({"label": label, "n": n, "pct": round(n * 100 / click_total) if click_total else 0})
    click_terms = list(
        clicks.values("detail").annotate(n=Count("id"), avg=Avg("rank")).order_by("-n", "detail")[:15]
    )
    for r in click_terms:
        r["avg"] = round(r["avg"] or 0, 1)

    return {
        "total": events.count(),
        "tabs": tabs,
        "tab_total": sum(t["n"] for t in tabs),
        "donate_total": donate.count(),
        "donate_orgs": donate_orgs,
        "outbound": outbound,
        "outbound_total": events.filter(kind=ActionEvent.Kind.OUTBOUND).count(),
        "share": share,
        "share_total": sum(s["n"] for s in share),
        "page_share": page_share,
        "click_total": click_total,
        "ranks": ranks,
        "click_terms": click_terms,
    }


def page_share_stats(qs) -> dict:
    """分享視窗按鈕（LK-263）：各管道、各頁面種類、最常被分享的頁（前 15，附名稱）。"""
    from orgs import taxonomy
    from orgs.models import Donor

    by_channel = {k: 0 for k in PAGE_SHARE_LABELS}
    by_kind = {label: 0 for _, label in PAGE_SHARE_KINDS}
    by_page: dict[str, int] = {}
    for r in qs.values("detail").annotate(n=Count("id")):
        channel, _, page = r["detail"].partition(" ")
        if channel in by_channel:
            by_channel[channel] += r["n"]
        for prefix, label in PAGE_SHARE_KINDS:
            if page.startswith(prefix):
                by_kind[label] += r["n"]
        by_page[page] = by_page.get(page, 0) + r["n"]
    top = sorted(by_page.items(), key=lambda kv: (-kv[1], kv[0]))[:15]

    org_ids = [p.split("/")[2] for p, _ in top if p.startswith("/orgs/")]
    donor_ids = [int(p.split("/")[2]) for p, _ in top if p.startswith("/donors/")]
    org_names = dict(Organization.objects.filter(ubn__in=org_ids).values_list("ubn", "name"))
    donor_names = dict(Donor.objects.filter(id__in=donor_ids).values_list("id", "name"))

    def name(page: str) -> str:
        key = page.split("/")[2]
        if page.startswith("/orgs/"):
            return org_names.get(key, "（名冊查無）")
        if page.startswith("/donors/"):
            return donor_names.get(int(key), "（查無此企業）")
        return taxonomy.LABELS.get(key, key)

    return {
        "total": sum(by_channel.values()),
        "channels": [{"label": PAGE_SHARE_LABELS[k], "n": n} for k, n in by_channel.items()],
        "kinds": [{"label": k, "n": n} for k, n in by_kind.items()],
        "pages": [{"page": p, "name": name(p), "n": n} for p, n in top],
    }


def unlock_funnel(today) -> list[dict]:
    """同議題資助者解鎖（LK-255）：近 7 天／近 30 天的點擊、從解鎖卡來的認領（開始／核准）。
    認領撤回是刪掉那一筆，所以不會算進來；核准＝目前狀態是「已核准」。"""
    from community.models import OrgClaim

    rows = []
    for days in (7, 30):
        start = today - timedelta(days=days - 1)
        claims = OrgClaim.objects.filter(source=OrgClaim.Source.PEER_FUNDERS, created_at__date__gte=start)
        rows.append({
            "days": days,
            "clicks": ActionEvent.objects.filter(kind=ActionEvent.Kind.UNLOCK_CLICK, day__gte=start).count(),
            "claims": claims.count(),
            "approved": claims.filter(status=OrgClaim.Status.APPROVED).count(),
        })
    return rows
