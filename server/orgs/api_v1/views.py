"""公開唯讀 API v1（LK-176）：給外部工具、AI 代理穩定使用的 /api/v1/*。

- 跟前台用的 /api/* 共用查詢與口徑（scoring、donor_rules、period、category_api），但輸出格式在這裡自己寫，
  欄位由 orgs/tests/test_api_v1.py 鎖住：只加不刪，要刪就開 v2。
- 個人捐款人一律不出現：捐款人只走 donor_rules.public_donors()／corporate_ranking()（企業與團體）。
- 不用登入、不帶 cookie；依真實 IP 限次（每分鐘 60、每天 5,000，npofile.ratelimit.V1*Throttle）；
  捐款類三支另計每天 500（LK-256，DonorV1View），/donors/<id> 的受贈組織只回前 10。
- CORS 只開在這一組（Access-Control-Allow-Origin: *，只允許 GET）。
"""

from __future__ import annotations

import logging
import math
import re
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from django.db.models import Max, Prefetch, Q
from django.http import Http404
from django.utils import timezone
from rest_framework import exceptions
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.views import exception_handler as drf_exception_handler

from crawling import site_watch
from npofile.ratelimit import V1DayThrottle, V1DonorDayThrottle, V1MinuteThrottle

from .. import category_api, donor_merge, donor_rules, name_search, period, scoring, taxonomy
from ..categorize import org_filter_q
from ..models import AnnualFundraising, Donor, FinancialYear, Grant, OrgDocument, Organization, Penalty, Project
from ..serializers import distinct_grants
from ..views import ORDERINGS, DEFAULT_ORDERING, stats_data
from . import openapi
from .summary import summary_sentence

logger = logging.getLogger(__name__)

PAGE_SIZE = 20
LICENSE = "CC BY 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/deed.zh-hant"
ATTRIBUTION = "資料來源：非營利檔案 NPOFile"
CACHE_CONTROL = "public, max-age=600"
DATA_DATE_CACHE_KEY = "api_v1:data_date"

# 錯誤代碼：外部程式照這個判斷，不看訊息文字
ERROR_CODES = {
    400: "bad_request",
    404: "not_found",
    405: "method_not_allowed",
    429: "rate_limited",
    503: "unavailable",
}


class BadParam(exceptions.APIException):
    status_code = 400
    default_code = "bad_request"


class Unavailable(exceptions.APIException):
    status_code = 503
    default_code = "unavailable"
    default_detail = "服務暫時無法使用，請稍後再試。"


def site_url(path: str) -> str:
    return settings.SITE_URL.rstrip("/") + path


def exception_handler(exc, context):
    """統一錯誤格式 {"error": {"code", "message"}}；資料庫或程式出錯回 503（細節只進伺服器日誌）。"""
    if isinstance(exc, Http404):
        exc = exceptions.NotFound("找不到這筆資料。")
    elif not isinstance(exc, exceptions.APIException):
        logger.exception("api v1 錯誤")
        exc = Unavailable()
    response = drf_exception_handler(exc, context)
    if response is None:  # pragma: no cover - 上面已把非 APIException 換成 503
        return None
    data = response.data
    message = str(data.get("detail", "")) if isinstance(data, dict) else ""
    if isinstance(exc, exceptions.Throttled):
        # 捐款類不提供整批下載（LK-256），不能叫人去開放資料找
        hint = (
            "企業捐款明細請看各組織頁與捐款企業頁，不提供整批下載"
            if isinstance(context.get("view"), DonorV1View) else "整批資料請改用開放資料下載"
        )
        message = f"請求太頻繁，請 {math.ceil(exc.wait) if exc.wait else 60} 秒後再試；{hint}。"
    elif isinstance(exc, exceptions.NotFound) and message in ("", "Not found.", "未找到。"):
        message = "找不到這筆資料。"
    error = {"code": ERROR_CODES.get(response.status_code, "error"), "message": message}
    error.update(getattr(exc, "extra", None) or {})
    response.data = {"error": error}
    if response.status_code == 503:
        response["Retry-After"] = "60"
    return response


def data_date() -> str:
    """整站的資料日期：最近一次成功跑完抓取的日期（台北時間）；抓取紀錄是空的就用今天。快取 10 分鐘。"""
    cached = cache.get(DATA_DATE_CACHE_KEY)
    if cached:
        return cached
    from crawling.models import CrawlRun  # crawling 依賴 orgs，這裡晚一點才載入

    last = CrawlRun.objects.filter(status=CrawlRun.Status.SUCCESS).aggregate(t=Max("finished_at"))["t"]
    value = (timezone.localtime(last).date() if last else timezone.localdate()).isoformat()
    cache.set(DATA_DATE_CACHE_KEY, value, 600)
    return value


def meta(source_path: str, date: str | None = None) -> dict:
    return {
        "data_date": date or data_date(),
        "source_url": site_url(source_path),
        "license": LICENSE,
        "license_url": LICENSE_URL,
        "attribution": ATTRIBUTION,
    }


def page_number(request) -> int:
    raw = request.query_params.get("page", "").strip()
    if not raw:
        return 1
    if not raw.isdigit() or int(raw) < 1:
        raise BadParam("page 要是 1 以上的整數。")
    return int(raw)


def paginate(request, items, count: int, page: int) -> dict:
    """items 是已切好這一頁的資料；next／previous 是完整網址，最後一頁之後回空的 results。"""
    total_pages = max(1, math.ceil(count / PAGE_SIZE))

    def link(n):
        params = request.query_params.copy()
        params["page"] = str(n)
        return request.build_absolute_uri(f"{request.path}?{params.urlencode()}")

    return {
        "count": count,
        "page": page,
        "page_size": PAGE_SIZE,
        "total_pages": total_pages,
        "next": link(page + 1) if page < total_pages else None,
        "previous": link(page - 1) if 1 < page <= total_pages + 1 else None,
        "results": items,
    }


def slice_of(page: int) -> slice:
    return slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)


class V1View(APIView):
    """所有 v1 端點的共同行為：限次、CORS、快取、錯誤格式、不認 cookie。"""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [V1MinuteThrottle, V1DayThrottle]
    http_method_names = ["get", "head", "options"]

    def get_exception_handler(self):
        return exception_handler

    def check_throttles(self, request):
        """同 DRF，但留下每個限次物件，回應才寫得出 X-RateLimit-*。"""
        self._throttles = []
        waits = []
        for throttle in self.get_throttles():
            self._throttles.append(throttle)
            if not throttle.allow_request(request, self):
                waits.append(throttle.wait())
        if waits:
            self.throttled(request, max((w for w in waits if w is not None), default=None))

    def options(self, request, *args, **kwargs):
        return Response(status=204)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Access-Control-Allow-Origin"] = "*"
        response["Access-Control-Allow-Methods"] = "GET, HEAD, OPTIONS"
        response["Access-Control-Expose-Headers"] = (
            "X-RateLimit-Limit, X-RateLimit-Remaining, X-RateLimit-Reset, "
            "X-RateLimit-Limit-Day, X-RateLimit-Remaining-Day, "
            "X-RateLimit-Limit-Donors-Day, X-RateLimit-Remaining-Donors-Day, Retry-After"
        )
        response["Access-Control-Max-Age"] = "86400"
        response["Cache-Control"] = CACHE_CONTROL if response.status_code == 200 else "no-store"
        for throttle in getattr(self, "_throttles", []):
            usage = throttle.usage()
            if usage is None:
                continue
            limit, remaining, reset = usage
            if isinstance(throttle, V1MinuteThrottle):
                response["X-RateLimit-Limit"] = str(limit)
                response["X-RateLimit-Remaining"] = str(remaining)
                response["X-RateLimit-Reset"] = str(reset)
            elif isinstance(throttle, V1DonorDayThrottle):
                response["X-RateLimit-Limit-Donors-Day"] = str(limit)
                response["X-RateLimit-Remaining-Donors-Day"] = str(remaining)
            else:
                response["X-RateLimit-Limit-Day"] = str(limit)
                response["X-RateLimit-Remaining-Day"] = str(remaining)
        return response


class DonorV1View(V1View):
    """捐款類 v1（LK-256）：另外多一個每天的上限，擋整批翻完「誰捐給誰」；單頁網站照舊完整公開。"""

    throttle_classes = [*V1View.throttle_classes, V1DonorDayThrottle]


# ── 組織 ─────────────────────────────────────────────────────────────


def org_url(ubn: str) -> str:
    return site_url(f"/orgs/{ubn}")


def api_url(request, path: str) -> str:
    return request.build_absolute_uri(f"/api/v1{path}")


def primary_field(org: Organization) -> dict | None:
    fields = category_api.org_categories(org)["fields"]
    return {"code": fields[0]["code"], "label": fields[0]["label"]} if fields else None


def org_brief(org: Organization) -> dict:
    return {"ubn": org.ubn, "name": org.name, "url": org_url(org.ubn)}


class OrgList(V1View):
    def get(self, request):
        params = request.query_params
        page = page_number(request)
        qs = Organization.objects.all()
        q = name_search.query_of(params)
        if q:
            qs = name_search.search(qs, q)  # 同查資料庫（LK-204）
        if county := params.get("county", "").strip():
            qs = qs.filter(city=county)
        if category := params.get("category", "").strip():
            if category not in taxonomy.LABELS:
                raise BadParam("category 不認得：代碼請見 /api/v1/taxonomy。")
            qs = qs.filter(org_filter_q(category))
        if level := params.get("level", "").strip():
            if not level.isdigit() or int(level) > scoring.MAX_LEVEL:
                raise BadParam(f"level 要是 0～{scoring.MAX_LEVEL} 的整數。")
            qs = qs.filter(disclosure_level=int(level))
        # 跟查資料庫預設同一個排序：有資料的先，再看近 5 年公開募款（LK-20／LK-46）；搜尋時別名完全相同的排最前（LK-142）
        ordering = ORDERINGS[DEFAULT_ORDERING]
        if q:
            # 再加一層符合程度：完全符合＞名稱開頭符合＞只是中間包含（LK-185，同查資料庫預設排序）
            qs = name_search.match_rank(qs, q)
            ordering = ("match_rank", "-alias_exact", *ordering)
        count = qs.count()
        rows = qs.prefetch_related("categories").order_by(*ordering)[slice_of(page)]
        results = [
            {
                "ubn": o.ubn,
                "name": o.name,
                "county": o.city,
                "org_type": o.org_type,
                "status": o.status,
                "status_label": o.get_status_display(),
                "primary_field": primary_field(o),
                "disclosure_level": o.disclosure_level,
                "public_raised_5y": o.public_raised_5y,
                "url": org_url(o.ubn),
                "api_url": api_url(request, f"/orgs/{o.ubn}"),
            }
            for o in rows
        ]
        source = "/?" + urlencode({"mode": "db", **({"q": q} if q else {})})
        return Response({"meta": meta(source), **paginate(request, results, count, page)})


def get_org(ubn: str, qs=None) -> Organization:
    if not re.fullmatch(r"\d{8}", ubn):
        raise BadParam("統一編號要是 8 碼數字。")
    org = (qs if qs is not None else Organization.objects.all()).filter(ubn=ubn).first()
    if org is None:
        raise exceptions.NotFound(f"查無統一編號 {ubn} 的組織。")
    return org


def org_date(org: Organization) -> str:
    """組織頁寫的「資料截至」：組織資料最後更新日（台北時間）。"""
    return timezone.localtime(org.updated_at).date().isoformat()


class OrgDetail(V1View):
    def get(self, request, ubn):
        qs = scoring.with_penalty_count(
            Organization.objects.prefetch_related(
                Prefetch("annual_records", queryset=AnnualFundraising.objects.filter(period.annual_q())),
                Prefetch("financials", queryset=FinancialYear.objects.filter(period.annual_q())),
                Prefetch("documents", queryset=OrgDocument.objects.filter(period.annual_q())),
                Prefetch("projects", queryset=Project.objects.filter(period.project_q())),
                Prefetch("grants", queryset=Grant.objects.filter(period.grant_q())),
                Prefetch("penalties", queryset=Penalty.objects.filter(scoring.penalty_shown_q())),
                "categories",
                "registry_entries",
            )
        )
        org = get_org(ubn, qs)
        grants = distinct_grants(org.grants.all())
        raised = scoring.public_raised(list(org.annual_records.all()), list(org.projects.all()))
        levels = scoring.levels(org, grants=list(org.grants.all()))  # 同組織頁（serializers.get_levels）
        categories = category_api.org_categories(org)
        updated = timezone.localtime(org.updated_at).isoformat()
        penalty_categories = [p.category for p in org.penalties.all()]
        summary = summary_sentence({
            "name": org.name, "ubn": org.ubn, "city": org.city, "status": org.status,
            "status_label": org.get_status_display(), "public_raised": raised,
            "grants": [{"amount": g.amount} for g in grants],
            "has_data": org.has_data,
            "penalty_count_5y": org.penalty_count_5y, "penalty_major_count": org.penalty_major_count,
            # 只預先載入了直接顯示的那幾筆，全部都是 shown
            "penalties": [{"category": c, "shown": True} for c in penalty_categories],
            "updated_at": updated,
        })
        base = f"/orgs/{org.ubn}"
        data = {
            "ubn": org.ubn,
            "name": org.name,
            "org_type": org.org_type,
            "county": org.city,
            "registered_address": org.registered_address,
            "website": site_watch.public_website(org),
            "purposes": org.purposes,
            "status": org.status,
            "status_label": org.get_status_display(),
            "disclosure_level": levels["level"],
            "disclosure_level_label": levels["medal"],
            "summary": summary,
            "since_roc_year": period.since_roc_year(),
            "public_raised_5y": raised["total"],
            "public_raised": raised,
            "grants_5y_total": sum(g.amount for g in grants),
            "penalty_count_5y": org.penalty_count_5y,
            "penalty_major_count": org.penalty_major_count,
            "fields": [
                {"code": f["code"], "label": f["label"], "subs": [{"code": s["code"], "label": s["label"]} for s in f["subs"]]}
                for f in categories["fields"]
            ],
            "targets": [{"code": t["code"], "label": t["label"]} for t in categories["targets"]],
            "updated_at": updated,
            "url": org_url(org.ubn),
            "markdown_url": site_url(f"{base}/summary.md"),
            "links": {
                "fundraising": api_url(request, f"{base}/fundraising"),
                "penalties": api_url(request, f"{base}/penalties"),
                "grants": api_url(request, f"{base}/grants"),
                "donors": api_url(request, f"{base}/donors"),
            },
        }
        return Response({"meta": meta(base, org_date(org)), "data": data})


class OrgFundraising(V1View):
    """近 5 年公開募款：勸募年度申報＋勸募活動（衛福部）。群眾集資只給金額（在 summary 裡），不列專案內容。"""

    def get(self, request, ubn):
        org = get_org(ubn)
        annual = list(org.annual_records.filter(period.annual_q()).order_by("-year", "source_name"))
        projects = list(org.projects.filter(period.project_q()))
        raised = scoring.public_raised(annual, projects)
        activities = [p for p in projects if p.channel == Project.Channel.PERMIT]
        return Response({
            "meta": meta(f"/orgs/{org.ubn}", org_date(org)),
            "organization": org_brief(org),
            "since_roc_year": period.since_roc_year(),
            "summary": raised,
            "annual": [
                {
                    "year": a.year, "raised": a.raised, "target": a.target,
                    "achievement_rate": round(a.raised * 100 / a.target, 1) if a.target else None,
                    "source_name": a.source_name, "source_url": a.source_url,
                }
                for a in annual
            ],
            "activities": [
                {
                    "name": p.name, "permit_no": p.permit_no, "category": p.category, "region": p.region,
                    "start_date": p.start_date, "end_date": p.end_date, "target": p.target, "raised": p.raised,
                    "result_filed_on": p.result_filed_on, "closed_filed_on": p.closed_filed_on,
                    "source_name": p.source_name, "source_url": p.source_url,
                }
                for p in activities
            ],
        })


class OrgPenalties(V1View):
    """組織頁直接顯示的裁罰（LK-57）：任何時期的重大＋近 5 年的一般；輕微與更早的一般不回。"""

    def get(self, request, ubn):
        org = get_org(ubn)
        rows = org.penalties.filter(scoring.penalty_shown_q()).order_by("-decided_on", "-id")
        results = [
            {
                "decided_on": p.decided_on, "authority": p.authority, "document_no": p.document_no,
                "category": p.category, "category_label": p.get_category_display(),
                "level": p.level, "level_label": p.get_level_display(), "level_note": p.level_note,
                "law": p.law, "content": p.content, "fine_text": p.fine_text, "reason": p.reason,
                "source_name": p.source_name, "source_url": p.source_url,
            }
            for p in rows
        ]
        major = sum(1 for p in results if p["level"] == Penalty.Level.MAJOR)
        return Response({
            "meta": meta(f"/orgs/{org.ubn}", org_date(org)),
            "organization": org_brief(org),
            "count": len(results),
            "major_count": major,
            "results": results,
        })


class OrgGrants(V1View):
    """近 5 年政府補助：同組織頁，兩個機關重複列出的同一筆只算一次（distinct_grants）。"""

    def get(self, request, ubn):
        org = get_org(ubn)
        grants = distinct_grants(org.grants.filter(period.grant_q()))
        return Response({
            "meta": meta(f"/orgs/{org.ubn}", org_date(org)),
            "organization": org_brief(org),
            "since_roc_year": period.since_roc_year(),
            "count": len(grants),
            "total": sum(g.amount for g in grants),
            "results": [
                {
                    "year": g.year, "quarter": g.quarter, "agency": g.agency, "county": g.county,
                    "recipient": g.recipient, "facility": g.facility, "purpose": g.purpose,
                    "approved_on": g.approved_on, "amount": g.amount,
                    "source_name": g.source_name, "source_url": g.source_url,
                }
                for g in grants
            ],
        })


class OrgDonors(DonorV1View):
    """捐給這個組織的企業與團體（近 5 年、具名、依金額排序）；個人捐款人不回（姓名本站任何地方都不公開，LK-281）。"""

    def get(self, request, ubn):
        page = page_number(request)
        org = get_org(ubn)
        ranking = donor_rules.corporate_ranking(org, size=None)
        items = [
            {
                "donor_id": r["donor_id"], "name": r["name"], "kind": r["kind"], "kind_label": r["kind_label"],
                "ubn": r["ubn"], "total": r["total"], "count": r["count"], "sources": r["sources"],
                "url": site_url(f"/donors/{r['donor_id']}"), "api_url": api_url(request, f"/donors/{r['donor_id']}"),
            }
            for r in ranking[slice_of(page)]
        ]
        return Response({
            "meta": meta(f"/orgs/{org.ubn}", org_date(org)),
            "organization": org_brief(org),
            **paginate(request, items, len(ranking), page),
        })


# ── 捐款企業與團體 ─────────────────────────────────────────────────────


def donor_row(request, d: Donor) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "kind": d.kind,
        "kind_label": d.get_kind_display(),
        "ubn": d.ubn,
        "total_5y": d.total,
        "org_count": d.org_count,
        "donation_count": d.donation_count,
        "active_year_count": d.active_year_count,
        "last_donated_on": d.last_donated_on,
        "url": site_url(f"/donors/{d.id}"),
        "api_url": api_url(request, f"/donors/{d.id}"),
    }


class DonorList(DonorV1View):
    """範圍同 /donors 排行：近 5 年有捐款、沒隱藏的企業與團體，不含政策性捐助（LK-144）。"""

    def get(self, request):
        params = request.query_params
        page = page_number(request)
        qs = donor_rules.public_donors()
        q = name_search.query_of(params)
        if q:
            from npofile_crawler.donors import identity_key

            qs = name_search.alias_folded(qs, "registered_name")
            cond = Q(name__icontains=q) | name_search.contains("registered_name", q) | Q(name_key__contains=identity_key(q))
            if re.fullmatch(r"\d{8}", q):
                cond |= Q(ubn=q)
            qs = qs.filter(cond)
        if kind := params.get("kind", "").strip():
            if kind not in Donor.PUBLIC_KINDS:
                raise BadParam("kind 只能是 company（企業）或 group（團體）；個人捐款人不在 API 裡。")
            qs = qs.filter(kind=kind)
        count = qs.count()
        rows = qs.order_by("-total", "name")[slice_of(page)]
        source = "/donors" + (f"?{urlencode({'q': q})}" if q else "")
        return Response({"meta": meta(source), **paginate(request, [donor_row(request, d) for d in rows], count, page)})


DONOR_ORGS_LIMIT = 10  # /donors/<id> 受贈組織只回前幾名（同 MCP get_donor）；完整名單看捐款企業頁（LK-256）


class DonorDetail(DonorV1View):
    def get(self, request, donor_id):
        if not donor_id.isdigit():
            raise BadParam("捐款人編號要是整數。")
        donor = donor_rules.public_donors(with_pages=True).filter(pk=int(donor_id)).first()
        if donor is None:
            moved = donor_merge.merged_into(int(donor_id))
            exc = exceptions.NotFound(
                f"這位捐款人已合併到編號 {moved}。" if moved is not None else f"查無編號 {donor_id} 的捐款企業或團體。"
            )
            if moved is not None:
                exc.extra = {"moved_to": moved}
            raise exc
        orgs = donor_rules.donor_by_org(donor)
        data = {
            **donor_row(request, donor),
            "registered_name": donor.registered_name,
            "since_roc_year": period.since_roc_year(),
            "policy": {"total": donor.policy_total, "count": donor.policy_count} if donor.policy_count else None,
            "organizations": [
                {
                    "ubn": o["ubn"], "name": o["name"], "total": o["total"], "count": o["count"], "years": o["years"],
                    "penalty_count": o["penalty_count"], "penalty_major_count": o["penalty_major_count"],
                    "policy": o["policy"],
                    "url": org_url(o["ubn"]), "api_url": api_url(request, f"/orgs/{o['ubn']}"),
                }
                for o in orgs[:DONOR_ORGS_LIMIT]
            ],
            "total_orgs": len(orgs),
            "organizations_url": site_url(f"/donors/{donor.id}"),
        }
        return Response({"meta": meta(f"/donors/{donor.id}"), "data": data})


# ── 其他 ─────────────────────────────────────────────────────────────


class Taxonomy(V1View):
    def get(self, request):
        return Response({"meta": meta("/"), "data": category_api.taxonomy_data()})


class Stats(V1View):
    def get(self, request):
        s = stats_data()
        data = {k: s[k] for k in (
            "organizations", "with_data", "diamond", "with_fundraising", "since_roc_year", "penalized_5y",
        )}
        data["public_donors"] = donor_rules.public_donors().count()
        return Response({"meta": meta("/about"), "data": data})


class OpenApi(V1View):
    def get(self, request):
        return Response(openapi.spec())


class NotFoundView(V1View):
    def get(self, request, *args, **kwargs):
        raise exceptions.NotFound("沒有這個端點；端點清單請見 /api/v1/openapi.json。")
