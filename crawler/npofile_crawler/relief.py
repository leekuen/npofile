"""政府賑災專戶公開徵信裡的法人捐款（LK-113）：哪家公司、哪個團體在災害時捐了多少進衛福部賑災專戶。

衛福部「賑災專戶公開徵信」（`np-4121`）每半年公告一份捐贈清冊（ODS），每個工作表是一個災害或用途
（「0403花蓮震災」「凱米颱風」「一般捐款」…）；大災害另有專案專區，例如土耳其震災逐日公告 PDF。
欄位：編號、捐贈日期、收據編號、捐贈者名稱或姓名、捐贈金額、捐贈用途、指定用途、說明（各期順序與名稱略有不同，依表頭認）。

只收法人：名稱看得出是公司、銀行、基金會、協會、學校、寺廟、教會等（npofile_crawler.donors.classify 的企業／團體），
個人、匿名、善心人士、看不出是法人的（例：只有三個字、結尾是「堂」的多半是人名；「某某國小六年級全體師生」是一群人）
在這裡就丟掉、不往下傳。名字被遮蔽的（「艾○○○○司」，113 年起衛福部全部遮蔽）一律丟掉，不還原。
「公司名＋聯絡人姓名」寫在一起的（「正瀚鋼模有限公司吳明顯」）只留公司名。利息、退款、作廢的列不是捐款，不收。

受款方是政府專戶、不是組織：後端只在企業頁列「災害捐款」，不掛到組織、不併進企業捐款總額（見 tickets/LK-113）。
"""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata
import zipfile
from collections.abc import Iterable, Iterator
from datetime import date
from io import BytesIO
from xml.etree.ElementTree import iterparse

from . import donors
from .http import PoliteClient
from .items import Item

SOURCE_NAME = "衛生福利部賑災專戶公開徵信"
RECIPIENT = "衛生福利部賑災專戶"
SITE = "https://www.mohw.gov.tw/"
INDEX = "https://www.mohw.gov.tw/np-4121-1.html"

# （列表頁網址樣式, 這一區的災害名稱（工作表與捐贈用途都看不出時用）, 只收標題符合的檔案）
LISTS: tuple[tuple[str, str, str], ...] = (
    # 半年一次的賑災專戶捐贈清冊（所有災害與一般捐款都在裡面；「辦理情形」是支出，不收）
    ("https://www.mohw.gov.tw/lp-4121-1-{page}-20.html", "一般捐款", r"捐款.*徵信"),
    # 土耳其震災專案（112 年）：逐日公告 PDF
    ("https://www.mohw.gov.tw/lp-6679-1-{page}-20.html", "土耳其震災專案", r"\d+年\d+月"),
    # 0402 臺鐵 408 次列車事故（110 年）：分 5 批的 ODS
    ("https://www.mohw.gov.tw/lp-5127-1-{page}-20.html", "0402臺鐵408次列車事故", r"捐款公開徵信"),
)
MAX_PAGES = 10

_LINK_RE = re.compile(r'<a[^>]*href="(https://www\.mohw\.gov\.tw/dl-\d+-[0-9a-f-]+\.html)"[^>]*>(.*?)</a>', re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_PUBLISHED_RE = re.compile(r"(\d{2,3})-(\d{1,2})-(\d{1,2})\s*$")


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub(" ", fragment or ""))).strip()


def list_files(page: str, title_re: str) -> list[tuple[str, str, date | None]]:
    """列表頁 → [(檔案網址, 標題, 公告日期)]。標題後面接著公告日期（民國「115-01-02」）。"""
    out: list[tuple[str, str, date | None]] = []
    seen: set[str] = set()
    for url, inner in _LINK_RE.findall(page):
        if url in seen:
            continue
        seen.add(url)
        title = _text(inner)
        published = None
        if m := _PUBLISHED_RE.search(title):
            y, mo, d = (int(x) for x in m.groups())
            try:
                published = date(y + 1911, mo, d)
            except ValueError:
                published = None
            title = title[: m.start()].strip()
        if re.search(title_re, title):
            out.append((url, title, published))
    return out


# ---- 名稱：只留法人 ----

MASK_RE = re.compile(r"[○〇◯Ｏ＊*]|[一-鿿]O|O[一-鿿]")
UBN_RE = re.compile(r"(?:統一編號|統編)\s*[:：]?\s*(\d{8})")
# 一群人，不是一個法人：「某國小 406 全體師生暨全體家長」「富源國中九年忠班」「某公司全體員工」
COLLECTIVE_RE = re.compile(r"全體|師生|家長|同仁|同學|員工|校友|班$|年級|夫婦|家族|闔家|全家")
LEGAL_SUFFIX = (r"股份有限公司|有限公司|公司|企業社|商行|商號|行號|工作室|事務所|銀行|基金會|協會|學會|公會|"
                r"教會|合作社|農會|漁會|醫院|診所")
# 法人名稱後面接著 2～4 個字的人名（聯絡人，可能隔著空白或「-」）：只留法人名稱
TRAILING_PERSON_RE = re.compile(rf"^(.+?(?:{LEGAL_SUFFIX}|實業|企業))[\s\-－—]*([一-鿿]{{2,4}})$")
SKIP_ROW_RE = re.compile(r"利息|退款|作廢|退回")


def legal_person(raw: str) -> tuple[str, str, str] | None:
    """清冊上的捐贈者名稱 →（法人名稱, 統編（名稱後有寫才有）, company／group）；個人、匿名、遮蔽、看不出是法人的回 None。"""
    raw = (raw or "").strip()
    if not raw or MASK_RE.search(raw):
        return None
    ubn = m.group(1) if (m := UBN_RE.search(unicodedata.normalize("NFKC", raw))) else ""
    name = donors.normalize(raw)
    name = re.sub(r"\s*[(（]\s*(?:統一編號|統編)\s*[:：]?\s*\d{8}\s*[)）]\s*", "", name).strip()
    if not name or re.search(r"[、,，/／&＆]", name) or COLLECTIVE_RE.search(name):
        return None  # 好幾位並列、一群人：看不出是哪一個法人
    if (m := TRAILING_PERSON_RE.match(name)) and donors.classify(m.group(2)) == donors.INDIVIDUAL \
            and not re.search(LEGAL_SUFFIX, m.group(2)):
        name = m.group(1)
    kind = donors.classify(name)
    if kind not in (donors.COMPANY, donors.GROUP):
        return None
    if kind == donors.GROUP and not (donors.GROUP_RE.search(name) or donors.GROUP_EN_RE.search(name)) \
            and len(name) <= 3 and name.endswith("堂"):
        return None  # 「施慶堂」「林裕堂」：三個字、結尾是堂，多半是人名
    return name[:200], ubn, kind


# ---- 日期與金額 ----

_DATE_RE = re.compile(r"^\s*(\d{2,4})\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})")


def parse_date(text: str) -> date | None:
    """「112年2月7日」「113/07/02」「110.7.5」「111.01.12」→ date。"""
    m = _DATE_RE.match(text or "")
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    if y < 1911:
        y += 1911
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def parse_amount(text: str) -> int | None:
    text = (text or "").replace(",", "").replace("，", "").strip()
    if not re.fullmatch(r"\d+(\.0+)?", text):
        return None
    value = int(float(text))
    return value or None


# ---- 清冊的列 ----

HEADER_KEYS = {
    "name": ("捐贈者名稱或姓名", "捐贈者名稱", "姓名"),
    "amount": ("捐贈金額", "金額"),
    "date": ("捐贈日期", "收據日期", "日期"),
    "receipt": ("收據編號",),
    "purpose": ("捐贈用途",),
    "note": ("備註", "說明"),
}
# 工作表名稱是收款管道或期間（「郵局(下)」「111年上半季」）時，不拿來當災害名稱
CHANNEL_SHEET_RE = re.compile(r"郵局|郵政|央行|銀行|台銀|臺銀|兆豐|信用卡|上半|下半|季|^\s*工作表|其他方式|^Sheet", re.I)


def _header(cells: list[str]) -> dict[str, int] | None:
    flat = [re.sub(r"\s+", "", c) for c in cells]
    cols: dict[str, int] = {}
    for key, names in HEADER_KEYS.items():
        for want in names:
            i = next((i for i, c in enumerate(flat) if c.startswith(want)), None)
            if i is not None:
                cols[key] = i
                break
    return cols if "name" in cols and "amount" in cols else None


def rows_from_table(rows: Iterable[list[str]], sheet: str = "") -> Iterator[dict]:
    """一個工作表的列（含表頭前的標題列）→ 每筆捐款 {name, amount_text, date_text, receipt, purpose, note, sheet}。"""
    cols: dict[str, int] | None = None
    for cells in rows:
        if cols is None:
            cols = _header(cells)
            continue

        def cell(key: str) -> str:
            i = cols.get(key)
            return (cells[i] or "").strip() if i is not None and i < len(cells) else ""

        if not cell("name") and not cell("amount"):
            continue
        yield {"name": cell("name"), "amount_text": cell("amount"), "date_text": cell("date"),
               "receipt": cell("receipt"), "purpose": cell("purpose"), "note": cell("note"), "sheet": sheet}


_NS_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_TABLE = f"{{{_NS_TABLE}}}table"
_TABLE_NAME = f"{{{_NS_TABLE}}}name"


def ods_rows(data: bytes) -> Iterator[dict]:
    """ODS：逐列串流讀（0402 臺鐵那批一份就有二十萬列）。每個工作表各自認表頭。"""
    def sheets() -> Iterator[tuple[str, Iterator[list[str]]]]:
        with zipfile.ZipFile(BytesIO(data)) as zf, zf.open("content.xml") as fh:
            events = iterparse(fh, events=("start", "end"))
            for ev, el in events:
                if ev == "start" and el.tag == _TABLE:
                    name = el.get(_TABLE_NAME) or ""

                    def table_rows(events=events) -> Iterator[list[str]]:
                        for ev2, el2 in events:
                            if ev2 == "end" and el2.tag == donors._ROW:
                                cells = donors._cells(el2)
                                el2.clear()
                                yield cells
                            elif ev2 == "end" and el2.tag == _TABLE:
                                el2.clear()
                                return

                    yield name, table_rows()

    for name, rows in sheets():
        yield from rows_from_table(rows, name)
        for _ in rows:  # 沒讀完的（例：表頭認不出來）讀到表尾，下一個工作表才對得上
            pass


def xlsx_rows(data: bytes) -> Iterator[dict]:
    import openpyxl

    wb = openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            rows = ([("" if v is None else str(v)) for v in row] for row in ws.iter_rows(values_only=True))
            yield from rows_from_table(rows, ws.title)
    finally:
        wb.close()


# PDF 一列一行：「1 112年2月7日 DA356180 靳佩芳 15,000 土耳其震災專案 是 郵局」；名稱可能夾空白，從兩頭認
_PDF_ROW_RE = re.compile(
    r"^\s*(\d+)\s+(\d{2,3}年\d{1,2}月\d{1,2}日|\d{2,3}/\d{1,2}/\d{1,2})\s+([A-Z]{1,3}\d{4,}\S*)\s+(.+?)\s+([\d,]+)\s+(\S+)\s+([是否])\s*(.*)$"
)


def text_rows(text: str) -> Iterator[dict]:
    """PDF 一頁的文字 → 每筆捐款（認不出來的行：表頭、合計、頁碼，略過）。"""
    for line in text.replace("\r", "").split("\n"):
        m = _PDF_ROW_RE.match(line)
        if m:
            _, on, receipt, name, amount, purpose, _, note = m.groups()
            yield {"name": name.strip(" 　"), "amount_text": amount, "date_text": on, "receipt": receipt,
                   "purpose": purpose, "note": note.strip(), "sheet": ""}


def pdf_rows(data: bytes) -> Iterator[dict]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            text = page.get_textpage().get_text_range()
            page.close()
            yield from text_rows(text)
    finally:
        pdf.close()


def file_rows(data: bytes) -> Iterator[dict]:
    if data[:4] == b"%PDF":
        return pdf_rows(data)
    if data[:2] == b"PK":
        with zipfile.ZipFile(BytesIO(data)) as zf:
            names = set(zf.namelist())
        if "content.xml" in names:
            return ods_rows(data)
        if any(n.startswith("xl/") for n in names):
            return xlsx_rows(data)
    return iter(())


# ---- 一份清冊 → Item ----

def tidy_campaign(text: str) -> str:
    """同一個災害各期寫法不同：「土耳其震災專案」「土耳其震災」、「0402台鐵…事故專用」「0402臺鐵…事故案」、
    「一般捐款(1_1-6_30)」→ 去掉結尾的「專案／專用／案」與括號附註，台一律寫臺。"""
    text = re.sub(r"\s+", "", text or "").replace("台", "臺")
    text = re.sub(r"[(（][^()（）]*[)）]$", "", text)
    text = re.sub(r"(?:專案|專用|案)$", "", text)
    return text[:100]


def _campaign(row: dict, last: str, default: str) -> str:
    purpose = re.sub(r"\s+", "", row.get("purpose") or "")
    if purpose and purpose not in ("同上", "〃", "''"):
        return tidy_campaign(purpose) or default
    if purpose and last:
        return last
    sheet = re.sub(r"^[_\s]+|[_\s]+$", "", row.get("sheet") or "")
    if sheet and not CHANNEL_SHEET_RE.search(sheet):
        return tidy_campaign(sheet) or default
    return tidy_campaign(default)


def relief_id(*parts: str) -> str:
    return "r" + hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:20]


def file_items(rows: Iterable[dict], *, url: str, default: str, floor: date, stats: dict | None = None) -> Iterator[Item]:
    """一份清冊的列 → 法人捐款的 Item（個人、匿名、遮蔽、看不出是法人、近 5 年以前、利息退款作廢的都不產生）。
    stats（給盤點用）：rows＝全部列、legal＝法人列（含 5 年以前）、kept＝產生的筆數、masked＝名字遮蔽的列。"""
    stats = stats if stats is not None else {}
    last_campaign: dict[str, str] = {}
    seen: dict[str, int] = {}
    for row in rows:
        stats["rows"] = stats.get("rows", 0) + 1
        sheet = row.get("sheet", "")
        campaign = _campaign(row, last_campaign.get(sheet, ""), default)
        last_campaign[sheet] = campaign
        if SKIP_ROW_RE.search(" ".join((row["name"], row.get("receipt", ""), row.get("note", ""), row.get("purpose", "")))):
            continue
        amount = parse_amount(row["amount_text"])
        if not amount:
            continue
        if MASK_RE.search(row["name"]):
            stats["masked"] = stats.get("masked", 0) + 1
            continue
        hit = legal_person(row["name"])
        if hit is None:
            continue
        stats["legal"] = stats.get("legal", 0) + 1
        on = parse_date(row["date_text"])
        if on is None or on < floor:
            continue
        name, ubn, kind = hit
        base = relief_id(url, row.get("receipt") or "", on.isoformat(), donors.identity_key(name), str(amount))
        seen[base] = seen.get(base, 0) + 1  # 同一份清冊同收據同金額列兩次：兩筆都留
        stats["kept"] = stats.get("kept", 0) + 1
        yield Item(
            "relief", "",
            {"donor_name": name, "donor_ubn": ubn, "donor_kind": kind, "donated_on": on, "amount": amount,
             "campaign": campaign, "recipient": RECIPIENT},
            source_url=url, external_id=base if seen[base] == 1 else f"{base}-{seen[base]}",
        )


def window_start(since_roc: int | None) -> date:
    return date(since_roc + 1911, 1, 1) if since_roc else date(date.today().year - 4, 1, 1)


def fetch(client: PoliteClient, limit: int | None = None, *, since_roc: int | None = None,
          listed: list[int] | None = None, stats: dict | None = None) -> Iterator[Item]:
    """逐個列表頁找清冊檔、下載、解析。公告日期在近 5 年開頭以前的檔案不下載（裡面的捐款一定更早）。
    limit 算的是檔案數。stats：{檔案網址: {title, rows, legal, kept, masked}}，盤點用。"""
    floor = window_start(since_roc)
    files = 0
    for pattern, default, title_re in LISTS:
        seen: set[str] = set()
        for page_no in range(1, MAX_PAGES + 1):
            found = [f for f in list_files(client.get(pattern.format(page=page_no)).text, title_re) if f[0] not in seen]
            if not found:
                break
            if listed is not None:
                listed[0] += len(found)
            for url, title, published in found:
                seen.add(url)
                if published is not None and published < floor:
                    continue
                if limit is not None and files >= limit:
                    return
                files += 1
                one: dict = {"title": title}
                if stats is not None:
                    stats[url] = one
                yield from file_items(file_rows(client.get(url).content), url=url, default=default, floor=floor, stats=one)
