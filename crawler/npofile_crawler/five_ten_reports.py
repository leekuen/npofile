"""一起夢想代募款的微型社福：每月款項使用報告的金額（LK-271）。

列表在徵信查詢 `/credit-investment?year=YYYY&month=MM&page=N`（每頁 50 筆，2021 年 1 月起），一筆是
「2026年10月份【機構名稱】款項使用報告」，機構名稱連到 `/donations/<類別>/<統編>`；已結束合作的沒有連結、沒有統編，
改用名稱對站上的組織（台／臺同字、不看空白與括號、有沒有「社團法人」都算同名，要唯一）。
同一機構同一個月只有一份報告（2026-12-26 掃過全部 10,603 份）。報告頁有兩種寫法：

- 2022 年到 2025 年 3 月：「本月（定期定額）募得金額」「目前（總）剩餘金額」，支出是自由文字、不讀。
- 2025 年 4 月起：「本月補助款／本月支出／本月餘款／總累計餘款」。補助款會寫「捐款 21,500 元＋填補 64,500 元＝86,000 元」，
  填補是一起夢想替募不足的機構補上的錢，不是捐款人給這家的，分開存。

2021 年的寫法不固定，只存連結。讀不出來的欄位留空，不填 0。故事內容、支出明細文字都不存（裡面有個案的名字）。
一起夢想自己的兩個專案（支持全台微型社福、支持一起夢想運作）沿用 LK-287，存成工作報告、不讀金額。
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import date

import httpx
from bs4 import BeautifulSoup

from . import five_ten
from .five_ten_agencies import AGENCY_RE, CORPORATION, MAX_PAGES, NAME_RE, list_url
from .http import PoliteClient
from .items import Item

FIRST_MONTH = (2021, 1)
READ_FROM_YEAR = 2022  # 這年以前只存連結

log = logging.getLogger(__name__)

NUMBER = r"[-－−]?\s*[\d０-９][\d,，０-９]*"
AMOUNT_RE = re.compile(rf"({NUMBER})\s*元")
PART_RE = re.compile(rf"([^\d０-９＝=元]*?)({NUMBER})\s*元")
TO_ASCII = str.maketrans("０１２３４５６７８９－−，＝", "0123456789--,=")


@dataclass(frozen=True)
class Row:
    year: int
    month: int
    report_id: str
    name: str
    ubn: str = ""

    @property
    def url(self) -> str:
        return f"{five_ten.BASE}/credit-investment/{self.report_id}"


@dataclass(frozen=True)
class Amounts:
    raised: int | None = None         # 本月捐款
    topped_up: int | None = None      # 一起夢想填補（2025 年 4 月起才有這一項；沒寫＝0）
    spent: int | None = None          # 本月支出（跟餘款對得起來才存）
    balance: int | None = None        # 本月餘款
    total_balance: int | None = None  # 累計餘款


def parse_rows(html: str) -> tuple[list[Row], int]:
    """列表頁上有款項使用報告的，與這一頁總共幾筆（判斷有沒有下一頁）。一起夢想自己的不在裡面。"""
    start = html.find("credit-table")
    items = [li for li in five_ten.LI_RE.findall(html[start:] if start >= 0 else html) if five_ten.MONTH_RE.search(li)]
    out = []
    for li in items:
        text = re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", li))
        month, name, report = five_ten.MONTH_RE.search(text), NAME_RE.search(text), five_ten.REPORT_RE.search(li)
        if not (month and name and report) or five_ten.SERIES_RE.search(text) or not 1 <= int(month.group(2)) <= 12:
            continue
        link = AGENCY_RE.search(li)
        out.append(Row(int(month.group(1)), int(month.group(2)), report.group(2), name.group(1), link.group(2) if link else ""))
    return out, len(items)


def _lines(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return [t for line in soup.get_text("\n").split("\n") if (t := re.sub(r"\s+", " ", line).strip())]


def _number(text: str) -> int:
    return int(re.sub(r"[,\s]", "", text.translate(TO_ASCII)))


def _block(lines: list[str], start: str, end: str) -> str | None:
    """從標題 start 到標題 end 之前的文字；沒有 start 回 None。標題要自己一行（可以接說明的括號或冒號），
    故事裡「本月支出很多……」這種句子不算。"""
    for i, line in enumerate(lines):
        if m := re.match(rf"{start}\s*(?:（[^）]*）)?\s*(?:[:：]|$)", line):
            parts = [line[m.end():]]
            for later in lines[i + 1:]:
                if re.match(end, later):
                    break
                parts.append(later)
            return "\n".join(parts).strip()
    return None


def _result(text: str | None) -> int | None:
    """一段算式的結果：有等號取最後一個等號後面的，沒有等號就要剛好只有一個金額；其他情況不猜。"""
    if not text:
        return None
    found = AMOUNT_RE.findall(text.translate(TO_ASCII).rsplit("=", 1)[-1])
    return _number(found[0]) if len(found) == 1 else None


def _income(text: str | None) -> tuple[int | None, int | None]:
    """（捐款, 填補）。寫了合計就要對得起來；有不認得的項目（不是捐款也不是填補）不猜是哪一種。這兩種情況兩個都留空。"""
    if not text:
        return None, None
    left, *right = text.translate(TO_ASCII).split("=")
    parts = [(label.strip(" \n:：+＋"), _number(n)) for label, n in PART_RE.findall(left)]
    if not parts or any(label and "捐款" not in label and "填補" not in label for label, _ in parts):
        return None, None
    topped_up = sum(n for label, n in parts if "填補" in label)
    raised = sum(n for label, n in parts if "填補" not in label)
    if right and _result("=" + right[-1]) != raised + topped_up:
        return None, None
    if not right and len(parts) > 1:
        return None, None
    return raised, topped_up


def parse_amounts(html: str) -> Amounts:
    lines = _lines(html)
    if (income := _block(lines, "本月補助款", "本月支出")) is not None:
        raised, topped_up = _income(income)
        balance = _result(_block(lines, "本月餘款", "截至本月底"))
        total = next((m.group(1) for line in lines if (m := re.search(r"總累計餘款.*?[:：]\s*(.*元)", line))), None)
        # 一行一個項目，金額在最後（「25人*22天*60元=33,000元：14,100元」）
        items = [found[-1] for line in (_block(lines, "本月支出", "本月餘款") or "").split("\n")
                 if (found := AMOUNT_RE.findall(line.translate(TO_ASCII)))]
        spent = sum(map(_number, items)) if items else None
        if None in (raised, topped_up, spent, balance) or raised + topped_up - spent != balance:
            spent = None
        return Amounts(raised, topped_up, spent, balance, _result(total))
    raised, _ = _income(_block(lines, "本月(?:定期定額)?募得金額", "上個月募得金額使用"))
    return Amounts(raised=raised, total_balance=_result(_block(lines, "目前總?剩餘金額", "剩餘金額預計")))


def _key(name: str) -> str:
    return re.sub(r"[\s「」『』（）()]", "", name).replace("臺", "台").removeprefix(CORPORATION)


def _months(today: date, since: date | None) -> Iterator[tuple[int, int]]:
    """這個月往回，到 since 那個月（沒給就到 2021 年 1 月）。"""
    year, month = today.year, today.month
    first = max(FIRST_MONTH, (since.year, since.month)) if since else FIRST_MONTH
    while (year, month) >= first:
        yield year, month
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)


def _amounts(client: PoliteClient, row: Row) -> Amounts:
    if row.year < READ_FROM_YEAR:
        return Amounts()
    try:
        return parse_amounts(client.get(row.url).text)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (404, 410):  # 列表還在、報告頁拿掉了：只存連結，不讓整輪一直失敗
            return Amounts()
        raise


def fetch(client: PoliteClient, limit: int | None = None, report_orgs: Mapping[str, str] | None = None,
          have: Collection[str] = frozenset(), since_date: date | None = None, listed: list[int] | None = None,
          unmatched: list[str] | None = None, today: date | None = None) -> Iterator[Item]:
    """report_orgs：{統編: 名稱}，站上收錄的組織；對不上的不開報告頁，統編或名稱記進 unmatched。have：收過的報告編號。
    since_date：只看這一天所在月份以後的列表（以前完整讀完過一次才會給）。新的月份先，limit 算報告份數。
    讀不到的報告先跳過、把其他的讀完，最後整輪算失敗：下次會再看全部列表，只補沒收到的。"""
    orgs = report_orgs or {}
    by_name: dict[str, set[str]] = defaultdict(set)
    for ubn, name in orgs.items():
        by_name[_key(name)].add(ubn)
    done, broken, in_a_row, missing = 0, [], 0, {}
    for year, month in _months(today or date.today(), since_date):
        for page in range(1, MAX_PAGES + 1):
            url = list_url(year, month, page)
            html = client.get(url).text
            rows, total = parse_rows(html)
            if listed is not None:
                listed[0] += total
            for own in five_ten.parse_reports(html):
                if own.year >= READ_FROM_YEAR and own.url.rsplit("/", 1)[-1] not in have:
                    yield five_ten.to_item(own, found_on=url)
            for row in rows:
                same = by_name.get(_key(row.name), set())
                ubn = row.ubn or (next(iter(same)) if len(same) == 1 else "")
                if ubn == five_ten.OWN_UBN:  # 一起夢想自己的走上面那一段，金額已含在衛福部勸募實募，不做月報
                    continue
                if ubn not in orgs:
                    missing[row.ubn or row.name] = None
                    continue
                if row.report_id in have:
                    continue
                if limit is not None and done >= limit:
                    return
                try:
                    a = _amounts(client, row)
                except Exception as exc:
                    log.warning("一起夢想月報讀不到：%s（%s）", row.url, exc)
                    broken.append(row.report_id)
                    in_a_row += 1
                    if in_a_row >= 5:  # 連續讀不到才是網站有問題；零星幾份壞的不擋後面的
                        raise
                    continue
                done += 1
                in_a_row = 0
                yield Item("agency_report", ubn, {"year": row.year, "month": row.month, "raised": a.raised, "topped_up": a.topped_up,
                                                  "spent": a.spent, "balance": a.balance, "total_balance": a.total_balance},
                           source_url=row.url, external_id=row.report_id)
            if total < 50:
                break
    if unmatched is not None:
        unmatched += list(missing)
    if broken:
        raise RuntimeError(f"{len(broken)} 份月報讀不到，下次再抓：{'、'.join(broken)}")
