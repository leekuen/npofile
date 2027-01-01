"""衛福部長照機構裁處名冊（LK-350）：地方政府依長期照顧服務法第 47、47-1 條裁處、依法公布名稱的長照機構。

衛福部長照專區（1966.gov.tw）的公告頁附一份 PDF，各縣市的處分彙整成一張表，不定期更新（檔名帶日期、下載網址會換），
所以每次從公告頁找最新的連結。欄位：代碼、縣市、裁處日期、機構名稱、負責人姓名、違反法規、裁罰事由、罰鍰金額。
2027-01-01 實測 139 筆（2 頁），兩個主機的 robots.txt 都沒有限制。

人名一律不存：負責人姓名只用來把機構名稱、事由裡的同一個姓名換成○○○，parse 之後就丟掉；
錯誤訊息只寫頁碼與第幾列，不印格子裡的字（錯誤會進執行紀錄）。

讀表寧可整份失敗，不存讀歪的：看起來像資料列、卻有一格讀不出來就報錯。
只收名稱對得到站上組織的，和名稱像非營利組織但對不到的（統編空白、進審核清單）；公司、個人經營與未立案的不收。
"""

from __future__ import annotations

import hashlib
import html as html_lib
import io
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date

from .child_welfare import MASK, authority, match, scrub
from .grants import OrgMatcher
from .http import PoliteClient
from .items import Item
from .labor import COMPANY_RE, NPO_NAME_RE
from .subsidy_stop import cjk_date

KEY = "mohw_ltc_penalty"
SOURCE_NAME = "衛生福利部長照機構裁處名冊"
NOTICE_URL = "https://1966.gov.tw/LTC/cp-6443-84735-207.html"
LAW = "長期照顧服務法"

LINK_RE = re.compile(r"<a\b[^>]*>", re.I)
ATTR_RE = re.compile(r'(href|title)="([^"]*)"', re.I)
FILE_HOST = "https://www.mohw.gov.tw/"

# 欄位左界（pt；頁面 1190×842 橫式，2026-12-15 版實測）。罰鍰不用左界切：數字置中，位數多的會往左凸出
COL_COUNTY, COL_DATE, COL_NAME, COL_PERSON, COL_LAW, COL_REASON = 44, 66, 118, 437, 568, 597
LINE_TOLERANCE = 3.0  # 同一列各欄的基線最多差這麼多（列距 9）
CELL_GAP = 10.0  # 同一格裡字與字的空隙不會這麼大（實測最多 2.9）；罰鍰前至少空 80

CODE_RE = re.compile(r"\d{1,2}")
COUNTY_RE = re.compile(r"[一-鿿]{2}[縣市]")
DATE_RE = re.compile(r"\d{2,3}年\d{1,2}月\d{1,2}日")
LAW_RE = re.compile(r"第\d+條(?:第\d+項)?(?:[、,，及]第\d+條(?:第\d+項)?)*")
_AMOUNT = r"\d[\d,]*(?:\.\d+)?(?:萬(?:\d+[仟千])?|[仟千])?元"
FINE_RE = re.compile(rf"{_AMOUNT}(?:[及、,，]{_AMOUNT})*")
PAGE_NO_RE = re.compile(r"第\d+頁[，,]?共\d+頁")
FOOTER_START = "資料來源"


@dataclass(frozen=True)
class Glyph:
    """PDF 上的一個字：左右邊界與垂直中心（y 由下往上）。"""
    x0: float
    x1: float
    y: float
    text: str


@dataclass(frozen=True)
class Row:
    """一筆處分。沒有負責人姓名（parse 時用完就丟）。"""
    county: str
    decided_on: date
    name: str
    law: str  # 「第44條」
    reason: str
    fine: str


class LayoutChanged(RuntimeError):
    """名冊的版面跟認得的不一樣：整份不收，等人看。"""


# ── 公告頁 ───────────────────────────────────────────────────────────


def roster_url(page: str) -> str:
    """公告頁 → 最新名冊 PDF 的下載網址。要剛好一個、而且放在衛福部官網。"""
    found: list[str] = []
    for tag in LINK_RE.findall(page):
        attrs = {k.lower(): html_lib.unescape(v) for k, v in ATTR_RE.findall(tag)}
        title = attrs.get("title", "")
        if "裁處案件名冊" in title and ".pdf" in title.lower() and attrs.get("href") not in (None, *found):
            found.append(attrs["href"])
    if len(found) != 1 or not found[0].startswith(FILE_HOST):
        raise RuntimeError(f"長照裁處公告頁上的名冊連結有 {len(found)} 個，認不出要讀哪一份（網站可能改版）")
    return found[0]


# ── PDF ──────────────────────────────────────────────────────────────


def read_glyphs(data: bytes) -> list[list[Glyph]]:
    """PDF → 每頁的字與座標（空白不算）。"""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTChar, LTContainer

    def chars(node):
        for child in node:
            if isinstance(child, LTChar):
                yield child
            elif isinstance(child, LTContainer):
                yield from chars(child)

    return [[Glyph(c.x0, c.x1, (c.y0 + c.y1) / 2, c.get_text()) for c in chars(page) if c.get_text().strip()]
            for page in extract_pages(io.BytesIO(data))]


def _lines(glyphs: Iterable[Glyph]) -> list[list[Glyph]]:
    """由上往下分列，列內由左往右。"""
    lines: list[list[Glyph]] = []
    for g in sorted(glyphs, key=lambda g: -g.y):
        if lines and lines[-1][0].y - g.y < LINE_TOLERANCE:
            lines[-1].append(g)
        else:
            lines.append([g])
    return [sorted(line, key=lambda g: g.x0) for line in lines]


def _text(glyphs: Iterable[Glyph]) -> str:
    return "".join(g.text for g in glyphs)


def _has_gap(glyphs: list[Glyph]) -> bool:
    return any(b.x0 - a.x1 > CELL_GAP for a, b in zip(glyphs, glyphs[1:]))


def _split_fine(glyphs: list[Glyph]) -> tuple[str, str]:
    """事由與罰鍰：從最後一個大空隙切開。切不出來回兩個空字串。"""
    for i in range(len(glyphs) - 1, 0, -1):
        if glyphs[i].x0 - glyphs[i - 1].x1 > CELL_GAP:
            return _text(glyphs[:i]), _text(glyphs[i:])
    return "", ""


def _parse_line(line: list[Glyph]) -> Row | None:
    """一列 → 一筆處分；不是資料列回 None；像資料列但有一格讀不出來丟 ValueError（訊息只寫哪一欄）。"""
    def cell(left: float, right: float) -> list[Glyph]:
        return [g for g in line if left <= g.x0 < right]

    code, county, decided = (_text(cell(*c)) for c in ((0, COL_COUNTY), (COL_COUNTY, COL_DATE), (COL_DATE, COL_NAME)))
    law = _text(cell(COL_LAW, COL_REASON))
    if not (CODE_RE.fullmatch(code) or DATE_RE.fullmatch(decided) or LAW_RE.fullmatch(law)):
        return None
    name_cell, person_cell = cell(COL_NAME, COL_PERSON), cell(COL_PERSON, COL_LAW)
    reason, fine = _split_fine(cell(COL_REASON, float("inf")))
    day = cjk_date(decided) if DATE_RE.fullmatch(decided) else None
    checks = {
        "代碼": CODE_RE.fullmatch(code), "縣市": COUNTY_RE.fullmatch(county), "裁處日期": day,
        # 名稱格裡有大空隙＝隔壁的負責人姓名落進來了
        "機構名稱": name_cell and not _has_gap(name_cell), "負責人姓名": person_cell,
        "違反法規": LAW_RE.fullmatch(law), "裁罰事由": reason, "罰鍰金額": FINE_RE.fullmatch(fine),
    }
    if bad := [label for label, ok in checks.items() if not ok]:
        raise ValueError("、".join(bad))
    persons = [p for p in re.split(r"[、,，/／；;（）()：:及]", _text(person_cell)) if len(p) >= 2]
    return Row(county=county.replace("台", "臺"), decided_on=day, name=scrub(_text(name_cell), persons),
               law=law, reason=scrub(reason, persons).strip("，,、 "), fine=fine)


def parse(pages: Iterable[list[Glyph]]) -> list[Row]:
    """每頁的字 → 全部處分。表格中間、或表格與附註之間有認不得的列（例：事由折成兩行）就報錯。"""
    out: list[Row] = []
    for page_no, glyphs in enumerate(pages, 1):
        started = footer = False
        for line_no, line in enumerate(_lines(glyphs), 1):
            text = _text(line)
            where = f"第 {page_no} 頁由上往下第 {line_no} 列"
            if text.startswith(FOOTER_START):
                footer = True
            if footer:
                continue
            try:
                row = _parse_line(line)
            except ValueError as exc:
                raise LayoutChanged(f"長照裁處名冊{where}讀不出：{exc}（PDF 版面可能變了）") from None
            if row is not None:
                started = True
                out.append(row)
            elif started and not PAGE_NO_RE.fullmatch(text):
                raise LayoutChanged(f"長照裁處名冊{where}不是認得的格式（PDF 版面可能變了）")
    if not out:
        raise LayoutChanged("長照裁處名冊一筆都讀不到（PDF 版面可能變了）")
    return out


# ── 轉成資料 ─────────────────────────────────────────────────────────


def _id_name(name: str) -> str:
    """算識別碼用的名稱：去空白、統一台／臺與括號；名冊把「機構」打成「機購」，改正後要還是同一筆。"""
    name = re.sub(r"\s+", "", name).translate(str.maketrans("台（）", "臺()"))
    return name.replace("機購", "機構")


def external_ids(rows: Iterable[Row]) -> list[str]:
    """每列的識別碼：縣市、裁處日期、名稱、條號，同鍵的再加序號。
    罰鍰與事由不算在內：來源更正金額或文字時要更新同一筆，不能多出一筆。"""
    seen: dict[str, int] = {}
    ids = []
    for r in rows:
        key = "|".join((r.county, r.decided_on.isoformat(), _id_name(r.name), r.law))
        digest = hashlib.sha256(key.encode()).hexdigest()[:20]
        seen[digest] = seen.get(digest, 0) + 1
        ids.append(f"{KEY}-{digest}-{seen[digest]}")
    return ids


def to_item(row: Row, external_id: str, ubn: str) -> Item:
    return Item(
        kind="penalty",
        ubn=ubn,
        external_id=external_id,
        source_url=NOTICE_URL,  # 下載網址每次更新會換，公告頁不變
        data={
            "category": "long_term_care",
            "org_name": row.name,
            "county": row.county,
            "authority": authority(row.county),
            "decided_on": row.decided_on,
            "law": LAW + row.law,
            "content": row.reason,
            "fine_text": "罰鍰新臺幣 " + re.sub(r"(?<=\d)(?=[萬仟千元])|(?<=[萬及、])(?=\d)", " ", row.fine),
            "reason": f"受處分機構：{row.name}",  # 附設機構的處分掛在母法人頁，要看得出是哪一家
        },
    )


def to_items(rows: Iterable[Row], matcher: OrgMatcher) -> Iterator[Item]:
    """對得上站上組織的帶統編；對不上、但名稱像非營利組織的統編空白；其餘（公司、個人、未立案）不收。"""
    rows = list(rows)
    for row, external_id in zip(rows, external_ids(rows)):
        ubn = match(matcher, row.name)
        if not ubn and (MASK in row.name or not NPO_NAME_RE.search(row.name) or COMPANY_RE.search(row.name)):
            continue
        yield to_item(row, external_id, ubn)


def fetch(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = (),
          listed: list[int] | None = None) -> Iterator[Item]:
    """公告頁 → 最新名冊 → 全部重讀（沒變的後端認得出來、不重寫）。limit 算的是 Item 數；listed[0] 記名冊有幾筆。"""
    url = roster_url(client.get(NOTICE_URL).text)
    rows = parse(read_glyphs(client.get(url).content))
    if listed is not None:
        listed[0] += len(rows)
    for count, item in enumerate(to_items(rows, OrgMatcher(orgs))):
        if limit is not None and count >= limit:
            return
        yield item
