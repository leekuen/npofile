"""認得真實訪客與限次（LK-151）。

對外只有一條路：Cloudflare tunnel → nginx → Next → Django。Cloudflare 會用真正的訪客 IP 覆寫
CF-Connecting-IP，所以只信這個標頭；X-Forwarded-For 一律不看。沒有這個標頭的請求是站內自己打的
（Next 伺服器端產生頁面、排程、健康檢查），身分就是 REMOTE_ADDR。

限次、登入鎖定、瀏覽去重都放專用快取（settings.CACHES 的 ratelimit／pageviews），
不跟首頁預熱快取搶位置，也不會被大量瀏覽擠掉。
"""

import hmac

from django.conf import settings
from django.core.cache import caches
from rest_framework.throttling import SimpleRateThrottle, UserRateThrottle

INTERNAL_TOKEN_HEADER = "HTTP_X_INTERNAL_TOKEN"


def client_ip(request) -> str:
    """真實訪客 IP：CF-Connecting-IP；沒有就是站內請求，用 REMOTE_ADDR。"""
    meta = request.META
    return (meta.get("HTTP_CF_CONNECTING_IP", "") or meta.get("REMOTE_ADDR", "")).strip()[:64]


def is_internal(request) -> bool:
    """Next 伺服器端打 API（產生頁面用）：不能被限次，否則全站流量算成同一人、整站被自己擋掉。

    設了 INTERNAL_API_TOKEN：要帶對的 X-Internal-Token 才算。
    沒設（本機開發、還沒設的機器）：沒有 CF-Connecting-IP 的就算站內（外面進來的一定有）。
    """
    token = settings.INTERNAL_API_TOKEN
    if token:
        return hmac.compare_digest(request.META.get(INTERNAL_TOKEN_HEADER, ""), token)
    return not request.META.get("HTTP_CF_CONNECTING_IP")


def ratelimit_cache():
    return caches["ratelimit"]


class RealIPMixin:
    """DRF 的 get_ident 預設會信 X-Forwarded-For（可偽造）；改成只認真實 IP，計數放專用快取。"""

    def __init__(self):
        self.cache = ratelimit_cache()
        super().__init__()

    def get_ident(self, request):
        return client_ip(request)


class IPRateThrottle(RealIPMixin, SimpleRateThrottle):
    """依真實 IP 計次（登入的人也一樣算）；scope 由子類別指定。"""

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class PublicApiThrottle(IPRateThrottle):
    """公開 API 整體上限（DEFAULT_THROTTLE_CLASSES）；站內 SSR 請求不算。"""

    scope = "api"

    def allow_request(self, request, view):
        if is_internal(request):
            return True
        return super().allow_request(request, view)


class V1Throttle(IPRateThrottle):
    """公開唯讀 API v1（LK-176）：跟前台用的 api 分開一組，依真實 IP 計次；站內 SSR 請求不算（同 PublicApiThrottle）。"""

    def allow_request(self, request, view):
        if is_internal(request):
            return True
        return super().allow_request(request, view)

    def usage(self) -> tuple[int, int, int] | None:
        """這次請求之後的（上限、剩餘、幾秒後重置）；站內請求沒計次回 None。"""
        history = getattr(self, "history", None)
        if history is None:
            return None
        remaining = max(0, self.num_requests - len(history))
        reset = int(self.duration - (self.timer() - history[-1])) if history else int(self.duration)
        return self.num_requests, remaining, max(0, reset)


class V1MinuteThrottle(V1Throttle):
    scope = "v1_min"


class V1DayThrottle(V1Throttle):
    scope = "v1_day"


class V1DonorDayThrottle(V1Throttle):
    """捐款類 v1（LK-256）：/orgs/<ubn>/donors、/donors、/donors/<id> 另計每個 IP 每天的上限，
    跟 v1_min／v1_day 並存、先到先擋——一般查詢不受影響，整批翻完「誰捐給誰」要花很多天。
    站內 SSR 不算（同 V1Throttle）；MCP 帶訪客真實 IP，照訪客算。"""

    scope = "v1_donor_day"


class AuthThrottle(IPRateThrottle):
    scope = "auth"


class ReportCreateThrottle(IPRateThrottle):
    """回報與官網網址提交：不用登入，照真實 IP 限次。"""

    scope = "report_create"


class SponsorCheckoutThrottle(IPRateThrottle):
    """贊助建結帳（LK-295）：同一真實 IP 每小時 10 次。"""

    scope = "sponsor_checkout"


class SponsorManageThrottle(IPRateThrottle):
    """每月贊助管理連結（LK-295）：同一真實 IP 每小時 5 次。"""

    scope = "sponsor_manage"


class PageViewThrottle(IPRateThrottle):
    scope = "pv"


class SearchQueryThrottle(IPRateThrottle):
    """前台搜尋紀錄（LK-182）：同一真實 IP 每分鐘最多 30 次，超過靜默不記。"""

    scope = "sq"


class ActionEventThrottle(IPRateThrottle):
    """前台關鍵動作（LK-207）：同一真實 IP 每分鐘最多 60 次，超過靜默不記。"""

    scope = "ev"


class CspReportThrottle(IPRateThrottle):
    """CSP 違規回報（LK-202）：同一真實 IP 每分鐘最多 30 次，超過靜默不記。"""

    scope = "csp"


class CommentCreateThrottle(RealIPMixin, UserRateThrottle):
    scope = "comment_create"


class MediaUploadThrottle(RealIPMixin, UserRateThrottle):
    """組織上傳圖片（LK-70）：每個帳號每小時 30 張。"""

    scope = "media_upload"


class ClaimSendThrottle(RealIPMixin, UserRateThrottle):
    """組織認領送出申請／重寄驗證碼（LK-193）：每個帳號每小時 5 次。"""

    scope = "claim_send"


def check(throttle_class, request) -> SimpleRateThrottle | None:
    """手動檢查一次限次：超過回傳那個 throttle（拿 wait()），沒超過回 None。"""
    throttle = throttle_class()
    return None if throttle.allow_request(request, None) else throttle
