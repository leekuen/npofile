"""測試用的 Google ID token（LK-163）：用自己產生的 RSA 金鑰簽，並把「抓 Google 公鑰」換成這把的公鑰。

驗證走的是正式程式碼（google.oauth2.id_token.verify_oauth2_token），只有公鑰來源被換掉，不連網。
"""

import time
from contextlib import contextmanager
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from google.auth import crypt, jwt

CLIENT_ID = "test-client.apps.googleusercontent.com"
KID = "test-kid"


def _pem_pair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()
    return private, public


_PRIVATE, _PUBLIC = _pem_pair()
_OTHER_PRIVATE, _ = _pem_pair()  # 不是「Google」的金鑰：拿來簽假 token


def make_token(sub="google-sub-1", email="donor@example.com", *, forged=False, **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": sub,
        "email": email,
        "email_verified": True,
        "name": "王小明",
        "picture": "https://example.com/a.png",
        "iat": now,
        "exp": now + 3600,
    }
    claims.update(overrides)
    signer = crypt.RSASigner.from_string(_OTHER_PRIVATE if forged else _PRIVATE, key_id=KID)
    return jwt.encode(signer, claims).decode()


@contextmanager
def google_keys():
    with mock.patch("google.oauth2.id_token._fetch_certs", return_value={KID: _PUBLIC}):
        yield
