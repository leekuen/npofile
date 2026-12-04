import json

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from npofile import ratelimit
from npofile.ratelimit import ActionEventThrottle, CspReportThrottle, PageViewThrottle, SearchQueryThrottle

from . import csp
from .tracking import record, record_event, record_search

MAX_BODY = 2048


@csrf_exempt  # 只收不吐、不讀登入狀態：瀏覽器用 sendBeacon 送，帶不了 CSRF token
@require_POST
def page_view(request):
    """前台每換一頁送一次（LK-94）。不管記或不記都回 204，不讓前台知道規則。"""
    # 同一真實 IP 每分鐘最多 60 次，超過靜默不記（LK-151）
    if len(request.body) <= MAX_BODY and ratelimit.check(PageViewThrottle, request) is None:
        try:
            data = json.loads(request.body or b"{}")
        except (ValueError, UnicodeDecodeError):
            data = None
        if isinstance(data, dict):
            record(request, data)
    return HttpResponse(status=204)


def _json_body(request):
    try:
        return json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return None


@csrf_exempt  # 同 page_view：sendBeacon 帶不了 CSRF token
@require_POST
def search_query(request):
    """前台關鍵字搜尋出結果後送一次（LK-182）：{q, count}。不管記或不記都回 204。"""
    if len(request.body) <= MAX_BODY and ratelimit.check(SearchQueryThrottle, request) is None:
        record_search(request, _json_body(request))
    return HttpResponse(status=204)


@csrf_exempt  # 瀏覽器自己送的回報，帶不了 CSRF token；只收不吐
@require_POST
def csp_report(request):
    """瀏覽器的 CSP 違規回報（LK-202）。不管記或不記都回 204。"""
    if len(request.body) <= csp.MAX_BODY and ratelimit.check(CspReportThrottle, request) is None:
        csp.record_reports(request, csp.parse_body(request.body))
    return HttpResponse(status=204)


@csrf_exempt  # 同 page_view：sendBeacon 帶不了 CSRF token
@require_POST
def action_event(request):
    """前台關鍵動作（LK-207）：換分頁、去官網捐款、外連、分享推薦小卡、搜尋結果點擊。不管記或不記都回 204。"""
    if len(request.body) <= MAX_BODY and ratelimit.check(ActionEventThrottle, request) is None:
        record_event(request, _json_body(request))
    return HttpResponse(status=204)
