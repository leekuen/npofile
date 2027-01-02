import io
import re

from django.conf import settings
from django.db.models import Case, Exists, IntegerField, OuterRef, Prefetch, Q, Value, When
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_safe
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.generics import ListAPIView
from npofile.ratelimit import PublicApiThrottle, V1DonorDayThrottle
from npofile_crawler.donors import identity_key
from rest_framework.response import Response

from . import badge, category_api, credited, open_data, donor_merge, donor_rules, funder_export, home, name_search, peer_funders, period, scoring, search_suggest, similar
from . import logo as org_logo
from . import mission as org_mission
from .models import AnnualFundraising, CareEvaluation, ControlYuanCase, CourtRegistration, Donor, FinancialYear, Grant, OrgDocument, Organization, OrgLogo, OrgMedia, Penalty, Project
from .serializers import (
    DonorDetailSerializer,
    DonorListSerializer,
    OrganizationDetailSerializer,
    OrganizationListSerializer,
)

# 預設「近 5 年公開募款」（勸募申報＋群眾集資，口徑見 tickets/LK-20）；沒有的組織排在後面，依揭露層級、名稱。
# 每一種排序都先排有資料的（LK-46）：只有財政部名冊基本資料的照樣搜得到，只是排在最後
ORDERINGS = {
    "raised": ("-has_data", "-public_raised_5y", "-disclosure_level", "name"),
    "level": ("-has_data", "-disclosure_level", "-public_raised_5y", "name"),
    "score": ("-has_data", "-disclosure_level", "-public_raised_5y", "name"),  # 舊網址（揭露指數時代）照樣能用
    "name": ("-has_data", "name"),
    # 依裁罰筆數（LK-145）：重大多的先、再看顯示中的總筆數（近 5 年一般＋重大）；口徑同 scoring.with_penalty_count
    "penalties": ("-penalty_major_count", "-penalty_count_5y", "-has_data", "-public_raised_5y", "name"),
}
DEFAULT_ORDERING = "raised"

# 裁罰篩選（LK-145）：口徑沿用 LK-57 的 penalty_shown_q——重大不限年份、一般只算近 5 年、輕微不算
PENALTY_FILTERS = {"major", "any", "none"}


def filter_penalties(qs, params):
    """penalty=major｜any｜none；ptype=裁罰類型（Penalty.Category）只跟 major／any 一起用，條件落在同一筆裁罰上。"""
    kind = params.get("penalty", "").strip()
    if kind not in PENALTY_FILTERS:
        return qs
    cond = Q(level=Penalty.Level.MAJOR) if kind == "major" else scoring.penalty_shown_q()
    if kind != "none" and (ptype := params.get("ptype", "").strip()) in Penalty.Category.values:
        cond &= Q(category=ptype)
    hit = Exists(Penalty.objects.filter(cond, organization=OuterRef("pk")))
    return qs.filter(~hit if kind == "none" else hit)


class OrganizationList(ListAPIView):
    serializer_class = OrganizationListSerializer

    def get_queryset(self):
        params = self.request.query_params
        qs = Organization.objects.all()
        q = name_search.query_of(params)
        if q:
            # 名稱或別名（家扶、世展、TFT；LK-142）含關鍵字，不分台臺（LK-136）、空白標點與全半形大小寫；
            # 統編 8 碼完全相同、4～7 碼也找（LK-204）
            qs = name_search.search(qs, q, synonyms=True)  # 通稱簡寫也找全稱（LK-274；公開 API v1 不展開）
        if city := params.get("city", "").strip():
            qs = qs.filter(city=city)
        if status := params.get("status", "").strip():
            qs = qs.filter(status=status)
        # 揭露層級（鑽石級專頁用，LK-46）
        if (level := params.get("level", "").strip()).isdigit():
            qs = qs.filter(disclosure_level=int(level))
        # 「金以上」這類下限篩選（查資料庫的層級下拉，LK-93）；level=0 就是只看資料不足（沒到銅級）
        if (level_min := params.get("level_min", "").strip()).isdigit():
            qs = qs.filter(disclosure_level__gte=int(level_min))
        qs = category_api.filter_orgs(qs, params)
        qs = filter_penalties(qs, params)
        # 卡片上的「總收入（民國 N 年度）」：近 5 年內、有總收入的最近一年（LK-17）；標誌、裁罰筆數、分類標籤（同 similar.py）
        qs = similar.with_list_fields(qs)
        key = params.get("ordering", DEFAULT_ORDERING)
        ordering = ORDERINGS.get(key, ORDERINGS[DEFAULT_ORDERING])
        if q:
            # 別名跟關鍵字完全相同的排最前面：搜「家扶」第一筆是家扶基金會，不是名稱含「家扶」的扶輪社（LK-142）
            ordering = ("-alias_exact", *ordering)
            # 預設排序再加一層符合程度：完全符合＞名稱開頭符合＞只是中間包含（LK-185）；
            # 使用者選了依名稱、依裁罰筆數等排序就照他選的，不套用
            if key not in ORDERINGS or key == DEFAULT_ORDERING:
                qs = name_search.match_rank(qs, q, synonyms=True)
                ordering = ("match_rank", *ordering)
            # 結果卡的「又稱」要用；沒搜尋就不必多查一次
            qs = qs.prefetch_related("aliases")
        return qs.order_by(*ordering)

    def list(self, request, *args, **kwargs):
        """查資料庫零結果、只打了關鍵字（沒有其他條件）時，把「你可能在找」裡明確的幾筆直接當相近結果列出（LK-252）。
        回應多一個 approximate: true，前台據此說明「沒有完全符合，以下是最接近的」；搜尋紀錄也分得出是靠相近結果。
        有篩選條件時不放寬：查無可能是被條件濾掉，放寬反而列出不符條件的組織。"""
        response = super().list(request, *args, **kwargs)
        params = request.query_params
        q = name_search.query_of(params)
        if response.data.get("count") or not q or any(params.get(k, "").strip() for k in NARROWING_PARAMS):
            return response
        if params.get("page", "1").strip() not in ("", "1"):
            return response
        ids = search_suggest.confident_ids(q)
        if not ids:
            return response
        order = Case(*(When(pk=pk, then=Value(i)) for i, pk in enumerate(ids)), output_field=IntegerField())
        qs = similar.with_list_fields(Organization.objects.filter(pk__in=ids)).prefetch_related("aliases").order_by(order)
        data = self.get_serializer(qs, many=True).data
        return Response({"count": len(data), "next": None, "previous": None, "results": data, "approximate": True})


# 會縮小範圍的篩選條件：有任何一個時，零結果不放寬成相近結果（LK-252）
NARROWING_PARAMS = ("city", "status", "level", "level_min", "field", "sub", "target", "penalty", "ptype")


@api_view(["GET"])
def organization_suggest(request):
    """搜尋零結果時的「你可能在找」（LK-204）：放寬比對最多 5 筆，只回結果卡要的欄位。不套其他篩選條件。"""
    q = name_search.query_of(request.query_params)
    rows = search_suggest.suggest(q) if q else []
    return Response({
        "results": [
            {"ubn": o.ubn, "name": o.name, "city": o.city, "org_type": o.org_type, "status": o.status,
             "status_label": o.get_status_display()}
            for o in rows
        ]
    })


@api_view(["GET"])
def organization_detail(request, ubn):
    qs = scoring.with_penalty_count(
        Organization.objects.prefetch_related(
            Prefetch("annual_records", queryset=AnnualFundraising.objects.filter(period.annual_q())),
            Prefetch("financials", queryset=FinancialYear.objects.filter(period.annual_q())),
            Prefetch("documents", queryset=OrgDocument.objects.filter(period.annual_q())),
            Prefetch("projects", queryset=Project.objects.filter(period.project_q())),
            "penalties",
            # 監察院案件（LK-173）：只有上架中的；審核佇列裡還沒核准的根本不在這張表
            Prefetch("control_yuan_cases", queryset=ControlYuanCase.objects.filter(status=ControlYuanCase.Status.PUBLISHED)),
            Prefetch("grants", queryset=Grant.objects.filter(period.grant_q())),
            # 法院登記公告全部保留（組織歷史，跟裁罰一樣不篩年度）；新到舊，第一筆決定頁首的解散標示
            Prefetch("court_registrations", queryset=CourtRegistration.objects.order_by("-posted_on", "-id")),
            # 兒少安置機構評鑑（LK-174）全部年度、新到舊；同一年度附設好幾家的照名單序號
            Prefetch("care_evaluations", queryset=CareEvaluation.objects.order_by("-year", "seq")),
            "categories",
            "registry_entries",
            "aliases",  # LK-302
        ).select_related("mission")
    )
    org = get_object_or_404(qs, ubn=ubn)
    return Response(OrganizationDetailSerializer(org).data)


@api_view(["GET"])
def organization_exists(request, ubn):
    """前台 proxy 送出組織頁前先問這個統編有沒有收錄（LK-188）：有 204、沒有 404。
    只查一個索引欄位，不拉整頁資料；查無時前台才回得出真正的 HTTP 404（頁面一開始串流狀態碼就定在 200）。"""
    if not Organization.objects.filter(ubn=ubn).exists():
        raise Http404
    return Response(status=204)


@api_view(["GET"])
def organization_share(request, ubn):
    """組織分享圖的資料（LK-95 預覽圖＋AGY-01 社群推薦小卡共用）：只回圖上要用的幾個欄位，前台產圖時不必拉整頁的組織資料。
    數字口徑同組織頁與列表：近 5 年公開勸募用 public_raised_5y、裁罰用 penalty_count_5y（LK-57）；
    圖上寫裁罰等級與類型（LK-143）另給其中重大的筆數與類型（筆數多的在前）；
    AGY-01 補上營運狀態、已公開的一句話介紹（同 orgs/mission.py 規則，LK-97）、標誌網址與主領域代號。"""
    qs = org_logo.with_logo(
        scoring.with_penalty_count(
            Organization.objects.select_related("mission").prefetch_related("categories")
        )
    )
    org = get_object_or_404(qs, ubn=ubn)
    mission = org_mission.for_org(org)
    fields = category_api.org_categories(org)["fields"]
    resp = Response({
        "ubn": org.ubn,
        "name": org.name,
        "status": org.status,
        "has_data": org.has_data,
        "disclosure_level": org.disclosure_level,
        "public_raised_5y": org.public_raised_5y,
        "penalty_count_5y": org.penalty_count_5y,
        "penalty_major_count": org.penalty_major_count,
        "penalty_categories": scoring.shown_penalty_categories(org) if org.penalty_count_5y else [],
        "mission_summary": mission["summary"] if mission else "",
        "logo_url": org_logo.list_url(org),
        "primary_field": fields[0]["code"] if fields else None,
    })
    resp["Cache-Control"] = "public, max-age=3600"
    return resp


@api_view(["GET"])
def organization_peer_funders(request, ubn):
    """同議題組織的資助者（LK-120）：組織頁「誰捐給他」分頁最下面那一段。跟組織資料分開一支，彙整走共用快取。
    資料不足（同領域有資助紀錄的其他組織少於 3 家、或組織沒有分類）回 {"peer_funders": null}。"""
    org = get_object_or_404(Organization.objects.only("id", "ubn", "name"), ubn=ubn)
    resp = Response({"peer_funders": peer_funders.for_org(org, peer_funders.tier_of(request.user, org))})
    _private(resp)
    return resp


@api_view(["GET"])
def funder_list(request):
    """付費名單介紹頁（LK-354）：上架的領域、各有幾家，加上固定一個領域前 3 家的範例。不收任何參數。"""
    return Response(funder_export.overview())


@api_view(["GET"])
def organization_similar(request, ubn):
    """同樣做 XX 的組織（LK-205）：組織頁主要內容之後那一段。跟組織資料分開一支，以領域＋縣市為單位快取。
    組織沒分類、或同領域沒有別家營運中的組織，回 {"similar": null}。"""
    org = get_object_or_404(Organization.objects.only("id", "ubn", "city").prefetch_related("categories"), ubn=ubn)
    return Response({"similar": similar.for_org(org)})


@api_view(["GET"])
def organization_peer_funder_records(request, ubn):
    """展開一個資助者的逐筆（哪家、哪年、多少、出處）。funder 是上一支回的 key；不認得回 404。"""
    org = get_object_or_404(Organization.objects.only("id", "ubn", "name"), ubn=ubn)
    funder = request.query_params.get("funder", "").strip()
    data = peer_funders.records_for(org, funder)
    if data is None:
        raise Http404
    # 只給看得到的那幾名（LK-255、LK-387）：沒認領、已認領、本站管理員各看幾名見 peer_funders.SHOWN
    if funder not in peer_funders.visible_keys(org, peer_funders.tier_of(request.user, org)):
        resp = Response({"detail": "這個資助者的紀錄沒有開放"}, status=403)
    else:
        resp = Response(data)
    _private(resp)
    return resp


def _private(resp):
    """依登入身分回不同內容（LK-255）：不能讓 CDN、共用快取把完整版給下一位。"""
    resp["Cache-Control"] = "private, no-store"
    patch_vary_headers(resp, ("Cookie",))


def organization_badge(request, ubn):
    """揭露徽章 SVG（LK-42）：查無統編也回一張「未收錄」的圖（404），組織官網不會出現破圖。"""
    org = Organization.objects.filter(ubn=ubn).only("disclosure_level", "status").first()
    if org is None:
        svg, status = badge.render(None, None), 404
    else:
        svg, status = badge.render(org.disclosure_level, org.status == Organization.Status.ACTIVE), 200
    resp = HttpResponse(svg, content_type="image/svg+xml; charset=utf-8", status=status)
    resp["Cache-Control"] = "public, max-age=21600"
    resp["X-Content-Type-Options"] = "nosniff"
    # 別的網站要能用 <img> 嵌入
    resp["Cross-Origin-Resource-Policy"] = "cross-origin"
    return resp


def organization_logo(request, ubn):
    """組織標誌縮圖（LK-68）：只有「顯示」的才給，其餘 404。網址帶 ?v=縮圖雜湊，換圖就換網址，可以快取一週。
    帶 ?format=png 時即時轉 PNG 供前台產圖引擎（Next ImageResponse／Satori，不吃 WebP）嵌入（AGY-01）。"""
    # 組織自己上傳的（LK-70）優先；兩種都有 image／sha256／content_type
    logo = (OrgMedia.objects.filter(organization__ubn=ubn, kind=OrgMedia.Kind.LOGO).first()
            or OrgLogo.objects.filter(organization__ubn=ubn, status=OrgLogo.Status.SHOWN).exclude(sha256="").first())
    if logo is None:
        raise Http404
    as_png = request.GET.get("format") == "png"
    etag = f'"{logo.sha256[:32]}-png"' if as_png else f'"{logo.sha256[:32]}"'
    if request.headers.get("If-None-Match") == etag:
        resp = HttpResponse(status=304)
    elif as_png:
        from PIL import Image

        buf = io.BytesIO()
        with Image.open(io.BytesIO(bytes(logo.image))) as img:
            img.convert("RGBA").save(buf, format="PNG")
        resp = HttpResponse(buf.getvalue(), content_type="image/png")
    else:
        resp = HttpResponse(bytes(logo.image), content_type=getattr(logo, "content_type", "image/webp"))
    resp["ETag"] = etag
    resp["Cache-Control"] = "public, max-age=604800"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


# LK-304：前台把清單切成每檔 4 萬個的子檔（單檔上限 5 萬是 sitemaps.org 規範），這裡只是防呆上限，
# 不再等於單檔上限——原本的 5 萬會讓捐款企業頁超過時被默默截掉。
SITEMAP_MAX_ORGS = 200_000


@api_view(["GET"])
def sitemap_orgs(request):
    """前台 sitemap.xml 用（LK-79）：組織頁上有任一種紀錄的組織，統編＋最後更新時間。
    只有名冊一行字的組織不列，免得搜尋引擎把整站當成大量空頁；這些頁面照樣開放爬取。
    LK-305：再排除不收錄的薄頁（口徑見 scoring.thin_org_q，組織頁的 noindex 同一套）。"""
    rows = (
        Organization.objects.filter(has_data=True).exclude(scoring.thin_org_q())
        .order_by("ubn")
        .values_list("ubn", "updated_at")[:SITEMAP_MAX_ORGS]
    )
    return Response({"results": [{"ubn": ubn, "updated_at": updated.isoformat()} for ubn, updated in rows]})


@api_view(["GET"])
def sitemap_donors(request):
    """前台 sitemap.xml 用（LK-148）：公開的捐款企業與團體頁（同 /donors 排行的範圍：近 5 年有捐款、沒隱藏），
    編號＋最近一筆有日期的捐款日（當作頁面最後變動）。
    LK-305：只列近 5 年總額滿門檻的（donor_rules.indexable_q，捐款企業頁的 noindex 同一套）。"""
    rows = donor_rules.public_donors().filter(donor_rules.indexable_q()).order_by("pk").values_list("pk", "last_donated_on")[:SITEMAP_MAX_ORGS]
    return Response({"results": [{"id": pk, "last_donated_on": last.isoformat() if last else None} for pk, last in rows]})


@api_view(["GET"])
def stats(request):
    return Response(stats_data())


def stats_data() -> dict:
    """首頁與資料說明頁的統計；公開 API v1 的 /api/v1/stats 也讀這支（LK-176），數字同一套。"""
    orgs = Organization.objects.all()
    return (
        {
            "organizations": orgs.count(),
            "with_data": orgs.filter(has_data=True).count(),
            "diamond": orgs.filter(disclosure_level=scoring.MAX_LEVEL).count(),
            "with_fundraising": orgs.filter(
                period.annual_q("annual_records__") | (Q(projects__isnull=False) & period.project_q("projects__"))
            ).distinct().count(),
            "since_roc_year": period.since_roc_year(),
            # 資料說明頁要寫個人捐款人的門檻：從設定讀，畫面不寫死（LK-22）
            "donor_individual_threshold": settings.DONOR_INDIVIDUAL_THRESHOLD,
            "penalized_5y": orgs.filter(scoring.penalty_shown_q("penalties__")).distinct().count(),  # LK-57：輕微不算
        }
    )


@api_view(["GET"])
def filters(request):
    cities = (
        Organization.objects.exclude(city="").values_list("city", flat=True).distinct().order_by("city")
    )
    return Response(
        {
            "cities": list(cities),
            "statuses": [{"value": v, "label": label} for v, label in Organization.Status.choices],
        }
    )


# LK-386：捐款企業的排行與明細，跟 v1 捐款類（LK-256）共用同一個每天上限，改打這兩支也翻不完整份「誰捐給誰」。
# 寫了 throttle_classes 就會蓋掉預設值，每分鐘的整體上限要一起列。前台頁面帶站內密鑰，不計次
DONOR_THROTTLES = [PublicApiThrottle, V1DonorDayThrottle]

DONOR_ORDERINGS = {"total": ("-total", "name"), "name": ("name",)}


class DonorList(ListAPIView):
    """捐款企業與團體排行（個人不在這裡：見 donor_rules）。"""

    serializer_class = DonorListSerializer
    throttle_classes = DONOR_THROTTLES

    def get_queryset(self):
        params = self.request.query_params
        # 政策性捐助（信用保證基金等）預設不算；policy=1 才算進去（LK-144）
        qs = donor_rules.public_donors(include_policy=params.get("policy") == "1")
        q = name_search.query_of(params)
        if q:
            # 比對用名稱也查：打「台灣」找得到「臺灣」、打「(股)」找得到「股份有限公司」、不看空白與大小寫（LK-16）
            # 登記名稱也不分台臺（LK-136）：打「臺灣積體」找得到登記名稱是「台灣積體電路…」的「台積電」
            qs = name_search.alias_folded(qs, "registered_name")
            cond = (
                Q(name__icontains=q)
                | name_search.contains("registered_name", q)
                | Q(name_key__contains=identity_key(q))
            )
            if re.fullmatch(r"\d{8}", q):
                cond |= Q(ubn=q)
            qs = qs.filter(cond)
        kind = params.get("kind", "").strip()
        if kind in Donor.PUBLIC_KINDS:
            qs = qs.filter(kind=kind)
        return qs.order_by(*DONOR_ORDERINGS.get(params.get("ordering", "total"), DONOR_ORDERINGS["total"]))

    def list(self, request, *args, **kwargs):
        """有關鍵字時，第一頁另外附上「捐款記在子公司名下」的母公司（LK-357）：不進排行，也不算在 count 裡。"""
        response = super().list(request, *args, **kwargs)
        params = request.query_params
        q = name_search.query_of(params)
        if q and params.get("page", "1") == "1":
            response.data["credited"] = [
                credited.payload(*row) for row in credited.search(q, params.get("kind", "").strip())]
        return response


@api_view(["GET"])
@throttle_classes(DONOR_THROTTLES)
def donor_detail(request, pk):
    donor = donor_rules.public_donors(with_pages=True).filter(pk=pk).first()
    if donor is None:
        # 管理員合併掉的捐款人（LK-144）：舊網址回保留那筆的編號，前台轉過去
        moved = donor_merge.merged_into(pk)
        if moved is not None:
            return Response({"moved_to": moved})
        # 捐款都改記到子公司的母公司（LK-357）：沒有企業頁的資料，只給說明與子公司連結
        found = credited.find(pk)
        if found is not None:
            return Response({"credited_to": credited.payload(*found)})
        raise Http404
    return Response(DonorDetailSerializer(donor).data)


@api_view(["GET"])
def donor_exists(request, pk):
    """同 organization_exists（LK-188）：捐款企業頁 /donors/<pk> 有頁面（或是合併掉、要轉走的舊編號，
    或是捐款都記在子公司名下、給說明頁的母公司 LK-357）回 204，沒有回 404。
    「有頁面」的口徑跟 donor_detail 一樣用 public_donors(with_pages=True)。"""
    if donor_rules.public_donors(with_pages=True).filter(pk=pk).exists() or donor_merge.merged_into(pk) is not None:
        return Response(status=204)
    if credited.find(pk) is not None:
        return Response(status=204)
    raise Http404


@api_view(["GET"])
def home_discover(request):
    """首頁探索區：快截止的募款、最新裁罰、企業捐款（LK-18）。"""
    return Response(home.discover())


@api_view(["GET"])
def home_picks(request):
    """首頁領域區：選了領域或服務對象時的組織（LK-18）；沒有可看的分類回 {"picks": null}。"""
    return Response({"picks": home.field_picks(request.query_params)})


@api_view(["GET"])
def home_guide(request):
    """首頁引導模式：所有公益大類各推薦最多三個組織，一次回（LK-51）。"""
    return Response(home.guide(request.query_params))


@api_view(["GET"])
def org_list_cards(request):
    """指定名單的推薦卡（LK-259 捐款指南）：?ubn=a,b,c&field=welfare，照順序回、查不到跳過、最多 60 家。"""
    return Response(home.list_cards(request.query_params))


@api_view(["GET"])
def home_guide_pool(request):
    """引導模式「再推薦三個」（LK-80）：一個領域第 round 輪的三個推薦；不認得的領域回 {"pool": null}。"""
    return Response({"pool": home.pool(request.query_params)})


_OPEN_DATA_TYPES = {
    ".csv": "text/csv; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".zip": "application/zip",
}


@api_view(["GET"])
def open_data_index(request):
    """開放資料頁（LK-175）：目前這一版的檔案清單、筆數、大小、資料日期；還沒產生過回 available=false。"""
    return Response(open_data.current_manifest() or {"available": False})


@require_safe
def open_data_file(request, name):
    """開放資料檔（前台 /data/<檔名> 轉過來）：靜態檔，不算進 API 限次；只有清單上的檔名才給，永遠是最新一版。"""
    manifest = open_data.current_manifest()
    real = open_data.public_names(manifest).get(name) if manifest else None
    if real is None:
        raise Http404
    path = open_data.current_dir() / real
    if not path.is_file():
        raise Http404
    ext = path.suffix
    resp = FileResponse(
        open(path, "rb"), content_type=_OPEN_DATA_TYPES.get(ext, "application/octet-stream"),
        as_attachment=ext in (".csv", ".zip"), filename=real,
    )
    resp["Cache-Control"] = "public, max-age=3600"
    resp["Access-Control-Allow-Origin"] = "*"
    return resp
