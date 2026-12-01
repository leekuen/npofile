"""財團法人年度捐贈名單清冊（LK-48）：《財團法人法》第 25 條第 3 項第 2 款要財團法人每年主動公開
前一年度的「接受補助、捐贈名單清冊」與「支付獎助、捐贈名單清冊」，只公開名稱（姓名）與金額。

這裡只管「認出是哪一種清冊」與「從檔案讀出名稱、金額」：
- 文字 PDF：依字的位置把同一列的字排回來，用表頭（受助者／補助單位…、金額）分欄；讀不出字的當掃描檔。
- Excel（xlsx）、ODS、網頁表格：找有名稱欄與金額欄的表頭列，往下讀。
分類（企業／團體／個人／匿名）與個人門檻沿用 donors.py；對組織（支付清冊的受捐者）在後端做。
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from io import BytesIO
from xml.etree.ElementTree import iterparse

from bs4 import BeautifulSoup

from . import donors
from .items import money

RECEIVE, PAY = "receive", "pay"
GOVERNMENT = "government"
HEADING_LINES = 6  # 表頭上面最多看幾列找標題
DIRECTION_LABELS = {RECEIVE: "接受", PAY: "支付"}

_LIST_WORD = r"(?:清冊|名單|名冊)"
PAY_RE = re.compile(r"(?:支付|支出|捐出|撥付)\S{0,8}?(?:獎助|捐贈|補助|捐助)\S{0,6}?" + _LIST_WORD)
RECEIVE_RE = re.compile(r"(?:接受|收受|受贈|獲得)\S{0,8}?(?:捐贈|補助|捐款|捐助)\S{0,6}?" + _LIST_WORD)
# 「接受本會補助(獎助)、捐贈名單清冊」是拿到本會錢的名單＝支付清冊（上海商銀文教基金會，LK-110）
FROM_US_RE = re.compile(r"(?:接受|獲得|受)(?:本會|本基金會)\S{0,6}?(?:獎助|捐贈|補助|捐助)")
# 標題只寫「捐贈名單清冊」沒寫方向：當成接受（法條的第一份）
GENERIC_RE = re.compile(r"捐贈名單" + _LIST_WORD)
# 每月徵信、芳名錄、徵信錄不是年度清冊，不收（條件確認第 1 條）
NOT_ANNUAL_RE = re.compile(r"(?<![年\d])\d{1,2}\s*月(?:份)?|月份|月報|季|徵信錄|芳名|收據")

NAME_HEADER_RE = re.compile(r"受[獎補捐]?助者|受贈|受捐|補助單位|補\(?捐\)?助單位|捐[贈助款]者|捐[贈款]人|捐助單位|名稱|姓名|單位|對象")
AMOUNT_HEADER_RE = re.compile(r"金額|金\s*額|補助額度|捐[贈助]額度|amount", re.I)  # 萬海：「補助額度」
# 表頭之外、看起來不像人名或單位名的字（說明列、合計列、計畫名稱）
# 「捐款收入」「勸募收入」「捐物收入」：清冊最後一頁的收入小計，不是捐款人（LK-125）
NOT_A_NAME_RE = re.compile(r"合計|總計|小計|共計|總額|以下空白|計畫|乙案|專案|活動|依據|財團法人法|^\S{0,4}收入$|年度\S{0,8}(?:清冊|明細表)$")
ITEM_HEADER_RE = re.compile(r"^(?:品\s*名|品\s*項|物\s*品|備\s*註|說\s*明)$")
NOTE_HEADER_RE = re.compile(r"^(?:備\s*註|說\s*明|附\s*註)$")
HAS_WORD_RE = re.compile(r"[一-鿿㐀-䶿A-Za-zＡ-Ｚａ-ｚㄅ-ㄩ]")  # 名稱至少要有一個字（只有「'」「_」這種殘字的不算）
MAX_NAME = 60
MONEY_CELL_RE = re.compile(r"^(?:NT\$|\$)?\s*\d{1,3}(?:,\d{3})+(?:\.\d+)?\s*元?$|^(?:NT\$|\$)?\s*\d+\s*元?$")
# 只有序號或日期的格（「12」「2024/01/31」「113.05.02」）
NO_DATE_ONLY_RE = re.compile(r"^[\d\s/.\-~～]+$|^(?:\d{2,3}\s*年\s*)?\d{1,2}\s*月\s*\d{1,2}\s*日$")  # 「01月01日」也是日期（LK-125）
# 「$500謝佳倫」：金額與右邊的捐款人黏成一格（惠光 111 年）
GLUED_AMOUNT_RE = re.compile(r"^((?:NT\$|\$)\s*\d[\d,]*|\d{1,3}(?:,\d{3})+)(?=[^\d,.\s元])(.+)$")
# 金額欄裡沒有「$」也沒有千分位的黏字（「600社團法人…」）：只對落在金額欄的格子用
GLUED_PLAIN_RE = re.compile(r"^(\d{1,3})(?=[一-鿿])(.+)$")
# PDF 的同一段字常把「序號 日期」黏在名稱前面：「104 2023/01~2023/12 某某協會」
LEADING_NO_DATE_RE = re.compile(r"^\d{1,5}\s+(?:\d{2,4}[/.\-]\d{1,2}(?:[/.\-]\d{1,2})?(?:\s*[~～\-]\s*\d{2,4}[/.\-]\d{1,2}(?:[/.\-]\d{1,2})?)?\s*)?")
SCANNED_MIN_TEXT = 40


# 部分 PDF 用部首區的字（萬海清冊：「⾦額」「⼈」「⺠」「⻑」，LK-111）：看起來一樣，但比對表頭與名稱會失敗。
# 康熙部首（U+2F00–）NFKC 就會換回一般字；部首補充區（U+2E80–）NFKC 不換，常見的自己對照
RADICAL_SUPPLEMENT = str.maketrans({
    "⺟": "母", "⺠": "民", "⻄": "西", "⻑": "長", "⻘": "青", "⻝": "食", "⻤": "鬼", "⻣": "骨", "⻩": "黃",
    "⻨": "麥", "⻆": "角", "⻅": "見", "⻋": "車", "⻓": "長", "⻔": "門", "⻢": "馬", "⻥": "魚", "⻦": "鳥", "⻬": "齊",
    "⻮": "齒", "⻯": "龍", "⻳": "龜", "⺁": "厂", "⺅": "亻", "⺮": "竹", "⺶": "羊", "⺼": "肉", "⻊": "足",
})
_COMPAT_RE = re.compile(r"[⺀-⿟豈-﫿\U0002f800-\U0002fa1f]")


def fold_compat(text: str) -> str:
    """部首區、相容區的字換回一般的字（其他字不動：全形英數留給 donors.normalize 處理）。"""
    if not text or not _COMPAT_RE.search(text):
        return text
    return _COMPAT_RE.sub(lambda m: unicodedata.normalize("NFKC", m.group(0).translate(RADICAL_SUPPLEMENT)), text)


def direction(text: str) -> str | None:
    """標題（連結文字＋檔名）看得出是年度接受／支付清冊就回傳方向；每月徵信、芳名錄回 None。"""
    t = re.sub(r"[\s()（）]", "", text or "")  # 「補(捐)助」→「補捐助」
    if NOT_ANNUAL_RE.search(t):
        return None
    if PAY_RE.search(t) or FROM_US_RE.search(t):
        return PAY
    if RECEIVE_RE.search(t) or GENERIC_RE.search(t):
        return RECEIVE
    return None


@dataclass
class RawRow:
    name: str
    amount: int
    # 一份檔裡接受、支付兩份清冊接著放（海華、金車：「一、接受補助…」「二、支付獎助…」）：這一列在哪一段（看不出是 None）
    section: str | None = None


@dataclass
class Parsed:
    format: str  # pdf | xlsx | ods | html
    rows: list[RawRow]
    scanned: bool = False
    # 檔案裡表格上面的標題看得出的方向（接受／支付）：連結文字常跟檔案內容不一致
    # （萬海官網連結寫「補助及捐贈清冊」，檔案其實是支付清冊，LK-47 的發現），以檔案裡的為準
    heading_direction: str | None = None


def heading_direction(lines: Iterable[str]) -> str | None:
    """標題那幾行看得出接受或支付就回傳。表格上面的法條說明常把兩份清冊都寫出來
    （「應主動公開接受補助、捐贈名單名冊及支付獎助、捐贈名單清冊」），含「依據」「財團法人法」的行不看。"""
    for text in lines:
        if not text or re.search(r"依據|依照|財團法人法|第\s*25\s*條", text):
            continue
        if d := direction(text):
            return d
    return None


def section_of(text: str) -> str | None:
    """表格中間的段落標題（「一、接受補助、捐贈名單清冊」「二、支付獎助、捐贈名單清冊」）看得出是哪一段就回傳；
    同時寫兩種的總標題（「接受補助…清冊及支付獎助…清冊」）看不出是哪一段，回 None。"""
    t = re.sub(r"[\s()（）]", "", fold_compat(text or ""))
    if PAY_RE.search(t) and RECEIVE_RE.search(t):
        return None
    return heading_direction([text])


def by_direction(parsed: "Parsed", fallback: str) -> list[tuple[str, list[RawRow]]]:
    """一份檔 → [(方向, 那一段的列)…]。分不出段落的整份用檔案標題的方向，標題也看不出就用 fallback（連結文字）。"""
    default = parsed.heading_direction or fallback
    groups: dict[str, list[RawRow]] = {}
    for r in parsed.rows:
        groups.setdefault(r.section or default, []).append(r)
    return list(groups.items()) or [(default, [])]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", fold_compat(text or "").replace("　", " ")).strip()


def _name_ok(name: str) -> bool:
    return (
        bool(name) and len(name) <= MAX_NAME and not NOT_A_NAME_RE.search(name) and not name.isdigit()
        and not NO_DATE_ONLY_RE.match(name) and bool(HAS_WORD_RE.search(name))
    )


def rows_from_table(table: Iterable[list[str]]) -> tuple[list[RawRow], str | None]:
    """表格（每列一串格子）→（名稱與金額, 表頭上面的標題看得出的方向）。表頭要同時有名稱欄與金額欄；
    同一份檔可以有好幾段表頭（分頁、分表）。"""
    out: list[RawRow] = []
    name_i = amount_i = None
    heading: list[str] = []
    section: str | None = None
    for cells in table:
        cells = [_clean(c) for c in cells]
        ni = next((i for i, c in enumerate(cells) if c and NAME_HEADER_RE.search(c) and len(c) <= 20), None)
        ai = next((i for i, c in enumerate(cells) if c and AMOUNT_HEADER_RE.search(c) and len(c) <= 20), None)
        if ni is not None and ai is not None and ni != ai:
            name_i, amount_i = ni, ai
            continue
        if name_i is None or amount_i is None:
            if len(heading) < HEADING_LINES:
                heading.append(" ".join(c for c in cells if c))
            section = section_of(" ".join(c for c in cells if c)) or section
            continue
        name = cells[name_i] if name_i < len(cells) else ""
        amount = money(cells[amount_i]) if amount_i < len(cells) else None
        if amount and _name_ok(name):
            out.append(RawRow(name, amount, section))
        elif not amount:
            section = section_of(" ".join(c for c in cells if c)) or section
    return out, heading_direction(heading)


# ---- 文字 PDF ----

MAX_PDF_PAGES = 3000


def _pdf_lines(data: bytes) -> Iterator[list[tuple[float, float, str]]]:
    """每一頁每一列（同一條水平線上的字）：[(x 左, x 右, 字)…]，由上往下。"""
    for _page, _y, line in pdf_page_lines(data):
        yield line


def pdf_page_lines(data: bytes, breaks: Iterable[float] = ()) -> Iterator[tuple[int, float, list[tuple[float, float, str]]]]:
    """同 _pdf_lines，多帶第幾頁與這一列的高度（y，越上面越大；LK-117 公彩核定表要靠高度把跨列的格子歸給同一筆）。
    breaks：欄與欄的分界（x）；字跨過分界就切成兩格，相鄰兩欄的字靠太近也不會黏在一起。
    用 pypdfium2 取每段字的座標（做法同 LK-47：1,638 頁的名單約 35 秒；pdfminer 要 5 分半）。"""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(BytesIO(data))
    try:
        for i in range(min(len(doc), MAX_PDF_PAGES)):
            page = doc[i]
            tp = page.get_textpage()
            # 逐字取座標再自己拼：用「框內文字」(get_text_bounded) 會把左右對齊撐開的字重複抓進來
            # （公視：「文化部捐 部捐贈 捐贈」「5 8 6,2 73」）
            chars: list[tuple[float, float, float, str]] = []
            text = fold_compat(tp.get_text_range())  # 一個字換一個字，長度不變，座標照樣對得上
            for k in range(min(tp.count_chars(), len(text))):
                ch = text[k]
                if not ch.strip():
                    continue
                left, bottom, right, top = tp.get_charbox(k)
                chars.append(((bottom + top) / 2, left, right, ch))
            tp.close()
            page.close()
            lines: list[tuple[float, list[tuple[float, float, str]]]] = []
            punct = []
            for y, left, right, ch in sorted(chars, key=lambda c: -c[0]):
                if ch in PUNCT:
                    punct.append((y, left, right, ch))
                elif lines and abs(lines[-1][0] - y) <= 3:
                    lines[-1][1].append((left, right, ch))
                else:
                    lines.append((y, [(left, right, ch)]))
            # 逗點、句點的框比字低，用中心點分列會自成一列、把金額切斷（「1,700,000」變「700」）：接回最近的那一列
            for y, left, right, ch in punct:
                near = min(lines, key=lambda ln: abs(ln[0] - y), default=None)
                if near is not None and abs(near[0] - y) <= 8:
                    near[1].append((left, right, ch))
            for y, line in lines:
                yield i, y, _segments(sorted(line), breaks)
    finally:
        doc.close()


SEGMENT_GAP = 7.0  # 同一列兩個字的間距超過這麼多就是不同格
AMOUNT_NEAR = 60.0  # 名稱在金額右邊的版型：金額格中心離金額表頭中心最多這麼遠
PUNCT = ",.，、．"


def _segments(chars: list[tuple[float, float, str]], breaks: Iterable[float] = ()) -> list[tuple[float, float, str]]:
    """一列的字（由左到右）→ 依間距拼成一格一格：[(x 左, x 右, 字)…]。"""
    out: list[tuple[float, float, str]] = []
    breaks = tuple(breaks)
    for left, right, ch in chars:
        crossed = bool(out) and any(out[-1][0] < b <= left for b in breaks)  # 這個字在分界右邊、這一格從分界左邊開始
        if out and left - out[-1][1] <= SEGMENT_GAP and not crossed:
            x0, _, t = out[-1]
            out[-1] = (x0, max(right, out[-1][1]), t + ch)
        else:
            out.append((left, right, ch))
    return out


def parse_pdf(data: bytes) -> Parsed:
    try:
        lines = list(_pdf_lines(data))
    except Exception:  # 壞檔、加密檔：當成讀不出來
        return Parsed("pdf", [], scanned=True)
    if sum(len(t) for line in lines for _, _, t in line) < SCANNED_MIN_TEXT:
        return Parsed("pdf", [], scanned=True)
    heading: list[str] = []
    for line in lines:  # 第一個表頭以上的幾列是標題
        texts = [t for _, _, t in line]
        if any(AMOUNT_HEADER_RE.search(t) and len(t) <= 20 for t in texts):
            break
        heading.append(" ".join(texts))
    return Parsed("pdf", rows_from_pdf_lines(lines), heading_direction=heading_direction(heading[:HEADING_LINES]))


def _split_amount_header(lines: list[list[tuple[float, float, str]]], k: int) -> list[float]:
    """表頭的金額欄被拆成上下兩列（「估價金」／「額」，惠光捐物明細）：上一列與下一列 x 重疊的字接起來看。"""
    above = lines[k - 1] if k > 0 else []
    below = lines[k + 1] if k + 1 < len(lines) else []
    for a0, a1, at in above:
        if AMOUNT_HEADER_RE.search(at) and len(at) <= 20:
            return [(a0 + a1) / 2]
        for b0, b1, bt in below:
            if b0 < a1 and a0 < b1 and AMOUNT_HEADER_RE.search(at + bt) and len(at + bt) <= 20:
                return [(min(a0, b0) + max(a1, b1)) / 2]
    return []


def _interleaved(t: str) -> tuple[str, str] | None:
    """「$4,0財00團法人…」：很長的名稱跟金額的字在 PDF 上疊在一起、被拼成一格（惠光 112 年）。
    從開頭的「$」往後挑出數字與逗點，湊成一個有千分位的完整金額就停；其餘的字還給名稱。
    湊不成有逗點的金額（「$5財00」分不出是 500 還是 5,00x）就不拆。"""
    if not re.match(r"^(?:\$|\d)", t):  # 「$國15際,60扶輪0社」：$ 後面也可能先疊到名稱的字
        return None
    lead = "$" if t.startswith("$") else ""
    t = t[len(lead):]
    digits, rest = "", []
    for k, ch in enumerate(t):
        if ch.isdigit() or ch == ",":
            digits += ch
            if re.fullmatch(r"\d{1,3}(?:,\d{3})+", digits) and not (t[k + 1:k + 2].isdigit()):
                return lead + digits, "".join(rest) + t[k + 1:]
        else:
            rest.append(ch)
        if k > 16:
            break
    return None


def _join_split_amount(line: list[tuple[float, float, str]], amount_x: float) -> list[tuple[float, float, str]]:
    """金額的千分位逗點掉到別列、數字被切成兩格（「$1」「500」、「15」「000」）：金額欄附近緊貼的兩格接回去。"""
    out: list[tuple[float, float, str]] = []
    for x0, x1, t in line:
        if (
            out and re.fullmatch(r"\$?\d{1,3}", out[-1][2]) and re.fullmatch(r"\d{3}", t)
            and x0 - out[-1][1] <= 3 * SEGMENT_GAP
            and abs((out[-1][0] + x1) / 2 - amount_x) <= AMOUNT_NEAR
        ):
            px0, _, pt = out.pop()
            out.append((px0, x1, f"{pt},{t}"))
            continue
        out.append((x0, x1, t))
    return out


def _split_glued(line: list[tuple[float, float, str]], amount_x: float) -> list[tuple[float, float, str]]:
    """「$500謝佳倫」這種金額與名稱黏成一格的拆成兩格（x 依字數比例切）；「$1」「500」被切成兩格的接回去。"""
    out: list[tuple[float, float, str]] = []
    for x0, x1, t in line:
        # 沒有千分位的只拆資料列（開頭是序號）裡、落在金額欄的格：頁首「112年度收據明細表」不能拆成 112 元
        plain_ok = len(line) >= 2 and line[0][2].isdigit() and abs(x0 - amount_x) <= AMOUNT_NEAR
        m = GLUED_AMOUNT_RE.match(t) or (GLUED_PLAIN_RE.match(t) if plain_ok else None)
        pair = (m.group(1), m.group(2)) if m and not re.search(r"\d", m.group(2)[:4]) else _interleaved(t)
        if not pair:
            out.append((x0, x1, t))
            continue
        cut = x0 + (x1 - x0) * len(pair[0]) / len(t)
        out += [(x0, cut, pair[0]), (cut, x1, pair[1].strip())]
    return out


def rows_from_pdf_lines(lines: Iterable[list[tuple[float, float, str]]]) -> list[RawRow]:
    """PDF 的每一列（[(x 左, x 右, 字)…]）→ 名稱與金額。"""
    out: list[RawRow] = []
    amount_x: float | None = None  # 金額欄表頭的中心
    name_right = False  # 表頭的名稱欄在金額欄右邊（「序號｜日期｜金額｜捐款人｜備註」，LK-125）
    name_end = float("inf")  # name_right 時名稱欄的右界（備註欄之前）
    one_name_cell = False  # 名稱欄與金額欄之間還有品名／備註欄：名稱只取一格（惠光捐物明細，LK-125）
    carry = ""  # 名稱太長折到上一行、這一列名稱格空著時接回去
    section: str | None = None  # 目前在接受還是支付那一段（RawRow.section）
    lines = [[(x0, x1, fold_compat(t)) for x0, x1, t in line] for line in lines]
    for k, line in enumerate(lines):
        texts = [t for _, _, t in line]
        if not any(MONEY_CELL_RE.match(t) for t in texts):
            section = section_of(" ".join(texts)) or section
        amount_head = [(x0 + x1) / 2 for x0, x1, t in line if AMOUNT_HEADER_RE.search(t) and len(t) <= 20]
        name_head = [
            (x0 + x1) / 2 for x0, x1, t in line
            if NAME_HEADER_RE.search(t) and len(t) <= 20 and not AMOUNT_HEADER_RE.search(t)
        ]
        if name_head and not amount_head:
            amount_head = _split_amount_header(lines, k)
        if amount_head and name_head:
            amount_x = amount_head[0]
            name_right = name_head[0] > amount_x
            centers = [((x0 + x1) / 2, t) for x0, x1, t in line]
            # 名稱格只要從備註欄表頭左邊開始就算名稱（太長的名稱會超出名稱欄：「…(統編:94073672」「)」）
            note = [x0 for x0, x1, t in line if NOTE_HEADER_RE.match(t) and (x0 + x1) / 2 > name_head[0]]
            name_end = note[0] - SEGMENT_GAP if name_right and note else float("inf")
            one_name_cell = not name_right and any(
                ITEM_HEADER_RE.match(t) and name_head[0] < c < amount_x for c, t in centers
            )
            carry = ""
            continue
        if amount_x is None:
            continue
        line = _join_split_amount(line, amount_x)
        if name_right:
            line = _split_glued(line, amount_x)
        # 字擠在一起時「依位置分欄」會把貼著日期的名稱分錯欄：金額＝離金額表頭最近的純數字格，
        # 名稱＝金額左邊、去掉序號與日期後還有字的格（序號、日期、名稱、金額、備註是常見順序，備註在金額右邊不讀）
        numbers = [(abs((x0 + x1) / 2 - amount_x), i) for i, (x0, x1, t) in enumerate(line) if MONEY_CELL_RE.match(t)]
        if name_right:  # 這種版型最左邊是序號：金額只認金額欄附近的格，不然讀不到金額時會抓到序號
            numbers = [n for n in numbers if n[0] <= AMOUNT_NEAR]
        if not numbers:
            name = " ".join(n for n in (LEADING_NO_DATE_RE.sub("", t) for _, _, t in line) if n and not NO_DATE_ONLY_RE.match(n))
            # 只有名稱、沒有金額：多半是折行的名稱，留給下一列
            carry = name if len(line) == 1 else ""
            continue
        amount_i = min(numbers)[1]
        amount = money(line[amount_i][2])
        if name_right:  # 名稱在金額右邊、備註欄之前；左邊只該有序號與日期
            left = [LEADING_NO_DATE_RE.sub("", t) for _, _, t in line[:amount_i]]
            if any(p and not NO_DATE_ONLY_RE.match(p) for p in left):
                carry = ""  # 金額左邊有文字（「捐款收入」「合計」）：小計列，不是捐款
                continue
            parts = [t for x0, x1, t in line[amount_i + 1:] if x0 < name_end]
        else:
            parts = [LEADING_NO_DATE_RE.sub("", t) for _, _, t in line[:amount_i]]
        parts = [p for p in parts if p and not NO_DATE_ONLY_RE.match(p)]
        if one_name_cell:
            parts = parts[:1]
        name = _clean(" ".join(parts))
        if carry and not _name_ok(name):
            name = carry  # 名稱折到上一行，這一列名稱格放的是說明（「補助辦理…計畫乙案」）或空的
        carry = ""
        if _name_ok(name):
            out.append(RawRow(name, amount, section))
    return out


# ---- Excel / ODS / 網頁表格 ----

def parse_xlsx(data: bytes) -> Parsed:
    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
    rows: list[RawRow] = []
    found: str | None = None
    for ws in wb.worksheets:
        got, heading = rows_from_table(["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True))
        rows.extend(got)
        found = found or heading
    return Parsed("xlsx", rows, heading_direction=found)


_NS_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_ROW = f"{{{_NS_TABLE}}}table-row"


def parse_ods(data: bytes) -> Parsed:
    def table() -> Iterator[list[str]]:
        with zipfile.ZipFile(BytesIO(data)) as zf, zf.open("content.xml") as fh:
            for _event, elem in iterparse(fh, events=("end",)):
                if elem.tag == _ROW:
                    yield donors._cells(elem)
                    elem.clear()

    rows, heading = rows_from_table(table())
    return Parsed("ods", rows, heading_direction=heading)


def parse_html(html: str) -> Parsed:
    soup = BeautifulSoup(html, "html.parser")
    rows: list[RawRow] = []
    found: str | None = None
    for t in soup.find_all("table"):
        got, heading = rows_from_table([c.get_text(" ") for c in tr.find_all(["td", "th"])] for tr in t.find_all("tr"))
        rows.extend(got)
        found = found or heading
    if found is None:  # 網頁的標題常在表格外面（h1～h3、caption）
        found = heading_direction(h.get_text(" ") for h in soup.find_all(["h1", "h2", "h3", "caption"])[:HEADING_LINES])
    return Parsed("html", rows, heading_direction=found)


def file_format(url: str, content: bytes, content_type: str = "") -> str | None:
    path = url.lower().split("?", 1)[0]
    if content.startswith(b"%PDF"):
        return "pdf"
    if content.startswith(b"PK"):
        if path.endswith(".ods") or b"opendocument.spreadsheet" in content[:200]:
            return "ods"
        return "xlsx"
    if "html" in content_type or content.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
        return "html"
    return None  # 舊版 .xls、Word 檔、圖片：不讀


def parse(url: str, content: bytes, content_type: str = "") -> Parsed | None:
    fmt = file_format(url, content, content_type)
    try:
        if fmt == "pdf":
            return parse_pdf(content)
        if fmt == "xlsx":
            return parse_xlsx(content)
        if fmt == "ods":
            return parse_ods(content)
        if fmt == "html":
            return parse_html(content.decode("utf-8", errors="replace"))
    except Exception:  # 壞檔：跳過這一份
        return None
    return None


# 清冊上常把「捐贈／補助」接在機關名後面（公視：「文化部捐贈」「教育部補助」）
TRAILING_KIND_RE = re.compile(r"\s*(?:捐贈|補助|捐助|補\(?捐\)?助|獎助)$")
# 政府機關與政府基金：不算捐款人（使用者 2026-11-28 決定；站上「政府補助」分頁另外收），只記筆數與金額
GOV_RE = re.compile(
    r"(?:政府|縣府|市府|公所|部|署|局|處|(?:行政|立法|監察|考試|司法)院|法院|委員會|"
    r"原民會|客委會|國發會|農委會|退輔會|僑委會|陸委會|金管會|公平會|通傳會|海委會|基金)$"
)
# 民間的「…基金會」「…協會」「…醫院」「…公司」，和公司名裡的「…門市部」不是政府機關
NOT_GOV_RE = re.compile(r"基金會|協會|學會|公會|教會|醫院|學院|書院|寺|宮|廟|股份|有限|公司|企業社|商行|門市部|營業部")
# 名字被遮（「華○工業有限公司」「陳Ｏ朝」）：認不出是哪一家、哪一位，一律當匿名（LK-47 的發現）
MASK_RE = re.compile(r"[○〇◯Ｏ＊*×✕●◎□]|(?<=[一-鿿])[Oo](?=[一-鿿]|$)")


def clean_name(name: str) -> str:
    return TRAILING_KIND_RE.sub("", donors.normalize(name)) or donors.normalize(name)


def is_government(name: str) -> bool:
    return bool(GOV_RE.search(name)) and not NOT_GOV_RE.search(name)


def kind_of(name: str) -> str:
    """企業／團體／個人／匿名，再加 GOVERNMENT（政府機關與政府基金）。"""
    if MASK_RE.search(name):
        return donors.ANONYMOUS
    if is_government(name):
        return GOVERNMENT
    return donors.classify(name)


def summarize(direction_: str, rows: list[RawRow], threshold: int = donors.DEFAULT_INDIVIDUAL_THRESHOLD) -> dict:
    """一份清冊＝一個組織一個年度。政府機關不算捐款人、被遮名的當匿名，兩者都只記筆數與金額。
    接受清冊：企業、團體全留；個人同一份累計達門檻才留姓名，其餘只留人數與金額（同衛福部清冊的規則）。
    支付清冊：受捐者只留團體與企業（之後對組織用）；個人受助者（喪葬補助、獎學金）一律不留姓名。"""
    kept: list[dict] = []
    individuals: dict[str, list[dict]] = defaultdict(list)
    summary = {"total_rows": 0, "total_amount": 0, "small_individual_count": 0, "small_individual_amount": 0,
               "anonymous_rows": 0, "anonymous_amount": 0, "government_rows": 0, "government_amount": 0,
               "threshold": threshold}
    for r in rows:
        summary["total_rows"] += 1
        summary["total_amount"] += r.amount
        name = clean_name(r.name)
        kind = kind_of(name)
        row = {"name": name, "kind": kind, "amount": r.amount}
        if kind == donors.ANONYMOUS:
            summary["anonymous_rows"] += 1
            summary["anonymous_amount"] += r.amount
        elif kind == GOVERNMENT:
            summary["government_rows"] += 1
            summary["government_amount"] += r.amount
        elif kind == donors.INDIVIDUAL:
            individuals[donors.identity_key(name)].append(row)
        else:
            kept.append(row)
    for rs in individuals.values():
        total = sum(x["amount"] for x in rs)
        if direction_ == RECEIVE and total >= threshold:
            kept.extend(rs)
        else:
            summary["small_individual_count"] += 1
            summary["small_individual_amount"] += total
    return {"summary": summary, "rows": kept}
