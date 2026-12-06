import re
import unicodedata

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


ROLE_ORDER = {Politician.Role.LEGISLATOR: 0, Politician.Role.MAYOR: 1, Politician.Role.COUNCILOR: 2,
              Politician.Role.TOWNSHIP: 3, Politician.Role.DISTRICT: 4, Politician.Role.OTHER: 5}
STANDING_ORDER = {Politician.Standing.CURRENT: 0, Politician.Standing.FORMER: 1, Politician.Standing.CANDIDATE: 2}


def _year(term: str) -> int:
    """from_funds 的 term 是選舉年（「113」）或屆次（「第10屆」）；取得到數字就用，排序新到舊。"""
    m = re.search(r"\d+", term or "")
    return int(m.group()) if m else 0


def _list_key(p: Politician):
    # LK-229：在任名冊上的先（立委→縣市長→議員，各依縣市），再來不在名冊上的，最後由申報建檔的參選人（選舉年新到舊）
    # LK-231：名冊上再分現任→前任→參選人
    if p.from_funds:
        return (4, -_year(p.term), ROLE_ORDER.get(p.role, 9), p.area, p.name)
    rank = STANDING_ORDER.get(p.standing, 2) if p.in_office else 3
    return (rank, ROLE_ORDER.get(p.role, 9), p.area, p.name)


@api_view(["GET"])
def politician_list(request):
    """有捐款紀錄的政治人物（LK-227；LK-226 加 fund_count）。LK-229：`?q=` 依名字篩（包含），
    `?name=` 完整姓名相符（組織搜尋結果頁用）。不給金額、不排名次。"""
    rows = with_records()
    name = unicodedata.normalize("NFKC", request.GET.get("name", "")).strip()
    q = unicodedata.normalize("NFKC", request.GET.get("q", "")).strip()
    if name:
        rows = rows.filter(name=name)
    elif q:
        rows = rows.filter(name__icontains=q[:50])
    rows = sorted(rows, key=_list_key)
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
