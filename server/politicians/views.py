import re
import unicodedata

from django.db.models import Count, OuterRef, Q, Subquery, Sum
from django.http import Http404
from rest_framework.decorators import api_view
from rest_framework.response import Response

from news import gifts as news_gifts
from orgs.models import Organization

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
              Politician.Role.TOWNSHIP: 3, Politician.Role.DISTRICT: 4, Politician.Role.DELEGATE: 5,
              Politician.Role.VILLAGE: 6, Politician.Role.OTHER: 7}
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
    `?name=` 完整姓名相符（組織搜尋結果頁用）。LK-253 起附政治獻金賸餘捐出總額 fund_total，並依它多到少排序。"""
    rows = with_records()
    name = unicodedata.normalize("NFKC", request.GET.get("name", "")).strip()
    q = unicodedata.normalize("NFKC", request.GET.get("q", "")).strip()
    if name:
        rows = rows.filter(name=name)
    elif q:
        rows = rows.filter(name__icontains=q[:50])
    # LK-253：政治獻金賸餘捐出的總金額（只算沒下架的）。用子查詢，避免跟新聞筆數的 join 相乘
    totals = (funds.visible().filter(politician=OuterRef("pk")).order_by().values("politician")
              .annotate(t=Sum("amount")).values("t"))
    # LK-253：依賸餘捐出總額多到少排；同額（含只有新聞紀錄的 0 元）照原本順序（sorted 是穩定排序）
    rows = sorted(sorted(rows.annotate(fund_total=Subquery(totals)), key=_list_key), key=lambda p: -(p.fund_total or 0))
    return Response({"results": [{**services.public(p), "news_count": p.news_count, "fund_count": p.fund_count,
                                  "fund_total": p.fund_total or 0}
                                 for p in rows]})


@api_view(["GET"])
def politician_orgs(request):
    """跟著政治人物一起捐（LK-235）：政治人物捐過、本站有資料（揭露層級不是資料不足）、營運中的組織，各附捐過的政治人物（同名只算一位）。
    來源同政治人物頁：政治獻金賸餘捐贈（LK-226）＋新聞提到的捐贈（LK-227），只算沒下架的。
    排序：捐過的政治人物人數多的在前，同人數看揭露層級、再看紀錄筆數。前台依政黨切換挑前三，所以全部回傳。"""
    donors: dict[int, set[int]] = {}
    gifts: dict[int, int] = {}
    pairs = [*funds.visible().filter(organization__isnull=False, politician__isnull=False)
             .values_list("organization_id", "politician_id"),
             *news_gifts._visible().filter(politician__isnull=False).values_list("organization_id", "politician_id")]
    for org_id, pol_id in pairs:
        donors.setdefault(org_id, set()).add(pol_id)
        gifts[org_id] = gifts.get(org_id, 0) + 1
    # 「有資料」＝組織頁有紀錄而且揭露層級不是「資料不足」（0）
    orgs = Organization.objects.filter(pk__in=donors, has_data=True, disclosure_level__gte=1,
                                       status=Organization.Status.ACTIVE)
    people = {p.pk: p for p in Politician.objects.filter(pk__in={i for s in donors.values() for i in s}, hidden=False)}
    rows = []
    for o in orgs:
        # 同一個人在不同選舉各有一筆（例：總統參選人、市長當選人），同一個組織只算一位，留排序最前面那筆的稱呼
        pols, seen = [], set()
        for p in sorted((people[i] for i in donors[o.pk] if i in people), key=_list_key):
            if p.name not in seen:
                seen.add(p.name)
                pols.append(p)
        if pols:
            rows.append((o, pols))
    rows.sort(key=lambda r: (-len(r[1]), -r[0].disclosure_level, -gifts[r[0].pk], r[0].name))
    return Response({"results": [
        {"ubn": o.ubn, "name": o.name, "city": o.city, "disclosure_level": o.disclosure_level, "gift_count": gifts[o.pk],
         "politicians": [services.public(p) for p in pols]}
        for o, pols in rows
    ]})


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
