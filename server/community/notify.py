"""新的資料回報寄 Email 給管理員（LK-99）。

沒設 REPORT_NOTIFY_EMAIL 或 EMAIL_HOST 就不寄（只存後台）；寄不出去只記 log，不影響回報本身。
回報人留的聯絡方式是 Email 時放進 Reply-To，管理員按「回覆」就能直接回他。
"""

import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.core.validators import validate_email

from .page_path import safe_page_path

logger = logging.getLogger(__name__)


def _is_email(value: str) -> bool:
    try:
        validate_email(value)
    except ValidationError:
        return False
    return True


def report_email(report) -> EmailMessage:
    site = settings.SITE_URL.rstrip("/")
    org = report.organization
    who = f"{org.name}（{org.ubn}）" if org else "沒有指定組織"
    page = safe_page_path(report.page_url)  # 舊資料或後台改過的也再檢查一次（LK-154）
    lines = [
        f"組織：{who}",
        f"問題類型：{report.get_kind_display()}",
        f"在哪一頁：{site}{page}" if page else "在哪一頁：（沒帶）",
        f"聯絡方式：{report.contact or '（沒留）'}",
        "",
        report.message,
        "",
        f"後台處理：{site}/admin/community/datareport/{report.pk}/change/",
    ]
    contact = report.contact.strip()
    return EmailMessage(
        subject=f"[NPOFile] 新的資料回報：{report.get_kind_display()}｜{org.name if org else '未指定組織'}",
        body="\n".join(lines),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=settings.REPORT_NOTIFY_EMAIL,
        reply_to=[contact] if _is_email(contact) else None,
    )


def submission_email(sub) -> EmailMessage:
    """組織提供的報告網址讀完了（LK-106）：附讀取結果與後台待審核連結。"""
    from crawling.org_submissions import review_path

    site = settings.SITE_URL.rstrip("/")
    org = sub.organization
    lines = [
        f"組織：{org.name}（{org.ubn}）",
        f"網址：{sub.url}",
        f"組織說是：{sub.year} 年度{sub.get_kind_display()}",
        f"說明：{sub.note or '（沒寫）'}",
        f"聯絡方式：{sub.contact or '（沒留）'}",
        "",
        f"讀取結果：{sub.get_status_display()}——{sub.result}",
        "",
        f"待審核：{site}{review_path(org.ubn)}",
        f"這筆送件：{site}/admin/community/orgsubmission/{sub.pk}/change/",
    ]
    contact = sub.contact.strip()
    return EmailMessage(
        subject=f"[NPOFile] 組織送來新資料：{org.name}（{sub.get_status_display()}）",
        body="\n".join(lines),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=settings.REPORT_NOTIFY_EMAIL,
        reply_to=[contact] if _is_email(contact) else None,
    )


def notify_submission(sub) -> bool:
    if not (settings.REPORT_NOTIFY_EMAIL and settings.EMAIL_HOST):
        return False
    try:
        submission_email(sub).send()
    except Exception:
        logger.exception("組織提供 #%s 的通知信寄不出去", sub.pk)
        return False
    return True


def notify_new_report(report) -> bool:
    """寄出回傳 True；沒設定或寄失敗回傳 False。"""
    if not (settings.REPORT_NOTIFY_EMAIL and settings.EMAIL_HOST):
        return False
    try:
        report_email(report).send()
    except Exception:  # 寄信失敗不能讓回報失敗
        logger.exception("資料回報 #%s 的通知信寄不出去", report.pk)
        return False
    return True


def donation_submission_email(sub) -> EmailMessage:
    """當事方提供的捐贈（LK-149）：附送件內容與後台審核連結；聯絡 Email 放 Reply-To。"""
    site = settings.SITE_URL.rstrip("/")
    amount = f"{sub.amount:,} 元" if sub.amount else "未公開"
    org = sub.organization
    lines = [
        f"送件身分：{sub.get_role_display()}",
        f"捐款方：{sub.donor_name}（統編 {sub.donor_ubn or '沒填'}）",
        f"受贈組織：{sub.recipient_name}（統編 {sub.recipient_ubn or '沒填'}）",
        f"站上對到的組織：{f'{org.name}（{org.ubn}）' if org else '沒有，審核時請指定'}",
        f"年度：{sub.year} 年度｜金額：{amount}｜形式：{sub.get_form_display()}",
        f"佐證：{sub.evidence_url}",
        f"說明：{sub.note or '（沒寫）'}",
        f"聯絡 Email：{sub.contact}",
        "",
        f"後台審核：{site}/admin/community/donationsubmission/{sub.pk}/change/",
    ]
    return EmailMessage(
        subject=f"[NPOFile] 當事方提供捐贈：{sub.donor_name} → {sub.recipient_name}",
        body="\n".join(lines),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=settings.REPORT_NOTIFY_EMAIL,
        reply_to=[sub.contact] if _is_email(sub.contact) else None,
    )


def notify_donation_submission(sub) -> bool:
    if not (settings.REPORT_NOTIFY_EMAIL and settings.EMAIL_HOST):
        return False
    try:
        donation_submission_email(sub).send()
    except Exception:  # 寄信失敗不能讓送件失敗
        logger.exception("當事方提供 #%s 的通知信寄不出去", sub.pk)
        return False
    return True
