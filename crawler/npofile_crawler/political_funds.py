"""政治獻金賸餘捐贈公益團體（LK-226）：監察院登錄在 data.gov.tw 的「賸餘政治獻金會計報告書」。

來源與邊界（票 LK-226〈逼問紀錄〉〈邊界〉）：
- 先讀 data.gov.tw 全目錄 CSV，只挑「提供機關＝監察院、名稱含『賸餘政治獻金會計報告書』、下載網址全都在
  ardata 下載 API 底下」的資料集。
- **只打目錄上列出的下載網址**：不自己組 ardata 網址、不碰 ardata 網站頁面（網站有驗證碼頁，不繞過）。
  download_gifts() 只接受 Dataset.urls 裡的網址，其他一律拒絕（測試有證明）。
- 授權：政府資料開放授權條款第 1 版，顯示時註明出處。

zip 裡的 expenditures.csv（UTF-8 BOM）只收「收支科目」＝「捐贈教育、文化、公益、慈善機構或團體支出」的列；
身分證字號、地址、電話一律不回傳；支出對象看起來是個人的列整列不收（條件確認第 4 條）。
這個模組不碰資料庫：抓下來、解析成 Gift 交給後端。
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from urllib.parse import parse_qs, urlsplit

from .http import PoliteClient

CATALOG_URL = "https://data.gov.tw/datasets/export/csv"
DATASET_PAGE = "https://data.gov.tw/dataset/{id}"
DOWNLOAD_PREFIX = "https://ardata.cy.gov.tw/api/v1/Search/download?"
DATASET_KEYWORD = "賸餘政治獻金會計報告書"
PROVIDER = "監察院"
SOURCE_LABEL = "監察院政治獻金公開查閱平臺（政府資料開放授權條款第 1 版）"

GIFT_SUBJECT = "捐贈教育、文化、公益、慈善機構或團體支出"
EXPENDITURES = "expenditures.csv"
CATALOG_MAX_BYTES = 200 * 1024 * 1024  # 全目錄約 70 MB，留餘裕
ZIP_MAX_BYTES = 64 * 1024 * 1024  # 一個縣市的 zip 目前最大約幾 MB

# 丟掉原因（統計用）
DROP_PERSON, DROP_BAD_DATE, DROP_BAD_AMOUNT = "person", "bad_date", "bad_amount"

# 支出對象名稱有這些字樣就當團體（條件確認第 4 條）
ORG_WORDS = (
    "協會", "基金會", "學校", "社區", "宮", "廟", "寺", "堂", "教會", "會", "社", "院", "所", "園", "中心", "團", "隊",
    "學", "校", "國小", "國中", "高中", "大學", "幼兒", "醫院", "館", "局", "處", "部", "公所", "政府", "村", "里",
    "殿", "壇", "庵", "之家", "家園", "班", "站", "室", "組", "公司", "法人", "聯盟", "促進", "委員",
)
_PERSON_NAME = re.compile(r"[一-鿿]{2,4}")
_PERSONAL_ID = re.compile(r"[A-Z][12890]\d{8}")  # 身分證、居留證的樣子
_UBN = re.compile(r"\d{8}")


@dataclass(frozen=True)
class Dataset:
    id: str
    name: str
    urls: tuple[str, ...]
    updated: str  # 目錄的「詮釋資料更新時間」；變了就重抓

    @property
    def page_url(self) -> str:
        return DATASET_PAGE.format(id=self.id)


@dataclass(frozen=True)
class Gift:
    dataset_id: str
    dataset_name: str
    declarant: str  # 擬參選人
    election: str  # 選舉名稱（例「113年立法委員選舉」）
    area: str  # 下載網址上的選舉區域（縣市；總統選舉是空字串）
    report: str  # 申報序號（例「第2次賸餘」）
    gift_date: date
    recipient: str  # 支出對象（原文）
    ubn: str  # 8 碼統編；沒有或不是統編的是空字串
    amount: int  # 元
    purpose: str  # 支出用途
    occurrence: int = 1  # 同一資料集裡第幾筆一模一樣的列（防重覆用的唯一鍵的一部分）


# ── 目錄 ─────────────────────────────────────────────────────────────


def parse_catalog(text: str) -> tuple[list[Dataset], Counter]:
    """data.gov.tw 全目錄 CSV → 賸餘會計報告書資料集。用欄名找欄位（欄序變了也讀得到）。"""
    csv.field_size_limit(1 << 30)
    stats: Counter = Counter()
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    header = next(reader, [])
    col = {name.strip(): i for i, name in enumerate(header)}
    try:
        i_id, i_name, i_urls, i_org = col["資料集識別碼"], col["資料集名稱"], col["資料下載網址"], col["提供機關"]
    except KeyError as exc:
        raise ValueError(f"data.gov.tw 目錄少了欄位 {exc}") from exc
    i_updated = col.get("詮釋資料更新時間")
    out: list[Dataset] = []
    for row in reader:
        if len(row) <= max(i_id, i_name, i_urls, i_org) or DATASET_KEYWORD not in row[i_name]:
            continue
        if row[i_org].strip() != PROVIDER:
            stats["other_provider"] += 1
            continue
        urls = tuple(u.strip() for u in row[i_urls].split(";") if u.strip())
        if not urls or not all(u.startswith(DOWNLOAD_PREFIX) for u in urls):
            stats["foreign_url"] += 1  # 有任何一個網址不在 ardata 下載 API 底下，整個資料集不碰
            continue
        updated = row[i_updated].strip() if i_updated is not None and i_updated < len(row) else ""
        out.append(Dataset(row[i_id].strip(), row[i_name].strip(), urls, updated))
    stats["datasets"] = len(out)
    return out, stats


def fetch_catalog(client: PoliteClient) -> tuple[list[Dataset], Counter]:
    resp = client.get(CATALOG_URL, max_bytes=CATALOG_MAX_BYTES)
    return parse_catalog(resp.content.decode("utf-8-sig"))


# ── 支出明細 ──────────────────────────────────────────────────────────


def roc_date(text: str) -> date | None:
    """民國 YYYMMDD（1140302）→ date；也吃 6 碼（990302）。格式不對回 None。"""
    s = re.sub(r"\D", "", text or "")
    if len(s) not in (6, 7):
        return None
    try:
        return date(int(s[:-4]) + 1911, int(s[-4:-2]), int(s[-2:]))
    except ValueError:
        return None


def amount(text: str) -> int | None:
    s = (text or "").replace(",", "").strip()
    try:
        value = round(float(s))
    except ValueError:
        return None
    return value if value > 0 else None


def ubn_of(text: str) -> str:
    """只留剛好 8 碼數字的統編；身分證字號等其他東西一律回空字串（不回傳、不存）。"""
    s = unicodedata.normalize("NFKC", text or "").strip()
    return s if _UBN.fullmatch(s) else ""


def looks_like_person(name: str, id_text: str) -> bool:
    """支出對象像個人：沒有統編，而且（名字是 2～4 個中文字、沒有團體字樣，或身分欄是身分證字號）。"""
    if ubn_of(id_text):
        return False
    name = unicodedata.normalize("NFKC", name or "").strip()
    if any(w in name for w in ORG_WORDS):
        return False
    if _PERSON_NAME.fullmatch(name.replace("‧", "").replace("・", "")):
        return True
    return bool(_PERSONAL_ID.fullmatch(unicodedata.normalize("NFKC", id_text or "").strip().upper()))


def area_of(url: str) -> str:
    """下載網址上的 ElectionArea（縣市）；只讀目錄給的網址，不拿來組新網址。"""
    return (parse_qs(urlsplit(url).query).get("ElectionArea") or [""])[0].strip()


def parse_expenditures(text: str, dataset: Dataset, area: str = "") -> tuple[list[Gift], Counter]:
    """expenditures.csv → 公益捐贈列。用欄名找欄位；身分證、地址、電話不進 Gift。"""
    stats: Counter = Counter()
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    out: list[Gift] = []
    for row in reader:
        row = {(k or "").strip(): (v or "").strip() for k, v in row.items() if k}
        if row.get("收支科目") != GIFT_SUBJECT:
            continue
        stats["rows"] += 1
        recipient, id_text = row.get("捐贈者／支出對象", ""), row.get("身分證／統一編號", "")
        if looks_like_person(recipient, id_text):
            stats[DROP_PERSON] += 1
            continue
        d = roc_date(row.get("交易日期", ""))
        if d is None:
            stats[DROP_BAD_DATE] += 1
            continue
        money = amount(row.get("支出金額", ""))
        if money is None:
            stats[DROP_BAD_AMOUNT] += 1
            continue
        out.append(Gift(
            dataset_id=dataset.id, dataset_name=dataset.name, declarant=row.get("擬參選人／政黨", ""),
            election=row.get("選舉名稱", ""), area=area, report=row.get("申報序號／年度", ""), gift_date=d,
            recipient=recipient, ubn=ubn_of(id_text), amount=money, purpose=row.get("支出用途", ""),
        ))
    return out, stats


def read_zip(content: bytes, dataset: Dataset, area: str = "") -> tuple[list[Gift], Counter]:
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        names = {n.rsplit("/", 1)[-1]: n for n in z.namelist()}
        if EXPENDITURES not in names:
            return [], Counter(no_expenditures=1)
        return parse_expenditures(z.read(names[EXPENDITURES]).decode("utf-8-sig"), dataset, area)


def number_occurrences(gifts: Iterable[Gift]) -> list[Gift]:
    """同一資料集裡一模一樣的列（同一天捐同一個對象同樣金額兩次）編第 1、2…筆，存檔時才不會被當成重覆。"""
    seen: Counter = Counter()
    out = []
    for g in gifts:
        key = (g.dataset_id, g.area, g.declarant, g.election, g.report, g.gift_date, g.recipient, g.amount)
        seen[key] += 1
        out.append(Gift(**{**g.__dict__, "occurrence": seen[key]}))
    return out


def download_gifts(client: PoliteClient, dataset: Dataset, urls: Iterable[str] | None = None) -> tuple[list[Gift], Counter]:
    """逐一下載資料集的 zip（PoliteClient 有間隔）。只打 dataset.urls 裡的網址，其他一律拒絕。"""
    stats: Counter = Counter()
    gifts: list[Gift] = []
    for url in dataset.urls if urls is None else urls:
        if url not in dataset.urls or not url.startswith(DOWNLOAD_PREFIX):
            raise ValueError(f"不在 data.gov.tw 目錄上的網址，不打：{url}")
        resp = client.get(url, max_bytes=ZIP_MAX_BYTES)
        found, s = read_zip(resp.content, dataset, area_of(url))
        stats.update(s)
        stats["zips"] += 1
        gifts += found
    return number_occurrences(gifts), stats


# ── 選舉名稱 → 身分 ────────────────────────────────────────────────────

LEGISLATOR, MAYOR, COUNCILOR, OTHER = "legislator", "mayor", "councilor", "other"


def role_of(election: str) -> str:
    """選舉名稱推身分：立法委員→立委；直轄市長、縣（市）長→縣市長；直轄市議員、縣（市）議員→議員；
    總統、鄉鎮市長、民意代表、村里長等→other。名冊（LK-227）只有前三種。"""
    e = unicodedata.normalize("NFKC", election or "")
    if "立法委員" in e:
        return LEGISLATOR
    if re.search(r"(直轄市|縣\(市\)|縣|市)議員", e) and "代表" not in e:
        return COUNCILOR
    if re.search(r"直轄市市?長|縣\(市\)長", e):
        return MAYOR
    return OTHER


def office_label(election: str, area: str) -> str:
    """不在名冊上的申報人在前台的稱呼（「立委參選人」「臺中市議員參選人」「總統參選人」）。"""
    e = unicodedata.normalize("NFKC", election or "")
    role = role_of(e)
    if role == LEGISLATOR:
        return "立委參選人"
    if role == COUNCILOR:
        return f"{area}議員參選人"
    if role == MAYOR:
        return f"{area}長參選人" if area else "縣市長參選人"
    for word, label in (("總統", "總統參選人"), ("村(里)長", "村里長參選人"), ("民代表", "民意代表參選人"),
                        ("市長補選", "鄉鎮市長參選人"), ("鄉(鎮、市)長", "鄉鎮市長參選人"), ("區長", "區長參選人")):
        if word in e:
            return label
    return "參選人"


def all_gifts(client: PoliteClient, datasets: Iterable[Dataset]) -> Iterator[tuple[Dataset, list[Gift], Counter]]:
    for ds in datasets:
        gifts, stats = download_gifts(client, ds)
        yield ds, gifts, stats
