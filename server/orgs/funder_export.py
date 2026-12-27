"""付費版「捐過同類組織的企業名單」匯出（LK-354）：管理員在後台匯出 CSV，手動寄給買家。

誰算同類、哪些捐款算數，全部照 `peer_funders`（LK-120），這裡不另寫。多做的只有一件：
販售的名單只含企業與法人、不含任何個人姓名，所以再篩一次名稱（`donor_rules.is_sellable_name`）。
"""

from __future__ import annotations

import csv
import io

from django.conf import settings

from . import donor_rules, peer_funders
from .models import Donor, Organization

HEADERS = (
    "名稱", "統一編號", "類型", "捐過幾個同類組織", "近3年有捐同類組織", "常見一筆金額（元）",
    "也捐過貴組織", "本站紀錄頁面",
)


def rows_for(org: Organization) -> tuple[str, list[list]] | None:
    """回傳（比較的領域名稱, 每家一列）；這個組織沒辦法比（沒有分類、同類太少）回 None。"""
    data = peer_funders.for_org(org, full=True)
    if data is None:
        return None
    funders = next((g["funders"] for g in data["groups"] if g["key"] == peer_funders.PRIVATE), [])
    funders = [f for f in funders if donor_rules.is_sellable_name(f["name"])]
    ubns = dict(Donor.objects.filter(pk__in=[f["donor_id"] for f in funders]).values_list("pk", "ubn"))
    site = settings.SITE_URL.rstrip("/")
    rows = [
        [
            f["name"], ubns.get(f["donor_id"], ""), f["type_label"], f["org_count"], "是" if f["recent"] else "否",
            "" if f["median_amount"] is None else f["median_amount"], "是" if f["funded_self"] else "",
            f"{site}/donors/{f['donor_id']}",
        ]
        for f in funders
    ]
    return data["field"]["label"], rows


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
