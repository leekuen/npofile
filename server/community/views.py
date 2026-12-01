from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import NotAuthenticated, NotFound, PermissionDenied, Throttled
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle

from orgs.models import Organization

from .models import Comment
from .notify import notify_donation_submission, notify_new_report
from .serializers import (
    CommentSerializer,
    DataReportSerializer,
    DonationSubmissionSerializer,
    LoginSerializer,
    OrgSubmissionSerializer,
    RegisterSerializer,
    me_payload,
)

LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_SECONDS = 15 * 60


def _enforce_csrf(request):
    """登入／註冊時還沒登入，DRF 不會自動檢查 CSRF；這兩支手動檢查，防止被別的網站代為登入。"""
    SessionAuthentication().enforce_csrf(request)


def _client_ip(request) -> str:
    return request.META.get("REMOTE_ADDR", "")


class CommentCreateThrottle(UserRateThrottle):
    scope = "comment_create"


@api_view(["GET"])
@ensure_csrf_cookie
def csrf(request):
    return Response({})


@api_view(["GET"])
def me(request):
    return Response({"user": me_payload(request.user) if request.user.is_authenticated else None})


@api_view(["POST"])
def register(request):
    _enforce_csrf(request)
    ser = RegisterSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    user = ser.save()
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return Response({"user": me_payload(user)}, status=status.HTTP_201_CREATED)


@api_view(["POST"])
def login_view(request):
    _enforce_csrf(request)
    ser = LoginSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    email = ser.validated_data["email"].strip().lower()
    key = f"login-fail:{email}:{_client_ip(request)}"
    if cache.get(key, 0) >= LOGIN_MAX_FAILURES:
        raise Throttled(wait=LOGIN_LOCK_SECONDS, detail="登入失敗太多次，請 15 分鐘後再試")
    user = authenticate(request, username=email, password=ser.validated_data["password"])
    if user is None:
        cache.set(key, cache.get(key, 0) + 1, LOGIN_LOCK_SECONDS)
        return Response(
            {"error": {"code": "invalid_credentials", "message": "Email 或密碼不正確", "fields": {}}},
            status=status.HTTP_400_BAD_REQUEST,
        )
    cache.delete(key)
    login(request, user)
    return Response({"user": me_payload(user)})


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
@throttle_classes([])
def org_comments(request, ubn):
    org = get_object_or_404(Organization, ubn=ubn)
    if request.method == "GET":
        ser = CommentSerializer(_visible_comments(request, org), many=True, context={"request": request})
        return Response({"results": ser.data})

    if not request.user.is_authenticated:
        raise NotAuthenticated("登入後才能留言")
    throttle = CommentCreateThrottle()
    if not throttle.allow_request(request, None):
        raise Throttled(wait=throttle.wait(), detail="留言太頻繁，請稍後再試（每分鐘最多 3 則）")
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


class ReportCreateThrottle(AnonRateThrottle):
    """不用登入也能回報，所以照來源 IP 限次數（登入的人一樣算）。"""

    scope = "report_create"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


@api_view(["POST"])
@throttle_classes([])
def data_report(request):
    """資料有誤回報（LK-61）：不用登入；website 欄是給機器人填的陷阱，有值就當作收到但不存。"""
    _enforce_csrf(request)
    throttle = ReportCreateThrottle()
    if not throttle.allow_request(request, None):
        raise Throttled(wait=throttle.wait(), detail="回報太頻繁，請稍後再試")
    ser = DataReportSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    if not ser.validated_data.pop("website", ""):
        notify_new_report(ser.save())
    return Response({"ok": True}, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@throttle_classes([])
def org_submission(request, ubn):
    """組織在工具包貼報告網址（LK-106）：不用登入，跟資料回報共用送出次數上限；先排隊，排程每分鐘讀一次。"""
    _enforce_csrf(request)
    org = Organization.objects.filter(ubn=ubn).first()
    if org is None:
        raise NotFound("找不到這個組織")
    throttle = ReportCreateThrottle()
    if not throttle.allow_request(request, None):
        raise Throttled(wait=throttle.wait(), detail="送出太頻繁，請稍後再試")
    ser = OrgSubmissionSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    if not ser.validated_data.pop("website", ""):
        ser.save(organization=org)
    return Response({"ok": True}, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@throttle_classes([])
def donation_submission(request):
    """捐款方或受贈方提供捐贈資料（LK-149）：不用登入，跟資料回報共用送出次數上限；存成待審核並寄信給管理員。"""
    _enforce_csrf(request)
    throttle = ReportCreateThrottle()
    if not throttle.allow_request(request, None):
        raise Throttled(wait=throttle.wait(), detail="送出太頻繁，請稍後再試")
    ser = DonationSubmissionSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    if not ser.validated_data.pop("website", ""):
        notify_donation_submission(ser.save())
    return Response({"ok": True}, status=status.HTTP_201_CREATED)
