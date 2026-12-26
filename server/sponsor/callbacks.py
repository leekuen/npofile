"""處理已驗過簽章的 Portaly 付款通知（LK-295）：去重後更新贊助紀錄。

去重照 portaly-payment 技能的規則：
- checkout.completed／checkout.failed：event + sessionId
- payment.succeeded：event + subscriptionId + chargedAt；payment.failed：event + subscriptionId + failedAt
- payment.refunded／refund_failed：event + orderId
- canceled：event + subscriptionId（一個訂閱最多一次）
- active／cancel_requested：會重複發生，不去重，只做冪等的狀態設定
"""

from __future__ import annotations

from datetime import datetime, timezone as dt_timezone

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import SponsorCheckout, SponsorEvent

P = "creator_subscription."


def _dt(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed, dt_timezone.utc)


def dedupe_key(event: str, p: dict) -> str | None:
    sid = p.get("subscriptionId") or p.get("sessionId") or ""
    if event in (P + "checkout.completed", P + "checkout.failed"):
        return f"{event}:{p.get('sessionId', '')}"
    if event == P + "payment.succeeded":
        return f"{event}:{sid}:{p.get('chargedAt', '')}"
    if event == P + "payment.failed":
        return f"{event}:{sid}:{p.get('failedAt', '')}"
    if event in (P + "payment.refunded", P + "payment.refund_failed"):
        return f"{event}:{p.get('orderId', '')}"
    if event == P + "canceled":
        return f"{event}:{sid}"
    return None


def _apply(checkout: SponsorCheckout, event: str, p: dict) -> None:
    fields: set[str] = set()

    def put(name, value):
        setattr(checkout, name, value)
        fields.add(name)

    email = p.get("customerEmail")
    if isinstance(email, str) and email and len(email) <= 254:
        put("email", email)
    if event == P + "checkout.completed":
        put("status", SponsorCheckout.Status.COMPLETED)
        paid = _dt(p.get("completedAt")) or timezone.now()
        put("completed_at", paid)
        put("last_paid_at", paid)
        if isinstance(p.get("amount"), int):
            put("amount", p["amount"])
        if checkout.plan == "monthly" and not checkout.subscription_status:
            put("subscription_status", "active")
    elif event == P + "checkout.failed":
        if checkout.status != SponsorCheckout.Status.COMPLETED:
            put("status", SponsorCheckout.Status.FAILED)
    elif event == P + "payment.succeeded":
        put("last_paid_at", _dt(p.get("chargedAt")) or timezone.now())
        put("subscription_status", p.get("status") or "active")
        if nxt := _dt(p.get("nextBillingAt")):
            put("next_billing_at", nxt)
    elif event == P + "payment.failed":
        put("subscription_status", p.get("status") or "past_due")
    elif event == P + "active":
        put("subscription_status", "active")
        put("cancel_at_period_end", bool(p.get("cancelAtPeriodEnd", False)))
    elif event == P + "cancel_requested":
        put("cancel_at_period_end", True)
    elif event == P + "canceled":
        put("subscription_status", "canceled")
    if fields:
        checkout.save(update_fields=sorted(fields))


def handle(event: str, payload: dict) -> bool:
    """記錄並套用一則通知；重送（去重鍵已存在）回 False、什麼都不改。"""
    sid = payload.get("subscriptionId") or payload.get("sessionId") or ""
    sid = sid if isinstance(sid, str) else ""
    amount = payload.get("amount")
    with transaction.atomic():
        checkout = SponsorCheckout.objects.select_for_update().filter(session_id=sid).first() if sid else None
        try:
            with transaction.atomic():
                SponsorEvent.objects.create(
                    event=event[:80],
                    dedupe_key=dedupe_key(event, payload),
                    session_id=sid[:100],
                    checkout=checkout,
                    amount=amount if isinstance(amount, int) else None,
                    mode=str(payload.get("mode") or "")[:10],
                )
        except IntegrityError:
            return False
        if checkout is not None:
            _apply(checkout, event, payload)
    return True
