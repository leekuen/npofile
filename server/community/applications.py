"""申請收錄（LK-221）：統編預查、送出時的快照與限次、官網網域信箱驗證碼、管理員通知、過期申請刪除。唯一出處。

驗證碼規則跟組織認領（LK-193，community/claims.py）同一套：信箱網域等於申請表填的官網網域（共用平台與免費信箱不算）、
站上有設 SMTP 才寄；6 位數、30 分鐘、存雜湊、錯 5 次作廢、60 秒內不能重寄。沒驗也算送出，只是 email_verified=False。
"""

from __future__ import annotations

import hmac
import logging
import re
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.mail import EmailMessage
from django.utils import timezone

from orgs.models import Organization

from . import claims
from .models import OrgApplication

logger = logging.getLogger(__name__)

DAILY_LIMIT = 3  # 每個帳號每天最多送幾件（退回後重送改同一筆，不算，見 LK-223）
RETENTION = timedelta(days=180)  # 退回／撤回的申請保留多久後連申請人資料一起刪
ADMIN_NOTIFY_PREFIX = "apply-admin-notify"

# 所在縣市（下拉）：22 個直轄市與縣市，用「臺」
CITIES = (
    "臺北市", "新北市", "桃園市", "臺中市", "臺南市", "高雄市", "基隆市", "新竹市", "嘉義市",
    "新竹縣", "苗栗縣", "彰化縣", "南投縣", "雲林縣", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣", "臺東縣",
    "澎湖縣", "金門縣", "連江縣",
)

# 送出時存進 original 的組織欄位（管理員核准前改了，原值留在這裡對照，LK-222）
ORG_FIELDS = (
    "ubn", "name", "org_type", "authority", "registration_no", "founded_on", "address", "city",
    "website", "public_contact", "intro", "report_url", "evidence_urls",
)

_UBN_STRIP = re.compile(r"[\s\-－‐–—]")
_WEIGHTS = (1, 2, 1, 2, 1, 2, 4, 1)


def normalize_ubn(raw: str) -> str:
    """去空白與連字號（同 LK-204 搜尋）。"""
    return _UBN_STRIP.sub("", raw or "")


def ubn_checksum_ok(ubn: str) -> bool:
    """財政部統一編號檢查碼（2023 年起除數改 5，舊號碼照樣通過）：每位乘權數、乘積的十位加個位相加，
    總和能被 5 整除；第 7 位是 7 時，總和加 1 能被 5 整除也算。"""
    if not re.fullmatch(r"\d{8}", ubn or ""):
        return False
    total = 0
    for digit, weight in zip(ubn, _WEIGHTS):
        product = int(digit) * weight
        total += product // 10 + product % 10
    if total % 5 == 0:
        return True
    return ubn[6] == "7" and (total + 1) % 5 == 0


def precheck(raw_ubn: str) -> dict:
    """預查結果只回「格式錯／檢查碼錯／已收錄／審核中／可申請」，不回任何申請內容（不透露誰申請過）。"""
    ubn = normalize_ubn(raw_ubn)
    if not re.fullmatch(r"\d{8}", ubn):
        return {"ubn": ubn, "result": "format"}
    if not ubn_checksum_ok(ubn):
        return {"ubn": ubn, "result": "checksum"}
    org = Organization.objects.filter(ubn=ubn).only("ubn", "name").first()
    if org is not None:
        return {"ubn": ubn, "result": "listed", "org": {"ubn": org.ubn, "name": org.name}}
    if OrgApplication.objects.filter(ubn=ubn, status=OrgApplication.Status.PENDING).exists():
        return {"ubn": ubn, "result": "pending"}
    return {"ubn": ubn, "result": "available"}


def submitted_today(user) -> int:
    start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
    return OrgApplication.objects.filter(user=user, created_at__gte=start).count()


def snapshot(app: OrgApplication) -> dict:
    """組織欄位快照（JSON 可存）：日期轉 ISO 字串。"""
    data = {}
    for field in ORG_FIELDS:
        value = getattr(app, field)
        data[field] = value.isoformat() if hasattr(value, "isoformat") else value
    return data


# ── 官網網域信箱驗證碼（規則與常數沿用 claims）──


def can_verify_by_code(app: OrgApplication) -> bool:
    return claims.can_send_mail() and claims.email_matches_site(app.applicant_email, app.website)


def _hash(app: OrgApplication, code: str) -> str:
    # 加 "app:" 前綴：認領與申請的 id 會重號，兩邊的驗證碼不能互通
    return claims.code_hash(f"app:{app.pk}", code)


def code_pending(app: OrgApplication) -> bool:
    return bool(app.status == OrgApplication.Status.PENDING and not app.email_verified and app.code_hash)


def resend_wait_seconds(app: OrgApplication) -> int:
    return claims.wait_seconds(app.code_sent_at) if code_pending(app) else 0


def send_code(app: OrgApplication) -> bool:
    """產生新驗證碼並寄給申請人的單位信箱；寄出回 True，寄失敗回 False（申請照樣在，只是信箱未驗證）。"""
    code = claims.new_code()
    msg = EmailMessage(
        subject="[NPOFile] 申請收錄信箱驗證碼",
        body="\n".join([
            f"{app.applicant_name} 你好：",
            "",
            f"你在 NPOFile 申請收錄「{app.name}」，信箱驗證碼是：",
            "",
            f"    {code}",
            "",
            "30 分鐘內有效。驗證後管理員核准時，你就直接成為這個組織頁的管理者。",
            "如果不是你申請的，請忽略這封信。",
        ]),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[app.applicant_email],
    )
    try:
        msg.send()
    except Exception:
        logger.exception("申請收錄 #%s 的驗證碼寄不出去", app.pk)
        return False
    app.code_hash = _hash(app, code)
    app.code_sent_at = timezone.now()
    app.code_attempts = 0
    app.save(update_fields=["code_hash", "code_sent_at", "code_attempts", "updated_at"])
    return True


def check_code(app: OrgApplication, code: str) -> None:
    """對了就標信箱已驗證；不對丟 claims.CodeError。呼叫端要先鎖住這筆（select_for_update）。"""
    if not code_pending(app):
        raise claims.CodeError("這筆申請不需要驗證碼")
    if app.code_attempts >= claims.CODE_MAX_ATTEMPTS:
        raise claims.CodeError("錯太多次了，請按「重寄驗證碼」")
    if not app.code_sent_at or timezone.now() - app.code_sent_at > claims.CODE_TTL:
        raise claims.CodeError("驗證碼過期了，請按「重寄驗證碼」")
    if not hmac.compare_digest(app.code_hash, _hash(app, (code or "").strip())):
        app.code_attempts += 1
        app.save(update_fields=["code_attempts", "updated_at"])
        left = claims.CODE_MAX_ATTEMPTS - app.code_attempts
        raise claims.CodeError(f"驗證碼不對，還可以試 {left} 次" if left else "錯太多次了，請按「重寄驗證碼」")
    app.email_verified = True
    app.code_hash = ""
    app.save(update_fields=["email_verified", "code_hash", "updated_at"])


# ── 管理員通知 ──


def notify_admin(app: OrgApplication) -> bool:
    """新申請寄給 REPORT_NOTIFY_EMAIL（沿用 LK-99；沒設不寄），附後台連結。寄不出去只記 log。"""
    if not (settings.REPORT_NOTIFY_EMAIL and settings.EMAIL_HOST):
        return False
    if not claims._admin_notify_quota(ADMIN_NOTIFY_PREFIX):
        logger.warning("申請收錄 #%s：今天的管理員通知信已達上限 %s 封，不寄（後台看得到）",
                       app.pk, claims.ADMIN_NOTIFY_PER_DAY)
        return False
    site = settings.SITE_URL.rstrip("/")
    msg = EmailMessage(
        subject=f"[NPOFile] 新的收錄申請：{app.name}",
        body="\n".join([
            f"組織：{app.name}（統編 {app.ubn}）",
            f"團體類型：{app.get_org_type_display()}｜主管機關：{app.authority}",
            f"官網：{app.website or '（沒有）'}",
            f"佐證網址：{'、'.join(app.evidence_urls)}",
            f"申請人：{app.applicant_name}（{app.get_relation_display()}）",
            f"信箱：{app.applicant_email}（{'官網網域，已寄驗證碼' if app.code_hash else '未驗證'}）",
            "",
            "請核對佐證後到後台核准或退回：",
            f"{site}/admin/community/orgapplication/{app.pk}/change/",
        ]),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=settings.REPORT_NOTIFY_EMAIL,
    )
    try:
        msg.send()
    except Exception:
        logger.exception("申請收錄 #%s 的管理員通知信寄不出去", app.pk)
        return False
    return True


# ── 給申請人本人看的狀態 ──


def payload(app: OrgApplication) -> dict:
    """只給申請人本人（POST 回應、驗證碼）。驗證碼雜湊永遠不回傳。"""
    return {
        "id": app.pk,
        "ubn": app.ubn,
        "name": app.name,
        "status": app.status,
        "status_label": app.get_status_display(),
        "applicant_email": app.applicant_email,
        "email_verified": app.email_verified,
        "code_pending": code_pending(app),
        "resend_wait": resend_wait_seconds(app),
        "created_at": app.created_at,
    }


# ── 保留期限 ──


def expired():
    """退回或申請人撤回、最後一次更新超過 180 天的申請（連申請人資料一起刪）。"""
    cutoff = timezone.now() - RETENTION
    return OrgApplication.objects.filter(
        status__in=[OrgApplication.Status.REJECTED, OrgApplication.Status.WITHDRAWN], updated_at__lt=cutoff,
    )
