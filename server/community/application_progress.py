"""申請收錄的進度與結果通知（LK-223）。

- 進度頁 API：本人看自己的申請（mine／單筆）、退回後修改重送（PATCH）、撤回（DELETE）。
- 結果通知信：接 community.signals 的核准／退回訊號，寄一封給申請人自己填的單位信箱。
  `ORG_APPLICATION_NOTIFY` 關掉或沒設 EMAIL_HOST 就不寄；寄不出去只記 log，絕不讓審核動作失敗。

申請人姓名、信箱、關係只回給本人；別人的申請一律當作不存在（404），不透露有沒有這一筆。
"""

import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from npofile.ratelimit import PublicApiThrottle

from . import applications
from .models import OrgApplication

logger = logging.getLogger(__name__)

# 申請人在表單填的欄位（統編不能改，所以不在裡面）
EDITABLE_FIELDS = (
    "name", "org_type", "authority", "registration_no", "founded_on", "address", "city", "website",
    "public_contact", "intro", "report_url", "evidence_urls",
    "applicant_name", "applicant_email", "relation", "relation_note",
)
# 撤回時一起清掉的申請人個資（LK-221 隱私規則：申請人資料只為審核而留）
PERSONAL_FIELDS = ("applicant_name", "applicant_email", "relation_note", "code_hash")


# ── 給本人看的資料 ──────────────────────────────────────────────


def _site() -> str:
    return settings.SITE_URL.rstrip("/")


def org_links(app: OrgApplication) -> dict:
    org = app.organization
    if app.status != OrgApplication.Status.APPROVED or org is None:
        return {"org_url": "", "manage_url": ""}
    return {"org_url": f"/orgs/{org.ubn}", "manage_url": f"/orgs/{org.ubn}/manage"}


def summary(app: OrgApplication) -> dict:
    """進度頁一列：組織全名、統編、送出時間、狀態，與這個狀態下能做的事。"""
    S = OrgApplication.Status
    return {
        "id": app.pk,
        "ubn": app.ubn,
        "name": app.name,
        "status": app.status,
        "status_label": app.get_status_display(),
        "created_at": app.created_at,
        "updated_at": app.updated_at,
        "decided_at": app.decided_at,
        "reject_reason": app.reject_reason if app.status == S.REJECTED else "",
        "applicant_email": app.applicant_email,
        "email_verified": app.email_verified,
        # 待審核、沒驗證、而且有寄過驗證碼（信箱網域對得上官網）才顯示輸入框；對不上的只能等管理員核對
        "needs_verification": applications.code_pending(app),
        "can_withdraw": app.status == S.PENDING,
        "can_edit": app.status == S.REJECTED,
        **org_links(app),
    }


def detail(app: OrgApplication) -> dict:
    """修改重送時表單預填用：本人自己的完整申請內容。"""
    data = summary(app)
    for f in EDITABLE_FIELDS:
        value = getattr(app, f)
        data[f] = value.isoformat() if f == "founded_on" and value else value
    return data


def _mine(request, pk, *, lock=False) -> OrgApplication:
    qs = OrgApplication.objects.filter(user=request.user)
    if lock:
        qs = qs.select_for_update()
    app = qs.filter(pk=pk).first()
    if app is None:  # 別人的與不存在的一樣回 404
        raise NotFound("找不到這筆申請")
    return app


def _error(code: str, message: str, http_status: int) -> Response:
    """同 views._error 的格式，前端 api() 讀 error.message。"""
    return Response({"error": {"code": code, "message": message, "fields": {}}}, status=http_status)


# ── API ─────────────────────────────────────────────────────────


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@throttle_classes([PublicApiThrottle])
def mine(request):
    """GET /api/org-applications/mine：這個帳號送過的申請，新的在前。"""
    apps = OrgApplication.objects.filter(user=request.user).select_related("organization").order_by("-created_at")
    return Response({"results": [summary(a) for a in apps]})


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
@throttle_classes([PublicApiThrottle])
def application(request, pk):
    """GET 本人的完整內容（表單預填）；PATCH 退回後修改重送；DELETE 待審核時撤回。"""
    S = OrgApplication.Status
    if request.method == "GET":
        return Response(detail(_mine(request, pk)))

    if request.method == "DELETE":
        with transaction.atomic():
            app = _mine(request, pk, lock=True)
            if app.status != S.PENDING:
                return _error("not_pending", "只有審核中的申請可以撤回", status.HTTP_409_CONFLICT)
            app.status = S.WITHDRAWN
            for f in PERSONAL_FIELDS:
                setattr(app, f, "")
            app.email_verified = False
            app.code_sent_at, app.code_attempts = None, 0
            app.save()
        return Response(summary(app))

    # 欄位檢查跟 LK-221 申請表單同一份；統編不能改：一律用這筆原本的統編，送來的忽略
    from .serializers import OrgApplicationSerializer

    current = _mine(request, pk)
    if current.status != S.REJECTED:  # 先擋狀態，免得對審核中的申請報一堆欄位錯
        return _error("not_rejected", "只有被退回的申請可以修改重送", status.HTTP_409_CONFLICT)
    body = {k: v for k, v in request.data.items() if k != "ubn"} if hasattr(request.data, "items") else {}
    ser = OrgApplicationSerializer(data={**body, "ubn": current.ubn})
    ser.is_valid(raise_exception=True)
    data = {k: v for k, v in ser.validated_data.items() if k != "ubn"}
    with transaction.atomic():
        app = _mine(request, pk, lock=True)
        if app.status != S.REJECTED:
            return _error("not_rejected", "只有被退回的申請可以修改重送", status.HTTP_409_CONFLICT)
        if OrgApplication.objects.filter(ubn=app.ubn, status=S.PENDING).exclude(pk=app.pk).exists():
            return _error("pending_exists", "這個組織已有人申請、審核中", status.HTTP_409_CONFLICT)
        # 驗證碼證明「信箱網域＝官網網域」：信箱或官網改了，之前的驗證就不算
        recheck = (data["applicant_email"] != app.applicant_email.strip().lower()
                   or (data.get("website") or "") != (app.website or ""))
        for f, v in data.items():
            setattr(app, f, v)
        # 上一次的退回原因留給管理員看（不吃每天 3 件的額度：改的是同一筆）
        if app.reject_reason:
            app.previous_reasons = [*app.previous_reasons, app.reject_reason]
        app.reject_reason = ""
        app.status = S.PENDING
        app.decided_at, app.decided_by = None, None
        app.original = applications.snapshot(app)  # 管理員對照的「申請人送來的原值」換成這次重送的
        if recheck:
            app.email_verified = False
            app.code_hash, app.code_sent_at, app.code_attempts = "", None, 0
        app.save()
    # 跟送出時一樣：沒驗證、信箱網域對得上官網就寄新驗證碼（寄不出去申請照樣在審核）
    if not app.email_verified and applications.can_verify_by_code(app):
        applications.send_code(app)
    return Response(detail(app))


# ── 結果通知信 ──────────────────────────────────────────────────


def can_notify() -> bool:
    return bool(getattr(settings, "ORG_APPLICATION_NOTIFY", True) and settings.EMAIL_HOST)


def _greeting(app: OrgApplication) -> str:
    return f"{app.applicant_name}，你好：" if app.applicant_name else "你好："


def approved_email(app: OrgApplication, organization) -> EmailMessage:
    site = _site()
    lines = [
        _greeting(app),
        "",
        f"你申請收錄的「{organization.name}」已經審核通過，組織頁上架了。",
        "",
        f"組織頁：{site}/orgs/{organization.ubn}",
        f"管理組織頁（補資料、更新介紹）：{site}/orgs/{organization.ubn}/manage",
        "",
        f"申請進度：{site}/orgs/apply/mine",
        "",
        "這封信是 NPOFile 自動寄出，因為你在申請收錄時留了這個信箱。",
    ]
    return EmailMessage(
        subject=f"[NPOFile] 你的組織已收錄：{organization.name}",
        body="\n".join(lines),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[app.applicant_email],
    )


def rejected_email(app: OrgApplication) -> EmailMessage:
    site = _site()
    lines = [
        _greeting(app),
        "",
        f"你申請收錄的「{app.name}」需要補正後才能上架，原因：",
        "",
        app.reject_reason or "（管理員沒有寫原因）",
        "",
        f"改好後可以到申請進度頁按「修改後重新送出」：{site}/orgs/apply/mine",
        "",
        "這封信是 NPOFile 自動寄出，因為你在申請收錄時留了這個信箱。",
    ]
    return EmailMessage(
        subject=f"[NPOFile] 收錄申請需要補正：{app.name}",
        body="\n".join(lines),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[app.applicant_email],
    )


def _deliver(build, app) -> bool:
    try:
        build().send()
    except Exception:  # 寄不出去不能讓審核失敗
        logger.exception("申請收錄 #%s 的結果通知信寄不出去", app.pk)
        return False
    return True


def _send(build, app) -> bool:
    """審核動作提交成功後才寄（審核若回滾就不寄）；沒在交易裡就立刻寄。"""
    if not (can_notify() and app.applicant_email):
        return False
    transaction.on_commit(lambda: _deliver(build, app))
    return True


def on_approved(sender, application=None, organization=None, **kwargs):
    try:
        org = organization or application.organization
        return _send(lambda: approved_email(application, org), application)
    except Exception:  # 訊號接收端出錯也不能讓審核失敗
        logger.exception("申請收錄核准通知處理失敗")
        return False


def on_rejected(sender, application=None, **kwargs):
    try:
        return _send(lambda: rejected_email(application), application)
    except Exception:
        logger.exception("申請收錄退回通知處理失敗")
        return False


def connect():
    from .signals import org_application_approved, org_application_rejected

    org_application_approved.connect(on_approved, dispatch_uid="lk223_notify_approved")
    org_application_rejected.connect(on_rejected, dispatch_uid="lk223_notify_rejected")
