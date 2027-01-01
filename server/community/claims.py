"""組織認領（LK-193）：誰能管理哪個組織頁、信箱算不算官網網域、驗證碼怎麼寄與核對。唯一出處。

驗證身分兩條路：
- 信箱網域跟組織官網一樣（或是它的子網域），而且站上有設 SMTP → 寄 6 位數驗證碼，輸入對了立即核准。
- 其他（沒官網、官網在共用平台、免費信箱、沒設 SMTP、寄信失敗）→ 等管理員人工核准
  （衛福部公益勸募團體頁沒有公開聯絡人信箱，管理員用登記電話或官網公開的聯絡方式確認）。

官網檢查有問題的組織暫停認領（LK-319）：兩條路都不開，已核准的不受影響。看 paused()。
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta
from urllib.parse import urlparse

from django.conf import settings
from django.core.cache import caches
from django.core.mail import EmailMessage
from django.utils import timezone

from crawling import site_watch

from .models import OrgClaim

logger = logging.getLogger(__name__)

CODE_TTL = timedelta(minutes=30)
CODE_MAX_ATTEMPTS = 5
RESEND_WAIT = timedelta(seconds=60)

# 官網在這些共用平台上：網域不是組織自己的，信箱網域對到也不算
SHARED_HOSTS = (
    "facebook.com", "fb.com", "fb.me", "instagram.com", "youtube.com", "youtu.be", "line.me", "linktr.ee",
    "google.com", "goo.gl", "blogspot.com", "wixsite.com", "wix.com", "weebly.com", "wordpress.com",
    "pixnet.net", "medium.com", "notion.site", "canva.site", "reurl.cc", "bit.ly", "tinyurl.com",
    "github.io", "gov.tw", "edu.tw", "hinet.net", "seed.net.tw",
    # LK-203 補：短網址與架站平台（網域是平台的，不是組織的）
    "lihi.cc", "lihi1.cc", "lihi1.com", "lihi2.cc", "lihi3.cc", "strikingly.com", "mystrikingly.com",
    "jimdo.com", "jimdosite.com", "squarespace.com", "webnode.tw", "webnode.page", "webnode.com",
    "wordpress.org", "wpcomstaging.com", "weebly.net", "vercel.app", "netlify.app",
    "pages.dev", "web.app", "firebaseapp.com", "herokuapp.com", "000webhostapp.com", "cyberbiz.co",
    "shopline.tw", "shoplineapp.com", "91app.com", "meepshop.com",
    "portaly.cc", "lin.ee", "pse.is", "ppt.cc", "x.com", "twitter.com", "threads.net", "linkedin.com",
)
# 免費信箱：任何人都申請得到，網域對到也不能證明是組織的人
FREE_MAIL_DOMAINS = (
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.com.tw", "ymail.com", "hotmail.com", "hotmail.com.tw",
    "outlook.com", "live.com", "msn.com", "icloud.com", "me.com", "proton.me", "protonmail.com",
    "pchome.com.tw", "kimo.com", "seed.net.tw", "ms1.hinet.net", "hinet.net", "qq.com", "163.com",
)


def _under(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def site_domain(website: str) -> str:
    """組織官網的網域（去掉 www.）；沒有官網或在共用平台上回空字串。"""
    host = (urlparse(website or "").hostname or "").lower().rstrip(".")
    host = host.removeprefix("www.")
    if not host or "." not in host or any(_under(host, s) for s in SHARED_HOSTS):
        return ""
    return host


def email_matches_site(email: str, website: str) -> bool:
    """信箱網域等於官網網域或是它的子網域；免費信箱一律不算。"""
    domain = site_domain(website)
    mail_host = email.rsplit("@", 1)[-1].lower().rstrip(".") if "@" in email else ""
    if not domain or not mail_host or any(_under(mail_host, f) for f in FREE_MAIL_DOMAINS):
        return False
    return _under(mail_host, domain)


def paused(org) -> bool:
    """這個組織現在暫停認領（LK-319）。送出申請與輸入驗證碼時都要問；已核准的不看這個。"""
    return bool(site_watch.claim_doubt(org))


def can_send_mail() -> bool:
    return bool(settings.EMAIL_HOST)


def can_manage(user, org) -> bool:
    """管理員，或這個帳號對這個組織有「已核准」的認領。LK-70 的上傳／刪除都用這個。"""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return False
    if user.is_staff:
        return True
    return OrgClaim.objects.filter(user=user, organization=org, status=OrgClaim.Status.APPROVED).exists()


def code_hash(key: str, code: str) -> str:
    """驗證碼雜湊（LK-221 申請收錄也用）：綁上 key（哪一筆），同一組數字在別筆對不上。"""
    return hmac.new(settings.SECRET_KEY.encode(), f"{key}:{code}".encode(), hashlib.sha256).hexdigest()


def new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def wait_seconds(sent_at) -> int:
    """上一封驗證碼寄出後還要等幾秒才能重寄（無條件進位）。"""
    if not sent_at:
        return 0
    left = (sent_at + RESEND_WAIT - timezone.now()).total_seconds()
    return max(0, int(left) + (1 if left % 1 else 0))


def _hash(claim: OrgClaim, code: str) -> str:
    # 綁上這筆的 id，同一組數字在別筆認領對不上
    return code_hash(str(claim.pk), code)


def resend_wait_seconds(claim: OrgClaim) -> int:
    if claim.status != OrgClaim.Status.PENDING_CODE:
        return 0
    return wait_seconds(claim.code_sent_at)


def send_code(claim: OrgClaim) -> bool:
    """產生新驗證碼並寄出；寄出回 True。寄失敗回 False（呼叫端改成等管理員確認）。"""
    code = new_code()
    org = claim.organization
    msg = EmailMessage(
        subject="[NPOFile] 組織認領驗證碼",
        body="\n".join([
            f"{claim.name} 你好：",
            "",
            f"你在 NPOFile 申請管理「{org.name}」的組織頁，驗證碼是：",
            "",
            f"    {code}",
            "",
            "30 分鐘內有效。如果不是你申請的，請忽略這封信，帳號不會有任何變動。",
            "",
            f"{settings.SITE_URL.rstrip('/')}/orgs/{org.ubn}/manage",
        ]),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[claim.email],
    )
    try:
        msg.send()
    except Exception:
        logger.exception("組織認領 #%s 的驗證碼寄不出去", claim.pk)
        return False
    claim.code_hash = _hash(claim, code)
    claim.code_sent_at = timezone.now()
    claim.code_attempts = 0
    claim.save(update_fields=["code_hash", "code_sent_at", "code_attempts"])
    return True


def move_to_review(claim: OrgClaim) -> None:
    """改成等管理員確認，寄出去的驗證碼作廢。"""
    claim.method, claim.status = OrgClaim.Method.MANUAL, OrgClaim.Status.PENDING_REVIEW
    claim.code_hash, claim.code_sent_at, claim.code_attempts = "", None, 0
    claim.save(update_fields=["method", "status", "code_hash", "code_sent_at", "code_attempts"])


class CodeError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def check_code(claim: OrgClaim, code: str) -> None:
    """對了就核准；不對丟 CodeError（錯 5 次或過期要重寄）。呼叫端要先鎖住這筆（select_for_update）。"""
    if claim.status != OrgClaim.Status.PENDING_CODE or not claim.code_hash:
        raise CodeError("這筆申請不需要驗證碼")
    if claim.code_attempts >= CODE_MAX_ATTEMPTS:
        raise CodeError("錯太多次了，請按「重寄驗證碼」")
    if not claim.code_sent_at or timezone.now() - claim.code_sent_at > CODE_TTL:
        raise CodeError("驗證碼過期了，請按「重寄驗證碼」")
    if not hmac.compare_digest(claim.code_hash, _hash(claim, (code or "").strip())):
        claim.code_attempts += 1
        claim.save(update_fields=["code_attempts"])
        left = CODE_MAX_ATTEMPTS - claim.code_attempts
        raise CodeError(f"驗證碼不對，還可以試 {left} 次" if left else "錯太多次了，請按「重寄驗證碼」")
    claim.status = OrgClaim.Status.APPROVED
    claim.code_hash = ""
    claim.decided_at = timezone.now()
    claim.reason = ""
    claim.save(update_fields=["status", "code_hash", "decided_at", "reason"])


# 全站每天最多寄幾封「認領待確認」給管理員（LK-203）：超過就不寄，申請照樣在後台待確認清單
ADMIN_NOTIFY_PER_DAY = 20


def _admin_notify_quota(prefix: str = "claim-admin-notify", limit: int | None = None) -> bool:
    """今天還能不能寄管理員通知（計數放限次專用快取，隔天自動歸零）。prefix 分開計數（LK-221 申請收錄另一組）。"""
    cache = caches["ratelimit"]
    key = f"{prefix}:{timezone.localdate():%Y%m%d}"
    cache.add(key, 0, timeout=2 * 24 * 3600)
    try:
        sent = cache.incr(key)
    except ValueError:  # 剛好過期被清掉
        cache.set(key, 1, timeout=2 * 24 * 3600)
        sent = 1
    return sent <= (ADMIN_NOTIFY_PER_DAY if limit is None else limit)


def notify_admin(claim: OrgClaim) -> bool:
    """要人工核准的申請寄給 REPORT_NOTIFY_EMAIL（沿用 LK-99 的設定；沒設不寄）。"""
    if not (settings.REPORT_NOTIFY_EMAIL and settings.EMAIL_HOST):
        return False
    if not _admin_notify_quota():
        logger.warning("組織認領 #%s：今天的管理員通知信已達上限 %s 封，不寄（後台待確認清單看得到）",
                       claim.pk, ADMIN_NOTIFY_PER_DAY)
        return False
    site = settings.SITE_URL.rstrip("/")
    org = claim.organization
    msg = EmailMessage(
        subject=f"[NPOFile] 組織認領待確認：{org.name}",
        body="\n".join([
            f"組織：{org.name}（{org.ubn}）",
            f"官網：{org.website or '（沒有）'}",
            f"衛福部登記電話：{org.phone or '（沒有）'}",
            f"申請人：{claim.name}",
            f"信箱：{claim.email}",
            "",
            "請用登記電話或官網公開的聯絡方式確認申請人是組織的人，再到後台核准或退回：",
            f"{site}/admin/community/orgclaim/{claim.pk}/change/",
        ]),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=settings.REPORT_NOTIFY_EMAIL,
    )
    try:
        msg.send()
    except Exception:
        logger.exception("組織認領 #%s 的管理員通知信寄不出去", claim.pk)
        return False
    return True


def payload(claim: OrgClaim | None, org) -> dict:
    """只給申請人本人看的狀態（GET/POST /api/orgs/<ubn>/claim）。驗證碼雜湊永遠不回傳。"""
    # paused 不說原因：檢查結果只有管理員看得到（LK-319）
    base = {"domain": site_domain(org.website), "mail_enabled": can_send_mail(), "paused": paused(org)}
    if claim is None:
        return {**base, "claim": None}
    return {
        **base,
        "claim": {
            "name": claim.name,
            "email": claim.email,
            "method": claim.method,
            "status": claim.status,
            "status_label": claim.get_status_display(),
            "reason": claim.reason,
            "created_at": claim.created_at,
            "resend_wait": resend_wait_seconds(claim),
        },
    }
