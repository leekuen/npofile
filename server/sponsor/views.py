"""贊助 NPOFile（LK-295）：建 Portaly 結帳、收付款通知、寄每月贊助管理連結。"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import caches
from django.core.mail import EmailMessage
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework import serializers, status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from community.claims import _admin_notify_quota, can_send_mail
from community.views import _enforce_csrf, _error, _human_check_failed, _throttle
from npofile.ratelimit import PublicApiThrottle, SponsorCheckoutThrottle, SponsorManageThrottle

from . import callbacks, portaly, signature
from .models import SponsorCheckout
from .plans import CUSTOM_MAX, CUSTOM_MIN, PLANS

log = logging.getLogger(__name__)

CALLBACK_PATH = "/api/sponsor/portaly/callback"
MAX_SKEW = timedelta(minutes=5)
MANAGE_PER_DAY = 20  # 管理連結：全站每天最多寄幾封
MANAGE_COOLDOWN = 10 * 60  # 同一 Email 幾秒內不重寄
MANAGE_REPLY = "如果這個 Email 有每月贊助，管理連結已寄出，請在 30 分鐘內打開。"
NOT_OPEN = ("sponsor_closed", "贊助功能尚未開放", status.HTTP_503_SERVICE_UNAVAILABLE)


def _site() -> str:
    return settings.SITE_URL.rstrip("/")


class CheckoutSerializer(serializers.Serializer):
    plan = serializers.ChoiceField(choices=list(PLANS))
    amount = serializers.IntegerField(required=False, min_value=CUSTOM_MIN, max_value=CUSTOM_MAX)

    def validate(self, attrs):
        if PLANS[attrs["plan"]].amount is None and "amount" not in attrs:
            raise serializers.ValidationError({"amount": f"請填 {CUSTOM_MIN}～{CUSTOM_MAX:,} 元的金額"})
        return attrs


@api_view(["POST"])
@throttle_classes([PublicApiThrottle])
def checkout(request):
    """按下贊助：向 Portaly 建結帳，回傳結帳頁網址，前台再把人導過去。"""
    _enforce_csrf(request)
    if not portaly.configured():
        return _error(*NOT_OPEN)
    _throttle(SponsorCheckoutThrottle, request, "按太多次了，請稍後再試")
    ser = CheckoutSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    plan = PLANS[ser.validated_data["plan"]]
    amount = plan.amount or ser.validated_data["amount"]
    record = SponsorCheckout(plan=plan.key, amount=amount, mode=portaly.key_mode())
    payload = {
        "planId": plan.portaly_id,
        "successRedirectUrl": f"{_site()}/support/thanks?ref={record.ref}",
        "cancelRedirectUrl": f"{_site()}/support",
        "callbackUrl": f"{_site()}{CALLBACK_PATH}",
        "merchantOrderNumber": f"npf-{record.ref}",
    }
    if plan.amount is None:
        payload["amount"] = amount
    try:
        data = portaly.create_checkout(payload)
    except portaly.PortalyError as exc:
        if exc.code == "PLAN_INACTIVE":
            return _error("plan_inactive", "這個方案目前暫停，請選其他方案", status.HTTP_409_CONFLICT)
        return _error("sponsor_unavailable", "暫時無法贊助，請稍後再試", status.HTTP_502_BAD_GATEWAY)
    except portaly.Unavailable:
        return _error("sponsor_unavailable", "暫時無法贊助，請稍後再試", status.HTTP_502_BAD_GATEWAY)
    record.session_id = str(data["sessionId"])[:100]
    if isinstance(data.get("amount"), int):
        record.amount = data["amount"]
    record.save()
    return Response({"checkoutUrl": data["checkoutUrl"]}, status=status.HTTP_201_CREATED)


def _reject(code: int, reason: str) -> JsonResponse:
    return JsonResponse({"ok": False, "error": reason}, status=code)


@csrf_exempt  # Portaly 伺服器直接打進來，帶不了本站 csrftoken；改驗 HMAC 簽章
@require_POST
def portaly_callback(request):
    """Portaly 付款通知。順序照技能：三個標頭 → 時間戳 → 驗簽（任何寫入之前）→ 事件名一致 → 去重套用。"""
    secret = settings.PORTALY_CALLBACK_SECRET
    if not secret:
        return _reject(503, "not configured")
    event = request.headers.get("x-portaly-event", "")
    stamp = request.headers.get("x-portaly-timestamp", "")
    sig = request.headers.get("x-portaly-signature", "")
    if not event or not stamp or not sig:
        return _reject(400, "missing headers")
    when = callbacks._dt(stamp)
    if when is None or abs(timezone.now() - when) > MAX_SKEW:
        return _reject(401, "stale timestamp")
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return _reject(400, "bad json")
    try:
        ok = signature.verify_callback(secret, payload, stamp, sig)
    except signature.UnsupportedV1Payload as exc:
        log.warning("Portaly 通知含驗簽不支援的內容，拒收：%s", exc)
        return _reject(401, "unsupported payload")
    if not ok:
        log.warning("Portaly 通知簽章不符，拒收：%s", event[:80])
        return _reject(401, "invalid signature")
    if not isinstance(payload, dict) or payload.get("event") != event:
        return _reject(400, "event mismatch")
    callbacks.handle(event, payload)
    return JsonResponse({"ok": True})


class ManageSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    website = serializers.CharField(required=False, allow_blank=True, write_only=True)  # 給機器人填的陷阱


def _manage_email(to: str, url: str) -> EmailMessage:
    body = "\n".join(
        [
            "你好，",
            "",
            "有人在 NPOFile 贊助頁用這個 Email 申請管理每月贊助。打開下面的連結，可以在 Portaly 查看、取消或恢復你的每月贊助：",
            "",
            url,
            "",
            "這個連結 30 分鐘內有效，過期請回贊助頁重新申請：",
            f"{_site()}/support",
            "",
            "如果不是你本人申請，忽略這封信就好，你的贊助不會有任何變動。",
            "",
            "NPOFile 非營利檔案",
        ]
    )
    return EmailMessage(
        subject="[NPOFile] 管理你的每月贊助",
        body=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to],
    )


def _send_manage_link(email: str) -> None:
    """有每月贊助才寄。任何一步不成立都靜靜結束：畫面回應永遠同一句，不透露這個 Email 有沒有贊助。"""
    cache = caches["ratelimit"]
    cooldown_key = "sponsor-manage:" + hashlib.sha256(email.lower().encode()).hexdigest()
    if not cache.add(cooldown_key, 1, timeout=MANAGE_COOLDOWN):
        return
    try:
        subs = portaly.subscriptions_for(email)
    except (portaly.Unavailable, portaly.PortalyError):
        return
    if not any(isinstance(s, dict) and s.get("billingPeriod") == "monthly" for s in subs):
        return
    if not can_send_mail() or not _admin_notify_quota("sponsor-manage", MANAGE_PER_DAY):
        log.info("每月贊助管理連結今天額度用完或沒設寄信，不寄")
        return
    try:
        url = portaly.create_portal(email, f"{_site()}/support")
    except (portaly.Unavailable, portaly.PortalyError):
        return
    try:
        _manage_email(email, url).send()
    except Exception:  # noqa: BLE001 寄不出去只記 log
        log.exception("每月贊助管理連結寄送失敗")


@api_view(["POST"])
@throttle_classes([PublicApiThrottle])
def manage(request):
    """每月贊助者要取消／換卡：輸入 Email，有每月贊助就寄 Portaly 管理連結。回應一律同一句。"""
    _enforce_csrf(request)
    if not portaly.configured():
        return _error(*NOT_OPEN)
    _throttle(SponsorManageThrottle, request, "送出太頻繁，請稍後再試")
    ser = ManageSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    if ser.validated_data.get("website"):
        return Response({"ok": True, "message": MANAGE_REPLY})
    if failed := _human_check_failed(request):
        return failed
    _send_manage_link(ser.validated_data["email"].strip())
    return Response({"ok": True, "message": MANAGE_REPLY})
