"""一起夢想代募款的微型社福：機構頁上的年度財報、名稱與介紹（LK-270）。

一起夢想（510.org.tw）替約 300 家微型社福代募款，每家一頁 `/donations/<類別>/<統編>`，頁面下方固定有
「點此查看114年度財報，包含「餘絀及稅額計算表」及「資產負債表」」兩個 PDF 連結，多數還有一段機構介紹。
機構清單從徵信查詢（`/credit-investment?year=YYYY&month=MM&page=N`，月份要補零、每頁 50 筆）最近兩個有資料的月份取；
捐款列表頁一次只露出十幾家，不能用。robots.txt 全部允許，每秒 1 個請求。

- 財報只存連結；數字由官網來源（orgsite）每晚讀「收到還沒讀的報告」時一起讀，挑有收支的餘絀及稅額計算表。
- 團體類型只替站上空白的補，而且只認名稱寫「社團法人」開頭的。頁面上的字號「社團字」只代表人民團體立案、不代表是法人，
  不拿來判斷；頁尾的「立案字號」是一起夢想自己的，更不能用。
- 介紹只有整理過（summarizer）才送，沒整理的不會顯示，送了反而擋住下次。
不收故事、目標與已募得金額、芳名錄。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date

from bs4 import BeautifulSoup

from . import five_ten, mission
from .http import PoliteClient
from .items import Item

ORIGIN = "five_ten"
LIST_MONTHS = 2       # 機構清單取最近幾個有資料的月份
LOOK_BACK_MONTHS = 5  # 最多往回找幾個月
MAX_PAGES = 20
MAX_FAILS = 5         # 連續這麼多家讀不到就停，當成網站有問題

log = logging.getLogger(__name__)

AGENCY_RE = re.compile(r'href="(?:https://510\.org\.tw)?(/donations/[^"/]+/(\d{8}))"')
NAME_RE = re.compile(r"【([^】|]+)[^】]*】")
FINANCE_RE = re.compile(r"點此查看\s*(\d{2,3})\s*年度財報(.*?)</p>", re.S)
PDF_RE = re.compile(r'<a[^>]+href="(https://storage\.googleapis\.com/[^"]+\.pdf)"[^>]*>(.*?)</a>', re.S | re.I)
CORPORATION = "社團法人"


@dataclass(frozen=True)
class Agency:
    ubn: str
    name: str
    url: str


def list_url(year: int, month: int, page: int = 1) -> str:
    url = f"{five_ten.BASE}/credit-investment?year={year}&month={month:02d}"
    return url if page == 1 else f"{url}&page={page}"


def parse_agencies(html: str) -> tuple[list[Agency], int]:
    """列表頁上帶統編的機構，與這一頁總共幾筆（含沒帶統編的，用來判斷有沒有下一頁）。"""
    start = html.find("credit-table")
    rows = [li for li in five_ten.LI_RE.findall(html[start:] if start >= 0 else html) if five_ten.MONTH_RE.search(li)]
    out = []
    for li in rows:
        link = AGENCY_RE.search(li)
        name = NAME_RE.search(re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", li)))
        if link and name:
            out.append(Agency(link.group(2), name.group(1), five_ten.BASE + link.group(1)))
    return out, len(rows)


def recent_months(today: date, count: int = LOOK_BACK_MONTHS) -> list[tuple[int, int]]:
    first = today.year * 12 + today.month - 1
    return [((first - i) // 12, (first - i) % 12 + 1) for i in range(count)]


def list_agencies(client: PoliteClient, today: date) -> list[Agency]:
    """最近兩個有資料的月份列過的機構，一個統編一筆；一起夢想自己不算。"""
    found: dict[str, Agency] = {}
    months = 0
    for year, month in recent_months(today):
        total = 0
        for page in range(1, MAX_PAGES + 1):
            agencies, rows = parse_agencies(client.get(list_url(year, month, page)).text)
            total += rows
            for a in agencies:
                if a.ubn != five_ten.OWN_UBN:
                    found.setdefault(a.ubn, a)
            if rows < 50:
                break
        months += total > 0
        if months >= LIST_MONTHS:
            break
    return list(found.values())


def parse_reports(html: str) -> list[tuple[int, str, str]]:
    """（民國年度, 標題, PDF 網址）；頁面沒放財報回空的。"""
    out = []
    for year, body in FINANCE_RE.findall(html):
        for url, title in PDF_RE.findall(body):
            title = re.sub(r"<[^>]+>|\s+", "", title)
            if title:
                out.append((int(year), title, url))
    return out


def _bare(name: str) -> str:
    name = re.sub(r"[\s「」『』（）()]", "", name).replace("臺", "台")
    return name.removeprefix("關於").removeprefix(CORPORATION)


def parse_intro(html: str, name: str) -> str:
    """標題就是機構名稱（可以多「關於」、引號、法人字樣）的那一段；找不到回空字串。
    標題只是提到機構名稱的不算（「傳遞瑪潮關懷協會的關懷行動」「○○協會｜認識微型社福系列」都是故事或影片）。
    「關於」後面寫簡稱的（關於正念關懷協會）也算，簡稱要整段出現在機構名稱裡。"""
    full = _bare(name)
    for head in BeautifulSoup(html, "html.parser").select("p.module_title"):
        raw = re.sub(r"\s+", "", head.get_text())
        title = _bare(raw)
        if not title or not (title == full or (raw.startswith("關於") and len(title) >= 4 and title in full)):
            continue
        body = head.find_next_sibling(class_="article")  # 有的頁用 div、有的用 p 包內文
        if body is not None and "module_title" in body.get("class", []):
            body = None
        text = re.sub(r"\s+", " ", body.get_text(" ")).strip() if body else ""
        if len(text) >= mission.MIN_TEXT:
            return text[:mission.MAX_TEXT]
    return ""


def fetch(client: PoliteClient, limit: int | None = None, agency_orgs: Mapping[str, Mapping] | None = None,
          summarizer: mission.Summarizer | None = None, mission_seen: Mapping[str, str] | None = None,
          listed: list[int] | None = None, unmatched: list[str] | None = None, today: date | None = None) -> Iterator[Item]:
    """agency_orgs：{統編: {name, needs_type, needs_mission}}，站上收錄的組織；不在裡面的機構不讀，統編記進 unmatched。
    limit 算機構數。先讀完全部機構的財報與類型，再整理介紹（慢），時間到了被切斷時少的只會是介紹。"""
    orgs = agency_orgs or {}
    agencies = list_agencies(client, today or date.today())
    if listed is not None:
        listed[0] += len(agencies)
    known = [a for a in agencies if a.ubn in orgs]
    if unmatched is not None:
        unmatched += [a.ubn for a in agencies if a.ubn not in orgs]
    log.info("一起夢想機構 %s 家，站上有的 %s 家", len(agencies), len(known))
    intros: list[tuple[Agency, str]] = []
    fails = 0
    for a in known[:limit]:
        try:
            html = client.get(a.url).text
        except Exception as exc:
            fails += 1
            log.warning("一起夢想機構頁讀不到：%s（%s）", a.url, exc)
            if fails >= MAX_FAILS:
                raise
            continue
        fails = 0
        org = orgs[a.ubn]
        for year, title, url in parse_reports(html):
            yield Item("document", a.ubn, {"year": year, "doc_kind": "financial", "title": title, "url": url, "found_on": a.url},
                       source_url=a.url, external_id=url.rsplit("/", 1)[-1])
        if org["needs_type"] and (a.name.startswith(CORPORATION) or org["name"].startswith(CORPORATION)):
            yield Item("org", a.ubn, {"org_type": CORPORATION}, source_url=a.url, external_id="org_type")
        if summarizer is not None and org["needs_mission"] and (text := parse_intro(html, a.name)):
            if (mission_seen or {}).get(a.ubn) != mission.text_hash(text):
                intros.append((a, text))
    for a, text in intros:
        item = mission._item(a.ubn, a.name, text, ORIGIN, five_ten.SOURCE_NAME, a.url, summarizer)
        if item is not None and item.data.get("summary_method") == "claude":  # 額度用完只取得到第一句的不送，下次再整理
            yield item
