"""用 Google 帳號登入（LK-163）：驗 ID token、依 Google 帳號找／綁／建捐款人帳號。

前台用 Google Identity Services 按鈕拿到 Google 簽發的 ID token（JWT），送到 POST /api/auth/google。
這裡驗簽章（Google 公鑰）、aud＝本站用戶端 ID、iss＝Google、未過期、email_verified，
都過了才找帳號：先找同一個 Google 帳號（sub）→ 再找同 Email 的舊帳號綁上去 → 都沒有才新建。

管理員（is_staff）帳號一律不能從這裡登入：Django 後台跟前台共用 session，
用 Google 登入管理員帳號等於繞過後台密碼與鎖定（LK-150）。
"""

from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from .models import GoogleAccount

User = get_user_model()

GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
CLOCK_SKEW_SECONDS = 10


class GoogleLoginError(Exception):
    """登入失敗；code 給前台分辨，message 直接顯示給捐款人。"""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    name: str


def verify_credential(credential: str) -> GoogleIdentity:
    """驗 Google ID token，回傳 sub／Email／名字；任何一項不對都丟 GoogleLoginError。"""
    if not credential or not isinstance(credential, str) or len(credential) > 4096:
        raise GoogleLoginError("invalid_token", "Google 登入資料不正確，請再試一次")
    try:
        claims = id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            audience=settings.GOOGLE_CLIENT_ID,
            clock_skew_in_seconds=CLOCK_SKEW_SECONDS,
        )
    except Exception:  # 簽章、過期、aud、格式錯，或 Google 公鑰抓不到：都當作登入失敗，不把細節回給前台
        raise GoogleLoginError("invalid_token", "Google 登入資料不正確或已過期，請再試一次")
    # verify_oauth2_token 已檢查 iss；這裡再明確檢查一次，避免套件行為改變時悄悄放行
    if claims.get("iss") not in GOOGLE_ISSUERS or claims.get("aud") != settings.GOOGLE_CLIENT_ID:
        raise GoogleLoginError("invalid_token", "Google 登入資料不正確，請再試一次")
    sub = str(claims.get("sub") or "")
    email = str(claims.get("email") or "").strip().lower()
    if not sub or not email:
        raise GoogleLoginError("invalid_token", "Google 登入資料不完整，請再試一次")
    if claims.get("email_verified") is not True:
        raise GoogleLoginError("email_unverified", "這個 Google 帳號的 Email 還沒驗證，請改用其他帳號")
    return GoogleIdentity(sub=sub, email=email, name=str(claims.get("name") or "").strip())


def _check_usable(user) -> None:
    if user.is_staff or user.is_superuser:
        raise GoogleLoginError("staff_account", "管理員帳號請從後台登入", status=403)
    if not user.is_active:
        raise GoogleLoginError("inactive", "這個帳號已停用", status=403)


def _find_or_create(identity: GoogleIdentity):
    link = GoogleAccount.objects.select_related("user").filter(sub=identity.sub).first()
    if link is not None:
        _check_usable(link.user)
        if link.email != identity.email:
            link.email = identity.email
            link.save(update_fields=["email"])
        return link.user

    # 舊的 Email＋密碼帳號（LK-04 的 username 就是小寫 Email）：Email 已由 Google 驗證，直接綁上去、留言紀錄保留
    user = (
        User.objects.filter(username=identity.email).first()
        or User.objects.filter(email__iexact=identity.email).order_by("pk").first()
    )
    if user is not None:
        _check_usable(user)
        if GoogleAccount.objects.filter(user=user).exists():
            # 這個帳號已綁了另一個 Google 帳號（對方換過 Email）：不搶，請對方用原本的 Google 帳號
            raise GoogleLoginError("email_taken", "這個 Email 已經綁定另一個 Google 帳號", status=409)
        with transaction.atomic():
            GoogleAccount.objects.create(user=user, sub=identity.sub, email=identity.email)
        return user

    with transaction.atomic():
        user = User(username=identity.email, email=identity.email)
        user.set_unusable_password()
        user.save()
        GoogleAccount.objects.create(user=user, sub=identity.sub, email=identity.email)
    return user


def login_user_for(identity: GoogleIdentity):
    """找到（或建立）這個 Google 帳號對應的捐款人帳號。同時送出兩次也只會有一個帳號。"""
    try:
        return _find_or_create(identity)
    except IntegrityError:
        # 雙擊或兩個分頁同時登入：另一個請求剛建好，重查一次就拿得到
        link = GoogleAccount.objects.select_related("user").filter(sub=identity.sub).first()
        if link is None:
            raise GoogleLoginError("conflict", "登入時發生衝突，請再試一次", status=409)
        _check_usable(link.user)
        return link.user
