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
DROP_BANK = "bank"
# 受贈方是銀行、郵局：是匯款手續費記在捐贈科目下（實際資料：同一家分行 50 列、每列 30 元），不是公益捐贈
BANK_RE = re.compile(r"銀行|郵局|郵政|信用合作社|農會信用部|漁會信用部")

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
        if BANK_RE.search(recipient):
            stats[DROP_BANK] += 1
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
TOWNSHIP, DISTRICT = "township", "district"  # LK-231


def role_of(election: str) -> str:
    """選舉名稱推身分：立法委員→立委；直轄市長、縣（市）長→縣市長；直轄市議員、縣（市）議員→議員；
    鄉鎮市長（含縣轄市長補選）→township；直轄市區長→district（LK-231）；總統、民意代表、村里長等→other。"""
    e = unicodedata.normalize("NFKC", election or "")
    if "立法委員" in e:
        return LEGISLATOR
    if re.search(r"(直轄市|縣\(市\)|縣|市)議員", e) and "代表" not in e:
        return COUNCILOR
    kind = e.split("年", 1)[-1] if re.match(r"\d{2,3}年", e) else e
    if "代表" not in kind and not re.search(r"村|里長", kind):
        if "區長" in kind:
            return DISTRICT
        if (re.search(r"鄉\(鎮、市\)長|[鄉鎮][鄉鎮]?長", kind)
                or re.search(r"縣.{1,3}市市?長", kind) and not kind.startswith("直轄市")):
            return TOWNSHIP
    if re.search(r"直轄市市?長|縣\(市\)長|.{2}[縣市][縣市]?長選舉", e) and not re.search(r"[鄉鎮區]", e.split("年")[-1][:4]):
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


# ── 中選會候選人名單：不在名冊上的申報人，找出他是哪一屆、哪一區、哪個黨、有沒有當選 ──────────

# 政治獻金的選舉名稱 → 中選會的選舉類別與屆別（總統、立委用「第幾任／屆」，其他用民國年）
PRESIDENT_TERM = {105: 14, 109: 15, 113: 16, 117: 17}
LEGISLATOR_TERM = {105: 9, 109: 10, 113: 11, 117: 12}
SIX_CITIES = ("臺北市", "新北市", "桃園市", "臺中市", "臺南市", "高雄市")


def cec_target(election: str) -> tuple[str, int] | None:
    """「107年直轄市議員選舉」→（"T1", 107）；補選、對不到的回 None。"""
    e = unicodedata.normalize("NFKC", election or "").replace("台", "臺")
    m = re.match(r"(\d{2,3})年(.+)", e)
    if not m or "補選" in e:
        return None
    year, kind = int(m.group(1)), m.group(2)
    if "總統" in kind:
        return ("P0", PRESIDENT_TERM[year]) if year in PRESIDENT_TERM else None
    if "立法委員" in kind:
        return ("L0", LEGISLATOR_TERM[year]) if year in LEGISLATOR_TERM else None
    if "代表" in kind:
        return ("R1" if "區民" in kind else "R2", year)
    if "村" in kind or "里長" in kind:
        return ("V0", year)
    if "議員" in kind:
        return ("T1", year) if "直轄市" in kind or kind.startswith(SIX_CITIES) else ("T2", year)
    if "區長" in kind:
        return ("D1", year)
    if re.search(r"[鄉鎮]|\(鎮、市\)", kind):
        return ("D2", year)
    if "長" in kind:
        return ("C1", year) if "直轄市" in kind or kind.startswith(SIX_CITIES) else ("C2", year)
    return None


def _fold_tai(text: str) -> str:
    return unicodedata.normalize("NFKC", text).replace("台", "臺").strip()


@dataclass(frozen=True)
class Candidate:
    name: str
    area: str  # 中選會開票檔的縣市（總統、不分區是「全國」）
    party: str
    won: bool


def parse_candidates(data: dict, county: str = "") -> list[Candidate]:
    """中選會開票檔 → 候選人。縣市層的檔每列只寫選區（「第08選舉區」），縣市由呼叫端從區域清單帶進來。"""
    out = []
    for rows in data.values():
        for x in rows:
            name = unicodedata.normalize("NFKC", x.get("cand_name") or "")
            m = re.match(r"[一-鿿‧．·]+", name)
            if not m:
                continue
            area = (x.get("area_name") or "").strip()
            if county and not area.startswith(county):
                area = county + area
            out.append(Candidate(m.group(0), area, (x.get("party_name") or "").strip(),
                                 bool((x.get("is_victor") or "").strip())))
    return out


CEC_PAGE = "https://db.cec.gov.tw/ElecTable/Election"


class CandidateLookup:
    """依選舉逐次下載中選會候選人名單（含落選人；同一場只抓一次）。抓不到的選舉當成沒有名單，不中斷匯入。"""

    BASE = "https://db.cec.gov.tw/static/elections"

    def __init__(self, client: PoliteClient):
        self.client = client
        self.cache: dict[tuple[str, int], list[Candidate]] = {}

    def _json(self, url: str):
        import json

        resp = self.client.get(url)
        resp.raise_for_status()
        return json.loads(resp.content.decode("utf-8-sig"))

    def candidates(self, subject: str, session: int) -> list[Candidate]:
        key = (subject, session)
        if key in self.cache:
            return self.cache[key]
        out: list[Candidate] = []
        try:
            themes = [t for a in self._json(f"{self.BASE}/list/ELC_{subject}.json") for t in a.get("theme_items", [])]
            for t in themes:
                if t.get("session") != session or not t.get("has_data"):
                    continue
                path = f"ELC/{subject}/{t.get('legislator_type_id') or '00'}/{t['theme_id']}"
                level = t.get("data_level")
                if level in ("N", "C"):
                    files = [(f"{self.BASE}/data/tickets/{path}/{level}/00_000_00_000_0000.json", "")]
                else:  # A（選區）或 D（鄉鎮市區，LK-231：鄉鎮市長、區長）：一個縣市一份
                    level = "D" if level == "D" else "A"
                    areas = self._json(f"{self.BASE}/data/areas/{path}/C/00_000_00_000_0000.json")["00_000_00_000_0000"]
                    files = [(f"{self.BASE}/data/tickets/{path}/{level}/{a['prv_code']}_{a['city_code']}_00_000_0000.json",
                              _fold_tai(a.get("area_name") or "")) for a in areas]
                for f, county in files:
                    try:
                        out += parse_candidates(self._json(f), county)
                    except Exception:  # 個別縣市檔壞掉：少那一縣市，其他照用
                        continue
        except Exception:
            out = []
        self.cache[key] = list({(c.name, c.area): c for c in out}.values())
        return self.cache[key]

    def find(self, name: str, election: str, area: str = "") -> Candidate | None:
        """這場選舉裡叫這個名字的候選人；有縣市就要縣市對得上；剛好一位才回，否則 None。"""
        target = cec_target(election)
        if target is None:
            return None
        same = [c for c in self.candidates(*target) if c.name == name]
        county = unicodedata.normalize("NFKC", area or "").replace("台", "臺")[:3]
        if county:
            local = [c for c in same if c.area.startswith(county)]
            same = local or [c for c in same if c.area in ("", "全國")]
        return same[0] if len(same) == 1 else None


def candidate_label(election: str, area: str, won: bool) -> str:
    """對得到候選人名單時的稱呼：「107年高雄市議員當選人」「111年彰化縣長參選人」「113年立委參選人」。

    落選不寫「落選」，寫「參選人」。職稱從選舉名稱來；名稱是通稱（直轄市議員、縣(市)長）時補上縣市。
    """
    e = unicodedata.normalize("NFKC", election or "").replace("台", "臺")
    m = re.match(r"(\d{2,3})年", e)
    year = f"{m.group(1)}年" if m else ""
    kind = re.sub(r"^(\d{2,3})年|選舉$", "", e)
    county = unicodedata.normalize("NFKC", area or "").replace("台", "臺")[:3]
    if role_of(e) == LEGISLATOR:
        office = "立委"
    elif "總統" in kind:
        office = "總統"
    elif "村(里)長" in kind:
        office = "村里長"
    elif kind.startswith("鄉(鎮、市)"):
        office = "鄉鎮市民代表" if "代表" in kind else "鄉鎮市長"
    elif kind.startswith(("直轄市", "縣(市)")):
        office = f"{county}{'議員' if '議員' in kind else '長'}" if county else kind.removeprefix("直轄市")
    else:
        office = re.sub(r"([縣市鄉鎮區])\1長$", r"\1長", kind)  # 彰化縣縣長→彰化縣長、古坑鄉鄉長→古坑鄉長
    return f"{year}{office}{'當選人' if won else '參選人'}"
