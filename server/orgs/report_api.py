"""年度公益勸募數據報告（LK-303）：每年一頁可單獨引用的統計，口徑見 tickets/LK-303〈數字口徑〉。

年度範圍與排行頁相同（topics_api.ranking_years）。
比率與增減（較前一年增減、前 10 大占比、成果備查逾期比率）只給「年度結束滿一年」的年度（使用者 2026-12-17 決定）：
今年（申報中）與去年（剛結束、可能還有補申報）都不給，免得用不完整的資料算出誤導的比率。
"""

from __future__ import annotations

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
    }


@api_view(["GET"])
def year_report(request, year: int):
    return Response(year_report_data(year))

