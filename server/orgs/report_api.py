"""年度公益勸募數據報告（LK-303）：每年一頁可單獨引用的統計，口徑見 tickets/LK-303〈數字口徑〉。

年度範圍與排行頁相同（topics_api.ranking_years）；近 5 年的最後一年還在申報，不出比率與增減。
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
    ongoing = year >= period.since_roc_year() + period.YEARS - 1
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
    if not ongoing and year - 1 in years:
        prev_total, _ = _raised(year - 1)
        prev = {"year": year - 1, "total": prev_total}

    return {
        "year": year,
        "years": years,
        "ongoing": ongoing,
        "data_date": data_date().isoformat(),
        "source": MOHW_SOURCE,
        "total": total,
        "org_count": org_count,
        "prev": prev,
        "project_count": projects.count(),
        # 申報中不出比率：前 10 大占比、逾期比率
        "top_total": None if ongoing else top_total,
        "result_due": None if ongoing else due.count(),
        "result_late": None if ongoing else due.filter(result_late=True).count(),
        "penalty_count": penalties.count(),
        "penalty_orgs": penalties.values("organization").distinct().count(),
        "top": top,
    }


@api_view(["GET"])
def year_report(request, year: int):
    return Response(year_report_data(year))

