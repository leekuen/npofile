import hmac
from urllib.parse import unquote, urlencode

from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_POST
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import NotAuthenticated, NotFound, PermissionDenied, Throttled
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from npofile import ratelimit
from npofile.ratelimit import AuthThrottle, ClaimSendThrottle, CommentCreateThrottle, PublicApiThrottle, ReportCreateThrottle

from orgs.models import Organization

from . import turnstile
from .google_login import GoogleLoginError, login_user_for, verify_credential
from .models import Comment, DonorProfile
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


# LK-210：手機改用 GIS redirect 模式。按鈕出現時前端先把「登入完回哪一頁」存在這個 cookie（Google 送回來是跨站 POST，
# 帶不了查詢參數，所以用 cookie；https 下設 SameSite=None 才帶得過來）。
LOGIN_NEXT_COOKIE = "npofile_login_next"
GOOGLE_CSRF_FIELD = "g_csrf_token"


def _safe_next(value: str | None) -> str:
    """回跳網址只收站內路徑（/ 開頭、不是 // 或 /\、沒有控制字元），其他一律回首頁。"""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value) or len(value) > 512:
        return "/"
    if not url_has_allowed_host_and_scheme(value, allowed_hosts=set()):
        return "/"
    return value


def _redirect_login_error(next_url: str, code: str) -> HttpResponseRedirect:
    resp = HttpResponseRedirect("/login?" + urlencode({"next": next_url, "google_error": code}))
    resp.delete_cookie(LOGIN_NEXT_COOKIE, path="/")
    return resp


@csrf_exempt  # 只豁免這一個端點：Google 從 accounts.google.com 跨站 POST 回來，帶不了本站 csrftoken；改驗 g_csrf_token 雙重提交
@require_POST
def google_auth_redirect(request):
    """用 Google 帳號登入的 redirect 模式（LK-210，手機用）：收 Google 的 form_post（credential＋g_csrf_token），
    驗過 g_csrf_token（cookie 與表單相同）後沿用 LK-163 驗 token／找帳號的邏輯，建 session 後 302 回原頁。"""
    next_url = _safe_next(unquote(request.COOKIES.get(LOGIN_NEXT_COOKIE, "")))  # 前端用 encodeURIComponent 存
    if ratelimit.check(AuthThrottle, request) is not None:
        return _redirect_login_error(next_url, "throttled")
    if not settings.GOOGLE_CLIENT_ID:
        return _redirect_login_error(next_url, "google_disabled")
    cookie_token = request.COOKIES.get(GOOGLE_CSRF_FIELD, "")
    body_token = request.POST.get(GOOGLE_CSRF_FIELD, "")
    if not cookie_token or not body_token or not hmac.compare_digest(cookie_token, body_token):
        return _redirect_login_error(next_url, "csrf")
    try:
        identity = verify_credential(request.POST.get("credential"))
        user = login_user_for(identity)
    except GoogleLoginError as exc:
        return _redirect_login_error(next_url, exc.code)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    if not hasattr(user, "donor_profile") and identity.name:
        request.session["google_name"] = identity.name[:DISPLAY_NAME_MAX]
    resp = HttpResponseRedirect(next_url)
    resp.delete_cookie(LOGIN_NEXT_COOKIE, path="/")
    return resp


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


# ── 組織認領（LK-193）─────────────────────────────────────────────


def _claim_org(ubn):
    org = Organization.objects.filter(ubn=ubn).first()
    if org is None:
        raise NotFound("找不到這個組織")
    return org


def _claim_paused():
    return _error("claim_paused", "這個組織頁目前暫停認領", status.HTTP_409_CONFLICT)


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
    if claims.paused(org) and not mine.filter(status=OrgClaim.Status.APPROVED).exists():
        return _claim_paused()
    _throttle(ClaimSendThrottle, request, "申請太頻繁了，請一小時後再試")
    with transaction.atomic():
        claim = mine.select_for_update().first()
        if claim and claim.status == OrgClaim.Status.APPROVED:
            return Response(claims.payload(claim, org))
        if claim and claims.resend_wait_seconds(claim) and claim.email == ser.validated_data["email"]:
            return _error("too_soon", f"驗證碼剛寄出，請 {claims.resend_wait_seconds(claim)} 秒後再重寄",
                          status.HTTP_429_TOO_MANY_REQUESTS)
        # 已在等人工確認、姓名信箱都沒變的重送：管理員已經收過通知，不再寄（LK-203）
        unchanged = bool(claim and claim.status == OrgClaim.Status.PENDING_REVIEW
                         and claim.name == ser.validated_data["name"] and claim.email == ser.validated_data["email"])
        claim = claim or OrgClaim(user=request.user, organization=org)
        claim.name = ser.validated_data["name"]
        claim.email = ser.validated_data["email"]
        # LK-255：記第一次帶來源的那一趟（之後沒帶 ?from= 的重送不蓋掉）
        if ser.validated_data["source"] and not claim.source:
            claim.source = ser.validated_data["source"]
        claim.reason = ""
        claim.code_hash, claim.code_sent_at, claim.code_attempts = "", None, 0
        claim.decided_at, claim.decided_by = None, None
        by_code = claims.can_send_mail() and claims.email_matches_site(claim.email, org.website)
        claim.method = OrgClaim.Method.DOMAIN if by_code else OrgClaim.Method.MANUAL
        claim.status = OrgClaim.Status.PENDING_CODE if by_code else OrgClaim.Status.PENDING_REVIEW
        claim.save()
    if by_code and not claims.send_code(claim):
        # 寄不出去不讓申請失敗：改成等管理員確認
        claims.move_to_review(claim)
    if claim.status == OrgClaim.Status.PENDING_REVIEW and not unchanged:
        claims.notify_admin(claim)
    return Response(claims.payload(claim, org), status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([AuthThrottle])
def org_claim_verify(request, ubn):
    """輸入驗證碼：對了立即核准；錯 5 次或過期要重寄。寄出之後才暫停認領的不核對（LK-319）。"""
    from . import claims
    from .models import OrgClaim

    org = _claim_org(ubn)
    with transaction.atomic():
        claim = OrgClaim.objects.select_for_update().filter(user=request.user, organization=org).first()
        if claim is None:
            return _error("no_claim", "還沒有申請", status.HTTP_404_NOT_FOUND)
        waiting = claim.status == OrgClaim.Status.PENDING_CODE
        if waiting and claims.paused(org):
            return _claim_paused()
        # 寄出驗證碼之後官網換了：信箱已經不是官網網域，改成等管理員確認
        moved = waiting and not claims.email_matches_site(claim.email, org.website)
        if moved:
            claims.move_to_review(claim)
        else:
            try:
                claims.check_code(claim, str(request.data.get("code", "")))
            except claims.CodeError as exc:
                # 在 atomic 裡用回傳（不是丟例外）結束：check_code 記下的錯誤次數會一起存進去
                return _error("bad_code", exc.message, status.HTTP_400_BAD_REQUEST, {"code": [exc.message]})
    if moved:
        claims.notify_admin(claim)
    return Response(claims.payload(claim, org))


# ── 申請收錄（LK-221）─────────────────────────────────────────────


def _require_applicant(request):
    """申請收錄要 Google 登入、設好顯示名稱（同留言規則）；管理員不用。"""
    if request.user.is_staff:
        return
    if not hasattr(request.user, "google_account"):
        raise PermissionDenied("請用 Google 帳號登入後再申請")
    if not hasattr(request.user, "donor_profile"):
        raise PermissionDenied("請先設定顯示名稱")


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@throttle_classes([PublicApiThrottle])
def org_application_precheck(request):
    """統編預查：只回「已收錄／審核中／檢查碼錯／可申請」，不回任何申請內容。"""
    from . import applications

    return Response(applications.precheck(request.query_params.get("ubn", "")))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([PublicApiThrottle])
def org_application_create(request):
    """送出申請：建一筆待審核的 OrgApplication；官網網域信箱寄驗證碼；寄通知給管理員。每個帳號每天最多 3 件。"""
    from django.db import IntegrityError

    from . import applications
    from .models import OrgApplication
    from .serializers import OrgApplicationSerializer

    _require_applicant(request)
    ser = OrgApplicationSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    data = ser.validated_data
    check = applications.precheck(data["ubn"])
    if check["result"] == "listed":
        return _error("listed", "這個組織已經收錄，不用再申請", status.HTTP_409_CONFLICT, {"ubn": ["這個組織已經收錄"]})
    if check["result"] == "pending":
        return _error("pending", "這個組織已有人申請、審核中", status.HTTP_409_CONFLICT, {"ubn": ["這個組織已有人申請、審核中"]})
    try:
        with transaction.atomic():
            # 鎖住這個帳號，同時按兩次也不會超過每天 3 件
            get_user_model().objects.select_for_update().filter(pk=request.user.pk).first()
            if applications.submitted_today(request.user) >= applications.DAILY_LIMIT:
                return _error("daily_limit", f"每個帳號每天最多送 {applications.DAILY_LIMIT} 件申請，請明天再送",
                              status.HTTP_429_TOO_MANY_REQUESTS)
            app = OrgApplication(user=request.user, **data)
            app.original = applications.snapshot(app)
            app.save()
    except IntegrityError:  # 同一個統編剛好同時有人送出
        return _error("pending", "這個組織已有人申請、審核中", status.HTTP_409_CONFLICT, {"ubn": ["這個組織已有人申請、審核中"]})
    if applications.can_verify_by_code(app):
        applications.send_code(app)
    applications.notify_admin(app)
    return Response(applications.payload(app), status=status.HTTP_201_CREATED)


def _my_application(request, pk, lock=False):
    """本人的申請；別人的、不存在的一律 404（不透露有沒有這筆）。"""
    from .models import OrgApplication

    qs = OrgApplication.objects.filter(pk=pk, user=request.user)
    app = (qs.select_for_update() if lock else qs).first()
    if app is None:
        raise NotFound("找不到這筆申請")
    return app


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([PublicApiThrottle])
def org_application_resend(request, pk):
    """重寄驗證碼：60 秒內不能重寄；每個帳號每小時最多 5 次（跟認領同一組上限）。"""
    from . import applications, claims

    with transaction.atomic():
        app = _my_application(request, pk, lock=True)
        if not applications.code_pending(app):
            return _error("no_code", "這筆申請不需要驗證碼", status.HTTP_400_BAD_REQUEST)
        if wait := applications.resend_wait_seconds(app):
            return _error("too_soon", f"驗證碼剛寄出，請 {wait} 秒後再重寄", status.HTTP_429_TOO_MANY_REQUESTS)
        _throttle(ClaimSendThrottle, request, "重寄太頻繁了，請一小時後再試")
        if not claims.can_send_mail():
            return _error("mail_disabled", "目前寄不出驗證碼，申請照樣在審核", status.HTTP_503_SERVICE_UNAVAILABLE)
    if not applications.send_code(app):
        return _error("send_failed", "驗證碼寄不出去，請稍後再試；申請照樣在審核", status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(applications.payload(app))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([AuthThrottle])
def org_application_verify(request, pk):
    """輸入驗證碼：對了標「信箱已驗證」；錯 5 次或過期要重寄。"""
    from . import applications, claims

    with transaction.atomic():
        app = _my_application(request, pk, lock=True)
        try:
            applications.check_code(app, str(request.data.get("code", "")))
        except claims.CodeError as exc:
            return _error("bad_code", exc.message, status.HTTP_400_BAD_REQUEST, {"code": [exc.message]})
    return Response(applications.payload(app))
