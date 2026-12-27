"""組織自己官網按月公開的捐款徵信（LK-353）：目前只有弘能家園，首頁「捐款徵信」每月一份 PDF。

隱私與比對規則沿用 LK-118（worldvision）：名稱像法人、而且對得到站上組織或財政部營業人名冊的列才往下游傳；
個人、對不到的在這裡就丟，不存、不寫進紀錄。
年月以每筆捐款的日期為準（官網有幾個月放錯檔、表頭打錯：111 年 6 月那份其實是 7 月的內容）；表頭不是「每月捐款明細」的檔（例：捐物明細，沒有金額）不讀。
「勸募徵信」是衛福部勸募專案的同一筆錢，站上已有總額，不讀。
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from . import annual_donors, orgsite, worldvision
from .http import PoliteClient
from .items import Item, money

log = logging.getLogger(__name__)

SOURCE_NAME = "組織官網按月捐款徵信"


@dataclass(frozen=True)
class Site:
    ubn: str
    url: str  # 列出各月份檔案的頁面


SITES = (Site("40934105", "https://hvtainan.org.tw/"),)  # 財團法人台南市私立荷園社會福利慈善事業基金會附設弘能家園

FILES_RE = re.compile(r"window\.HN_DON\s*=\s*(\{.*?\})\s*;\s*$", re.M | re.S)
HEADING_RE = re.compile(r"每月捐款明細\s*(\d{3})\s*年\s*(\d{1,2})\s*月")
SEQ_RE = re.compile(r"^\d{6}$")  # 流水編號：有它的才是一筆捐款
DATE_RE = re.compile(r"^(\d{3})/(\d{1,2})/\d{1,2}$")
WRAP_MAX = 8  # 名稱太長折到下一行的尾巴最多幾個字（「會福利推展協會」）；再長的是頁首之類
AMOUNT_RE = re.compile(r"^(?:\d{1,3}(?:,\d{3})+|\d+)$")


def file_urls(html: str) -> list[str]:
    """頁面上各月份的捐款徵信檔（只看 donate：捐物、勸募不讀）。"""
    m = FILES_RE.search(html)
    if not m:
        return []
    years = json.loads(m.group(1)).get("donate") or {}
    return [url for year in sorted(years) for _, url in sorted(years[year].items(), key=lambda x: int(x[0]))]


def parse(lines: Iterable[list[str]]) -> tuple[int, int, list[tuple[str, int]]] | None:
    """一份檔的文字列 →（民國年, 月, 名稱像法人的（名稱, 金額））；不是每月捐款明細回 None。"""
    lines = [[t.strip() for t in line if t.strip()] for line in lines]
    heading = next((m for line in lines[:6] if (m := HEADING_RE.search("".join(line)))), None)
    if not heading:
        return None
    records: list[list] = []  # [名稱, 金額]
    months: Counter = Counter()
    open_row = False  # 上一行是一筆捐款：緊接著只有一格文字的行是它折下去的名稱
    for line in lines:
        seq = next((i for i, t in enumerate(line) if SEQ_RE.match(t)), None)
        if seq is None:
            if open_row and len(line) == 1 and len(line[0]) <= WRAP_MAX and not any(c.isdigit() for c in line[0]):
                records[-1][0] += line[0]
            open_row = False
            continue
        open_row = False
        rest = []
        for i, t in enumerate(line):
            if d := DATE_RE.match(t):
                months[(int(d.group(1)), int(d.group(2)))] += 1
            elif i != seq:  # 只拿掉流水編號：沒加千分位的六位數金額（130000）長得一樣
                rest.append(t)
        at = next((i for i, t in enumerate(rest) if AMOUNT_RE.match(t)), None)
        if not at:  # 沒有金額，或金額前面沒有名稱
            continue
        records.append(["".join(rest[:at]), money(rest[at]) or 0])
        open_row = True
    year, month = months.most_common(1)[0][0] if months else (int(heading.group(1)), int(heading.group(2)))
    return year, month, [(name, amount) for name, amount in records if worldvision.legal_looking(name)]


def _pdf_text(data: bytes) -> Iterator[list[str]]:
    for _page, _y, line in annual_donors.pdf_page_lines(data):
        yield [cell[2] for cell in line]


def fetch(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = (),
          have: Iterable[str] = (), since_roc: int | None = None, listed: list[int] | None = None,
          registry: worldvision.RegistryLookup | None = None) -> Iterator[Item]:
    """一個月一筆 Item（只含留下的法人列）。limit：最多讀幾份檔。have：讀過的檔（編號＝統編＋網址雜湊），不再下載。"""
    done, orgs = set(have), list(orgs)
    robots = orgsite._RobotsByHost(client)
    read = 0
    for site in SITES:
        if not robots.file_allowed(site.url):
            log.info("monthly_statements: robots.txt disallows %s", site.url)
            continue
        urls = file_urls(client.get(site.url).text)
        if listed is not None:
            listed[0] += len(urls)
        months = []  # (編號, 檔案網址, 民國年, 月, 法人列)
        for url in urls:
            uid = f"{site.ubn}:{orgsite.url_id(url)}"
            if uid in done or (limit is not None and read >= limit) or not robots.file_allowed(url):
                continue
            read += 1
            try:
                parsed = parse(_pdf_text(client.get(url).content))
            except Exception as exc:  # 一份檔壞掉不影響其他；下次重抓
                log.warning("monthly_statements: %s failed: %s", url, type(exc).__name__)
                continue
            if parsed and (since_roc is None or parsed[0] >= since_roc):
                months.append((uid, url, *parsed))
        if not months:
            continue
        # 所有月份的名稱一起對一次名冊（營業人名冊約 66 MB，不要每個月下載一次）
        names = [(name, 0) for m in months for name, _ in m[4]]
        lookup = registry or worldvision.registry_from_fia(client)
        matched = {r["name"]: r for r in worldvision.match_rows(names, orgs, lookup, self_ubn=site.ubn)}
        for uid, url, year, month, rows in months:
            kept = []
            for name, amount in rows:
                if hit := matched.get(name):
                    kept.append({**hit, "amount": amount})
            yield Item(
                kind=worldvision.KIND, ubn=site.ubn, source_url=url, external_id=uid,
                data={"year": year + 1911, "month": month,
                      "donated_on": worldvision.month_end(year + 1911, month), "complete": True, "rows": kept},
            )
