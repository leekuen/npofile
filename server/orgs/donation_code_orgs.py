"""只在財政部電子發票捐贈碼清單上、組織表沒有的統編，補建成組織（LK-248）。

捐贈碼清單本來只「對既有組織」不建檔（LK-32），所以財政部非營利名冊與營業稅籍都沒有、只在清單上的團體站上查不到
（例：台灣人權促進會，LK-246 單獨補了）。能收發票捐贈的多半是真的在運作的非營利組織。

補哪些（tickets/LK-248〈條件確認〉，使用者 2026-12-07 同意）：
- 補：名稱有財團／社團法人的，與其他團體（協會、寺廟、劇團、社區發展協會、教養院…）。
- 不補：附設／附屬機構（母法人的分支，捐款歸母法人）、工會、政府機關與公立學校／醫院。
  國立大學的「系友會」是校友團體、不是學校，照補。

新增的組織：名稱用清單上的寫法、縣市用清單縣市，出處記捐贈碼清單；地址、電話、負責人一律不填（清單上本來就沒有）。
之後財政部名冊出現同統編時，照常由名冊更新基本欄位（`crawling.ingest._apply_org_records`）。
統編檢查碼要對；同一個統編有好幾個捐贈碼時用捐贈碼最小的那一列的名稱。跑幾次結果都一樣（已有的統編不動）。
"""

from __future__ import annotations

import re

from community.applications import ubn_checksum_ok
from politicians.recipient_orgs import COUNTIES, is_gov_or_school

EINVOICE_NAME = "財政部電子發票受捐贈機關或團體捐贈碼清單"
EINVOICE_URL = "https://data.gov.tw/dataset/31868"

ATTACHED_RE = re.compile(r"附設|附屬")
UNION_RE = re.compile(r"工會")
LEGAL_PERSON_RE = re.compile(r"財團法人|社團法人|財法")
# 公立學校、醫院：「國立臺灣海洋大學」「高雄市立凱旋醫院」「桃園市立迴龍國民中小學」；名稱以「會」結尾的是團體（系友會）
PUBLIC_RE = re.compile(r"^(?:國立|市立|縣立|..[縣市]立)")

SKIP_ATTACHED = "附設／附屬機構"
SKIP_UNION = "工會"
SKIP_GOV = "政府機關與公立學校"


def skip_reason(name: str) -> str | None:
    """不補建的原因；要補建回 None。"""
    n = re.sub(r"\s+", "", name or "")
    if ATTACHED_RE.search(n):
        return SKIP_ATTACHED
    if UNION_RE.search(n):
        return SKIP_UNION
    if LEGAL_PERSON_RE.search(n):  # 私立學校、道院這類財團法人（「福智學校財團法人福智佛教學院」）照補
        return None
    if is_gov_or_school(n) or (PUBLIC_RE.search(n) and not n.endswith("會")):
        return SKIP_GOV
    return None


def _city(county: str) -> str:
    c = (county or "").strip().replace("台", "臺")
    return c if c in COUNTIES else ""


def add(donation_code_model=None, organization_model=None) -> tuple[dict[str, int], list[str]]:
    """補建組織；回傳（{結果: 個數}, 新建的統編）。資料遷移會傳歷史模型進來，平常用目前的模型。"""
    if donation_code_model is None or organization_model is None:
        from .models import DonationCode, Organization

        donation_code_model, organization_model = DonationCode, Organization
    have = set(organization_model.objects.values_list("ubn", flat=True))
    first: dict[str, object] = {}
    for code in donation_code_model.objects.exclude(ubn="").order_by("code"):
        if code.ubn not in have:
            first.setdefault(code.ubn, code)

    stats = {"created": 0, SKIP_ATTACHED: 0, SKIP_UNION: 0, SKIP_GOV: 0, "統編檢查碼不對": 0, "沒有名稱": 0}
    new = []
    for ubn, code in first.items():
        name = (code.registered_name or "").strip()
        if not name:
            stats["沒有名稱"] += 1
            continue
        if not ubn_checksum_ok(ubn):
            stats["統編檢查碼不對"] += 1
            continue
        if reason := skip_reason(name):
            stats[reason] += 1
            continue
        new.append(
            organization_model(
                ubn=ubn, name=name[:200], city=_city(code.county), status="active",
                source_links=[{"name": EINVOICE_NAME, "url": EINVOICE_URL}],
            )
        )
    organization_model.objects.bulk_create(new, ignore_conflicts=True)
    stats["created"] = len(new)
    return stats, [o.ubn for o in new]
