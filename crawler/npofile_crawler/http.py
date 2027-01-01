from __future__ import annotations

import ipaddress
import socket
import ssl
import time
from typing import Callable

import certifi
import httpcore
import httpx

from .extra_certs import EXTRA_INTERMEDIATES

USER_AGENT = "NPOFile-crawler/0.1 (public-data transparency project)"

# 這些主機有部分機器只接受 TLS 1.2 的 RSA 金鑰交換（例 AES256-GCM-SHA384），
# Python 預設的加密方式清單沒有它，連線時好時壞（SSLV3_ALERT_HANDSHAKE_FAILURE）。
# 只對清單上的主機多開這兩種，憑證照樣驗證；其他網站維持預設。（LK-128）
# 立法院開放資料（LK-227）：伺服器還要舊式重新協商（unsafe legacy renegotiation），一般連線會被 OpenSSL 3 拒絕
LEGACY_TLS_HOSTS = frozenset({"mopsov.twse.com.tw", "data.ly.gov.tw"})
LEGACY_TLS_CIPHERS = "AES256-GCM-SHA384:AES128-GCM-SHA256"

# 一個回應最多讀多少位元組（LK-155）：超過就中止，不整個讀進記憶體。
# 目前最大的正常下載是財政部稅籍登記 zip（約 66MB），留兩倍餘裕；官網的報告檔另有更小的上限（orgsite.MAX_PDF_BYTES）。
DEFAULT_MAX_BYTES = 128 * 1024 * 1024

Resolver = Callable[..., list]
_DEFAULT = object()  # request() 沒給 max_bytes：用 client 的預設上限


def legacy_tls_context() -> ssl.SSLContext:
    # 憑證庫跟 httpx 預設一樣用 certifi（系統憑證庫在 Windows 上驗不過觀測站的憑證鏈）
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.set_ciphers(f"DEFAULT:{LEGACY_TLS_CIPHERS}")
    ctx.options |= ssl.OP_LEGACY_SERVER_CONNECT
    return ctx


def intermediates_context(pem: str, cafile: str | None = None) -> ssl.SSLContext:
    """補上伺服器漏送的中繼憑證（LK-349）。信任的起點仍只有 certifi 的根憑證：
    Python 3.13 起預設「接到清單裡任何一張就算數」，會把補的中繼憑證也當成起點，所以關掉。"""
    ctx = ssl.create_default_context(cafile=cafile or certifi.where())
    ctx.load_verify_locations(cadata=pem)
    ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    return ctx


# ── 只連公開網路（LK-155）──────────────────────────────────────────────
# 先查 DNS 檢查、連線時又查一次 DNS，兩次之間可以被換成內網位址（DNS rebinding）。
# 這裡改成在建立 TCP 連線的那一層：查一次 DNS → 每個位址都得是公開網路 → 直接連到查到的那個 IP。
# TLS 的 SNI 與憑證檢查、HTTP 的 Host 仍用原本的主機名（httpcore 照 origin 的主機名做），
# 轉址的每一站都是新的連線，會再走一次這裡。


class BlockedAddress(httpcore.ConnectError):
    """主機解析到內網、保留位址，不連。httpx 會把它包成 httpx.ConnectError（__cause__ 是這個）。"""


class ResponseTooLarge(httpx.HTTPError):
    """回應超過上限，已中止下載。"""


def is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """公開網路位址才算：私有、保留、loopback、link-local（含雲端 metadata 169.254.169.254）、
    CGNAT、多播、Docker 預設網段（172.16/12、192.168/16、10/8）都不算。"""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                                 or ip.is_reserved or ip.is_unspecified)


def resolve_public(host: str, port: int, resolver: Resolver = socket.getaddrinfo) -> list[str]:
    """查一次 DNS，回傳可以連的 IP（照解析順序、去重）。任何一個位址不是公開網路就整個拒絕。"""
    try:
        infos = resolver(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise httpcore.ConnectError(f"找不到主機 {host}（{exc}）") from exc
    ips: list[str] = []
    for info in infos:
        ip = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
        if not is_public_ip(ip):
            raise BlockedAddress(f"{host} 解析到內部網路位址，不連")
        if str(ip) not in ips:
            ips.append(str(ip))
    if not ips:
        raise httpcore.ConnectError(f"找不到主機 {host}")
    return ips


class PublicOnlyBackend(httpcore.NetworkBackend):
    """建立 TCP 連線前自己查 DNS、檢查，再連到檢查過的 IP。"""

    def __init__(self, resolver: Resolver | None = None):
        self._inner = httpcore.SyncBackend()
        self._resolver = resolver or socket.getaddrinfo

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        last: Exception | None = None
        for ip in resolve_public(host, port, self._resolver):
            try:
                return self._inner.connect_tcp(ip, port, timeout=timeout, local_address=local_address,
                                               socket_options=socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last = exc  # 同一主機的下一個位址
        raise last  # type: ignore[misc]

    def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise BlockedAddress("不連本機 unix socket")

    def sleep(self, seconds: float) -> None:
        self._inner.sleep(seconds)


def public_transport(verify: ssl.SSLContext | bool = True, resolver: Resolver | None = None) -> httpx.HTTPTransport:
    """httpx 的預設 transport，只是把連線層換成 PublicOnlyBackend。
    給了 transport，httpx 就不會再照環境變數走 HTTP_PROXY（走代理就繞過這道檢查）。"""
    transport = httpx.HTTPTransport(verify=verify)
    transport._pool._network_backend = PublicOnlyBackend(resolver)
    return transport


def read_limited(resp: httpx.Response, max_bytes: int | None) -> bytes:
    """串流讀完回應；先看 Content-Length，再邊讀邊累計，超過 max_bytes 就中止。讀完可照常用 resp.content。"""
    if max_bytes is not None:
        declared = resp.headers.get("content-length", "").strip()
        if declared.isdigit() and int(declared) > max_bytes:
            raise ResponseTooLarge(f"{resp.url} 檔案 {int(declared)} 位元組，超過上限 {max_bytes}")
    chunks: list[bytes] = []
    total = 0
    for chunk in resp.iter_bytes():
        total += len(chunk)
        if max_bytes is not None and total > max_bytes:
            raise ResponseTooLarge(f"{resp.url} 下載超過上限 {max_bytes} 位元組，已中止")
        chunks.append(chunk)
    resp._content = b"".join(chunks)  # 跟 httpx Response.read() 做的一樣
    return resp._content


class PoliteClient:
    """每個請求之間至少間隔 min_interval 秒；網路錯誤或 5xx 最多重試 retries 次。

    public_only：只連公開網路（預設開，LK-155）；max_bytes：每個回應最多讀多少（單次可用 max_bytes= 覆寫）；
    verify_tls=False：憑證有問題也讀，只給「這個網站現在是誰的」這種不採用內容的判斷用（LK-317）。"""

    def __init__(self, min_interval: float = 1.0, retries: int = 2, timeout: float = 30.0,
                 public_only: bool = True, max_bytes: int | None = DEFAULT_MAX_BYTES,
                 resolver: Resolver | None = None, verify_tls: bool = True):
        self.min_interval = min_interval
        self.retries = retries
        self.max_bytes = max_bytes
        self._last = 0.0
        self._timeout = timeout
        self._public_only = public_only
        self._resolver = resolver
        self._client = self._new_client(verify_tls)
        self._legacy_client: httpx.Client | None = None

    def _new_client(self, verify: ssl.SSLContext | bool) -> httpx.Client:
        transport = public_transport(verify, self._resolver) if self._public_only else None
        # 補中繼憑證的主機（LK-349）：用 httpx 的 mounts 綁主機名，每次轉址都重新挑，
        # 從這台轉去別台、或別台轉來這台都不會用錯。本來就不驗憑證的（verify_tls=False）不用補
        mounts = {} if verify is False else {
            f"https://{host}": self._intermediates_transport(pem) for host, pem in EXTRA_INTERMEDIATES.items()}
        if transport is None:
            return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=self._timeout, follow_redirects=True,
                                verify=verify, mounts=mounts)
        return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=self._timeout, follow_redirects=True,
                            transport=transport, mounts=mounts)

    def _intermediates_transport(self, pem: str) -> httpx.HTTPTransport:
        ctx = intermediates_context(pem)
        return public_transport(ctx, self._resolver) if self._public_only else httpx.HTTPTransport(verify=ctx)

    def _client_for(self, url: str) -> httpx.Client:
        if httpx.URL(url).host not in LEGACY_TLS_HOSTS:
            return self._client
        if self._legacy_client is None:
            self._legacy_client = self._new_client(legacy_tls_context())
        return self._legacy_client

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def request(self, method: str, url: str, max_bytes=_DEFAULT, **kwargs) -> httpx.Response:
        limit = self.max_bytes if max_bytes is _DEFAULT else max_bytes
        attempt = 0
        while True:
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                with self._client_for(url).stream(method, url, **kwargs) as resp:
                    read_limited(resp, limit)
                if resp.status_code < 500:
                    resp.raise_for_status()
                    return resp
                error: Exception = httpx.HTTPStatusError(
                    f"server error {resp.status_code}", request=resp.request, response=resp
                )
            except httpx.TransportError as exc:
                if isinstance(exc.__cause__, BlockedAddress):
                    raise  # 內網位址重試也一樣，不重試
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
