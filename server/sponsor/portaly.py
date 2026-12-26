"""呼叫 Portaly Payment API（LK-295）。

金鑰只從 settings 讀（PORTALY_API_KEY），不寫進 log。沒設金鑰 → configured() 為 False，贊助功能整個關著。
連不上或回了看不懂的東西 → Unavailable；Portaly 明確拒絕（4xx/5xx 有 code）→ PortalyError，帶 Portaly 的 code。
"""

from __future__ import annotations

import logging

import httpx
from django.conf import settings

log = logging.getLogger(__name__)

# 2026-12-17 上線第一次建結帳超過 8 秒（之後約 1.3 秒），使用者決定放寬到 20 秒；gunicorn 與 nginx 都是 60 秒，不會先被切斷
TIMEOUT = 20


class Unavailable(Exception):
    """Portaly 連不上或回應不是預期的 JSON。"""


class PortalyError(Exception):
    def __init__(self, http_status: int, code: str):
        super().__init__(f"Portaly {http_status} {code}")
        self.http_status = http_status
        self.code = code


def configured() -> bool:
    return bool(settings.PORTALY_API_KEY and settings.PORTALY_CALLBACK_SECRET)


def key_mode() -> str:
    """金鑰是測試（pcs_test_）還是正式；Portaly 的結帳、訂閱都跟著金鑰的模式走。"""
    return "test" if settings.PORTALY_API_KEY.startswith("pcs_test_") else "live"


def _request(method: str, path: str, *, json=None, params=None) -> dict:
    url = settings.PORTALY_API_HOST.rstrip("/") + path
    headers = {"Authorization": f"Bearer {settings.PORTALY_API_KEY}"}
    try:
        resp = httpx.request(method, url, json=json, params=params, headers=headers, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        log.warning("Portaly 連不上：%s %s：%s", method, path, type(exc).__name__)
        raise Unavailable from exc
    try:
        body = resp.json()
    except ValueError as exc:
        log.warning("Portaly 回應不是 JSON：%s %s → %s", method, path, resp.status_code)
        raise Unavailable from exc
    if resp.status_code >= 400:
        code = body.get("code", "") if isinstance(body, dict) else ""
        log.warning("Portaly 拒絕：%s %s → %s %s", method, path, resp.status_code, code)
        raise PortalyError(resp.status_code, code)
    data = body.get("data") if isinstance(body, dict) else None
    if data is None:
        raise Unavailable
    return data


def create_checkout(payload: dict) -> dict:
    """建結帳；回 data（sessionId、checkoutUrl、amount、expiresAt…）。"""
    data = _request("POST", "/api/creator-subscription/checkout-sessions", json=payload)
    if not isinstance(data, dict) or not data.get("sessionId") or not data.get("checkoutUrl"):
        raise Unavailable
    return data


def subscriptions_for(email: str) -> list[dict]:
    """這個 Email 在本商家的訂閱（金鑰模式內）。"""
    data = _request("GET", "/api/creator-subscription/subscriptions", params={"customerEmail": email, "limit": 20})
    return data if isinstance(data, list) else []


def create_portal(email: str, return_url: str) -> str:
    """建 Portaly 自助管理頁（30 分鐘有效），回 portalUrl。"""
    data = _request(
        "POST",
        "/api/creator-subscription/portal-sessions",
        json={"customerEmail": email, "returnUrl": return_url},
    )
    url = data.get("portalUrl") if isinstance(data, dict) else None
    if not isinstance(url, str) or not url.startswith("https://"):
        raise Unavailable
    return url
