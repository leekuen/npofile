"""贊助紀錄（LK-295）。

只存使用者同意存的：贊助編號、方案、金額、狀態、時間、Email。不存姓名、電話、卡號、整包通知原文。
Email 只有管理員（後台）看得到，不進任何公開 API／匯出；最後一筆付款後 2 年由 prune_sponsors 清掉。
"""

import uuid

from django.db import models

from .plans import PLAN_CHOICES


def new_ref() -> str:
    return uuid.uuid4().hex[:16]


class SponsorCheckout(models.Model):
    """一次「按下贊助」：本站建的 Portaly 結帳。每月贊助的訂閱編號就是 session_id（Portaly 規定兩者相同）。"""

    class Status(models.TextChoices):
        CREATED = "created", "已建立（還沒付款）"
        COMPLETED = "completed", "付款完成"
        FAILED = "failed", "付款失敗"

    class Mode(models.TextChoices):
        LIVE = "live", "正式"
        TEST = "test", "測試"

    ref = models.CharField("本站編號", max_length=32, unique=True, default=new_ref)
    session_id = models.CharField("Portaly 結帳編號", max_length=100, unique=True)
    plan = models.CharField("方案", max_length=20, choices=PLAN_CHOICES)
    amount = models.PositiveIntegerField("金額（元）")
    mode = models.CharField("模式", max_length=10, choices=Mode.choices)
    status = models.CharField("狀態", max_length=20, choices=Status.choices, default=Status.CREATED)
    email = models.EmailField("Email", blank=True)
    subscription_status = models.CharField("每月贊助狀態", max_length=20, blank=True)
    cancel_at_period_end = models.BooleanField("當期結束後停止", default=False)
    next_billing_at = models.DateTimeField("下次扣款", null=True, blank=True)
    created_at = models.DateTimeField("建立時間", auto_now_add=True)
    completed_at = models.DateTimeField("付款完成時間", null=True, blank=True)
    last_paid_at = models.DateTimeField("最後一次付款", null=True, blank=True)

    class Meta:
        verbose_name = "贊助"
        verbose_name_plural = "贊助"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_plan_display()} {self.amount} 元（{self.get_status_display()}）"


class SponsorEvent(models.Model):
    """收到的每一則 Portaly 付款通知（驗過簽章的才存）。dedupe_key 有值的重送只記一次；
    active／cancel_requested 這類會重複發生的狀態通知 dedupe_key 留空、照樣記。"""

    event = models.CharField("通知類型", max_length=80)
    dedupe_key = models.CharField("去重鍵", max_length=255, unique=True, null=True, blank=True)
    session_id = models.CharField("Portaly 結帳／訂閱編號", max_length=100, blank=True, db_index=True)
    checkout = models.ForeignKey(
        SponsorCheckout, null=True, blank=True, on_delete=models.SET_NULL, related_name="events", verbose_name="贊助"
    )
    amount = models.IntegerField("金額（元）", null=True, blank=True)
    mode = models.CharField("模式", max_length=10, blank=True)
    received_at = models.DateTimeField("收到時間", auto_now_add=True)

    class Meta:
        verbose_name = "付款通知"
        verbose_name_plural = "付款通知"
        ordering = ["-received_at"]

    def __str__(self):
        return f"{self.event} {self.session_id}"
