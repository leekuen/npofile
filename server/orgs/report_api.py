"""年度公益勸募數據報告（LK-303）：每年一頁可單獨引用的統計，口徑見 tickets/LK-303〈數字口徑〉。

年度範圍與排行頁相同（topics_api.ranking_years）。
比率與增減（較前一年增減、前 10 大占比、成果備查逾期比率）只給「年度結束滿一年」的年度（使用者 2026-12-17 決定）：
今年（申報中）與去年（剛結束、可能還有補申報）都不給，免得用不完整的資料算出誤導的比率。
"""

from __future__ import annotations

from collections import defaultdict

from django.db.models import Count, Sum
from django.http import Http404
from django.utils import timezone
from npofile_crawler.mohw import SOURCE_NAME as MOHW_SOURCE
from rest_framework.decorators import api_view
from rest_framework.response import Response

from crawling.models import CrawlRun

from . import period
from .models import AnnualFundraising, Organization, Penalty, Project
from .topics_api import ranking_years

TOP_N = 10
ACTIVITIES_SOURCE_KEY = "mohw_activities"

# 衛福部勸募活動的「勸募用途」→ 報告頁顯示的短名（LK-308；排列照衛福部選單順序，未標明放最後）
PURPOSE_LABELS = {
    "社會福利事業/社會慈善事業": "社會福利",
    "教育事業": "教育",
    "文化事業": "文化",
    "醫療保健事業": "醫療保健",
    "環境保護事業": "環境保護",
    "動物保護事業": "動物保護",
    "援外或國際人道救援": "國際援助",
    "其他經主管機關認定之事業": "其他事業",
}
UNKNOWN_PURPOSE = "未標明"


def purpose_breakdown(projects) -> dict:
    """各勸募用途的實募與案數（LK-308〈數字口徑〉N8、N9）。

    活動自己沒寫用途（空白或泛稱「公益勸募活動」）時依同一團體推回：
    1. 團體登記的勸募用途只有一種 → 用它；
    2. 同團體其他有寫用途的衛福部活動（不限年度）全是同一類 → 用那類；
    3. 都推不出 → 未標明。只在算報告時推，不回寫資料庫。
    """
    rows = list(projects.values_list("organization_id", "category", "raised"))
    need = {o for o, c, _ in rows if c not in PURPOSE_LABELS}
    registered = {}
    for oid, text in Organization.objects.filter(id__in=need).values_list("id", "purposes"):
        known = {p.strip() for p in (text or "").split("、")} & PURPOSE_LABELS.keys()
        if len(known) == 1:
            registered[oid] = known.pop()
    own = defaultdict(set)
    for oid, c in (
        Project.objects.filter(source_name=MOHW_SOURCE, organization_id__in=need - registered.keys(),
                               category__in=PURPOSE_LABELS)
        .values_list("organization_id", "category")
        .distinct()
    ):
        own[oid].add(c)

    raised, count = defaultdict(int), defaultdict(int)
    inferred = 0
    for oid, c, r in rows:
        r = r or 0
        if c not in PURPOSE_LABELS:
            c = registered.get(oid) or (next(iter(own[oid])) if len(own[oid]) == 1 else UNKNOWN_PURPOSE)
            if c != UNKNOWN_PURPOSE:
                inferred += r
        raised[c] += r
        count[c] += 1
    order = [*PURPOSE_LABELS, UNKNOWN_PURPOSE]
    items = [
        {"key": c, "label": PURPOSE_LABELS.get(c, UNKNOWN_PURPOSE), "raised": raised[c], "count": count[c]}
        for c in order
        if count[c]
    ]
    # 金額大到小；未標明一律放最後
    items.sort(key=lambda i: (i["key"] == UNKNOWN_PURPOSE, -i["raised"], order.index(i["key"])))
    return {"total": sum(raised.values()), "inferred": inferred, "items": items}


def data_date():
    """資料截至日期（D）：最後一次勸募活動爬蟲成功的結束日（台灣日期）；沒有就用今天。"""
    run = (
        CrawlRun.objects.filter(source__key=ACTIVITIES_SOURCE_KEY, status=CrawlRun.Status.SUCCESS, finished_at__isnull=False)
        .order_by("-finished_at")
        .first()
    )
    return timezone.localdate(run.finished_at) if run else period.today()


def _raised(year: int) -> tuple[int, int]:
    agg = AnnualFundraising.objects.filter(year=year, raised__gt=0).aggregate(
        s=Sum("raised"), n=Count("organization", distinct=True)
    )
    return agg["s"] or 0, agg["n"]


def year_report_data(year: int) -> dict:
    years = sorted((y["year"] for y in ranking_years()), reverse=True)
    if year not in years:
        raise Http404
    today = period.today()
    current = today.year - 1911
    ongoing = year >= current  # 今年：還在申報中
    settled = year <= current - 2  # 年度結束滿一年：才出比率與增減
    total, org_count = _raised(year)

    rows = list(
        AnnualFundraising.objects.filter(year=year, raised__gt=0)
        .values("organization")
        .annotate(raised=Sum("raised"))
        .order_by("-raised", "organization")[:TOP_N]
    )
    orgs = Organization.objects.in_bulk([r["organization"] for r in rows])
    top = [
        {"ubn": orgs[r["organization"]].ubn, "name": orgs[r["organization"]].name, "city": orgs[r["organization"]].city,
         "raised": r["raised"]}
        for r in rows
    ]
    top_total = sum(r["raised"] for r in top)

    projects = Project.objects.filter(period_year=year, source_name=MOHW_SOURCE)
    due = projects.filter(result_due_on__lte=today)
    penalties = Penalty.objects.filter(category=Penalty.Category.FUNDRAISING, decided_on__year=year + 1911)

    prev = None
    if settled and year - 1 in years:
        prev_total, _ = _raised(year - 1)
        prev = {"year": year - 1, "total": prev_total}

    return {
        "year": year,
        "years": years,
        "ongoing": ongoing,
        "settled": settled,
        "data_date": data_date().isoformat(),
        "source": MOHW_SOURCE,
        "total": total,
        "org_count": org_count,
        "prev": prev,
        "project_count": projects.count(),
        # 未滿一年不出比率：前 10 大占比、逾期比率
        "top_total": None if not settled else top_total,
        "result_due": None if not settled else due.count(),
        "result_late": None if not settled else due.filter(result_late=True).count(),
        "penalty_count": penalties.count(),
        "penalty_orgs": penalties.values("organization").distinct().count(),
        "top": top,
        # 用途占比每個年度都出，未滿一年由前端標「數字可能再變」（LK-308 使用者 2026-12-20 決定）
        "purposes": purpose_breakdown(projects),
    }


@api_view(["GET"])
def year_report(request, year: int):
    return Response(year_report_data(year))

