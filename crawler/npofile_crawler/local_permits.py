"""地方政府核准的公益勸募活動（LK-170）。

公益勸募條例第 7 條：只在一個直轄市／縣市辦的勸募由該地方政府許可，衛福部公益勸募管理系統裡沒有。
目前只接臺北市政府社會局（六都盤點見 tickets/LK-170〈開發備註〉）：

- 「歷年度許可案件」：每個年度一份「勸募許可案件統計表」PDF（108 年起只有 PDF），
  欄位：辦理單位、許可文號、活動名稱、勸募用途、活動期間、募得款使用期限、實籌款、成果備查函文、結案備查、財務查核年度。
  表格有框線，用框線切欄列（pdfminer 取字與線的座標）。年度＝核准的年度，表會在之後補上實籌款與備查文號。
- 「本年度許可案件」：一案一頁，還沒有實籌款；有許可文號、起迄日期、預定勸募金額。

表上只有名稱、沒有統編，而且常省略「社團法人」（「國際人道建築與教育協會」）→ 名稱對組織用
grants.OrgMatcher(loose_prefix=True)：要唯一才認；對不上的照樣交出去（統編空白），留在審核清單等管理員指定或退回。
實籌款空白或 0：不知道募到多少（表還沒更新、或社會局沒填），存成空值，前台顯示「未提供」、不算進近 5 年公開募款。
勸募用途欄的字常超出格子、跟下一列疊在一起，不收。
"""

from __future__ import annotations

import base64
import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from urllib.parse import unquote, urljoin

from bs4 import BeautifulSoup

from .grants import OrgMatcher, looks_like_html
from .http import PoliteClient
from .items import Item

TPE_BASE = "https://dosw.gov.taipei/"
TPE_AUTHORITY = "臺北市政府社會局"
TPE_SOURCE_NAME = "臺北市政府社會局公益勸募許可案件"
TPE_PAST_LIST = TPE_BASE + "News.aspx?n=DF3502C26D77EE17&sms=223354176E7A9E78"  # 歷年度許可案件
TPE_CURRENT_LIST = TPE_BASE + "News.aspx?n=EEC349515F8AF58F&sms=551C7DA0B676EC69"  # 本年度許可案件
MAX_LIST_PAGES = 20

DATE_RE = re.compile(r"(\d{2,3})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日|(\d{2,3})\.(\d{1,2})\.(\d{1,2})")
# 「北市社團字第1123169168號」；少數列寫成「112.08.21北市社團1123110141」
PERMIT_RE = re.compile(r"(北市社團)字?第?(\d{9,12})號?")
# 「111年8月26日至9月30日」：迄日沒寫年，沿用起日的年
SAME_YEAR_END_RE = re.compile(r"(\d{2,3})年\d{1,2}月\d{1,2}日起?至(\d{1,2})月(\d{1,2})日")
MONEY_RE = re.compile(r"NT\$\s*([\d,]+)|新臺幣\s*([\d,]+)\s*元")
YEAR_TITLE_RE = re.compile(r"(\d{2,3})\s*年度勸募許可案件")
# 成果備查欄寫「未報」「未報送」「期限屆滿未報送」「未備查」：社會局表列組織沒報（LK-296）
UNFILED_RE = re.compile(r"未報|未備查")

# 表頭關鍵字 → 欄位（各年度表頭寫法略有不同：辦理單位／申請單位、實籌款）
HEADER_KEYS = (
    ("org", ("辦理單位", "申請單位")),
    ("permit", ("許可文號",)),
    ("name", ("活動名稱",)),
    ("period", ("活動期間",)),
    ("use", ("使用期限",)),
    ("raised", ("實籌", "實收", "實際募得")),
    ("result", ("成果備查",)),
    ("closed", ("結案",)),
    ("audit", ("財務查核",)),
)


def roc(y: str, m: str, d: str) -> date | None:
    try:
        return date(int(y) + 1911, int(m), int(d))
    except ValueError:
        return None


def dates_in(text: str) -> list[date]:
    out = []
    for m in DATE_RE.finditer(text or ""):
        g = m.groups()
        if d := (roc(*g[:3]) if g[0] else roc(*g[3:])):
            out.append(d)
    return out


def permit_no(text: str) -> tuple[str, str]:
    """回傳（許可文號全文「北市社團字第…號」, 文號數字）；沒有回 ("", "")。"""
    m = PERMIT_RE.search(re.sub(r"\s+", "", text or ""))
    if not m:
        return "", ""
    return f"{m.group(1)}字第{m.group(2)}號", m.group(2)


def amount(text: str) -> int | None:
    """實籌款：0 或空白當成「未提供」（None），不當成募到 0 元。"""
    m = MONEY_RE.search(re.sub(r"\s+", "", text or ""))
    if not m:
        return None
    value = int((m.group(1) or m.group(2)).replace(",", ""))
    return value or None


def is_zero_amount(text: str) -> bool:
    """實籌款格明寫 0（「NT$0」「新臺幣 0 元」）；空白、####（欄寬不夠沒印出數字）都不算。"""
    m = MONEY_RE.search(re.sub(r"\s+", "", text or ""))
    return bool(m) and int((m.group(1) or m.group(2)).replace(",", "") or "1") == 0


def filing(text: str) -> tuple[bool | None, date | None]:
    """成果／結案備查欄：有函文字號＝已備查（日期有寫就一起回）；寫「未報送」這類字＝社會局表列沒報（False，
    LK-296）；空白或「無」＝不知道（None）。"""
    flat = re.sub(r"\s+", "", text or "")
    if not PERMIT_RE.search(flat):
        return (False, None) if UNFILED_RE.search(flat) else (None, None)
    found = dates_in(flat)
    return True, found[0] if found else None


def period(text: str, approved_on: date | None) -> tuple[date | None, date | None]:
    """「自111年1月26日起至111年12月31日止」「自許可日至113年12月31日止」「113年1月20日起至114年1月19日」。"""
    flat = re.sub(r"\s+", "", text or "")
    found = dates_in(flat)
    head, _, tail = flat.partition("至")
    if ("許可日" in head or "核准日" in head) and approved_on:
        # 「自許可日（114年2月7日）起至114年12月31日止」：括號裡的是起日，迄日看「至」後面
        ends = dates_in(tail)
        return approved_on, ends[0] if ends else None
    if len(found) == 1 and (m := SAME_YEAR_END_RE.search(flat)):
        return found[0], roc(m.group(1), m.group(2), m.group(3))
    if len(found) >= 2:
        return found[0], found[1]
    if len(found) == 1:
        return found[0], None
    return None, None


RADICAL_RE = re.compile(r"[⺀-⿟]")


def fold_radicals(text: str) -> str:
    """PDF 常把字印成長得一樣的部首字（「⾧」U+2FA7）：換回一般的字（「長」）。"""
    return RADICAL_RE.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), text or "")


def clean_org(text: str) -> str:
    name = re.sub(r"\s+", "", fold_radicals(text)).strip("　 ")
    name = re.sub(r"^公益性(?=社團法人|財團法人)", "", name)  # 「公益性社團法人中華救助總會」
    return re.sub(r"^(財團法人|社團法人)\1", r"\1", name)  # 「財團法人財團法人臺北市…」


def clean_name(text: str) -> str:
    name = re.sub(r"\s*\n\s*", "", fold_radicals(text)).strip()
    return re.sub(r"\s{2,}", " ", name)


# ---- PDF 表格：用框線切欄列 ----

def _dedupe(values: Iterable[float], tol: float = 2.5) -> list[float]:
    out: list[float] = []
    for v in sorted(values):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def _collect(obj, chars: list, hs: list, vs: list) -> None:
    from pdfminer.layout import LTChar, LTCurve, LTLine, LTRect

    for x in obj:
        if isinstance(x, LTChar):
            if x.get_text().strip():
                chars.append((x.x0, x.x1, x.y0, x.y1, x.get_text()))
        elif isinstance(x, (LTRect, LTLine, LTCurve)):
            left, bottom, right, top = x.bbox
            if right - left > 15 and top - bottom < 2:
                hs.append(((bottom + top) / 2, left, right))
            elif top - bottom > 8 and right - left < 2:
                vs.append(((left + right) / 2, bottom, top))
            elif isinstance(x, LTRect) and right - left > 15 and top - bottom > 8:  # 畫成方框的格子：四邊都算線
                hs += [(bottom, left, right), (top, left, right)]
                vs += [(left, bottom, top), (right, bottom, top)]
        elif hasattr(x, "__iter__"):
            _collect(x, chars, hs, vs)


def _cell_text(chars: list) -> str:
    """同一格的字：先依基準線分行（上到下），行內依 x 排。"""
    lines: dict[float, list] = {}
    for c in chars:
        key = next((k for k in lines if abs(k - c[2]) < 3), c[2])
        lines.setdefault(key, []).append(c)
    return "\n".join("".join(ch[4] for ch in sorted(lines[k], key=lambda c: c[0])) for k in sorted(lines, reverse=True))


def page_rows(page) -> list[list[str]]:
    chars: list = []
    hs: list = []
    vs: list = []
    _collect(page, chars, hs, vs)
    if not hs or not vs:
        return []
    xs = _dedupe(v[0] for v in vs)
    left, right = xs[0], xs[-1]
    ys = _dedupe(h[0] for h in hs if h[2] - h[1] > (right - left) * 0.3)
    rows = []
    for i in range(len(ys) - 1, 0, -1):
        top, bottom = ys[i], ys[i - 1]
        cells: list[list] = [[] for _ in range(len(xs) - 1)]
        for c in chars:
            cx, cy = (c[0] + c[1]) / 2, (c[2] + c[3]) / 2
            if bottom < cy < top and left < cx < right:
                k = max(j for j in range(len(xs) - 1) if xs[j] <= cx)
                cells[k].append(c)
        texts = [_cell_text(cell) for cell in cells]
        if any(t.strip() for t in texts):
            rows.append(texts)
    return rows


def pdf_rows(data: bytes) -> Iterator[list[str]]:
    from pdfminer.high_level import extract_pages

    for page in extract_pages(BytesIO(data)):
        yield from page_rows(page)


def _columns(header: list[str]) -> dict[str, int]:
    flat = [re.sub(r"\s+", "", h) for h in header]
    cols: dict[str, int] = {}
    for key, words in HEADER_KEYS:
        for i, h in enumerate(flat):
            if i not in cols.values() and any(w in h for w in words):
                cols[key] = i
                break
    return cols


def table_records(rows: Iterable[list[str]]) -> Iterator[dict]:
    """表格列 → 一案一筆。表頭（有「辦理單位」「許可文號」）決定欄位；編號格是數字開頭的列才是一案，
    編號空白的列是上一案跨頁的續行（接在上一案後面）。"""
    cols: dict[str, int] = {}
    current: dict | None = None
    for row in rows:
        flat = [re.sub(r"\s+", "", c) for c in row]
        if any("許可文號" in c for c in flat) and any(("辦理單位" in c or "申請單位" in c) for c in flat):
            cols = _columns(row)
            continue
        if not cols:
            continue
        cell = {k: (row[i] if i < len(row) else "") for k, i in cols.items()}
        first = flat[0] if flat else ""
        if re.match(r"^\d+", first):
            if current:
                yield current
            current = {k: v for k, v in cell.items()}
        elif current is not None:
            for k, v in cell.items():
                if v.strip():
                    current[k] = f"{current.get(k, '')}\n{v}".strip()
    if current:
        yield current


def _split_overflow(rec: dict) -> dict:
    """辦理單位名稱太長、字溢進許可文號格（「財團法人台灣醫療改」＋許可文號格裡的「革基金會」）：
    許可文號格裡沒有數字、也沒有「北市社團」「字」「第」「號」的行，接回辦理單位。"""
    keep, spill = [], []
    for line in (rec.get("permit") or "").split("\n"):
        if line.strip() and not re.search(r"[\d北市社團字第號年月日.]", line):
            spill.append(line.strip())
        else:
            keep.append(line)
    if not spill:
        return rec
    return {**rec, "permit": "\n".join(keep), "org": (rec.get("org") or "") + "".join(spill)}


def record_data(rec: dict, year: int | None = None) -> dict | None:
    """一案 → 專案欄位；沒有許可文號的（表的說明列、合計列）回 None。"""
    rec = _split_overflow(rec)
    if any("不予許可" in re.sub(r"\s+", "", v or "") for v in rec.values()):
        return None
    # 表上少畫一條橫線，兩案擠在同一格：分不出哪個名稱配哪個文號，整格不收
    if len(set(PERMIT_RE.findall(re.sub(r"\s+", "", rec.get("permit", ""))))) > 1:
        return None
    full_no, digits = permit_no(rec.get("permit", ""))
    if not digits:
        return None
    approved = dates_in(rec.get("permit", ""))
    approved_on = approved[0] if approved else None
    start, end = period(rec.get("period", ""), approved_on)
    result_done, result_on = filing(rec.get("result", ""))
    closed_done, closed_on = filing(rec.get("closed", ""))
    data = {
        "org_name": clean_org(rec.get("org", "")),
        "name": clean_name(rec.get("name", "")) or "（未寫活動名稱）",
        "permit_no": full_no,
        "start_date": start,
        "end_date": end,
        "raised": amount(rec.get("raised", "")),
        "authority": TPE_AUTHORITY,
        "approved_on": approved_on,
        "channel": "permit",
    }
    if result_done:
        data["result_done"] = True
        if result_on:
            data["result_filed_on"] = result_on
        if data["raised"] is None and is_zero_amount(rec.get("raised", "")):
            # LK-296：成果已備查、實籌款明寫 0 ＝真的募到 0 元；沒備查的 0 仍當未提供
            data["raised"] = 0
    elif result_done is False:
        data["result_done"] = False  # LK-296：社會局表列「未報送」
    if closed_done:
        data["closed_done"] = True
        if closed_on:
            data["closed_filed_on"] = closed_on
    if year is not None:
        data["list_year"] = year
    return {"digits": digits, **data}


# ---- 本年度許可案件：一案一頁 ----

def detail_fields(html: str) -> dict[str, str]:
    """案件頁是一串「標題、內容」交錯的區塊；回傳 {標題: 內容}。"""
    soup = BeautifulSoup(html, "html.parser")
    area = soup.select_one(".area-essay") or soup
    texts = [t.strip() for t in area.get_text("\n").split("\n") if t.strip()]
    labels = ("勸募團體", "勸募團體負責人", "勸募團體承辦人", "勸募團體聯絡電話", "勸募活動名稱", "勸募活動地區", "勸募方式",
              "勸募活動起迄日期", "勸募目的", "預定勸募財物", "實際募得財物", "勸募活動必要支出(條例17條)",
              "公告及徵信方式", "捐款專戶(條例13條)", "捐款專戶備查日期及文號", "勸募許可日期及文號",
              "募得財物使用期限", "成果備查(條例18條)", "結案備查(條例20條)",
              "賸餘款使用計畫許可日期及文號(條例19條)", "賸餘款再執行期限(條例19條)", "會計師查核日期", "相關檔案")
    out: dict[str, str] = {}
    key = None
    for t in texts:
        if t in labels:
            key = t
            out.setdefault(key, "")
        elif key:
            out[key] = f"{out[key]}\n{t}".strip()
    return out


def detail_data(html: str) -> dict | None:
    f = detail_fields(html)
    full_no, digits = permit_no(f.get("勸募許可日期及文號", ""))
    if not digits:
        return None
    approved = dates_in(f.get("勸募許可日期及文號", ""))
    start, end = period(f.get("勸募活動起迄日期", ""), approved[0] if approved else None)
    name = clean_name(f.get("勸募活動名稱", ""))
    name = re.sub(r"^(申請)?辦理", "", name).strip() or "（未寫活動名稱）"
    target = None
    if m := re.search(r"新臺幣\s*([\d,]+(?:\.\d+)?)\s*(萬)?\s*元", re.sub(r"\s+", "", f.get("預定勸募財物", ""))):
        num = float(m.group(1).replace(",", ""))
        target = int(num * 10000) if m.group(2) else int(num)
    return {
        "digits": digits,
        "org_name": clean_org(f.get("勸募團體", "")),
        "name": name,
        "permit_no": full_no,
        "start_date": start,
        "end_date": end,
        "target": target,
        "raised": amount(f.get("實際募得財物", "")),
        "region": clean_name(f.get("勸募活動地區", ""))[:100],
        "authority": TPE_AUTHORITY,
        "approved_on": approved[0] if approved else None,
        "channel": "permit",
    }


# ---- 列表頁 ----

@dataclass
class YearFile:
    year: int
    url: str


def _decode_name(url: str) -> str:
    m = re.search(r"[?&]n=([^&]+)", url)
    if not m:
        return ""
    try:
        return base64.b64decode(unquote(m.group(1))).decode("utf-8", "replace")
    except ValueError:
        return ""


def year_pages(html: str) -> list[tuple[int, str]]:
    """歷年度許可案件列表 → [(年度, 該年度頁網址)]。"""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for a in soup.select("a[href*='News_Content']"):
        m = YEAR_TITLE_RE.search(a.get("title") or a.get_text())
        if m:
            out.append((int(m.group(1)), urljoin(TPE_BASE, a["href"])))
    return sorted(set(out), reverse=True)


def pdf_link(html: str) -> str | None:
    """年度頁的附件裡 PDF 那一個（下載網址的 n 參數是 base64 的檔名）。"""
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.select("a[href*='Download.ashx']"):
        href = a["href"]
        if _decode_name(href).lower().endswith(".pdf"):
            return urljoin(TPE_BASE, href)
    return None


def detail_links(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links = []
    for a in soup.select("a[href*='News_Content']"):
        url = urljoin(TPE_BASE, a["href"])
        if "n=EEC349515F8AF58F" in url and url not in links:
            links.append(url)
    return links


def to_item(data: dict, matcher: OrgMatcher, source_url: str) -> Item:
    data = dict(data)
    digits = data.pop("digits")
    hit = matcher.match(data["org_name"])
    return Item(kind="project", ubn=hit[0] if hit else "", external_id=f"tpe-{digits}", source_url=source_url, data=data)


def fetch_taipei(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
                 orgs: Iterable[tuple[str, str]] = ()) -> Iterator[Item]:
    """近 5 年（含早一年核准、活動跨進近 5 年的）每年一份統計表，加上本年度的一案一頁。limit 算 Item 數。

    同一個許可文號：年度表的值優先（有實籌款與備查文號）；本年度頁只補年度表空著的欄位（預定金額、地區、
    年度表還沒更新的實籌款），年度表沒有的案子整筆收。"""
    matcher = OrgMatcher(orgs, loose_prefix=True)
    found: dict[str, tuple[dict, str]] = {}

    for year, page in year_pages(client.get(TPE_PAST_LIST).text):
        if since_roc is not None and year < since_roc - 1:
            continue
        url = pdf_link(client.get(page).text)
        if not url:
            continue
        data = client.get(url, timeout=120).content
        if looks_like_html(data):
            continue
        for rec in table_records(pdf_rows(data)):
            d = record_data(rec, year)
            if d is not None and d["digits"] not in found:
                found[d["digits"]] = (d, page)

    links: list[str] = []
    for n in range(1, MAX_LIST_PAGES + 1):
        more = [u for u in detail_links(client.get(f"{TPE_CURRENT_LIST}&page={n}").text) if u not in links]
        if not more:
            break
        links += more
    for url in links:
        d = detail_data(client.get(url).text)
        if d is None:
            continue
        if d["digits"] in found:
            base, src = found[d["digits"]]
            for k, v in d.items():
                if v not in (None, "") and base.get(k) in (None, ""):
                    base[k] = v
        else:
            found[d["digits"]] = (d, url)

    for count, (d, src) in enumerate(found.values()):
        if limit is not None and count >= limit:
            return
        yield to_item(d, matcher, src)
