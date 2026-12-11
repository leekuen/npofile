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
NOT_ANNUAL_RE = re.compile(r"月份|月報|季|徵信錄|芳名|收據")
# 寫了月份的（「2026年3月」「10-12月」「1-5月」）是一段期間的名單，除非是整年（「1月至12月」「1-12月」，LK-166：雅文、司改、菩提）；
# 「1月1日」這種日期不算月份
MONTH_RE = re.compile(r"\d{1,2}\s*月(?!\s*\d{1,2}\s*日)")
FULL_YEAR_RE = re.compile(r"(?<!\d)0?1\s*月?\s*[-~～至到]\s*12\s*月")
# 「20230321-20230630」這種寫在標題裡的起訖日期：不到一整年的徵信名單（紅絲帶）
DATE_RANGE_RE = re.compile(r"(?<!\d)(20\d{2})(\d{4})\s*[-~～至到]\s*(20\d{2})(\d{4})(?!\d)")


def not_annual(text: str) -> bool:
    """標題看得出不是年度清冊：每月、每季、一段期間（不是整年）、芳名錄、徵信錄、收據。"""
    t = re.sub(r"\s", "", text or "")
    if NOT_ANNUAL_RE.search(t):
        return True
    if MONTH_RE.search(t) and not FULL_YEAR_RE.search(t):
        return True
    m = DATE_RANGE_RE.search(t)
    return bool(m) and not (m.group(2) == "0101" and m.group(4) == "1231")


# 「捐款公司/個人」（許願，LK-166）
NAME_HEADER_RE = re.compile(r"受[獎補捐]?助者|受贈|受捐|補助單位|補\(?捐\)?助單位|捐[贈助款]者|捐[贈款]人|捐助單位|捐[贈款]公司|(?:徵信)?抬頭|名稱|姓名|單位|對象")  # 台新「徵信抬頭」、富邦「抬頭」（LK-124）
AMOUNT_HEADER_RE = re.compile(r"金額|金\s*額|補助額度|捐[贈助]額度|捐[贈款]收入|amount", re.I)  # 萬海「補助額度」、張榮發慈善「捐贈收入」（LK-124）
# 表頭之外、看起來不像人名或單位名的字（說明列、合計列、計畫名稱）
NOT_A_NAME_RE = re.compile(r"合計|總計|小計|共計|累計|總額|以下空白|計畫|乙案|專案|活動|依據|財團法人法|明細表|清冊|^\S{0,4}收入$")  # 「捐款收入」彙總列、表名（LK-133）
MAX_NAME = 60
TOTAL_RE = re.compile(r"^(?:合\s*計|總\s*計|小\s*計|共\s*計|累\s*計|總\s*額)$")  # 「累計」：會計帳的逐月累計列（惟生 114 年，LK-282）
# 會計帳格式的清冊（「月｜日｜傳票編號｜摘要｜借方金額｜貸方金額｜餘額」，惟生 114 年，LK-282）：
# 摘要欄放捐款人；同一列沒有別的名稱欄表頭時才把「摘要」當名稱欄
LEDGER_NAME_RE = re.compile(r"^摘\s*要$")
DEBIT_RE, CREDIT_RE = re.compile(r"借\s*方"), re.compile(r"貸\s*方")
# 切字的位置是照平均字寬估的；切完若在法人名稱結尾後只多出幾個字（「…基金會公務車」），切回名稱結尾
ORG_END_RE = re.compile(r"(?:基金會|協會|學會|公會|公司|扶輪社|獅子會|同濟會|教會|醫院|學校|大學)")
ITEM_HEADER_RE = re.compile(r"品名|品項|物品|物資|捐物|內容")
# 這些欄的數字不是金額（衡山：金額格讀不到時，抓到「收據編號」111010102773 當金額，LK-133）
NOT_AMOUNT_HEADER_RE = re.compile(r"編號|序號|項次|號碼|統編|電話|日期|餘\s*額")  # 餘額：會計帳的累計餘額（LK-282）
MONEY_CELL_RE = re.compile(r"^(?:NT\$|\$)?\s*\d{1,3}(?:,\d{3})+(?:\.\d+)?\s*元?$|^(?:NT\$|\$)?\s*\d+\s*元?$")
# 只有序號或日期的格（「12」「2024/01/31」「113.05.02」，LK-133 加中文寫法「01月02日」「111年3月4日」）
NO_DATE_ONLY_RE = re.compile(r"^(?:[\d\s/.\-~～]+|(?:\d{2,4}\s*年\s*)?\d{1,2}\s*月\s*\d{1,2}\s*日)$")
# 金額和名稱黏成一格（惠光：「$500謝佳倫」「$1,814善心人士」）：拆成金額與名稱兩格（LK-133）
# 沒有 $ 的要有千分位逗點才拆（盲人重建院：「100,000財團法人…」）；後面只有「元」「元整」的是金額格，不拆
MONEY_THEN_NAME_RE = re.compile(
    r"^((?:NT\$|\$)\s*\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d{1,3}(?:,\d{3})+)\s*(?!元整?$)([^\d\s,.].*)$"
)
# PDF 的同一段字常把「序號 日期」黏在名稱前面：「104 2023/01~2023/12 某某協會」
LEADING_NO_DATE_RE = re.compile(
    r"^\d{1,5}\s+(?:\d{2,4}[/.\-]\d{1,2}(?:[/.\-]\d{1,2})?(?:\s*[~～\-]\s*\d{2,4}[/.\-]\d{1,2}(?:[/.\-]\d{1,2})?)?\s*)?"
    r"|^(?:\d{1,5}\s+)?(?:\d{2,4}\s*年\s*)?\d{1,2}\s*月\s*\d{1,2}\s*日\s*"
)
SCANNED_MIN_TEXT = 40
# 連結與檔案標題都看不出接受還是支付時，看表頭（LK-166）：表頭寫受贈者、受補助單位、補助對象＝支付；
# 寫捐贈者、捐款人、捐款公司＝接受。「補助單位」兩種清冊都用（接受清冊是補助我們的機關），不算。兩種都有或都沒有＝看不出
PAY_HEADER_RE = re.compile(
    r"受[獎補捐]?助(?:者|人|單位|對象|機構|團體)|受贈(?:者|人|單位|對象|機構|團體)|受捐(?:者|人|單位)|受獎(?:者|人)|"
    r"(?:支出|給付|補助|獎助|捐贈)對象"
)
RECEIVE_HEADER_RE = re.compile(r"捐[贈款助](?:者|人|單位|公司|機構|團體)|捐款(?:芳名|來源)|捐贈來源")
UNKNOWN = "unknown"  # 連結字看不出方向（DocLink.doc_kind = donor_unknown）：要看檔案裡的標題或表頭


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
    if not_annual(t):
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
    # 標題看不出、連結字也看不出時才用：第一個表頭看得出的方向（LK-166）
    header_direction: str | None = None


def heading_direction(lines: Iterable[str]) -> str | None:
    """標題那幾行看得出接受或支付就回傳。表格上面的法條說明常把兩份清冊都寫出來
    （「應主動公開接受補助、捐贈名單名冊及支付獎助、捐贈名單清冊」），含「依據」「財團法人法」的行不看。"""
    for text in lines:
        if not text or re.search(r"依據|依照|財團法人法|第\s*25\s*條", text):
            continue
        if d := direction(text):
            return d
    return None


def header_direction(cells: Iterable[str]) -> str | None:
    """表頭那一列看得出接受或支付就回傳（LK-166）；兩種都有或都沒有回 None。"""
    t = re.sub(r"[\s()（）]", "", fold_compat(" ".join(c for c in cells if c)))
    pay, receive = PAY_HEADER_RE.search(t), RECEIVE_HEADER_RE.search(t)
    if pay and not receive:
        return PAY
    if receive and not pay:
        return RECEIVE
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
    if default == UNKNOWN and parsed.header_direction:
        default = parsed.header_direction
    groups: dict[str, list[RawRow]] = {}
    for r in parsed.rows:
        groups.setdefault(r.section or default, []).append(r)
    return list(groups.items()) or [(default, [])]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", fold_compat(text or "").replace("　", " ")).strip()


def _name_ok(name: str) -> bool:
    return bool(name) and len(name) <= MAX_NAME and not NOT_A_NAME_RE.search(name) and not name.isdigit()


def rows_from_table(table: Iterable[list[str]], headers: list[str] | None = None) -> tuple[list[RawRow], str | None]:
    """表格（每列一串格子）→（名稱與金額, 表頭上面的標題看得出的方向）。表頭要同時有名稱欄與金額欄；
    同一份檔可以有好幾段表頭（分頁、分表）。headers：給了就把每個表頭列看得出的方向（header_direction）加進去。"""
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
            if headers is not None and (hd := header_direction(cells)):
                headers.append(hd)
            continue
        if name_i is None or amount_i is None:
            if len(heading) < HEADING_LINES:
                heading.append(" ".join(c for c in cells if c))
            section = section_of(" ".join(c for c in cells if c)) or section
            continue
        name = cells[name_i] if name_i < len(cells) else ""
        amount = _money(cells[amount_i]) if amount_i < len(cells) else None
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
PUNCT = ",.，、．"
AMOUNT_NEAR = 60.0  # 切開的金額要接回去時，兩格的中心離金額表頭中心最多這麼遠（LK-135）
SPLIT_HEAD_RE = re.compile(r"(?:NT\$|\$)?\d{1,3}")  # 被切開的金額前半（「$1」「15」）
INTERLEAVED_MONEY_RE = re.compile(r"\d{1,3}(?:,\d{3})+")
MAX_INTERLEAVED = 18  # 疊字的格只在開頭這幾個字裡找金額
HAS_WORD_RE = re.compile(r"[一-鿿㐀-䶿A-Za-z]")
GLUED_PLAIN_RE = re.compile(r"^(\d{1,3})(?=[一-鿿])(.+)$")  # 「600社團法人…」：只用在金額欄的格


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
    header: str | None = None
    for n, line in enumerate(lines):  # 第一個表頭以上的幾列是標題
        texts = [t for _, _, t in line]
        if any(AMOUNT_HEADER_RE.search(t) and len(t) <= 20 for t in texts):
            # 表頭常折成兩列（「金額」一列、「受獎助/受贈人名稱」下一列）：連下一列一起看
            header = header_direction(texts + [t for _, _, t in (lines[n + 1] if n + 1 < len(lines) else [])])
            break
        heading.append(" ".join(texts))
    return Parsed("pdf", rows_from_pdf_lines(lines), heading_direction=heading_direction(heading[:HEADING_LINES]),
                  header_direction=header)


def _split_money_name(line: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    """「$500謝佳倫」這種金額黏著名稱的格拆成兩格；名稱那格的左邊界照字數比例估（LK-133）。"""
    out = []
    for x0, x1, t in line:
        m = MONEY_THEN_NAME_RE.match(t)
        # 名稱開頭幾個字裡又有數字（「$3重00慶國小」「$4,0財00團法人」）：金額和名稱的字疊在一起，不是單純黏著（LK-135）
        pair = (m.group(1), m.group(2)) if m and not re.search(r"\d", m.group(2)[:4]) else _interleaved(t)
        if pair:
            cut = x0 + (x1 - x0) * len(pair[0]) / len(t)
            out += [(x0, cut, pair[0]), (cut, x1, pair[1])]
        else:
            out.append((x0, x1, t))
    return out


def _interleaved(t: str, in_amount_col: bool = False) -> tuple[str, str] | None:
    """「$4,0財00團法人…」「$國15際,60扶輪0社…」：名稱跟金額的字在 PDF 上疊在一起、被拼成一格（惠光 112 年，LK-135）。
    從「$」後面挑出數字與逗點，湊成一個有千分位的完整金額就停，其餘的字還給名稱；
    湊不成有逗點的金額（「$3重00」分不出是 300 還是 3,00x）就不拆，這一列讀不到金額。
    沒有「$」的（「3,0永00慶…」，盲人重建院 112 年）只在金額欄裡才拆（in_amount_col）。"""
    lead = "$" if t.startswith("$") else ""
    if not lead and not (in_amount_col and t[:1].isdigit()):
        return None
    digits, rest = "", []
    body = t[len(lead):]
    for k, ch in enumerate(body[:MAX_INTERLEAVED]):
        if ch.isdigit() or ch == ",":
            digits += ch
            if INTERLEAVED_MONEY_RE.fullmatch(digits) and not body[k + 1:k + 2].isdigit():
                name = ("".join(rest) + body[k + 1:]).strip()
                return (lead + digits, name) if HAS_WORD_RE.search(name) else None
        else:
            rest.append(ch)
    return None


def _split_glued_in_amount_col(line: list[tuple[float, float, str]], amount_x: float) -> list[tuple[float, float, str]]:
    """金額欄裡沒有「$」、也沒有千分位的黏字（「600社團法人…」）或疊字（「3,0永00慶…」）：拆成金額與名稱（LK-135）。
    只拆資料列（第一格是序號）裡、從金額欄開始的格：頁首「112年度收據明細表」不能拆成 112 元。"""
    if len(line) < 2 or not line[0][2].isdigit():
        return line
    out: list[tuple[float, float, str]] = []
    for x0, x1, t in line:
        pair = None
        if abs(x0 - amount_x) <= AMOUNT_NEAR and not MONEY_CELL_RE.match(t):
            m = GLUED_PLAIN_RE.match(t)
            pair = (m.group(1), m.group(2)) if m and not re.search(r"\d", m.group(2)[:4]) else _interleaved(t, in_amount_col=True)
        if pair:
            cut = x0 + (x1 - x0) * len(pair[0]) / len(t)
            out += [(x0, cut, pair[0]), (cut, x1, pair[1])]
        else:
            out.append((x0, x1, t))
    return out


def _join_split_amount(line: list[tuple[float, float, str]], amount_x: float) -> list[tuple[float, float, str]]:
    """金額的千分位逗點掉到別列、數字被切成兩格（「$1」「500」、捐物表「15」「000」）：
    金額欄附近緊貼的兩格接回去（LK-135）。"""
    out: list[tuple[float, float, str]] = []
    for x0, x1, t in line:
        if (
            out and SPLIT_HEAD_RE.fullmatch(out[-1][2]) and re.fullmatch(r"\d{3}", t)
            and x0 - out[-1][1] <= 3 * SEGMENT_GAP
            and abs((out[-1][0] + x1) / 2 - amount_x) <= AMOUNT_NEAR
        ):
            px0, _, pt = out.pop()
            out.append((px0, x1, f"{pt},{t}"))
            continue
        out.append((x0, x1, t))
    return out


def _split_amount_header(lines: list[list[tuple[float, float, str]]], k: int) -> tuple[float, float, str] | None:
    """表頭的金額欄被拆成上下兩列（「估價金」／「額」，惠光捐物明細）：上一列與下一列 x 重疊的字接起來看（LK-135）。"""
    above = lines[k - 1] if k > 0 else []
    below = lines[k + 1] if k + 1 < len(lines) else []
    if not (0 < len(above) <= 2 and 0 < len(below) <= 2):  # 表頭碎片自成一列、只有一兩格；資料列不算
        return None
    for a0, a1, at in above:
        for b0, b1, bt in below:
            if b0 < a1 and a0 < b1 and AMOUNT_HEADER_RE.search(at + bt) and len(at + bt) <= 20:
                return (min(a0, b0), max(a1, b1), at + bt)
    return None


def _money(text: str) -> int | None:
    """「300,000.00」→ 300000：小數點後面不算進金額（原本整串數字接起來，變成 100 倍，LK-282）。"""
    return money(re.sub(r"\.\d*(?=\s*元?\s*$)", "", text or ""))


def _name_head(texts: list[str], amount_head: list[int]) -> list[int]:
    """名稱欄表頭是第幾格；都沒有才看會計帳的「摘要」（LK-282）。"""
    found = [i for i, t in enumerate(texts) if NAME_HEADER_RE.search(t) and len(t) <= 20 and i not in amount_head]
    return found or [i for i, t in enumerate(texts) if LEDGER_NAME_RE.match(t) and i not in amount_head]


def _column(x0: float, head_right: list[float]) -> int:
    """這一格屬於第幾欄：左邊界落在哪一個表頭格的右邊界之前（資料常靠左對齊、表頭置中，
    所以拿表頭的右邊界當這一欄的結尾；比用中心點近不近準，LK-133）。"""
    for k, right in enumerate(head_right):
        if x0 < right:
            return k
    return len(head_right) - 1


def _cut_at(cell: tuple[float, float, str], limit: float | None) -> str:
    """名稱太長、跟右邊那一欄的字黏成一格（「…基金會毛毯」）：超過右邊那一欄起點的字切掉；字寬照平均估（LK-133）。"""
    x0, x1, t = cell
    if limit is None or x1 <= limit + 2 or x0 >= limit or len(t) < 2:
        return t
    keep = round((limit - x0) / ((x1 - x0) / len(t)))
    if keep <= 0:
        return t
    ends = [m.end() for m in ORG_END_RE.finditer(t[:keep])]
    if ends and keep - ends[-1] <= 4:
        keep = ends[-1]
    return t[:keep]


def rows_from_pdf_lines(lines: Iterable[list[tuple[float, float, str]]]) -> list[RawRow]:
    """PDF 的每一列（[(x 左, x 右, 字)…]）→ 名稱與金額。"""
    out: list[RawRow] = []
    amount_x: float | None = None  # 金額欄表頭的中心
    head_right: list[float] = []  # 表頭每一格的右邊界（由左到右）
    head_texts: list[str] = []
    head_mid: list[float] = []  # 表頭每一格的中心
    name_col = amount_col = None  # 名稱欄、金額欄是表頭的第幾格
    item_next = False  # 名稱欄右邊那一欄是不是品名
    next_start: float | None = None  # 名稱欄右邊那一欄的資料從哪裡開始（太長的名稱黏到品名時從這裡切開）
    carry = ""  # 名稱太長折到上一行、這一列名稱格空著時接回去
    section: str | None = None  # 目前在接受還是支付那一段（RawRow.section）
    ledger = False  # 會計帳格式：金額只看指定的借方或貸方那一欄（LK-282）
    ledger_pay = False  # 會計帳表頭上面寫的是支出科目
    lines = [[(x0, x1, fold_compat(t)) for x0, x1, t in line] for line in lines]
    for k, line in enumerate(lines):
        line = _split_money_name(line)
        texts = [t for _, _, t in line]
        if not any(MONEY_CELL_RE.match(t) for t in texts):
            section = section_of(" ".join(texts)) or section
            joined = " ".join(texts)
            if "科目" in joined and ("支出" in joined or "收入" in joined):
                ledger_pay = "支出" in joined
        amount_head = [i for i, t in enumerate(texts) if AMOUNT_HEADER_RE.search(t) and len(t) <= 20]
        name_head = _name_head(texts, amount_head)
        if name_head and not amount_head and (split := _split_amount_header(lines, k)):
            line = sorted(line + [split])  # 金額欄表頭折成上下兩列：補進這一列當成表頭的一格
            texts = [t for _, _, t in line]
            amount_head = [texts.index(split[2])]
            name_head = _name_head(texts, amount_head)
        if amount_head and name_head:
            ledger = any(DEBIT_RE.search(texts[i]) for i in amount_head) and any(CREDIT_RE.search(texts[i]) for i in amount_head)
            if ledger:
                # 借方、貸方兩欄：收入科目（接受清冊）看貸方、支出科目看借方；另一欄是沖銷，不能當捐款（LK-282）
                want = DEBIT_RE if section == PAY or (section is None and ledger_pay) else CREDIT_RE
                amount_head = [i for i in amount_head if want.search(texts[i])] + [i for i in amount_head if not want.search(texts[i])]
            amount_x = (line[amount_head[0]][0] + line[amount_head[0]][1]) / 2
            new_right = [x1 for _, x1, _ in line]
            if [round(x) for x in new_right] != [round(x) for x in head_right]:
                next_start = None  # 換了一種表（例：捐款表換成捐物表），重新看下一欄從哪裡開始
            head_right = new_right
            head_texts = texts
            head_mid = [(x0 + x1) / 2 for x0, x1, _ in line]
            # 名稱欄右邊是品名（捐物表）才需要切：備註欄常跟長名稱靠很近，不切
            nxt = name_head[0] + 1
            item_next = nxt < len(texts) and nxt != amount_head[0] and bool(ITEM_HEADER_RE.search(texts[nxt]))
            name_col, amount_col = name_head[0], amount_head[0]
            carry = ""
            continue
        if amount_x is None:
            continue
        # 先拆黏字再接切開的金額：「$3」「000林口社大…」→「$3」「000」「林口社大…」→「$3,000」
        line = _join_split_amount(_split_glued_in_amount_col(line, amount_x), amount_x)
        texts = [t for _, _, t in line]
        # 金額＝離金額表頭最近的純數字格（金額欄裡有的話只看金額欄：品名裡的「1包5」不算金額）
        numbers = [(abs((x0 + x1) / 2 - amount_x), i) for i, (x0, x1, t) in enumerate(line) if MONEY_CELL_RE.match(t)]
        # 數字常靠右對齊、超出表頭右邊界：數字格歸「表頭中心最近」的那一欄
        cols = [(n, min(range(len(head_mid)), key=lambda k: abs(head_mid[k] - (line[n[1]][0] + line[n[1]][1]) / 2)))
                for n in numbers]
        numbers = [n for n, c in cols if not NOT_AMOUNT_HEADER_RE.search(head_texts[c])]
        in_col = [n for n, c in cols if c == amount_col and n in numbers]
        if not numbers:
            name = " ".join(n for n in (LEADING_NO_DATE_RE.sub("", t) for _, _, t in line) if n and not NO_DATE_ONLY_RE.match(n))
            # 只有名稱、沒有金額：多半是折行的名稱，留給下一列
            carry = name if len(line) == 1 else ""
            continue
        total_i = next((i for i, t in enumerate(texts) if TOTAL_RE.search(t)), None)
        # 「合計」前面沒有別的字（只有序號、日期、數字）才是合計列；左右並排兩張表時，右邊那張的「總計」不影響左邊那筆
        if total_i is not None and all(MONEY_CELL_RE.match(t) or NO_DATE_ONLY_RE.match(t) for t in texts[:total_i]):
            carry = ""  # 合計列：不收，也不能拿上一行折下來的字（「(B06-Y01)」「執行」）當名稱（LK-133）
            continue
        if not in_col and (ledger or (name_col is not None and amount_col is not None and name_col > amount_col)):
            # 「序號｜日期｜金額｜名稱」：金額欄讀不到金額就整列不收，不拿左邊的序號當金額（惠光 112 年，LK-135）
            carry = ""
            continue
        amount_i = min(in_col or numbers)[1]
        amount = _money(line[amount_i][2])
        # 名稱：先照表頭位置只取名稱欄（金額在名稱左邊、名稱右邊還有品名或備註的表也對，LK-133）；
        # 名稱欄是空的、或表頭位置對不上，退回「金額左邊、去掉序號與日期後還有字的格」
        # （字擠在一起時依位置分欄會把貼著日期的名稱分錯欄）
        name = ""
        if name_col is not None:
            for x0, _, _t in (line if item_next else []):  # 名稱欄右邊那一欄（品名、備註）實際從哪裡開始：看過的資料格裡最靠左的
                if _column(x0, head_right) == name_col + 1 and x0 > head_right[name_col]:
                    next_start = min(next_start or x0, x0)
            in_name = [c for i, c in enumerate(line) if i != amount_i and _column(c[0], head_right) == name_col]
            if not NOT_A_NAME_RE.search(" ".join(t for _, _, t in in_name)):  # 切掉的部分是「…計畫乙案」也不算名稱
                cells = [_cut_at(c, next_start) for c in in_name]
                name = _clean(" ".join(n for n in (LEADING_NO_DATE_RE.sub("", t) for t in cells) if n and not NO_DATE_ONLY_RE.match(n)))
        if not _name_ok(name):
            parts = [LEADING_NO_DATE_RE.sub("", t) for _, _, t in line[:amount_i]]
            name = _clean(" ".join(p for p in parts if p and not NO_DATE_ONLY_RE.match(p)))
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
    headers: list[str] = []
    for ws in wb.worksheets:
        got, heading = rows_from_table(
            (["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True)), headers)
        rows.extend(got)
        found = found or heading
    return Parsed("xlsx", rows, heading_direction=found, header_direction=next(iter(headers), None))


_NS_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_ROW = f"{{{_NS_TABLE}}}table-row"


def parse_ods(data: bytes) -> Parsed:
    def table() -> Iterator[list[str]]:
        with zipfile.ZipFile(BytesIO(data)) as zf, zf.open("content.xml") as fh:
            for _event, elem in iterparse(fh, events=("end",)):
                if elem.tag == _ROW:
                    yield donors._cells(elem)
                    elem.clear()

    headers: list[str] = []
    rows, heading = rows_from_table(table(), headers)
    return Parsed("ods", rows, heading_direction=heading, header_direction=next(iter(headers), None))


def parse_html(html: str) -> Parsed:
    soup = BeautifulSoup(html, "html.parser")
    rows: list[RawRow] = []
    found: str | None = None
    headers: list[str] = []
    for t in soup.find_all("table"):
        got, heading = rows_from_table(
            ([c.get_text(" ") for c in tr.find_all(["td", "th"])] for tr in t.find_all("tr")), headers)
        rows.extend(got)
        found = found or heading
    if found is None:  # 網頁的標題常在表格外面（h1～h3、caption）
        found = heading_direction(h.get_text(" ") for h in soup.find_all(["h1", "h2", "h3", "caption"])[:HEADING_LINES])
    return Parsed("html", rows, heading_direction=found, header_direction=next(iter(headers), None))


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
MASK_RE = re.compile(r"[○〇◯Ｏ＊*×✕●◎□]|(?<=[一-鿿])[Oo](?=[一-鿿]|$)|^[Oo]{2,}$")  # 「OOO」整個遮掉（惟生，LK-282）


# 名稱前面黏著收據或客戶編號（「A002808傳飛投資股份」「A2723-傳飛投資股份有限公司」，惟生，LK-282）
CODE_PREFIX_RE = re.compile(r"^[A-Za-z]{1,3}\d{3,}\s*[-－]?\s*(?=[一-鿿○〇◯ＯOo])")  # 後面接遮名（「A2728-OOO」）也拿掉
# 整格只有編號、沒有名字（「NO112000211」，許願，LK-282）：認不出是誰，當匿名
CODE_ONLY_RE = re.compile(r"^[A-Za-z]{1,3}\d{3,}$")


def clean_name(name: str) -> str:
    name = CODE_PREFIX_RE.sub("", name or "")
    return TRAILING_KIND_RE.sub("", donors.normalize(name)) or donors.normalize(name)


def is_government(name: str) -> bool:
    return bool(GOV_RE.search(name)) and not NOT_GOV_RE.search(name)


def kind_of(name: str) -> str:
    """企業／團體／個人／匿名，再加 GOVERNMENT（政府機關與政府基金）。"""
    if MASK_RE.search(name) or CODE_ONLY_RE.match(name):
        return donors.ANONYMOUS
    if is_government(name):
        return GOVERNMENT
    return donors.classify(name)


# 單筆金額超過這個數字就當成讀錯（例：金額黏到收據編號 7,011,404,070,000）。
# 2026-12-11 prod 合理的最大單筆是國科會補助國家同步輻射研究中心約 19.7 億（LK-282）
MAX_ROW_AMOUNT = 5_000_000_000


def suspicious(rows: list[RawRow]) -> str:
    """這份清冊看起來讀錯了：回傳原因（給後台看）；正常回空字串。"""
    big = [r for r in rows if r.amount > MAX_ROW_AMOUNT]
    if big:
        r = max(big, key=lambda x: x.amount)
        return f"{len(big)} 筆單筆金額超過 {MAX_ROW_AMOUNT:,} 元（最大：{r.name} {r.amount:,}），整份先不入帳，請人工檢查"
    return ""


def summarize(direction_: str, rows: list[RawRow], threshold: int = donors.DEFAULT_INDIVIDUAL_THRESHOLD) -> dict:
    """一份清冊＝一個組織一個年度。政府機關不算捐款人、被遮名的當匿名，兩者都只記筆數與金額。
    接受清冊：企業、團體全留；個人同一份累計達門檻才留姓名，其餘只留人數與金額（同衛福部清冊的規則）。
    支付清冊：受捐者只留團體與企業（之後對組織用）；個人受助者（喪葬補助、獎學金）一律不留姓名。"""
    if (bad := suspicious(rows)):
        # 讀錯的清冊整份不入帳：只記筆數與原因，金額不加總（天價會上捐款人排行，LK-282）
        return {"summary": {"total_rows": len(rows), "total_amount": 0, "small_individual_count": 0,
                            "small_individual_amount": 0, "anonymous_rows": 0, "anonymous_amount": 0,
                            "government_rows": 0, "government_amount": 0, "threshold": threshold},
                "rows": [], "review_note": bad}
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
