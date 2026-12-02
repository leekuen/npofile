from django.conf import settings
from django.contrib.auth import login, logout
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.exceptions import NotAuthenticated, NotFound, PermissionDenied, Throttled
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from npofile import ratelimit
from npofile.ratelimit import AuthThrottle, ClaimSendThrottle, CommentCreateThrottle, PublicApiThrottle, ReportCreateThrottle

from orgs.models import Organization

from . import turnstile, watch
from .google_login import GoogleLoginError, login_user_for, verify_credential
from .models import Comment, DonorProfile, Follow, FollowSetting
from .notify import notify_donation_submission, notify_new_report
from .serializers import (
    CommentSerializer,
    DISPLAY_NAME_MAX,
    DataReportSerializer,
    DisplayNameSerializer,
    DonationSubmissionSerializer,
    OrgSubmissionSerializer,
    me_payload,
)


def _enforce_csrf(request):
    """登入時還沒登入，DRF 不會自動檢查 CSRF；免登入的 POST 手動檢查，防止被別的網站代為送出。"""
    SessionAuthentication().enforce_csrf(request)


def _throttle(throttle_class, request, detail):
    if (hit := ratelimit.check(throttle_class, request)) is not None:
        raise Throttled(wait=hit.wait(), detail=detail)


def _error(code: str, message: str, http_status: int, fields=None) -> Response:
    return Response({"error": {"code": code, "message": message, "fields": fields or {}}}, status=http_status)


def _human_check_failed(request) -> Response | None:
    """免登入表單的真人驗證（LK-152）：欄位都檢查過、真的要存之前才驗（token 只能用一次，欄位填錯不浪費）。
    沒設金鑰時一律通過。沒通過回 400、Cloudflare 連不上回 503；通過回 None。"""
    try:
        if turnstile.verify(request):
            return None
    except turnstile.Unavailable:
        return _error("turnstile_unavailable", "驗證服務暫時連不上，請稍後再試", status.HTTP_503_SERVICE_UNAVAILABLE)
    return _error("turnstile", "請再按一次驗證", status.HTTP_400_BAD_REQUEST)


@api_view(["GET"])
@ensure_csrf_cookie
def csrf(request):
    return Response({})


@api_view(["GET"])
def me(request):
    return Response({"user": me_payload(request.user, request) if request.user.is_authenticated else None})


@api_view(["POST"])
def gone(request):
    """LK-163：前台不再開放 Email＋密碼註冊與登入（管理員後台 /admin/ 的密碼登入不受影響）。"""
    return _error("gone", "請改用 Google 帳號登入", status.HTTP_410_GONE)


@api_view(["POST"])
@throttle_classes([AuthThrottle])
def google_auth(request):
    """用 Google 帳號登入（LK-163）：收 Google ID token，驗過後找／綁／建帳號並登入（Django session）。"""
    _enforce_csrf(request)
    if not settings.GOOGLE_CLIENT_ID:
        return _error("google_disabled", "登入功能暫停中", status.HTTP_503_SERVICE_UNAVAILABLE)
    try:
        identity = verify_credential(request.data.get("credential"))
        user = login_user_for(identity)
    except GoogleLoginError as exc:
        return _error(exc.code, exc.message, exc.status)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    if not hasattr(user, "donor_profile") and identity.name:
        request.session["google_name"] = identity.name[:DISPLAY_NAME_MAX]
    return Response({"user": me_payload(user, request)})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([AuthThrottle])
def profile(request):
    """設定／修改自己的顯示名稱（1～30 字，會公開在留言上）。"""
    if request.user.is_staff:
        raise PermissionDenied("管理員不用設定顯示名稱")
    ser = DisplayNameSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    name = ser.validated_data["display_name"]
    DonorProfile.objects.update_or_create(user=request.user, defaults={"display_name": name})
    request.session.pop("google_name", None)
    request.user.refresh_from_db()
    return Response({"user": me_payload(request.user, request)})


@api_view(["POST"])
def logout_view(request):
    logout(request)
    return Response({"user": None})


def _visible_comments(request, org):
    cond = Q(status=Comment.Status.APPROVED)
    if request.user.is_authenticated:
        cond |= Q(author=request.user)
    return org.comments.filter(cond).select_related("author__donor_profile")


@api_view(["GET", "POST"])
@throttle_classes([PublicApiThrottle])
def org_comments(request, ubn):
    org = get_object_or_404(Organization, ubn=ubn)
    if request.method == "GET":
        ser = CommentSerializer(_visible_comments(request, org), many=True, context={"request": request})
        return Response({"results": ser.data})

    if not request.user.is_authenticated:
        raise NotAuthenticated("登入後才能留言")
    if not request.user.is_staff:
        # LK-163：只收 Google 登入的帳號（舊 Email＋密碼帳號要先用同 Email 的 Google 帳號登入綁定）
        if not hasattr(request.user, "google_account"):
            raise PermissionDenied("請用 Google 帳號登入後再留言")
        if not hasattr(request.user, "donor_profile"):
            raise PermissionDenied("請先設定顯示名稱")
    _throttle(CommentCreateThrottle, request, "留言太頻繁，請稍後再試（每分鐘最多 3 則）")
    ser = CommentSerializer(data=request.data, context={"request": request})
    ser.is_valid(raise_exception=True)
    comment = ser.save(organization=org, author=request.user)
    return Response(CommentSerializer(comment, context={"request": request}).data, status=status.HTTP_201_CREATED)


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def comment_delete(request, pk):
    comment = get_object_or_404(Comment, pk=pk)
    if comment.author_id != request.user.id and not request.user.is_staff:
        raise PermissionDenied("只能刪除自己的留言")
    comment.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@throttle_classes([PublicApiThrottle])
def data_report(request):
    """資料有誤回報（LK-61）：不用登入；website 欄是給機器人填的陷阱，有值就當作收到但不存。"""
    _enforce_csrf(request)
    _throttle(ReportCreateThrottle, request, "回報太頻繁，請稍後再試")
    ser = DataReportSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    if not ser.validated_data.get("website") and (failed := _human_check_failed(request)):
        return failed
    if not ser.validated_data.pop("website", ""):
        notify_new_report(ser.save())
    return Response({"ok": True}, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@throttle_classes([PublicApiThrottle])
def org_submission(request, ubn):
    """組織在工具包貼報告網址（LK-106）：不用登入，跟資料回報共用送出次數上限；先排隊，排程每分鐘讀一次。"""
    _enforce_csrf(request)
    org = Organization.objects.filter(ubn=ubn).first()
    if org is None:
        raise NotFound("找不到這個組織")
    _throttle(ReportCreateThrottle, request, "送出太頻繁，請稍後再試")
    ser = OrgSubmissionSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    if not ser.validated_data.get("website") and (failed := _human_check_failed(request)):
        return failed
    if not ser.validated_data.pop("website", ""):
        ser.save(organization=org)
    return Response({"ok": True}, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@throttle_classes([PublicApiThrottle])
def donation_submission(request):
    """捐款方或受贈方提供捐贈資料（LK-149）：不用登入，跟資料回報共用送出次數上限；存成待審核並寄信給管理員。"""
    _enforce_csrf(request)
    _throttle(ReportCreateThrottle, request, "送出太頻繁，請稍後再試")
    ser = DonationSubmissionSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    if not ser.validated_data.get("website") and (failed := _human_check_failed(request)):
        return failed
    if not ser.validated_data.pop("website", ""):
        notify_donation_submission(ser.save())
    return Response({"ok": True}, status=status.HTTP_201_CREATED)


# ── 關注組織（LK-187）：清單只有本人看得到；不回傳關注人數 ──────────────


def _follow_user(request):
    """能關注的人：登入、而且有收信的 Email（捐款人要用 Google 登入）。"""
    if not request.user.is_authenticated:
        raise NotAuthenticated("登入後才能關注")
    if not request.user.is_staff and not hasattr(request.user, "google_account"):
        raise PermissionDenied("請用 Google 帳號登入後再關注")
    if not watch.notify_email(request.user):
        raise PermissionDenied("這個帳號沒有 Email，收不到通知")
    return request.user


def _watch_payload(user) -> dict:
    follows = Follow.objects.filter(user=user).select_related("organization").order_by("-created_at")
    return {
        "frequency": watch.frequency_of(user),
        "email": watch.notify_email(user),
        "follows": [
            {
                "ubn": f.organization.ubn,
                "name": f.organization.name,
                "followed_at": f.created_at,
                "last_notified_at": f.last_notified_at,
            }
            for f in follows
        ],
    }


@api_view(["GET", "POST", "DELETE"])
@throttle_classes([PublicApiThrottle])
def org_follow(request, ubn):
    """GET：我有沒有關注（沒登入一律 false）；POST 關注、DELETE 取消，重複按也安全。"""
    org = get_object_or_404(Organization, ubn=ubn)
    if request.method == "GET":
        following = request.user.is_authenticated and Follow.objects.filter(user=request.user, organization=org).exists()
        return Response({"following": bool(following)})
    user = _follow_user(request)
    if request.method == "POST":
        Follow.objects.get_or_create(user=user, organization=org)
        return Response({"following": True})
    Follow.objects.filter(user=user, organization=org).delete()
    return Response({"following": False})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@throttle_classes([PublicApiThrottle])
def my_watch(request):
    """我的關注：只回登入者自己的清單（沒有任何參數可以查別人）。"""
    return Response(_watch_payload(request.user))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([PublicApiThrottle])
def watch_settings(request):
    frequency = request.data.get("frequency")
    if frequency not in FollowSetting.Frequency.values:
        return _error("invalid", "請選擇寄信頻率", status.HTTP_400_BAD_REQUEST, {"frequency": ["請選擇寄信頻率"]})
    FollowSetting.objects.update_or_create(user=request.user, defaults={"frequency": frequency})
    return Response(_watch_payload(request.user))


@api_view(["POST"])
@authentication_classes([])
@permission_classes([])
@throttle_classes([PublicApiThrottle])
def watch_unsubscribe(request):
    """信裡的一鍵取消（不用登入；信箱的「取消訂閱」按鈕也打這裡）。token 是唯一的憑證，查不到別人的資料。"""
    token = request.data.get("token") or request.query_params.get("token") or ""
    result = watch.apply_unsubscribe(token)
    if result is None:
        return _error("invalid_token", "這個取消連結無效，請登入後到「我的關注」調整", status.HTTP_400_BAD_REQUEST)
    return Response(result)


# ── 組織認領（LK-193）─────────────────────────────────────────────


def _claim_org(ubn):
    org = Organization.objects.filter(ubn=ubn).first()
    if org is None:
        raise NotFound("找不到這個組織")
    return org


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsAuthenticated])
@throttle_classes([PublicApiThrottle])
def org_claim(request, ubn):
    """我對這個組織的認領：GET 看狀態、POST 申請（或重寄驗證碼）、DELETE 撤回（姓名與信箱一起刪）。只回本人的。"""
    from . import claims
    from .models import OrgClaim
    from .serializers import OrgClaimSerializer

    org = _claim_org(ubn)
    mine = OrgClaim.objects.filter(user=request.user, organization=org)
    if request.method == "GET":
        return Response(claims.payload(mine.first(), org))
    if request.method == "DELETE":
        mine.delete()
        return Response(claims.payload(None, org))

    ser = OrgClaimSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    _throttle(ClaimSendThrottle, request, "申請太頻繁了，請一小時後再試")
    with transaction.atomic():
        claim = mine.select_for_update().first()
        if claim and claim.status == OrgClaim.Status.APPROVED:
            return Response(claims.payload(claim, org))
        if claim and claims.resend_wait_seconds(claim) and claim.email == ser.validated_data["email"]:
            return _error("too_soon", f"驗證碼剛寄出，請 {claims.resend_wait_seconds(claim)} 秒後再重寄",
                          status.HTTP_429_TOO_MANY_REQUESTS)
        claim = claim or OrgClaim(user=request.user, organization=org)
        claim.name = ser.validated_data["name"]
        claim.email = ser.validated_data["email"]
        claim.reason = ""
        claim.code_hash, claim.code_sent_at, claim.code_attempts = "", None, 0
        claim.decided_at, claim.decided_by = None, None
        by_code = claims.can_send_mail() and claims.email_matches_site(claim.email, org.website)
        claim.method = OrgClaim.Method.DOMAIN if by_code else OrgClaim.Method.MANUAL
        claim.status = OrgClaim.Status.PENDING_CODE if by_code else OrgClaim.Status.PENDING_REVIEW
        claim.save()
    if by_code and not claims.send_code(claim):
        # 寄不出去不讓申請失敗：改成等管理員確認
        claim.method, claim.status = OrgClaim.Method.MANUAL, OrgClaim.Status.PENDING_REVIEW
        claim.save(update_fields=["method", "status"])
    if claim.status == OrgClaim.Status.PENDING_REVIEW:
        claims.notify_admin(claim)
    return Response(claims.payload(claim, org), status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([AuthThrottle])
def org_claim_verify(request, ubn):
    """輸入驗證碼：對了立即核准；錯 5 次或過期要重寄。"""
    from . import claims
    from .models import OrgClaim

    org = _claim_org(ubn)
    with transaction.atomic():
        claim = OrgClaim.objects.select_for_update().filter(user=request.user, organization=org).first()
        if claim is None:
            return _error("no_claim", "還沒有申請", status.HTTP_404_NOT_FOUND)
        try:
            claims.check_code(claim, str(request.data.get("code", "")))
        except claims.CodeError as exc:
            # 在 atomic 裡用回傳（不是丟例外）結束：check_code 記下的錯誤次數會一起存進去
            return _error("bad_code", exc.message, status.HTTP_400_BAD_REQUEST, {"code": [exc.message]})
    return Response(claims.payload(claim, org))
