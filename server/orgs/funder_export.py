"""付費版「捐過同類組織的企業名單」（LK-354）：管理員在後台匯出 CSV，手動寄給買家；介紹頁的範例也從這裡拿。

誰算同類、哪些捐款算數，全部照 `peer_funders`（LK-120），這裡不另寫。多做兩件事：
- 販售的名單只含企業與法人、不列個人捐款人，所以再篩一次名稱（`donor_rules.is_sellable_name`）。
- 公開資訊觀測站、保險業公開資訊觀測站的著作權屬原網站，這兩個來源的紀錄不放進販售的名單（使用者 2026-12-28 決定）：
  只出現在那裡的企業不列，其他企業的家數、近 3 年、金額也不含那裡的紀錄。
"""

from __future__ import annotations

import csv
import io

from django.conf import settings
from npofile_crawler.corporate_gifts import INS_SOURCE_NAME, MOPS_SOURCE_NAME

from . import donor_rules, peer_funders
from .models import Donor, Organization

HEADERS = (
    "名稱", "統一編號", "類型", "捐過幾個同類組織", "近3年有捐同類組織", "常見一筆金額（元）",
    "也捐過貴組織", "本站紀錄頁面",
)

SAMPLE_UBN = "52628812"  # 介紹頁範例用哪個組織的名單
SAMPLE_SIZE = 3

_EXCLUDED_NAMES = frozenset((MOPS_SOURCE_NAME, INS_SOURCE_NAME))
_EXCLUDED_HOSTS = ("//mops.twse.com.tw", "//mopsov.twse.com.tw", "//ins-info.ib.gov.tw")


def is_excluded_source(name: str, url: str) -> bool:
    """不能拿來賣的來源。當事方提供的捐贈，佐證網址指到這兩個網站的也算。"""
    return name in _EXCLUDED_NAMES or any(host in (url or "").lower() for host in _EXCLUDED_HOSTS)


def funders_for(org: Organization) -> tuple[str, list[dict]] | None:
    """回（比較的領域名稱, 付費名單上的資助者）；這個組織沒辦法比（沒有分類、同類太少）回 None。"""
    found = peer_funders.private_funders(org, is_excluded_source)
    if found is None:
        return None
    label, funders = found
    own = {
        donor_id for donor_id, name, url in
        peer_funders.legal_donations().filter(organization=org).values_list("donor_id", "source_name", "source_url")
        if not is_excluded_source(name, url)
    }
    return label, [
        {**f, "funded_self": f["donor_id"] in own} for f in funders if donor_rules.is_sellable_name(f["name"])
    ]


def rows_for(org: Organization) -> tuple[str, list[list]] | None:
    """回（比較的領域名稱, CSV 每家一列）；沒辦法比回 None。"""
    found = funders_for(org)
    if found is None:
        return None
    label, funders = found
    ubns = dict(Donor.objects.filter(pk__in=[f["donor_id"] for f in funders]).values_list("pk", "ubn"))
    site = settings.SITE_URL.rstrip("/")
    return label, [
        [
            f["name"], ubns.get(f["donor_id"], ""), f["type_label"], f["org_count"], "是" if f["recent"] else "否",
            "" if f["median_amount"] is None else f["median_amount"], "是" if f["funded_self"] else "",
            f"{site}/donors/{f['donor_id']}",
        ]
        for f in funders
    ]


def sample() -> dict | None:
    """介紹頁的範例：固定一個組織、只給最前面幾家。做不出來回 None，頁面整段不出。"""
    org = Organization.objects.filter(ubn=SAMPLE_UBN).only("id", "ubn", "name").first()
    found = funders_for(org) if org else None
    if not found or not found[1]:
        return None
    fields = ("donor_id", "name", "type_label", "org_count", "recent", "median_amount")
    return {
        "org": {"ubn": org.ubn, "name": org.name},
        "field_label": found[0],
        "funders": [{k: f[k] for k in fields} for f in found[1][:SAMPLE_SIZE]],
    }


def _cell(value):
    """試算表會把 = + - @ 開頭的格子當公式跑。"""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def to_csv(rows: list[list]) -> bytes:
    """Excel 直接打開不亂碼（UTF-8 加 BOM）；統一編號的前導零用 ="…" 保住。"""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(HEADERS)
    for row in rows:
        cells = [_cell(v) for v in row]
        if cells[1]:
            cells[1] = f'="{cells[1]}"' if str(cells[1]).isdigit() else cells[1]
        writer.writerow(cells)
    return out.getvalue().encode("utf-8-sig")
