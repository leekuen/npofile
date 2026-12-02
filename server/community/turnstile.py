"""免登入表單的真人驗證（LK-152）：前台的 Cloudflare Turnstile 小方塊給一個一次性 token，這裡向 Cloudflare 確認。

settings 的 TURNSTILE_SITE_KEY 與 TURNSTILE_SECRET_KEY 都有設才驗；沒設（本機開發、測試）一律放行，跟以前一樣。
連不上 Cloudflare 時不放行（回「請稍後再試」）：本站本來就在 Cloudflare 後面，它連不上時網站多半也連不上。
"""

from __future__ import annotations

import logging

import httpx
from django.conf import settings

from npofile.ratelimit import client_ip

log = logging.getLogger(__name__)

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TOKEN_FIELD = "turnstile"
TOKEN_MAX = 2048  # Cloudflare 文件：token 最長 2048 字


class Unavailable(Exception):
    """Cloudflare 驗證服務連不上或回了看不懂的東西。"""


def enabled() -> bool:
    return bool(settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY)


def _post(data: dict) -> dict:
    resp = httpx.post(VERIFY_URL, data=data, timeout=8)
    resp.raise_for_status()
    return resp.json()


def verify(request, post=None) -> bool:
    """有開就向 Cloudflare 確認 request.data 裡的 token；沒開回 True。post 可替換（測試用）。"""
    if not enabled():
        return True
    token = request.data.get(TOKEN_FIELD) if hasattr(request.data, "get") else None
    if not isinstance(token, str) or not token or len(token) > TOKEN_MAX:
        return False
    data = {"secret": settings.TURNSTILE_SECRET_KEY, "response": token}
    if ip := client_ip(request):
        data["remoteip"] = ip
    try:
        result = (post or _post)(data)
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Turnstile 驗證服務連不上：%s", exc)
        raise Unavailable from exc
    if not isinstance(result, dict):
        raise Unavailable
    if not result.get("success"):
        log.info("Turnstile 沒通過：%s", result.get("error-codes"))
        return False
    return True
