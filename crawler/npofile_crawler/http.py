from __future__ import annotations

import ssl
import time

import certifi
import httpx

USER_AGENT = "NPOFile-crawler/0.1 (public-data transparency project)"

# 這些主機有部分機器只接受 TLS 1.2 的 RSA 金鑰交換（例 AES256-GCM-SHA384），
# Python 預設的加密方式清單沒有它，連線時好時壞（SSLV3_ALERT_HANDSHAKE_FAILURE）。
# 只對清單上的主機多開這兩種，憑證照樣驗證；其他網站維持預設。（LK-128）
LEGACY_TLS_HOSTS = frozenset({"mopsov.twse.com.tw"})
LEGACY_TLS_CIPHERS = "AES256-GCM-SHA384:AES128-GCM-SHA256"


def legacy_tls_context() -> ssl.SSLContext:
    # 憑證庫跟 httpx 預設一樣用 certifi（系統憑證庫在 Windows 上驗不過觀測站的憑證鏈）
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.set_ciphers(f"DEFAULT:{LEGACY_TLS_CIPHERS}")
    return ctx


class PoliteClient:
    """每個請求之間至少間隔 min_interval 秒；網路錯誤或 5xx 最多重試 retries 次。"""

    def __init__(self, min_interval: float = 1.0, retries: int = 2, timeout: float = 30.0):
        self.min_interval = min_interval
        self.retries = retries
        self._last = 0.0
        self._timeout = timeout
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True
        )
        self._legacy_client: httpx.Client | None = None

    def _client_for(self, url: str) -> httpx.Client:
        if httpx.URL(url).host not in LEGACY_TLS_HOSTS:
            return self._client
        if self._legacy_client is None:
            self._legacy_client = httpx.Client(
                headers={"User-Agent": USER_AGENT}, timeout=self._timeout,
                follow_redirects=True, verify=legacy_tls_context(),
            )
        return self._legacy_client

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        attempt = 0
        while True:
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                resp = self._client_for(url).request(method, url, **kwargs)
                if resp.status_code < 500:
                    resp.raise_for_status()
                    return resp
                error: Exception = httpx.HTTPStatusError(
                    f"server error {resp.status_code}", request=resp.request, response=resp
                )
            except httpx.TransportError as exc:
                error = exc
            attempt += 1
            if attempt > self.retries:
                raise error
            time.sleep(self.min_interval * 2**attempt)

    def close(self) -> None:
        self._client.close()
        if self._legacy_client is not None:
            self._legacy_client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
