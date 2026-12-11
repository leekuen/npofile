"""一起夢想公益協會 510.org.tw 的每月款項使用報告（LK-287）。

一起夢想（社團法人台灣一起夢想公益協會，31894406）不另外做年報，每個月公開款項使用與工作報告。
列表在 `/credit-investment?agencyName=…`（分頁 `&page=N`），每一筆是
「2026年10月份【社團法人台灣一起夢想公益協會|支持一起夢想運作】＋款項使用報告連結」，
連到 `/credit-investment/<編號>` 那個月的報告頁。robots.txt 全部允許，每秒 1 個請求。

只收連結（document 項目，系列＝專案名、月份），不收報告內文、捐款芳名錄、金額
（金額已含在衛福部勸募實募，見 docs/research/LK-269 第 6 節）。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import quote

from .http import PoliteClient
from .items import Item

BASE = "https://510.org.tw"
OWN_UBN = "31894406"
OWN_AGENCY = "一起夢想"
SOURCE_NAME = "台灣一起夢想公益協會"
MAX_PAGES = 20

log = logging.getLogger(__name__)

LI_RE = re.compile(r"<li[^>]*>(.*?)</li>", re.S)
MONTH_RE = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月份")
# 【社團法人台灣一起夢想公益協會|支持一起夢想運作】：直線後面是專案（系列）名稱
SERIES_RE = re.compile(r"【[^】|]*\|+([^】|]+)】")
REPORT_RE = re.compile(r'href="(https://510\.org\.tw/credit-investment/(\d+))"[^>]*>\s*款項使用報告')
PAGE_RE = re.compile(r"[?&]amp;page=(\d+)|[?&]page=(\d+)")


@dataclass(frozen=True)
class MonthlyReport:
    year: int  # 西元
    month: int
    series: str
    url: str

    @property
    def roc_year(self) -> int:
        return self.year - 1911

    @property
    def title(self) -> str:
        return f"{self.year} 年 {self.month} 月 款項使用與工作報告（{self.series}）"


def list_url(agency: str = OWN_AGENCY, page: int = 1) -> str:
    url = f"{BASE}/credit-investment?agencyName={quote(agency)}"
    return url if page == 1 else f"{url}&page={page}"


def parse_reports(html: str) -> list[MonthlyReport]:
    """列表頁上每一筆有「款項使用報告」連結的月報（保持頁面順序）；沒有報告連結的（只有芳名錄）略過。"""
    start = html.find("credit-table")
    body = html[start:] if start >= 0 else html
    out: list[MonthlyReport] = []
    for li in LI_RE.findall(body):
        text = re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", li))
        month = MONTH_RE.search(text)
        series = SERIES_RE.search(text)
        report = REPORT_RE.search(li)
        if not (month and series and report):
            continue
        m = int(month.group(2))
        if not 1 <= m <= 12:
            continue
        out.append(MonthlyReport(int(month.group(1)), m, series.group(1).strip(), report.group(1)))
    return out


def last_page(html: str) -> int:
    """分頁連結裡最大的頁碼（沒有分頁＝1）。"""
    pages = [int(a or b) for a, b in PAGE_RE.findall(html)]
    return max(pages, default=1)


def fetch_own_reports(client: PoliteClient, since_year: int = 2022) -> Iterator[MonthlyReport]:
    """一起夢想自己的月報，西元 since_year 年以後的；同一個報告網址只給一次。"""
    seen: set[str] = set()
    first = client.get(list_url()).text
    pages = min(last_page(first), MAX_PAGES)
    for page in range(1, pages + 1):
        html = first if page == 1 else client.get(list_url(page=page)).text
        rows = parse_reports(html)
        log.info("一起夢想月報第 %s／%s 頁：%s 筆", page, pages, len(rows))
        for r in rows:
            if r.year >= since_year and r.url not in seen:
                seen.add(r.url)
                yield r


def to_item(r: MonthlyReport, found_on: str = "") -> Item:
    """寫進報告文件（OrgDocument kind=work）的 document 項目；series、month 讓組織頁把同年同系列收合成一行。"""
    return Item(
        kind="document",
        ubn=OWN_UBN,
        data={"year": r.roc_year, "doc_kind": "work", "title": r.title, "url": r.url,
              "found_on": found_on or list_url(), "series": r.series, "month": r.month},
        source_url=r.url,
        external_id=r.url.rsplit("/", 1)[-1],
    )
