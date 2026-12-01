"""LK-128：觀測站舊站只接受 RSA 金鑰交換，只對它放寬加密方式。"""
import ssl
import unittest

from npofile_crawler.http import LEGACY_TLS_HOSTS, PoliteClient, legacy_tls_context
from npofile_crawler.corporate_gifts import MOPS_URL

import httpx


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


if __name__ == "__main__":
    unittest.main()
