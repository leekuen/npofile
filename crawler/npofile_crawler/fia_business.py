"""財政部「全國營業(稅籍)登記資料集」裡的財團法人、社團法人（LK-62）。

有營業稅籍的財團法人（例：國巨基金會出版書籍、富邦文教基金會製作節目）登記在營業人名冊，
不在「非營利事業機關團體資料集」（fia.py）裡；企業捐贈公告的受贈對象常是這些基金會。
這裡只挑名稱有「財團法人／社團法人」的營業人建成組織，附設單位、分支、門市、個人獨資都不收。
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Iterator

from .http import PoliteClient
from .items import Item

SOURCE_URL = "https://eip.fia.gov.tw/data/BGMOPEN1.zip"
SOURCE_PAGE = "https://data.gov.tw/dataset/9400"
SOURCE_NAME = "財政部全國營業(稅籍)登記資料集（財團法人、社團法人）"

UBN_RE = re.compile(r"^\d{8}$")
LEGAL_RE = re.compile(r"(?:財團|社團)法人")
ATTACHED_RE = re.compile(r"附設|附屬")
# 法人底下的營業單位：上層組織不在站上時，靠字尾認
UNIT_SUFFIX_RE = re.compile(r"(?:營業部|販賣部|學用品部|租賃部|營運部|職工福利社|發票專用|分事務所|\(福利社\))$")
CITY_RE = re.compile(r"^(..[縣市])")
MIN_PARENT_LEN = 6  # 上層組織名稱至少這麼長才拿來比字首（太短會誤判，例：「財團法人」本身）

# 欄位：營業地址,統一編號,總機構統一編號,營業人名稱,資本額,設立日期,組織別名稱,…
ADDRESS, UBN, HQ_UBN, NAME, _CAPITAL, _FOUNDED, ORG_KIND = range(7)


def key(name: str) -> str:
    return re.sub(r"\s+", "", name or "").replace("臺", "台").replace("（", "(").replace("）", ")")


def city_of(address: str) -> str:
    m = CITY_RE.match(re.sub(r"\s+", "", address or ""))
    return m.group(1).replace("臺北縣", "新北市") if m else ""


def legal_rows(rows: Iterable[list[str]]) -> Iterator[list[str]]:
    """名稱有財團法人／社團法人、不是分支（有總機構統編）、不是獨資、不是附設單位的列。"""
    for row in rows:
        if len(row) <= ORG_KIND:
            continue
        row = [c.strip() for c in row]
        if not UBN_RE.match(row[UBN]) or not LEGAL_RE.search(row[NAME]):
            continue
        if row[HQ_UBN] or row[ORG_KIND] == "獨資" or ATTACHED_RE.search(row[NAME]):
            continue
        if UNIT_SUFFIX_RE.search(key(row[NAME])):
            continue
        yield row


def to_items(rows: Iterable[list[str]], orgs: Iterable[tuple[str, str]], limit: int | None = None) -> Iterator[Item]:
    """站上已有的統編、站上已有同名組織（同一個組織的另一個統編）、名稱以站上或名冊裡另一個組織的全名開頭
    （「X基金會台中分事務所」「X基金會中山店」）的都不收。"""
    site = {ubn: key(name) for ubn, name in orgs if ubn and name}
    site_names = set(site.values())
    candidates = [r for r in legal_rows(rows) if r[UBN] not in site and key(r[NAME]) not in site_names]
    known = site_names | {key(r[NAME]) for r in candidates}
    count = 0
    for row in candidates:
        name = key(row[NAME])
        if any(name[:i] in known for i in range(MIN_PARENT_LEN, len(name))):
            continue
        yield Item(
            kind="org",
            ubn=row[UBN],
            data={"name": row[NAME], "city": city_of(row[ADDRESS]), "status": "active"},
            source_url=SOURCE_PAGE,
        )
        count += 1
        if limit and count >= limit:
            return


def csv_rows(data: bytes) -> Iterator[list[str]]:
    """壓縮檔裡的 CSV（約 300 MB）逐列讀，不整份解開到記憶體。"""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(name) as fh:
            yield from csv.reader(io.TextIOWrapper(fh, encoding="utf-8-sig", errors="replace", newline=""))


def fetch(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = ()) -> Iterator[Item]:
    data = client.get(SOURCE_URL, timeout=600).content
    yield from to_items(csv_rows(data), list(orgs), limit=limit)
