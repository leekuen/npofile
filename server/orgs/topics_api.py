"""主題落地頁（LK-165）：領域×縣市、年度公益勸募排行。

只出內容夠厚的頁，不產一大堆空頁：
- 領域×縣市：該縣市、該領域「活動可查」（揭露層級第 2 層）以上的組織至少 10 個；不含非公益類（other）。
- 年度排行：近 5 年內、當年有公益勸募實募紀錄的組織至少 20 個（今年多半還沒申報，通常不到門檻）。
"""

from __future__ import annotations

from django.db.models import Count, Sum
from django.http import Http404
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import period, taxonomy
from .categorize import org_filter_q
from .models import AnnualFundraising, Organization

TOPIC_MIN_LEVEL = 2
TOPIC_MIN_ORGS = 10
RANKING_MIN_ORGS = 20
RANKING_TOP = 50


def topic_fields():
    return [f for f in taxonomy.FIELDS if f.code not in taxonomy.NAME_ONLY_FIELDS]


def topic_list() -> list[dict]:
    out = []
    for f in topic_fields():
        rows = (
            Organization.objects.filter(org_filter_q(f.code), disclosure_level__gte=TOPIC_MIN_LEVEL)
            .exclude(city="")
            .values("city")
            .annotate(n=Count("pk"))
        )
        out += [
            {"field": f.code, "field_label": f.label, "city": r["city"], "org_count": r["n"]}
            for r in rows
            if r["n"] >= TOPIC_MIN_ORGS
        ]
    return sorted(out, key=lambda t: (-t["org_count"], t["field"], t["city"]))


def ranking_years() -> list[dict]:
    since = period.since_roc_year()
    rows = (
        AnnualFundraising.objects.filter(year__gte=since, year__lt=since + period.YEARS, raised__gt=0)
        .values("year")
        .annotate(n=Count("organization", distinct=True))
    )
    return sorted(
        ({"year": r["year"], "org_count": r["n"]} for r in rows if r["n"] >= RANKING_MIN_ORGS),
        key=lambda y: -y["year"],
    )


@api_view(["GET"])
def topics(request):
    return Response({"topics": topic_list(), "ranking_years": ranking_years(), "since_roc_year": period.since_roc_year()})


@api_view(["GET"])
def year_ranking(request, year: int):
    years = {y["year"]: y["org_count"] for y in ranking_years()}
    if year not in years:
        raise Http404
    base = AnnualFundraising.objects.filter(year=year, raised__gt=0)
    rows = list(base.values("organization").annotate(raised=Sum("raised")).order_by("-raised", "organization")[:RANKING_TOP])
    orgs = Organization.objects.in_bulk([r["organization"] for r in rows])
    return Response(
        {
            "year": year,
            "org_count": years[year],
            "total": base.aggregate(s=Sum("raised"))["s"] or 0,
            "years": sorted(years, reverse=True),
            "top": [
                {
                    "ubn": orgs[r["organization"]].ubn,
                    "name": orgs[r["organization"]].name,
                    "city": orgs[r["organization"]].city,
                    "disclosure_level": orgs[r["organization"]].disclosure_level,
                    "raised": r["raised"],
                }
                for r in rows
            ],
        }
    )
