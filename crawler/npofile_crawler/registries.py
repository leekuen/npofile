"""主管機關名冊與電子發票捐贈碼（LK-32）。兩份都是政府資料開放平臺上整份下載的 CSV，每月檢查一次。

- 教育部主管教育財團法人基本資料（dataset 117679，ws.moe.edu.tw，cp950）：一家一列、沒有統編，
  名稱對組織照補助的規則（grants.OrgMatcher：正規化後完全相同且唯一）。對不上的照樣回傳（統編留空），
  後端記下不顯示，管理員可在後台手動指定組織。
- 受捐贈機關或團體捐贈碼清單（dataset 31868，dataset.einvoice.nat.gov.tw，UTF-8 BOM）：有統編，直接對。

教育部名冊上的董事長、執行長、聯絡人姓名／職稱／電話／電子郵件一律不讀進來（票：不存個人姓名與聯絡方式）。

內政部三份名冊（LK-191），同樣整份下載、每月檢查一次，只補站上已有的組織：
- 全國宗教資訊系統資料-寺廟（dataset 8203，temple.xml）：約 1/4 有統編。有統編的只用統編對（統編不在組織名冊就不顯示，
  不退回去比名稱）；沒統編的用名稱，且整份名冊上同名的只有這一間（「福德祠」這種同名很多間的不連）、
  組織所在縣市也跟寺廟的行政區相同才連（寺廟名稱常跨縣市重複，名冊沒統編的那間多半不是財政部名冊上同名的那間）。
- 全國宗教資訊系統資料-基金會（dataset 8205，Foundation.xml）、全國性人民團體名冊（dataset 13603，CSV）：沒有統編，用名稱。
  全國性人民團體名冊的名稱多半沒寫「社團法人」，LK-240 起加上法人字樣後全站唯一也算（grants.OrgMatcher loose_prefix）。
負責人、理事長、電話、地址、座標一律不讀進來。
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import date, datetime
from xml.etree.ElementTree import iterparse

from .grants import DATASET_API, DATASET_PAGE, OrgMatcher, normalize
from .http import PoliteClient
from .items import Item, money

MOE_DATASET = 117679
MOE_NAME = "教育部主管教育財團法人基本資料"
MOE_AUTHORITY = "教育部"
EINVOICE_DATASET = 31868
EINVOICE_NAME = "財政部電子發票受捐贈機關或團體捐贈碼清單"

# 只讀這些欄；名冊上其他欄（董事長、執行長、聯絡人、地址、成立背景…）不讀
MOE_HEADERS = {
    "基金會名稱": "name",
    "設立許可文號": "permit_no",
    "西元年": "y",
    "月份": "m",
    "日": "d",
    "許可設立財產總額(元)": "permitted_assets",
    "最新法人登記證書之財產總額/基金(元)": "registered_assets",
    "成立宗旨": "purpose",
    "主要業務": "main_business",
    "服務對象": "service_targets",
    "主要業務類別": "business_category",
    "基金會狀態": "status",
}
EINVOICE_HEADERS = {
    "受捐贈機關或團體名稱": "name",
    "捐贈碼": "code",
    "受捐贈機關或團體簡稱": "short_name",
    "受捐贈機關或團體統編": "ubn",
    "縣市": "county",
}


def _header(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").lstrip("﻿")).replace("（", "(").replace("）", ")")


def _rows(text: str, headers: dict[str, str]) -> Iterator[dict[str, str]]:
    index: dict[str, int] | None = None
    for cells in csv.reader(io.StringIO(text)):
        if index is None:
            found = {headers[_header(c)]: i for i, c in enumerate(cells) if _header(c) in headers}
            if "name" in found:
                index = found
            continue
        if not any(c.strip() for c in cells):
            continue
        yield {k: (cells[i].strip() if i < len(cells) else "") for k, i in index.items()}


def decode_moe(data: bytes) -> str:
    """教育部的檔是 Big5（cp950）；之後若改成 UTF-8 也認。"""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp950", errors="replace")


def _founded(row: dict) -> date | None:
    try:
        return date(int(row.get("y", "")), int(row.get("m", "")), int(row.get("d", "")))
    except ValueError:
        return None


def parse_moe(text: str) -> Iterator[dict]:
    for row in _rows(text, MOE_HEADERS):
        name = " ".join(row["name"].split())
        if not name:
            continue
        yield {
            "authority": MOE_AUTHORITY,
            "name": name,
            "permit_no": row.get("permit_no", ""),
            "founded_on": _founded(row),
            "permitted_assets": money(row.get("permitted_assets", "")),
            "registered_assets": money(row.get("registered_assets", "")),
            "purpose": row.get("purpose", ""),
            "main_business": row.get("main_business", ""),
            "service_targets": row.get("service_targets", ""),
            "business_category": row.get("business_category", ""),
            "status": row.get("status", ""),
        }


def registry_id(authority: str, name: str) -> str:
    """名冊上同一家用名稱認（教育部名冊的設立許可文號有空白、重複，不能當編號）。"""
    key = f"{authority}|{normalize(name)}"
    return "reg-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]


def moe_items(rows: Iterable[dict], matcher: OrgMatcher, data_date: date | None) -> Iterator[Item]:
    for row in rows:
        ubn = _matched_ubn(matcher, row["name"])
        yield Item(
            kind="registry",
            ubn=ubn,
            external_id=registry_id(row["authority"], row["name"]),
            source_url=DATASET_PAGE.format(id=MOE_DATASET),
            data={**row, "data_date": data_date},
        )


def parse_einvoice(text: str) -> Iterator[Item]:
    for row in _rows(text.lstrip("﻿"), EINVOICE_HEADERS):
        code = row.get("code", "").strip()
        ubn = re.sub(r"\D", "", row.get("ubn", ""))
        if not code:
            continue
        if ubn and len(ubn) < 8:
            ubn = ubn.zfill(8)
        yield Item(
            kind="einvoice",
            ubn=ubn if len(ubn) == 8 else "",
            external_id=code,
            source_url=DATASET_PAGE.format(id=EINVOICE_DATASET),
            data={
                "code": code,
                "name": " ".join(row["name"].split()),
                "short_name": row.get("short_name", "").strip(),
                "county": row.get("county", "").strip(),
            },
        )


def _matched_ubn(matcher: OrgMatcher, name: str) -> str:
    hit = matcher.match(name)
    # 「某某附設某某」不是名冊上的那一家：只認名稱直接對到的
    return hit[0] if hit and not hit[1] else ""


def _meta(client: PoliteClient, dataset: int) -> dict:
    return client.get(DATASET_API.format(id=dataset)).json()["result"]


def _csv_url(meta: dict) -> str:
    for d in meta.get("distribution", []):
        if (d.get("resourceFormat") or "").upper() == "CSV" and d.get("resourceDownloadUrl"):
            return d["resourceDownloadUrl"]
    raise ValueError("資料集裡找不到 CSV 檔")


def meta_date(meta: dict) -> date | None:
    try:
        return datetime.strptime((meta.get("modifiedDate") or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def fetch_moe(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = ()) -> Iterator[Item]:
    meta = _meta(client, MOE_DATASET)
    text = decode_moe(client.get(_csv_url(meta)).content)
    for i, item in enumerate(moe_items(parse_moe(text), OrgMatcher(orgs), meta_date(meta))):
        if limit is not None and i >= limit:
            return
        yield item


def fetch_einvoice(client: PoliteClient, limit: int | None = None) -> Iterator[Item]:
    meta = _meta(client, EINVOICE_DATASET)
    text = client.get(_csv_url(meta)).content.decode("utf-8-sig", errors="replace")
    for i, item in enumerate(parse_einvoice(text)):
        if limit is not None and i >= limit:
            return
        yield item


# ── 內政部（LK-191） ───────────────────────────────────────────────────────

TEMPLE_DATASET = 8203
TEMPLE_NAME = "全國宗教資訊系統資料-寺廟"
TEMPLE_URL = "https://religion.moi.gov.tw/Report/temple.xml"
# 檔案沒有主管機關欄（寺廟多由縣市政府登記，但檔上看不出是哪一層）：照票寫登錄的系統，不從行政區推測
TEMPLE_AUTHORITY = "內政部全國宗教資訊系統登錄"
RELIGIOUS_FOUNDATION_DATASET = 8205
RELIGIOUS_FOUNDATION_NAME = "全國宗教資訊系統資料-基金會"
RELIGIOUS_FOUNDATION_URL = "https://religion.moi.gov.tw/Report/Foundation.xml"
NATIONAL_GROUP_DATASET = 13603
NATIONAL_GROUP_NAME = "全國性人民團體名冊"
MOI_AUTHORITY = "內政部"


def _xml_records(data: bytes, tag: str) -> Iterator[dict[str, str]]:
    """一筆一個 <tag>，子元素名稱就是欄名（中文）。只回傳要的欄，其他（負責人、電話、地址、座標）丟掉。"""
    for _, el in iterparse(io.BytesIO(data)):
        if el.tag != tag:
            continue
        yield {child.tag: " ".join((child.text or "").split()) for child in el}
        el.clear()


def _ubn(text: str) -> str:
    digits = re.sub(r"\D", "", text or "")
    if not digits or len(digits) > 8:
        return ""
    return digits.zfill(8)  # 名冊上有些統編少了開頭的 0（7 碼）


def parse_temples(data: bytes) -> Iterator[dict]:
    for r in _xml_records(data, "OpenData_3"):
        name = r.get("寺廟名稱", "")
        if not name:
            continue
        yield {
            "authority": TEMPLE_AUTHORITY,
            "name": name,
            "temple_no": r.get("編號", ""),
            "religion": r.get("教別", ""),
            "registration": r.get("登記別", ""),
            "ubn": _ubn(r.get("統一編號", "")),
            "county": r.get("行政區", ""),  # 只拿來比對，不存
        }


def parse_religious_foundations(data: bytes) -> Iterator[dict]:
    for r in _xml_records(data, "OpenData_5"):
        name = r.get("基金會名稱", "")
        if name:
            yield {"authority": MOI_AUTHORITY, "name": name}


GROUP_HEADERS = {"協會名稱": "name", "Name": "name", "成立日期": "founded", "Date_of_Establishment": "founded"}


def roc_date(text: str) -> date | None:
    """民國年月日（「1040412」或「820319」，年 2～3 碼）。"""
    text = (text or "").strip()
    if not text.isdigit() or len(text) not in (6, 7):
        return None
    try:
        return date(int(text[:-4]) + 1911, int(text[-4:-2]), int(text[-2:]))
    except ValueError:
        return None


def parse_national_groups(text: str) -> Iterator[dict]:
    """第一列英文欄名、第二列中文欄名，兩種都認；中文那列被當成資料時（名稱＝「協會名稱」）跳過。"""
    for row in _rows(text.lstrip("\ufeff"), GROUP_HEADERS):
        name = " ".join(row["name"].split())
        if not name or name in GROUP_HEADERS:
            continue
        yield {"authority": MOI_AUTHORITY, "name": name, "founded_on": roc_date(row.get("founded", ""))}


def _county(text: str) -> str:
    return (text or "").strip().replace("台", "臺")


def moi_items(rows: Iterable[dict], matcher: OrgMatcher, dataset: int, data_date: date | None,
              cities: dict[str, str] | None = None) -> Iterator[Item]:
    """有統編的列只用統編（統編不在組織名冊就留空、不比名稱）；沒統編的，整份名冊上同名的只有這一列才比名稱
    （有統編的同名列也算在內）。給了 cities（統編 → 組織所在縣市）時，名稱對到的組織縣市要跟列上的 county 相同。"""
    rows = list(rows)
    names = Counter(normalize(r["name"]) for r in rows)
    for row in rows:
        if row.get("ubn"):
            ubn = row["ubn"] if row["ubn"] in matcher.ubns else ""
            via = "ubn"
        elif names[normalize(row["name"])] == 1:
            ubn = _matched_ubn(matcher, row["name"])
            if ubn and cities is not None and _county(cities.get(ubn, "")) != _county(row.get("county", "")):
                ubn = ""
            via = "name"
        else:
            ubn, via = "", ""
        external_id = f"temple-{row['temple_no']}" if row.get("temple_no") else registry_id(row["authority"], row["name"])
        data = {k: v for k, v in row.items() if k not in ("temple_no", "ubn")}  # 縣市留著給受贈方核對（LK-240）
        yield Item(
            kind="registry",
            ubn=ubn,
            external_id=external_id,
            source_url=DATASET_PAGE.format(id=dataset),
            data={**data, "registry_ubn": row.get("ubn", ""), "matched_via": via if ubn else "", "data_date": data_date},
        )


def _file_url(meta: dict, fmt: str, fallback: str = "") -> str:
    for d in meta.get("distribution", []):
        if (d.get("resourceFormat") or "").upper() == fmt and d.get("resourceDownloadUrl"):
            return d["resourceDownloadUrl"]
    if fallback:
        return fallback
    raise ValueError(f"資料集裡找不到 {fmt} 檔")


def _limited(items: Iterator[Item], limit: int | None) -> Iterator[Item]:
    for i, item in enumerate(items):
        if limit is not None and i >= limit:
            return
        yield item


def fetch_temples(client: PoliteClient, limit: int | None = None,
                  orgs_city: Iterable[tuple[str, str, str]] = ()) -> Iterator[Item]:
    meta = _meta(client, TEMPLE_DATASET)
    data = client.get(_file_url(meta, "XML", TEMPLE_URL)).content
    orgs, cities = [], {}
    for ubn, name, city in orgs_city:
        orgs.append((ubn, name))
        cities[ubn] = city or ""
    items = moi_items(parse_temples(data), OrgMatcher(orgs), TEMPLE_DATASET, meta_date(meta), cities)
    yield from _limited(items, limit)


def fetch_religious_foundations(client: PoliteClient, limit: int | None = None,
                                orgs: Iterable[tuple[str, str]] = ()) -> Iterator[Item]:
    meta = _meta(client, RELIGIOUS_FOUNDATION_DATASET)
    data = client.get(_file_url(meta, "XML", RELIGIOUS_FOUNDATION_URL)).content
    rows = parse_religious_foundations(data)
    yield from _limited(moi_items(rows, OrgMatcher(orgs), RELIGIOUS_FOUNDATION_DATASET, meta_date(meta)), limit)


def fetch_national_groups(client: PoliteClient, limit: int | None = None,
                          orgs: Iterable[tuple[str, str]] = ()) -> Iterator[Item]:
    meta = _meta(client, NATIONAL_GROUP_DATASET)
    text = client.get(_file_url(meta, "CSV")).content.decode("utf-8-sig", errors="replace")
    rows = parse_national_groups(text)
    # 名冊名稱多半沒寫「社團法人」（LK-240）：加上法人字樣後全站唯一也算對到；名冊自己寫了法人類別的照舊要完全相同
    matcher = OrgMatcher(orgs, loose_prefix=True)
    yield from _limited(moi_items(rows, matcher, NATIONAL_GROUP_DATASET, meta_date(meta)), limit)
