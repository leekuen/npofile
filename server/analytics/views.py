import json

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from npofile import ratelimit
from npofile.ratelimit import PageViewThrottle

from .tracking import record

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
