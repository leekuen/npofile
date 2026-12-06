from django.db.models import Count, Q
from django.http import Http404
from rest_framework.decorators import api_view
from rest_framework.response import Response

from news import gifts as news_gifts

from . import funds, services
from .models import Politician

SITEMAP_MAX = 50_000


def with_records():
    """有公開捐款紀錄的政治人物：新聞提到的公益捐款（LK-227）或政治獻金賸餘捐贈（LK-226）任一有就算。
    沒有紀錄的不產生頁面、不進 sitemap。"""
    return (
        Politician.objects.filter(hidden=False)
        .annotate(news_count=Count("news_gifts", filter=Q(news_gifts__hidden=False), distinct=True),
                  fund_count=Count("fund_gifts", filter=Q(fund_gifts__hidden=False), distinct=True))
        .filter(Q(news_count__gt=0) | Q(fund_count__gt=0))
    )


@api_view(["GET"])
def politician_list(request):
    """有捐款紀錄的政治人物（LK-227；LK-226 加 fund_count）：依身分、縣市排。"""
    rows = with_records().order_by("role", "area", "name")
    return Response({"results": [{**services.public(p), "news_count": p.news_count, "fund_count": p.fund_count}
                                 for p in rows]})


@api_view(["GET"])
def politician_detail(request, pk: int):
    """政治人物頁（LK-227）：基本資料＋新聞提到的公益捐款＋政治獻金賸餘捐贈（LK-226）。隱藏的、沒有任何紀錄的一律 404。"""
    p = with_records().filter(pk=pk).first()
    if p is None:
        raise Http404
    return Response({
        **services.public(p),
        "term": p.term,
        "in_office": p.in_office,
        "source_url": p.source_url,
        "news_gifts": news_gifts.for_politician(p),
        "fund_gifts": funds.for_politician(p),
    })


@api_view(["GET"])
def sitemap_politicians(request):
    """前台 sitemap.xml 用（LK-227）：有捐款紀錄的政治人物頁。"""
    return Response({"results": [{"id": pk} for pk in with_records().order_by("pk").values_list("pk", flat=True)[:SITEMAP_MAX]]})
