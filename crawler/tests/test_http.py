"""LK-128：觀測站舊站只接受 RSA 金鑰交換，只對它放寬加密方式。
LK-155：只連公開網路（查一次 DNS、檢查、連到檢查過的 IP；轉址每站重做）、回應大小上限（串流中止）。"""
import socket
import ssl
import unittest
from unittest import mock

import httpcore
import httpx

from npofile_crawler import orgsite
from npofile_crawler.corporate_gifts import MOPS_URL
from npofile_crawler.http import (
    LEGACY_TLS_HOSTS, BlockedAddress, PoliteClient, PublicOnlyBackend, ResponseTooLarge, is_public_ip,
    legacy_tls_context,
)


def cipher_names(ctx: ssl.SSLContext) -> set[str]:
    return {c["name"] for c in ctx.get_ciphers()}


class LegacyTlsTests(unittest.TestCase):
    def test_mops_host_is_on_legacy_list(self):
        self.assertIn(httpx.URL(MOPS_URL).host, LEGACY_TLS_HOSTS)

    def test_legacy_context_adds_rsa_gcm_and_still_verifies(self):
        ctx = legacy_tls_context()
        self.assertIn("AES256-GCM-SHA384", cipher_names(ctx))
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    def test_default_context_lacks_rsa_gcm(self):
        # 前提：Python 預設沒有這個加密方式，所以才需要另開（預設改了這條會提醒我們重看）
        self.assertNotIn("AES256-GCM-SHA384", cipher_names(ssl.create_default_context()))

    def test_only_legacy_host_uses_legacy_client(self):
        with PoliteClient(min_interval=0) as client:
            self.assertIs(client._client_for("https://example.org/a"), client._client)
            self.assertIs(client._client_for("https://mops.twse.com.tw/x"), client._client)
            self.assertIsNone(client._legacy_client)
            legacy = client._client_for(MOPS_URL)
            self.assertIsNot(legacy, client._client)
            self.assertIs(client._client_for(MOPS_URL), legacy)

    def test_requests_route_by_host(self):
        seen = []

        def handler(request):
            seen.append(request.url.host)
            return httpx.Response(200, text="ok")

        with PoliteClient(min_interval=0) as client:
            client._client = httpx.Client(transport=httpx.MockTransport(handler))
            client._legacy_client = httpx.Client(transport=httpx.MockTransport(
                lambda r: (seen.append("legacy:" + r.url.host), httpx.Response(200, text="ok"))[1]))
            client.get("https://example.org/")
            client.post(MOPS_URL, data={"a": "1"})
        self.assertEqual(seen, ["example.org", "legacy:mopsov.twse.com.tw"])


PUBLIC_IP = "93.184.215.14"
MB = 1024 * 1024


def addr(ip: str, port: int = 80) -> list:
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    return [(family, socket.SOCK_STREAM, 6, "", (ip, port))]


class FakeStream(httpcore.NetworkStream):
    """假的 TCP 連線：送出固定的 HTTP 回應，不連網。"""

    def __init__(self, raw: bytes):
        self._raw = raw

    def read(self, max_bytes, timeout=None):
        out, self._raw = self._raw[:max_bytes], self._raw[max_bytes:]
        return out

    def write(self, buffer, timeout=None):
        pass

    def close(self):
        pass

    def get_extra_info(self, info):
        return None


class FakeInner:
    """記下真正要連的 IP；回應照主機（依 IP 反查）給。"""

    def __init__(self, responses: dict[str, bytes]):
        self.responses = responses
        self.connected: list[str] = []

    def connect_tcp(self, host, port, **kw):
        self.connected.append(host)
        return FakeStream(self.responses[host])

    def sleep(self, seconds):
        pass


class SequenceResolver:
    """每問一次 DNS 照順序給下一個答案（模擬 DNS rebinding：第一次公網、第二次內網）。"""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked: list[str] = []

    def __call__(self, host, port, *a, **kw):
        self.asked.append(host)
        return addr(self.answers.pop(0), port)


class PublicOnlyTests(unittest.TestCase):
    def test_is_public_ip(self):
        import ipaddress
        for ip in ("127.0.0.1", "10.0.0.5", "172.17.0.2", "172.20.0.3", "192.168.1.1", "169.254.169.254",
                   "100.64.0.1", "0.0.0.0", "224.0.0.1", "240.0.0.1", "::1", "fe80::1", "fd00::1",
                   "::ffff:127.0.0.1", "::ffff:10.0.0.1", "198.18.0.1"):
            with self.subTest(ip=ip):
                self.assertFalse(is_public_ip(ipaddress.ip_address(ip)))
        for ip in (PUBLIC_IP, "140.112.8.116", "2606:4700::1111"):
            self.assertTrue(is_public_ip(ipaddress.ip_address(ip)))

    def test_rebinding_second_lookup_internal_is_refused(self):
        """第一次查到公網、第二次查到 127.0.0.1：第二次連線被拒，而且根本沒連出去。"""
        resolver = SequenceResolver(PUBLIC_IP, "127.0.0.1")
        backend = PublicOnlyBackend(resolver)
        backend._inner = inner = FakeInner({PUBLIC_IP: b""})
        backend.connect_tcp("rebind.example", 80)
        with self.assertRaises(BlockedAddress):
            backend.connect_tcp("rebind.example", 80)
        self.assertEqual(inner.connected, [PUBLIC_IP])  # 連的是查到的 IP，不是主機名（不會再查一次 DNS）

    def test_any_internal_address_in_answer_refuses(self):
        backend = PublicOnlyBackend(lambda host, port, **kw: addr(PUBLIC_IP) + addr("10.0.0.1"))
        backend._inner = inner = FakeInner({})
        with self.assertRaises(BlockedAddress):
            backend.connect_tcp("mixed.example", 80)
        self.assertEqual(inner.connected, [])

    def client(self, resolver, responses):
        client = PoliteClient(min_interval=0, resolver=resolver)
        inner = FakeInner(responses)
        client._client._transport._pool._network_backend._inner = inner
        return client, inner

    def test_client_refuses_internal_without_retry(self):
        resolver = SequenceResolver("127.0.0.1", "127.0.0.1", "127.0.0.1")
        client, inner = self.client(resolver, {})
        with client, self.assertRaises(httpx.ConnectError) as ctx:
            client.get("http://rebind.example/")
        self.assertIsInstance(ctx.exception.__cause__, BlockedAddress)
        self.assertEqual((resolver.asked, inner.connected), (["rebind.example"], []))  # 不重試

    def test_redirect_to_internal_refused(self):
        hosts = {"public.example": PUBLIC_IP, "internal.example": "10.0.0.5"}
        client, inner = self.client(lambda host, port, **kw: addr(hosts[host], port), {
            PUBLIC_IP: b"HTTP/1.1 302 Found\r\nLocation: http://internal.example/admin\r\nContent-Length: 0\r\n\r\n",
        })
        with client, self.assertRaises(httpx.ConnectError) as ctx:
            client.get("http://public.example/report.pdf")
        self.assertIsInstance(ctx.exception.__cause__, BlockedAddress)
        self.assertEqual(inner.connected, [PUBLIC_IP])

    def test_public_site_with_redirect_still_works(self):
        """正常網站（短網址轉址，LK-89）照常：每一站都連到查到的公網 IP，Host 仍是原本的主機名。"""
        hosts = {"short.example": PUBLIC_IP, "www.example": "140.112.8.116"}
        client, inner = self.client(lambda host, port, **kw: addr(hosts[host], port), {
            PUBLIC_IP: b"HTTP/1.1 301 Moved\r\nLocation: http://www.example/a.pdf\r\nContent-Length: 0\r\n\r\n",
            "140.112.8.116": b"HTTP/1.1 200 OK\r\nContent-Type: application/pdf\r\nContent-Length: 8\r\n\r\n%PDF-1.4",
        })
        with client:
            resp = client.get("http://short.example/x")
        self.assertEqual((str(resp.url), resp.content), ("http://www.example/a.pdf", b"%PDF-1.4"))
        self.assertEqual(resp.request.headers["host"], "www.example")
        self.assertEqual(inner.connected, [PUBLIC_IP, "140.112.8.116"])

    def test_public_only_can_be_turned_off(self):
        with PoliteClient(min_interval=0, public_only=False) as client:
            self.assertNotIsInstance(client._client._transport._pool._network_backend, PublicOnlyBackend)

    def test_https_keeps_sni_hostname(self):
        """TLS 用原本的主機名（SNI、憑證檢查），連線用 IP：httpcore 照 origin 的主機名做 start_tls。"""
        seen = {}

        class TlsStream(FakeStream):
            def start_tls(self, ssl_context, server_hostname=None, timeout=None):
                seen["sni"] = server_hostname
                raise httpcore.ConnectError("stop here")

        backend = PublicOnlyBackend(lambda host, port, **kw: addr(PUBLIC_IP, port))
        backend._inner = mock.Mock(connect_tcp=lambda host, port, **kw: (seen.setdefault("ip", host), TlsStream(b""))[1])
        pool = httpcore.ConnectionPool(network_backend=backend)
        with self.assertRaises(httpcore.ConnectError):
            pool.request("GET", "https://www.example.org/")
        self.assertEqual(seen, {"ip": PUBLIC_IP, "sni": "www.example.org"})


class SizeLimitTests(unittest.TestCase):
    def client(self, handler, **kw):
        client = PoliteClient(min_interval=0, **kw)
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        return client

    def test_declared_length_over_limit_aborts_before_reading(self):
        sent = []

        def body():
            sent.append(1)
            yield b"x"

        client = self.client(lambda r: httpx.Response(200, headers={"Content-Length": str(50 * MB)}, content=body()))
        with client, self.assertRaises(ResponseTooLarge):
            client.get("https://npo.example/big.pdf", max_bytes=20 * MB)
        self.assertEqual(sent, [])

    def test_endless_stream_aborts_past_limit(self):
        sent = []

        def endless():
            while True:
                sent.append(MB)
                yield b"\0" * MB

        client = self.client(lambda r: httpx.Response(200, content=endless()))
        with client, self.assertRaises(ResponseTooLarge):
            client.get("https://npo.example/endless.pdf", max_bytes=20 * MB)
        self.assertLessEqual(sum(sent), 21 * MB)  # 剛超過上限就停，不會一路讀下去

    def test_default_limit_applies_without_argument(self):
        client = self.client(lambda r: httpx.Response(200, content=b"x" * 11), max_bytes=10)
        with client, self.assertRaises(ResponseTooLarge):
            client.get("https://npo.example/")

    def test_under_limit_reads_normally(self):
        client = self.client(lambda r: httpx.Response(200, headers={"Content-Type": "text/html"}, text="<p>好</p>"))
        with client:
            resp = client.get("https://npo.example/", max_bytes=1000)
        self.assertEqual(resp.text, "<p>好</p>")

    def test_orgsite_download_pdf_gives_up_on_big_file(self):
        client = self.client(lambda r: httpx.Response(200, headers={"Content-Length": str(50 * MB)}, content=b"%PDF"))
        with client:
            self.assertIsNone(orgsite.download_pdf(client, "https://npo.example/big.pdf"))


if __name__ == "__main__":
    unittest.main()
