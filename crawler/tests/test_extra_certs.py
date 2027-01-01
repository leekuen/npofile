"""LK-349 只替 ap.ece.moe.edu.tw 補它漏送的中繼憑證：這台連得上、別台用不到、憑證不對照樣失敗、沒有多信任根憑證。

連線測試在本機開一個 TLS 伺服器，用當場產生的假憑證（根 → 中繼 → 主機），不連網。
"""

import socket
import ssl
import tempfile
import threading
import unittest
import warnings
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import certifi
import httpcore
import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from npofile_crawler import extra_certs, http
from npofile_crawler.http import PoliteClient, intermediates_context

HOST = "ap.ece.moe.edu.tw"
NOW = datetime.now(timezone.utc)


def issue(name, issuer=None, ca=False, days=30):
    """發一張憑證；issuer＝（憑證, 金鑰），不給就是自簽。"""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    parent, parent_key = issuer or (None, key)
    builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(parent.subject if parent else subject)
               .public_key(key.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(NOW - timedelta(days=60)).not_valid_after(NOW + timedelta(days=days))
               .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(parent_key.public_key()), critical=False))
    if ca:
        builder = builder.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
    else:
        builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
    return builder.sign(parent_key, hashes.SHA256()), key


def pem(cert):
    return cert.public_bytes(serialization.Encoding.PEM).decode()


class ShippedCertTests(unittest.TestCase):
    def setUp(self):
        self.certs = {c.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value: c
                      for c in x509.load_pem_x509_certificates(extra_certs.EXTRA_INTERMEDIATES[HOST].encode())}

    def test_only_this_host(self):
        self.assertEqual(list(extra_certs.EXTRA_INTERMEDIATES), [HOST])

    def test_fingerprints(self):
        self.assertEqual({n: c.fingerprint(hashes.SHA256()).hex() for n, c in self.certs.items()}, extra_certs.FINGERPRINTS)

    def test_signed_by_builtin_root(self):
        """SSL 中繼由 G3 簽、G3 由 certifi 本來就有的根憑證簽；兩張都不是自簽的根憑證。"""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            roots = x509.load_pem_x509_certificates(Path(certifi.where()).read_bytes())
        root = next(c for c in roots if c.fingerprint(hashes.SHA256()).hex()
                    == "3f63bb2814be174ec8b6439cf08d6d56f0b7c405883a5648a334424d6b3ec558")
        g3, ssl_ca = self.certs["TWCA CYBER Root CA G3"], self.certs["TWCA SSL Certification Authority"]
        g3.verify_directly_issued_by(root)
        ssl_ca.verify_directly_issued_by(g3)
        for c in (g3, ssl_ca):
            self.assertNotEqual(c.subject, c.issuer)


class ToLocal(httpcore.NetworkBackend):
    """不管連哪台都接到本機的測試伺服器（TLS 照原本的主機名檢查）。"""

    def __init__(self, port):
        self.port = port

    def connect_tcp(self, host, port=None, **kwargs):
        return httpcore.SyncBackend().connect_tcp("127.0.0.1", self.port, **kwargs)


class HandshakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root, cls.mid, cls.other_root = issue("測試根", ca=True), None, issue("別的根", ca=True)
        cls.mid = issue("測試中繼", cls.root, ca=True)
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.dir = Path(tmp.name)
        (cls.dir / "roots.pem").write_text(pem(cls.root[0]))
        (cls.dir / "other.pem").write_text(pem(cls.other_root[0]))

    @contextmanager
    def server(self, leaf, reply=b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok"):
        """只送主機自己那張憑證、不送中繼（跟教保資訊網一樣）。"""
        cert, key = leaf
        path = self.dir / f"{id(leaf)}.pem"
        path.write_text(pem(cert) + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                      serialization.NoEncryption()).decode())
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(path)
        sock = socket.create_server(("127.0.0.1", 0))

        def serve():
            while True:
                try:
                    conn, _ = sock.accept()
                except OSError:
                    return
                try:
                    with ctx.wrap_socket(conn, server_side=True) as tls:
                        tls.recv(65536)
                        tls.sendall(reply)
                except OSError:
                    pass

        threading.Thread(target=serve, daemon=True).start()
        try:
            yield sock.getsockname()[1]
        finally:
            sock.close()

    def get(self, url, port, roots="roots.pem", **kwargs):
        """真的 PoliteClient：只把內建根憑證清單與補的中繼換成測試用的，連線導到本機。"""
        roots = str(self.dir / roots)
        with mock.patch.object(http.certifi, "where", return_value=roots), \
             mock.patch.dict(http.EXTRA_INTERMEDIATES, {HOST: pem(self.mid[0])}), \
             mock.patch.object(http, "PublicOnlyBackend", lambda resolver=None: ToLocal(port)), \
             PoliteClient(min_interval=0, retries=0, **kwargs) as client:
            # httpx 的預設連線直接用 certifi，不經過這支程式：換成同一份測試根憑證
            client._client._transport = http.public_transport(ssl.create_default_context(cafile=roots))
            return client.get(url).text

    def assertCertError(self, *args, **kwargs):
        with self.assertRaises(httpx.ConnectError) as caught:
            self.get(*args, **kwargs)
        self.assertIn("CERTIFICATE_VERIFY_FAILED", str(caught.exception))

    def test_this_host_connects(self):
        with self.server(issue(HOST, self.mid)) as port:
            self.assertEqual(self.get(f"https://{HOST}/x", port), "ok")

    def test_other_hosts_do_not_get_it(self):
        """別台漏送同一張中繼憑證：照舊連不上；名稱相近的也不算。"""
        for host in ("example.org", "www.ece.moe.edu.tw", "x." + HOST):
            with self.subTest(host), self.server(issue(host, self.mid)) as port:
                self.assertCertError(f"https://{host}/", port)

    def test_redirect_to_other_host_does_not_get_it(self):
        other = issue("example.org", self.mid)
        with self.server(other) as port2:
            reply = b"HTTP/1.1 302 Found\r\nLocation: https://example.org/\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            with self.server(issue(HOST, self.mid), reply) as port:
                real = ToLocal.connect_tcp

                def route(backend, host, **kw):
                    backend.port = port if host == HOST else port2
                    return real(backend, host, **kw)

                with mock.patch.object(ToLocal, "connect_tcp", route):
                    self.assertCertError(f"https://{HOST}/", port)

    def test_bad_certs_fail(self):
        fake_mid = issue("測試中繼", self.other_root, ca=True)
        cases = {
            "主機名不對": issue("example.org", self.mid), "過期": issue(HOST, self.mid, days=-1),
            "自簽": issue(HOST), "同名但別人簽的中繼": issue(HOST, fake_mid),
        }
        for label, leaf in cases.items():
            with self.subTest(label), self.server(leaf) as port:
                self.assertCertError(f"https://{HOST}/", port)

    def test_intermediate_is_not_a_trust_anchor(self):
        """內建清單裡沒有那張根憑證時，就算有補中繼也連不上。"""
        with self.server(issue(HOST, self.mid)) as port:
            self.assertCertError(f"https://{HOST}/", port, roots="other.pem")

    def test_checks_stay_on(self):
        ctx = intermediates_context(extra_certs.EXTRA_INTERMEDIATES[HOST])
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertFalse(ctx.verify_flags & ssl.VERIFY_X509_PARTIAL_CHAIN)


if __name__ == "__main__":
    unittest.main()
