"""申請收錄（LK-221）：統編預查、送出時的快照與限次、官網網域信箱驗證碼、管理員通知、過期申請刪除。唯一出處。

驗證碼規則跟組織認領（LK-193，community/claims.py）同一套：信箱網域等於申請表填的官網網域（共用平台與免費信箱不算）、
站上有設 SMTP 才寄；6 位數、30 分鐘、存雜湊、錯 5 次作廢、60 秒內不能重寄。沒驗也算送出，只是 email_verified=False。

審核（LK-222，下半部）：管理員在後台按「核准並建立組織頁」或「退回」，都走這裡。

核准：
- 統編此時已在站上（申請後爬蟲剛好收進來）→ 不新建組織，只把申請連過去、處理認領（created=False）。
- 否則用申請資料建 Organization（不寫 locked_fields：政府資料到位時以政府為準，LK-224），
  有填介紹就建 OrgMission（來源「組織提供」）。
- 申請人直接成為組織頁管理者：建 OrgClaim（LK-193）。信箱已驗證 → 已核准；沒驗證 → 看管理員有沒有勾「也核准認領」。
- 有填財報／年報網址 → 建一筆 OrgSubmission（LK-106），走既有讀取與審核流程。
- 重算這個組織的揭露層級與 has_data。
退回：必填原因（申請人看得到，300 字內）。

兩個動作都在交易提交之後送 community.signals 的訊號，結果通知（LK-223）與上架後補資料（LK-224）接手；
接收端自己負責不丟例外（見 signals.py）。
"""

from __future__ import annotations

import hmac
import logging
import re
from datetime import datetime, time, timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone

from orgs import period, scoring
from orgs.models import Organization, OrgMission
from orgs.search_suggest import suggest

from . import claims
from .models import OrgApplication, OrgClaim, OrgSubmission
from .signals import org_application_approved, org_application_rejected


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


# ── 審核（LK-222）──

# 退回時可選的常用原因（後台下拉選單；選了會帶進原因欄，管理員可再改）
COMMON_REJECT_REASONS = (
    "不在收錄範圍：本站收錄非營利組織（財團法人、社團法人、人民團體、宗教團體），公司行號與個人工作室不收。",
    "統一編號與組織名稱對不上：請確認財政部稅籍登記的名稱與統一編號後再送一次。",
    "佐證網址看不到組織全名或統一編號：請提供看得到這兩項的公開網頁（例如主管機關公告、立案證書頁）。",
    "這個組織已經以別的統一編號收錄在本站：請直接搜尋組織名稱，用「認領」成為組織頁管理者。",
)
REJECT_REASON_MAX = 300
# 組織介紹的出處：跟 LK-106「組織提供的資料」同一個名稱
ORG_PROVIDED = "組織提供"

# 管理員在核准前可以修正的組織欄位（申請人原填的值另外留在 OrgApplication.original）
EDITABLE_ORG_FIELDS = (
    "ubn", "name", "org_type", "authority", "registration_no", "founded_on", "address", "city", "website",
    "public_contact", "intro", "report_url",
)


class NotPending(Exception):
    """這筆申請已經審核過（或申請人撤回），不能再核准或退回。"""




def _phone(public_contact: str) -> str:
    """「公開聯絡電話或信箱」只有電話寫進組織的電話欄；信箱不放（Organization 沒有公開信箱欄）。"""
    value = (public_contact or "").strip()
    return "" if "@" in value else value[:50]


def _source_links(app: OrgApplication, day) -> list[dict]:
    evidence = [u for u in (app.evidence_urls or []) if u]
    links = [{"name": f"{OrgApplication.SOURCE_NAME}（管理員 {day.isoformat()} 核對）", "url": evidence[0] if evidence else ""}]
    links += [{"name": f"{OrgApplication.SOURCE_NAME}－佐證 {i}", "url": u} for i, u in enumerate(evidence[1:], start=2)]
    return links


def _summary(intro: str) -> str:
    """一句話介紹（40 字內）：取第一句，太長就截斷；管理員可在組織理念後台改。"""
    first = intro.strip().split("。")[0].strip()
    return first if len(first) <= 40 else first[:39] + "…"


def _create_org(app: OrgApplication, day) -> Organization:
    org = Organization.objects.create(
        ubn=app.ubn,
        name=app.name.strip(),
        org_type=app.get_org_type_display(),
        registered_address=app.address.strip(),
        city=app.city.strip(),
        phone=_phone(app.public_contact),
        website=app.website.strip(),
        status=Organization.Status.ACTIVE,
        source_links=_source_links(app, day),
    )
    intro = (app.intro or "").strip()
    if intro:
        OrgMission.objects.create(
            organization=org,
            text=intro,
            summary=_summary(intro),
            intro=intro,
            summary_method=OrgMission.Method.MANUAL,
            source_name=ORG_PROVIDED,
            source_url=org.website,
            fetched_on=day,
            # 管理員核對過才上架，視同管理員填寫：前台會顯示（mission.shown），官網重抓也不覆蓋
            locked=True,
        )
    return org


def _claim(app: OrgApplication, org: Organization, by, also_approve_claim: bool, now) -> OrgClaim:
    if app.email_verified:
        status, method = OrgClaim.Status.APPROVED, OrgClaim.Method.DOMAIN
    elif also_approve_claim:
        status, method = OrgClaim.Status.APPROVED, OrgClaim.Method.MANUAL
    else:
        status, method = OrgClaim.Status.PENDING_REVIEW, OrgClaim.Method.MANUAL
    approved = status == OrgClaim.Status.APPROVED
    claim = OrgClaim.objects.filter(user=app.user, organization=org).first()
    if claim is not None and claim.status == OrgClaim.Status.APPROVED:
        return claim  # 已經是管理者，不動（不降級）
    if claim is None:
        claim = OrgClaim(user=app.user, organization=org)
    claim.name = app.applicant_name
    claim.email = app.applicant_email
    claim.method = method
    claim.status = status
    claim.reason = ""
    claim.code_hash = ""
    claim.decided_at = now if approved else None
    claim.decided_by = by if approved else None
    claim.save()
    return claim


def approve(app: OrgApplication, by, *, also_approve_claim: bool = False) -> tuple[Organization, bool]:
    """核准並建立組織頁；回傳 (組織, 這次有沒有新建)。不是待審核就丟 NotPending。"""
    now = timezone.now()
    day = timezone.localdate(now)
    with transaction.atomic():
        app = OrgApplication.objects.select_for_update().get(pk=app.pk)
        if app.status != OrgApplication.Status.PENDING:
            raise NotPending(f"這筆申請目前是「{app.get_status_display()}」，不能再核准。")
        org = Organization.objects.filter(ubn=app.ubn).first()
        created = org is None
        if created:
            org = _create_org(app, day)
        _claim(app, org, by, also_approve_claim, now)
        if (app.report_url or "").strip():
            OrgSubmission.objects.create(
                organization=org,
                url=app.report_url.strip(),
                kind=OrgSubmission.Kind.FINANCIAL,
                year=period.today().year - 1911 - 1,
                note="申請收錄時提供的最近一年財報或年報（LK-222）",
            )
        app.status = OrgApplication.Status.APPROVED
        app.organization = org
        app.reject_reason = ""
        app.decided_at = now
        app.decided_by = by
        app.save(update_fields=["status", "organization", "reject_reason", "decided_at", "decided_by", "updated_at"])
        scoring.recompute(Organization.objects.filter(pk=org.pk))
    org.refresh_from_db()
    org_application_approved.send(sender=OrgApplication, application=app, organization=org, created=created)
    return org, created


def reject(app: OrgApplication, by, reason: str) -> OrgApplication:
    """退回；原因必填、300 字內（申請人看得到）。"""
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("退回要寫原因（申請人看得到）")
    if len(reason) > REJECT_REASON_MAX:
        raise ValueError(f"退回原因最多 {REJECT_REASON_MAX} 字")
    with transaction.atomic():
        app = OrgApplication.objects.select_for_update().get(pk=app.pk)
        if app.status != OrgApplication.Status.PENDING:
            raise NotPending(f"這筆申請目前是「{app.get_status_display()}」，不能再退回。")
        app.status = OrgApplication.Status.REJECTED
        app.reject_reason = reason
        app.decided_at = timezone.now()
        app.decided_by = by
        app.save(update_fields=["status", "reject_reason", "decided_at", "decided_by", "updated_at"])
    org_application_rejected.send(sender=OrgApplication, application=app)
    return app


# 核對連結（後台單筆頁，新分頁開啟）。這幾個政府查詢頁都要驗證碼或只收 POST，網址帶不進查詢條件（2026-12-06 實測），
# 所以連到查詢頁、旁邊列出要貼上的統編或名稱；另給一個網址帶好統編的 Google 搜尋。
_GOV_CHECKS = (
    ("財政部稅籍登記查詢", "https://www.etax.nat.gov.tw/etwmain/etw113w1/ban/query", "ubn"),
    ("全國財團法人資料庫（法務部財團法人專區）", "https://www.moj.gov.tw/2204/2205/2323/2354/2413/Nodelist", "name"),
    ("內政部全國性人民團體查詢", "https://group.moi.gov.tw/sgms/html/new_search_team!searchteam.action", "name"),
    ("司法院法人登記公告查詢", "https://aomp109.judicial.gov.tw/judbp/whd6k/WHD6K01.htm", "name"),
)


def check_links(app: OrgApplication) -> list[dict]:
    """[{label, url, hint}]：hint 是要貼進查詢頁的值。"""
    values = {"ubn": f"貼上統編 {app.ubn}", "name": f"貼上名稱「{app.name}」"}
    links = [{"label": label, "url": url, "hint": values[key]} for label, url, key in _GOV_CHECKS]
    links.append({
        "label": "Google 搜尋這個統編", "url": "https://www.google.com/search?" + urlencode({"q": f'"{app.ubn}" {app.name}'}),
        "hint": "已帶好統編與名稱",
    })
    return links


def maybe_duplicates(app: OrgApplication) -> list[Organization]:
    """站上可能是同一個的組織：同統編的排第一，再加名稱核心字相近的（沿用 LK-204「你可能在找」），最多 5 筆。"""
    if app.status == OrgApplication.Status.APPROVED:
        return []  # 已經建好或連到組織了，再列只會列到它自己
    same = list(Organization.objects.filter(ubn=app.ubn))
    seen = {o.pk for o in same}
    similar = [o for o in suggest(app.name) if o.pk not in seen]
    return (same + similar)[:5]
