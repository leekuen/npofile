"""揭露層級（口徑見 tickets/LK-35）、近 5 年公開募款與近五年裁罰的期間定義。

只有這裡算分；後台、API、統計都讀這支。
"""

from __future__ import annotations

from datetime import date, timedelta

from django.db.models import Count, Exists, OuterRef, Prefetch, Q, QuerySet
from django.utils import timezone

from . import period
from .models import AgencyReport, AnnualFundraising, Donation, FinancialYear, Grant, OrgDocument, Organization, Penalty, Project

# 揭露層級（口徑見 tickets/LK-35）：四層依序達成，每一層的條件全部達到才算
LEVEL_NAMES = {0: "資料不足", 1: "身分可查", 2: "活動可查", 3: "財務可查", 4: "長期可查"}
# 給人看的等級名稱（使用者 2026-11-28 定案：銅銀金鑽石，最高一級參考台灣綠建築標章的「鑽石級」）
LEVEL_MEDALS = {0: "資料不足", 1: "銅", 2: "銀", 3: "金", 4: "鑽石"}
MAX_LEVEL = 4
FINANCIAL_RECENT_YEARS = 2  # 第 3 層：年度 ≥ 今年 − 2
CONSECUTIVE_YEARS = 3  # 第 4 層：連續 3 個年度
AGENCY_REPORT_MIN = 6  # 第 2 層：近 12 個月至少幾份一起夢想月報算有活動（使用者 2026-12-09，LK-272）


def today() -> date:
    return timezone.localdate()


def five_years_ago(ref: date | None = None) -> date:
    ref = ref or today()
    try:
        return ref.replace(year=ref.year - 5)
    except ValueError:  # 2/29
        return ref.replace(year=ref.year - 5, day=28)


def penalty_5y_filter(prefix: str = "") -> Q:
    return Q(**{f"{prefix}decided_on__gte": five_years_ago()})


def penalty_shown_q(prefix: str = "") -> Q:
    """組織頁直接顯示、站上各處會數到的裁罰（LK-57）：任何時期的重大＋處分日在近 5 年內的一般。
    輕微與超過 5 年（或沒有處分日）的一般收在組織頁「其他紀錄」，不算進任何數字。"""
    return Q(**{f"{prefix}level": Penalty.Level.MAJOR}) | (
        Q(**{f"{prefix}level": Penalty.Level.GENERAL}) & penalty_5y_filter(prefix)
    )


def has_data_q() -> Q:
    """「有資料」的組織（LK-46，列表排在前面）：組織頁上看得到任一種紀錄——近 5 年的勸募申報、勸募活動或集資、補助、
    財報、年報文件、捐款，或任何一筆裁罰（裁罰永久保留，不看年度）。只有基本資料（財政部名冊、分類、法人登記）的不算。"""
    pk = OuterRef("pk")
    return (
        Exists(AnnualFundraising.objects.filter(period.annual_q(), organization=pk))
        | Exists(Project.objects.filter(period.project_q(), organization=pk))
        | Exists(Grant.objects.filter(period.grant_q(), organization=pk))
        | Exists(FinancialYear.objects.filter(period.annual_q(), organization=pk))
        | Exists(OrgDocument.objects.filter(period.annual_q(), organization=pk))
        | Exists(Donation.objects.filter(period.donation_q(), organization=pk))
        | Exists(Penalty.objects.filter(organization=pk))
    )


def thin_org_q() -> Q:
    """不給搜尋引擎收錄的組織頁（LK-305，AdSense「缺乏價值的內容」退件後，使用者 2026-12-20 決定）：
    有資料（has_data），但揭露層級 0，而且沒有任何裁罰、沒有近 5 年捐款、勸募活動、年度勸募——這種頁面多半只有一筆補助或文件。
    頁面照樣開放瀏覽與站內連結，只是 noindex 而且不進網站地圖。
    沒有任何資料的組織（has_data=False）不在這裡：原本就不進網站地圖，頁面維持收錄。年度範圍與 has_data_q 同一套。"""
    pk = OuterRef("pk")
    substantive = (
        Q(disclosure_level__gt=0)
        | Exists(Penalty.objects.filter(organization=pk))
        | Exists(Donation.objects.filter(period.donation_q(), organization=pk))
        | Exists(Project.objects.filter(period.project_q(), organization=pk))
        | Exists(AnnualFundraising.objects.filter(period.annual_q(), organization=pk))
    )
    return Q(has_data=True) & ~substantive


def with_penalty_count(qs: QuerySet[Organization]) -> QuerySet[Organization]:
    """penalty_count_5y：直接顯示的裁罰筆數（近 5 年一般＋任何時期重大，LK-57）；penalty_major_count：其中重大的。"""
    return qs.annotate(
        penalty_count_5y=Count("penalties", filter=penalty_shown_q("penalties__"), distinct=True),
        penalty_major_count=Count("penalties", filter=Q(penalties__level=Penalty.Level.MAJOR), distinct=True),
    )


# 裁罰類型的排序（LK-143）：筆數多的在前，同筆數照這個順序；跟前台 web/lib/penalty-levels.ts 的 PENALTY_CATEGORIES 同一份順序
PENALTY_CATEGORY_ORDER = ["labor", "fundraising", "environment", "procurement", "subsidy_stop", "child_welfare",
                          "long_term_care", "preschool"]


def shown_penalty_categories(org: Organization) -> list[str]:
    """直接顯示的裁罰（同 penalty_count_5y 口徑）有哪幾類：筆數多的在前。分享預覽圖寫「勞動法令」「勞動法令等 2 類」用（LK-143）。"""
    counts: dict[str, int] = {}
    for c in org.penalties.filter(penalty_shown_q()).values_list("category", flat=True):
        counts[c] = counts.get(c, 0) + 1
    rank = {c: i for i, c in enumerate(PENALTY_CATEGORY_ORDER)}
    return sorted(counts, key=lambda c: (-counts[c], rank.get(c, len(rank))))


# 揭露檢核表（LK-91）每一項「為什麼重要」：固定文案，只講這項資料能讓讀者查到什麼，不評好壞
CHECK_WHY = {
    "active": "註銷、撤銷或歇業的組織不能再合法募款，捐款前先確認還在營運。",
    "ubn": "有統一編號，才對得上政府各機關公開的紀錄。",
    "org_type": "知道是社團、財團法人或其他類型，才知道由哪個機關管、依法要公開什麼。",
    "address": "有登記或聯絡地址，才知道組織在哪裡、歸哪個縣市管。",
    "purpose": "宗旨或勸募用途說明組織要做什麼、募來的錢預計用在哪裡。",
    "contact": "有電話或官網，捐款人才問得到、查得到組織本身。",
    "activity": "看得到近年的勸募活動、政府補助、登記的主要業務、每月的款項使用報告，或組織自己公開的年報、工作報告，才知道組織實際在做事。",
    "results_filed": "公益勸募條例要求勸募活動期滿後 30 日內成果備查，公開募到多少、怎麼用。",
    "financial_recent": "近年的財務報告公開收入和支出，看得到錢從哪裡來、花在哪裡。",
    "financial_consecutive": "連續幾年的財務報告放在一起，才看得出收入和支出怎麼變化。",
    "report": "年報或工作／成果報告說明這一年做了哪些事。",
}

Source = tuple[str, str]  # (來源名稱, 網址)


def _check(key: str, label: str, met: bool, hint: str = "", *,
           source: Source | None = None, year: int | None = None) -> dict:
    """一個檢核項目。source／year 是資料出處（LK-91）：哪個公開來源、民國哪個年度；查不到就留空。"""
    name, url = source or ("", "")
    return {"key": key, "label": label, "met": bool(met), "hint": hint, "why": CHECK_WHY.get(key, ""),
            "source_name": name or "", "source_url": url or "", "year": year}


def _first_source(rows, url_attr: str = "source_url") -> Source | None:
    """清單裡第一筆有來源名稱的出處。"""
    for r in rows:
        name = getattr(r, "source_name", "") or ""
        if name:
            return name, getattr(r, url_attr, "") or ""
    return None


def _report_source(docs) -> Source | None:
    """報告文件裡第一份有來源名稱的出處（報告檔網址，沒有就用找到它的那一頁）。"""
    return next(((d.source_name, d.url or d.found_on or "") for d in docs if d.source_name), None)


def recent_agency_reports(rows, ref: date) -> list[AgencyReport]:
    """近 12 個月的一起夢想月報，新到舊：這個月往前數 12 個月，加上這個月（月報是次月才公開，這個月的通常還沒有）。"""
    now = ref.year * 12 + ref.month
    return sorted((r for r in rows if 0 <= now - (r.year * 12 + r.month) <= 12), key=lambda r: (r.year, r.month), reverse=True)


def _newest(rows, attr: str) -> list:
    return sorted(rows, key=lambda r: getattr(r, attr) or 0, reverse=True)


RESULT_DAYS = timedelta(days=30)  # 公益勸募條例第 18 條：勸募活動期滿之翌日起 30 日內成果備查


def result_due(p: Project, ref: date) -> bool:
    """這個勸募活動的成果備查到期了沒（LK-43）：先看活動頁的法定期限，沒有就用期滿日 + 30 日，
    都沒有（只抓過團體頁的舊資料）才退回「活動年度早於今年」。"""
    if p.result_due_on:
        return p.result_due_on < ref
    if p.end_date:
        return p.end_date + RESULT_DAYS < ref
    return p.period_year is not None and p.period_year < ref.year - 1911


def result_filed(p: Project) -> bool:
    """已成果備查：團體頁列表有備查日期，或活動頁看得到已備查（逾期補交也算交了）。"""
    return bool(p.result_filed_on or p.result_done)


def _has_report(f) -> bool:
    """這個年度算「有公開財報」：有報告檔可看，或有總收入與總支出（衛福部決算只有數字）。

    有檔案就算，不看本站讀不讀得出數字（LK-71）：自律聯盟財報多是掃描檔、格式不一，讀不到支出不是組織沒公開。"""
    return bool(f.document_url) or (f.total_revenue is not None and f.total_expenses is not None)


def levels(org: Organization, *, projects=None, financials=None, documents=None, registries=None,
           has_grants=None, grants=None, agency_reports=None, ref: date | None = None) -> dict:
    """揭露層級：回傳層級（0～4）、名稱與四層各條件有沒有達到。

    只用站上收錄的公開資料；可傳入已預先載入的清單，避免重複查詢。裁罰不影響層級（另外標示）。
    """
    ref = ref or today()
    roc = ref.year - 1911
    since = period.since_roc_year(ref)
    projects = list(org.projects.all()) if projects is None else projects
    financials = list(org.financials.all()) if financials is None else financials
    documents = list(org.documents.all()) if documents is None else documents
    registries = list(org.registry_entries.all()) if registries is None else registries
    if grants is not None:  # 傳了補助清單就順便拿來標出處（組織頁已預先載入）
        grants = [g for g in grants if g.year is not None and g.year >= since]
        has_grants = bool(grants)
    if has_grants is None:
        has_grants = org.grants.filter(year__gte=since).exists()

    # 基本資料的出處：財政部名冊、衛福部勸募團體等（Organization.source_links 第一個有名稱的）
    basic = next(((s.get("name", ""), s.get("url", "")) for s in (org.source_links or []) if s.get("name")), None)

    # 第 1 層：身分可查
    purpose = bool(org.purposes.strip()) or any(r.purpose.strip() for r in registries)
    purpose_src = basic if org.purposes.strip() else _first_source(r for r in registries if r.purpose.strip())
    layer1 = [
        _check("active", "營運中", org.status == Organization.Status.ACTIVE, source=basic),
        _check("ubn", "統一編號", bool(org.ubn), source=basic),
        _check("org_type", "團體類型", bool(org.org_type.strip()), source=basic),
        _check("address", "地址", bool(org.registered_address.strip() or org.contact_address.strip()), source=basic),
        _check("purpose", "宗旨或勸募用途", purpose, source=purpose_src),
        _check("contact", "電話或官網", bool(org.phone.strip() or org.website.strip()), source=basic),
    ]

    # 年報、工作／成果報告：第 2 層的活動與第 4 層都用；財報與工作報告合訂本也算（LK-122）
    # 同一年有每月報告（LK-287）時，出處取最新的那個月
    report_docs = sorted((d for d in documents if d.kind in (OrgDocument.Kind.ANNUAL, OrgDocument.Kind.WORK) or d.also_report),
                         key=lambda d: (d.year or 0, d.month or 0), reverse=True)

    # 第 2 層：活動可查；有辦勸募的，到期的活動要全部成果備查
    permits = [p for p in projects if p.channel == Project.Channel.PERMIT and period.in_window(p.period_year, ref)]
    has_business = any(r.main_business.strip() for r in registries)
    # 地方核准的勸募（LK-170）來源只有社會局的年度表，備查欄常還沒更新：不拿來判斷「都已成果備查」，只算進有活動
    due = [p for p in permits if not p.authority and (p.raised or 0) > 0 and result_due(p, ref)]
    filed = [p for p in due if result_filed(p)]
    # 活動的出處：最新的勸募活動，其次政府補助，再其次主管機關名冊
    business = [r for r in registries if r.main_business.strip()]
    act_src, act_year = None, None
    if permits:
        rows = _newest(permits, "period_year")
        act_src, act_year = _first_source(rows), rows[0].period_year
    elif grants:
        rows = _newest(grants, "year")
        act_src, act_year = _first_source(rows), rows[0].year
    elif business:
        act_src = _first_source(business)
    has_activity = bool(permits) or has_grants or has_business
    # 前三種都沒有，才看一起夢想的月報（LK-272），再看組織自己公開的年報／工作報告（LK-275）；
    # 證據是組織填報或寫的、不是政府紀錄，要在這一項寫明
    act_hint = ""
    if not has_activity:
        months = recent_agency_reports(AgencyReport.visible().filter(organization=org) if agency_reports is None else agency_reports, ref)
        if len(months) >= AGENCY_REPORT_MIN:
            has_activity = True
            act_src, act_year = _first_source(months, "url"), months[0].year - 1911
            act_hint = f"依一起夢想公開的每月款項使用報告（近 12 個月 {len(months)} 份）；本站沒查到勸募、政府補助或主管機關名冊的紀錄"
    recent_reports = [d for d in report_docs if (d.year or 0) >= since]
    if not has_activity and recent_reports:
        has_activity = True
        act_src, act_year = _report_source(recent_reports), recent_reports[0].year
        act_hint = f"依組織自己公開的年報／工作報告（{act_year} 年度）；本站沒查到勸募、政府補助或主管機關名冊的紀錄"
    due_rows = _newest(due, "period_year")
    layer2 = [
        _check("activity", f"{since} 年以後有看得到的活動（勸募活動、政府補助、主管機關名冊的主要業務、一起夢想月報或年報／工作報告）",
               has_activity, act_hint, source=act_src, year=act_year),
        _check("results_filed", "到期的勸募活動都已成果備查", len(filed) == len(due),
               f"已備查 {len(filed)}／{len(due)}" if due else "沒有到期的勸募活動",
               source=_first_source(due_rows), year=due_rows[0].period_year if due_rows else None),
    ]

    # 第 3 層：財務可查
    # 官網、社家署收到的財報檔存成報告文件（OrgDocument kind=financial），沒有讀出數字也算公開了（LK-86）
    fin_years = sorted({f.year for f in financials if _has_report(f)}
                       | {d.year for d in documents if d.kind == OrgDocument.Kind.FINANCIAL}, reverse=True)
    # 每個年度財報的出處：年度財務（決算或讀過的報告）優先，其次報告文件
    fin_src: dict[int, Source] = {}
    for f in financials:
        if _has_report(f) and f.year not in fin_src and f.source_name:
            fin_src[f.year] = (f.source_name, f.document_url or "")
    for d in documents:
        if d.kind == OrgDocument.Kind.FINANCIAL and d.year not in fin_src and d.source_name:
            fin_src[d.year] = (d.source_name, d.url or d.found_on or "")
    latest_fin = fin_years[0] if fin_years else None
    recent_from = roc - FINANCIAL_RECENT_YEARS
    layer3 = [
        _check("financial_recent", f"{recent_from} 年以後公開的財務報告",
               bool(fin_years) and fin_years[0] >= recent_from,
               source=fin_src.get(latest_fin), year=latest_fin),
    ]

    # 第 4 層：長期可查
    years = set(fin_years)
    runs = [y for y in fin_years if y >= recent_from and all(y - i in years for i in range(CONSECUTIVE_YEARS))]
    consecutive = bool(runs)
    run_year = runs[0] if runs else latest_fin
    # 不看會計師查核：衛福部決算不公布查核與否，「敢發出財報就算有提供」（使用者 2026-11-28，LK-45）
    reports = any(d.year >= recent_from for d in report_docs)
    report_src = _report_source(report_docs)
    layer4 = [
        _check("financial_consecutive", f"連續 {CONSECUTIVE_YEARS} 個年度的財務報告", consecutive,
               ("、".join(str(y) for y in sorted(fin_years)) + " 年度有公開") if fin_years else "",
               source=fin_src.get(run_year), year=run_year),
        _check("report", f"{recent_from} 年以後的年報或工作／成果報告", reports,
               source=report_src, year=report_docs[0].year if report_docs else None),
    ]

    layers = []
    level = 0
    for n, checks in enumerate((layer1, layer2, layer3, layer4), start=1):
        met = all(c["met"] for c in checks)
        layers.append({"level": n, "medal": LEVEL_MEDALS[n], "name": LEVEL_NAMES[n], "met": met, "checks": checks})
        if met and level == n - 1:
            level = n
    return {
        "level": level,
        "medal": LEVEL_MEDALS[level],
        "name": LEVEL_NAMES[level],
        "max_level": MAX_LEVEL,
        "active": org.status == Organization.Status.ACTIVE,
        "layers": layers,
        "results_due": len(due),
        "results_filed": len(filed),
    }


def local_permits_by_year(projects, ref: date | None = None) -> dict[int, int]:
    """地方政府核准的勸募活動（LK-170）實籌款，依活動開始的年度加總。衛福部年度募款不含地方核准的，所以直接相加。
    實籌款空白（社會局表上 0 或還沒填）不算；沒有日期的算今年。"""
    since = period.since_roc_year(ref)
    out: dict[int, int] = {}
    for p in projects:
        if p.channel == Project.Channel.PERMIT and p.authority and (p.raised or 0) > 0 and period.in_window(p.period_year, ref):
            y = p.period_year if p.period_year is not None else since + period.YEARS - 1
            out[y] = out.get(y, 0) + p.raised
    return out


def public_raised(annual, projects, ref: date | None = None) -> dict:
    """近 5 年公開募款（LK-20）。

    群眾集資平台沒有勸募字號，分不出哪些錢之後也會報進勸募。為了不重複算，逐年判斷：
    那一年勸募已申報（實募 > 0）就用勸募；還沒申報（0）才用當年開始的群眾集資補上。
    群眾集資只算一次性／累計募得，不算每月定期定額。
    """
    since = period.since_roc_year(ref)
    permit_by_year: dict[int, int] = {}
    for a in annual:
        if a.year >= since:
            permit_by_year[a.year] = permit_by_year.get(a.year, 0) + (a.raised or 0)
    for y, amount in local_permits_by_year(projects, ref).items():
        permit_by_year[y] = permit_by_year.get(y, 0) + amount
    crowd_by_year: dict[int, int] = {}
    for p in projects:
        if p.channel == Project.Channel.CROWDFUNDING and period.in_window(p.period_year, ref) and (p.raised or 0) > 0:
            # 沒有日期的集資當作今年（最可能還沒申報的年度）
            y = p.period_year if p.period_year is not None else since + period.YEARS - 1
            crowd_by_year[y] = crowd_by_year.get(y, 0) + p.raised
    permit = sum(permit_by_year.values())
    crowd = sum(crowd_by_year.values())
    crowd_counted = sum(v for y, v in crowd_by_year.items() if permit_by_year.get(y, 0) <= 0)
    return {
        "total": permit + crowd_counted,
        "permit": permit,
        "crowdfunding": crowd,
        "crowdfunding_counted": crowd_counted,
    }


def donation_trend(annual, projects, grants, ref: date | None = None) -> list[dict]:
    """近 5 年受捐款趨勢（LK-33）：每年勸募實募、群眾集資、政府補助各自加總（元），給組織頁折線圖。

    三種錢來源不同、可能重疊（勸募申報可能已含集資），所以只分開列、不相加。
    勸募與集資的年度歸屬跟 public_raised 同一套；補助要先用 distinct_grants 去重再傳進來。
    沒有紀錄的年度是 0；今年三種都還是 0（多半是還沒申報）就不列今年，免得圖尾掉到 0。
    """
    since = period.since_roc_year(ref)
    years = list(range(since, since + period.YEARS))
    rows = {y: {"year": y, "permit": 0, "crowdfunding": 0, "grants": 0} for y in years}
    for a in annual:
        if a.year in rows:
            rows[a.year]["permit"] += a.raised or 0
    for y, amount in local_permits_by_year(projects, ref).items():
        if y in rows:
            rows[y]["permit"] += amount
    for p in projects:
        if p.channel == Project.Channel.CROWDFUNDING and period.in_window(p.period_year, ref) and (p.raised or 0) > 0:
            y = p.period_year if p.period_year is not None else years[-1]
            if y in rows:
                rows[y]["crowdfunding"] += p.raised
    for g in grants:
        if g.year in rows:
            rows[g.year]["grants"] += g.amount or 0
    out = [rows[y] for y in years]
    last = out[-1]
    if not (last["permit"] or last["crowdfunding"] or last["grants"]):
        out.pop()
    return out


def recompute(orgs: QuerySet[Organization] | None = None, chunk: int = 2000) -> int:
    """重算揭露層級、近 5 年公開募款、有沒有資料並寫回；回傳有變動的組織數。"""
    since = period.since_roc_year()
    qs = (orgs if orgs is not None else Organization.objects.all()).order_by("pk")
    with_data = set(qs.filter(has_data_q()).values_list("pk", flat=True))
    qs = qs.prefetch_related(
        Prefetch("annual_records", queryset=AnnualFundraising.objects.filter(year__gte=since)),
        Prefetch("projects", queryset=Project.objects.filter(period.project_q())),
        Prefetch("financials", queryset=FinancialYear.objects.filter(year__gte=since)),
        Prefetch("documents", queryset=OrgDocument.objects.filter(year__gte=since)),
        Prefetch("agency_reports", queryset=AgencyReport.visible().filter(year__gte=today().year - 1), to_attr="visible_agency_reports"),
        "registry_entries",
    ).annotate(_grants=Count("grants", filter=Q(grants__year__gte=since)))
    changed = 0
    batch: list[Organization] = []
    for org in qs.iterator(chunk_size=chunk):
        annual = list(org.annual_records.all())
        projects = list(org.projects.all())
        level = levels(
            org, projects=projects, financials=list(org.financials.all()), documents=list(org.documents.all()),
            registries=list(org.registry_entries.all()), has_grants=org._grants > 0,
            agency_reports=org.visible_agency_reports,
        )["level"]
        raised = public_raised(annual, projects)["total"]
        has_data = org.pk in with_data
        if level != org.disclosure_level or raised != org.public_raised_5y or has_data != org.has_data:
            org.disclosure_level = level
            org.public_raised_5y = raised
            org.has_data = has_data
            batch.append(org)
        if len(batch) >= chunk:
            changed += _flush(batch)
    changed += _flush(batch)
    return changed


def _flush(batch: list[Organization]) -> int:
    n = len(batch)
    if n:
        Organization.objects.bulk_update(batch, ["disclosure_level", "public_raised_5y", "has_data"])
        batch.clear()
    return n
