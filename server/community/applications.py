"""申請收錄的審核（LK-222）：管理員在後台按「核准並建立組織頁」或「退回」，都走這裡。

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

from urllib.parse import urlencode

from django.db import transaction
from django.utils import timezone

from orgs import period, scoring
from orgs.models import Organization, OrgMission
from orgs.search_suggest import suggest

from .models import OrgApplication, OrgClaim, OrgSubmission
from .signals import org_application_approved, org_application_rejected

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


def snapshot(app: OrgApplication) -> dict:
    """申請人原填的組織欄位（JSON 可存的形式）。"""
    out = {}
    for f in EDITABLE_ORG_FIELDS:
        v = getattr(app, f)
        out[f] = v.isoformat() if hasattr(v, "isoformat") else v
    out["evidence_urls"] = list(app.evidence_urls or [])
    return out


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
