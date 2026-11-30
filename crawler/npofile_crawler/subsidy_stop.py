"""衛福部「社福人員勞動申訴及溝通平臺」違規停止補助名單（LK-67）。

受補助單位薪資未全額給付或薪資回捐，查獲屬實起停止補助 1～5 年並公布名稱。
網站是伺服器輸出的 HTML：查詢頁拿 `SYNCHRONIZER_TOKEN` → 一般表單 POST `taSearch`（`isOver=1` 連停補期間已過的也列）
→ 從結果表格取每筆明細頁編號 → 讀明細頁。勾了 `isOver` 的結果表格沒有公告單位與事由，所以每筆都讀明細頁（欄位齊全）。
名單只有名稱、沒有統編：照 LK-37 名稱比對，名稱像非營利組織或對得上站上組織才收；對不上的統編空白、進審核清單。
2026-11-30 實測含過期共 7 筆，robots.txt 404（沒有限制），不需要無頭瀏覽器。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from datetime import date

from bs4 import BeautifulSoup

from .grants import OrgMatcher
from .http import PoliteClient
from .items import Item
from .labor import COMPANY_RE, NPO_NAME_RE

KEY = "mohw_subsidy_stop"
SITE = "https://socialcom.mohw.gov.tw/swalPublic/front/"
INDEX_URL = SITE + "taIndex"
SEARCH_URL = SITE + "taSearch"
VIEW_URL = SITE + "taView/{id}"
SOURCE_NAME = "衛生福利部社福人員勞動申訴及溝通平臺 違規停止補助名單"
PAGE_SIZE = 100

TOKEN_RE = re.compile(r'name="SYNCHRONIZER_TOKEN"\s+value="([^"]+)"')
VIEW_ID_RE = re.compile(r"taView/(\d+)")
CJK_DATE_RE = re.compile(r"(\d{2,3})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")


def _text(node) -> str:
    return " ".join(node.get_text(" ", strip=True).split()) if node is not None else ""


def cjk_date(text: str) -> date | None:
    """「112年04月27日」→ 2023-04-27；解析不了回 None。"""
    m = CJK_DATE_RE.search(text or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def roc_display(d: date | None) -> str:
    return f"{d.year - 1911}/{d.month:02d}/{d.day:02d}" if d else ""


def token(html: str) -> str:
    m = TOKEN_RE.search(html)
    if not m:
        raise RuntimeError("停止補助名單查詢頁找不到 SYNCHRONIZER_TOKEN（網站可能改版）")
    return m.group(1)


def view_ids(html: str) -> list[str]:
    """結果表格裡每筆「檢視」連結的明細編號（照出現順序、去重）。"""
    seen: list[str] = []
    for vid in VIEW_ID_RE.findall(html):
        if vid not in seen:
            seen.append(vid)
    return seen


def parse_view(html: str, vid: str) -> dict | None:
    """明細頁 → 一筆資料；找不到單位名稱（網站改版或空頁）回 None。"""
    soup = BeautifulSoup(html, "html.parser")
    name = _text(soup.select_one("p.item-name"))
    if not name:
        return None
    period = soup.select("p.period-date span.period-date")
    start = cjk_date(_text(period[0])) if period else None
    end = cjk_date(_text(period[-1])) if len(period) > 1 else None
    rule = next((t for p in soup.find_all("p") if "不再給予補助" in (t := _text(p))), "")
    return {
        "id": vid,
        "name": name,
        "county": _text(soup.select_one("p.item-place")).replace("台", "臺"),
        "reason": _text(soup.select_one("p.item-reason")),
        "found_on": cjk_date(_text(soup.select_one("p.item-date"))),
        "authority": _text(soup.select_one("p.unit-name")),
        "announced_on": cjk_date(_text(soup.select_one("p.unit-date"))),
        "stop_from": start,
        "stop_to": end,
        "rule": rule,
    }


def to_item(row: dict, ubn: str) -> Item:
    period = "～".join(x for x in (roc_display(row["stop_from"]), roc_display(row["stop_to"])) if x)
    reason = row["reason"] or "違規"
    content = f"停止補助：{reason}" + (f"；停止補助期間 {period}" if period else "")
    announced = f"公告日期 {roc_display(row['announced_on'])}" if row["announced_on"] else ""
    return Item(
        kind="penalty",
        ubn=ubn,
        external_id=f"{KEY}-{row['id']}",
        source_url=VIEW_URL.format(id=row["id"]),
        data={
            "category": "subsidy_stop",
            "org_name": row["name"],
            "county": row["county"],
            "authority": row["authority"],
            "decided_on": row["found_on"],
            "announced_on": row["announced_on"],
            "stop_from": row["stop_from"],
            "stop_to": row["stop_to"],
            "content": content,
            "reason": "\n".join(x for x in (announced, row["rule"]) if x),
        },
    )


def to_items(rows: Iterable[dict], matcher: OrgMatcher) -> Iterator[Item]:
    """名稱像非營利組織或對得上站上組織才收（診所、公司不收）。"""
    for row in rows:
        hit = matcher.match(row["name"])
        if hit is None and (not NPO_NAME_RE.search(row["name"]) or COMPANY_RE.search(row["name"])):
            continue
        yield to_item(row, hit[0] if hit else "")


def search(client: PoliteClient) -> str:
    page = client.get(INDEX_URL)
    form = {
        "SYNCHRONIZER_TOKEN": token(page.text), "SYNCHRONIZER_URI": "/swalPublic/front/taIndex",
        "unitName": "", "cntcode": "", "foundDt1": "", "foundDt2": "", "_isOver": "", "isOver": "1",
        "offset": "0", "limit": str(PAGE_SIZE),
    }
    return client.post(SEARCH_URL, data=form, headers={"Referer": INDEX_URL}).text


def fetch(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = (),
          listed: list[int] | None = None) -> Iterator[Item]:
    """查一次（含過期）、每筆讀明細頁。limit 算的是 Item 數；listed[0] 記名單有幾筆（給 crawl 判斷網站是不是改版）。"""
    ids = view_ids(search(client))
    if len(ids) >= PAGE_SIZE:
        raise RuntimeError(f"停止補助名單超過 {PAGE_SIZE} 筆，要改成翻頁")
    if listed is not None:
        listed[0] += len(ids)
    matcher = OrgMatcher(orgs)

    def rows() -> Iterator[dict]:
        for vid in ids:
            row = parse_view(client.get(VIEW_URL.format(id=vid)).text, vid)
            if row is None:
                raise RuntimeError(f"停止補助明細頁 {vid} 讀不到單位名稱（網站可能改版）")
            yield row

    for count, item in enumerate(to_items(rows(), matcher)):
        if limit is not None and count >= limit:
            return
        yield item
