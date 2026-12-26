"""監察院糾正案、調查報告、彈劾案（LK-173）：兒少安置機構發生的事件，監察院糾正主管機關。

**目前停用（LK-347）**：2026-12-26 從正式站主機確認，www.cy.gov.tw 與 cybsbox.cy.gov.tw 整站（含 robots.txt）
都要先過真人驗證（Cloudflare，回 403、標頭 `cf-mitigated: challenge`）；開放資料平臺上的「監察院公報」檔案也在同一道驗證後面。
我們不繞過，所以拿掉排程；程式與測試留著，對方放行後把排程加回來就能用。

來源（2026-12-02 開發時不需登入、沒有驗證，兩個網域的 robots.txt 都是 404）：
- 列表 GET `https://www.cy.gov.tw/CyBsBox.aspx?n={n}&CSN={csn}&page={page}&PageSize=200`：
  糾正 n=134&CSN=2、調查 n=133&CSN=1、彈劾 n=135&CSN=4。每列：審議日期、案號、案由全文、檔案下載（PDF）。
- 案文 PDF `https://cybsbox.cy.gov.tw/CYBSBoxSSL/edoc/download/<id>`，有文字層；舊檔有轉碼字（「帅」＝幼、「尌」＝就）。

流程：列表全抓 → 案由用關鍵字篩候選 → 只下載候選的 PDF → 在案由與案文找機構全名、對組織 → 一律進審核佇列。

不存人名（LK-171 條件）：案由與案文都只在記憶體裡比對，**不存原文**；存下來的只有案號、日期、類型、
被糾正機關（機關名）、對到的機構名稱與它出現在哪幾頁。列表上檔案連結的 title（常寫「○姓處長…案」）也不讀。

涉案與順帶提到（LK-173 條件）：調查報告常列出「履勘」「座談」「訪談」的機構，那些不是事件發生地。
案文以句為單位（。；換行切），句子裡有 EXCLUDE_CONTEXT_RE 的字就整句不算；只出現在那種句子的機構不收。
匿名的（A 機構、某安置機構、○○家園）本來就沒有名稱可對，名稱前面是「某、該、本、A～Z、甲乙丙、○」的不收。
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date

from bs4 import BeautifulSoup

from .grants import LEGAL_PREFIX_RE, OrgMatcher, normalize
from .http import PoliteClient
from .items import Item, roc_date

KEY = "control_yuan"
SOURCE_NAME = "監察院 糾正案、調查報告、彈劾案"
SITE = "https://www.cy.gov.tw"
LIST_URL = SITE + "/CyBsBox.aspx?n={n}&CSN={csn}&page={page}&PageSize={size}"
PAGE_SIZE = 200
MAX_PDF_BYTES = 40_000_000
MAX_PAGES = 200  # 一種案件最多翻幾頁（調查約 6,000 筆＝30 頁）：網站改版、頁碼讀錯時不會無限翻


@dataclass(frozen=True)
class CaseList:
    case_type: str  # correction｜investigation｜impeachment
    label: str
    n: int
    csn: int


LISTS = (
    CaseList("correction", "糾正", 134, 2),
    CaseList("investigation", "調查", 133, 1),
    CaseList("impeachment", "彈劾", 135, 4),
)
LIST_PAGES = {c.case_type: LIST_URL.format(n=c.n, csn=c.csn, page=1, size=PAGE_SIZE) for c in LISTS}

# ── 文字正規化 ──────────────────────────────────────────────
# 舊案文 PDF 的字型對應錯字（2026-12-02 掃 198 份候選案文的文字層，不在 Big5 裡、上下文看得出原字的）：
# 「育帅院」（32 份）、「尌讀」、「以冺」＝以免、「分冸」＝分別、「形圕」＝形塑、「杒絕」＝杜絕、「帄均」＝平均。比對前換回正字
GLYPH_FIXES = str.maketrans({
    "帅": "幼", "尌": "就", "冺": "免", "冸": "別", "圕": "塑", "杒": "杜", "帄": "平",
    "内": "內", "査": "查", "啓": "啟", "爲": "為", "衞": "衛", "敍": "敘", "没": "沒", "説": "說", "别": "別",
})


def normalize_text(text: str) -> str:
    """相容字（康熙部首「⽅」、全形英數）換一般字、轉碼字換回正字。一個字換一個字（長度不變）。"""
    out = []
    for ch in text or "":
        folded = unicodedata.normalize("NFKC", ch)
        out.append(folded if len(folded) == 1 else ch)
    return "".join(out).translate(GLYPH_FIXES)


def _squash(text: str) -> str:
    """PDF 文字層每行斷開、字間有空白：去掉所有空白（中文名稱會被斷在行尾）。"""
    return re.sub(r"\s+", "", text)


# ── 列表 ──────────────────────────────────────────────────
@dataclass
class CaseRow:
    case_type: str
    case_no: str
    decided_on: date | None
    summary: str  # 案由：只在記憶體裡篩選、比對，不存
    pdf_url: str
    page_url: str


def _cell(tr, *titles: str):
    for t in titles:
        td = tr.find("td", attrs={"data-title": t})
        if td is not None:
            return td
    return None


def _clean_summary(td) -> str:
    if td is None:
        return ""
    for a in td.find_all("a"):
        a.decompose()  # 「...詳全文」
    return " ".join(td.get_text(" ", strip=True).split())


def _pick_pdf(td) -> str:
    """檔案下載欄的 PDF：彈劾案的「審查決定書」不要，要案文；調查案要調查報告。"""
    if td is None:
        return ""
    pdfs = [a for a in td.find_all("a", href=True) if "pdf" in (a.get("class") or []) or a.get_text().lower().endswith(".pdf")]
    for a in pdfs:
        if "審查決定書" not in a.get_text():
            return a["href"]
    return pdfs[0]["href"] if pdfs else ""


def parse_list(html: str, case_type: str) -> tuple[list[CaseRow], int]:
    """列表頁 →（這頁的案件, 最後一頁頁碼）。"""
    soup = BeautifulSoup(html, "html.parser")
    rows: list[CaseRow] = []
    for tr in soup.select("table tr"):
        no_td = _cell(tr, "案號", "調查案號")
        if no_td is None:
            continue
        case_no = "".join(no_td.get_text(strip=True).split())
        if not case_no:
            continue
        summary_td = _cell(tr, "文件案由/案名")
        link = summary_td.find("a", href=True) if summary_td is not None else None
        page_url = SITE + link["href"] if link is not None and link["href"].startswith("/") else ""
        rows.append(CaseRow(
            case_type=case_type,
            case_no=case_no,
            decided_on=roc_date(_cell(tr, "審議日期").get_text(strip=True)) if _cell(tr, "審議日期") else None,
            summary=_clean_summary(summary_td),
            pdf_url=_pick_pdf(_cell(tr, "檔案下載")),
            page_url=page_url,
        ))
    last = 1
    for a in soup.select("a[href*='page=']"):
        if m := re.search(r"[?&]page=(\d+)", a["href"]):
            last = max(last, int(m.group(1)))
    return rows, last


# ── 候選：案由關鍵字 ────────────────────────────────────────
# 兒少安置機構相關的字；「兒少」「家園」很寬，只用來決定要不要下載 PDF（真正收不收看有沒有對到機構名稱）
CANDIDATE_RE = re.compile(
    r"安置機構|安置中心|安置|育幼院|少年之家|少女之家|兒童之家|兒少之家|家園|教養院|兒童福利中心|少年學園|院童|院生|兒少|兒童及少年福利機構"
)
# 不收（ticket 邊界）：寄養家庭、少年輔育院與矯正學校（矯正機關）——案由只有這些、沒有其他安置機構字樣的不下載
OUT_OF_SCOPE_RE = re.compile(r"寄養|少年輔育院|矯正學校|少年觀護所|誠正中學|明陽中學|勵志中學|敦品中學")
STRONG_RE = re.compile(r"安置機構|安置中心|育幼院|少年之家|少女之家|兒童之家|兒少之家|教養院|兒童福利中心|少年學園|院童|院生")


def is_candidate(summary: str) -> bool:
    s = normalize_text(summary)
    if not CANDIDATE_RE.search(s):
        return False
    if OUT_OF_SCOPE_RE.search(s) and not STRONG_RE.search(OUT_OF_SCOPE_RE.sub("", s)):
        return False
    return True


# ── 案文 ──────────────────────────────────────────────────
def pdf_pages(pdf: bytes) -> list[str]:
    """PDF → 每頁文字（已正規化）。讀不到文字層的頁是空字串。"""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf)
    pages = []
    try:
        for i in range(len(doc)):
            page = doc[i]
            tp = page.get_textpage()
            pages.append(normalize_text(tp.get_text_range()))
            tp.close()
            page.close()
    finally:
        doc.close()
    return pages


RESPONDENT_RE = re.compile(r"壹、?被糾正機關[：:](.+?)(?:貳、|案由[：:])")


def respondents(text: str) -> str:
    """糾正案文開頭「壹、被糾正機關：花蓮縣政府。」→「花蓮縣政府」。只取機關名（不含人名），找不到回空字串。"""
    m = RESPONDENT_RE.search(_squash(text[:3000]))
    if not m:
        return ""
    value = m.group(1).strip("。．.，, ")
    return value[:200]


# ── 機構名稱 → 組織 ─────────────────────────────────────────
FACILITY_SUFFIX = r"(?:育幼院|少年之家|少女之家|兒童之家|兒少之家|家園|教養院|兒童福利中心|少年學園|安置機構|安置中心)"
FACILITY_END_RE = re.compile(FACILITY_SUFFIX)
# 名稱前面是這些字＝匿名或代稱（某安置機構、該育幼院、A 家園、○○家園），不收
ANON_RE = re.compile(r"(?:某|該|本|此|各|其|貴|[A-ZＡ-Ｚa-z甲乙丙丁戊○◯〇Ｏ*＊])$")
# 子句裡有這些字：是履勘、座談、訪談、參訪、詢問等調查程序順帶提到的機構，不是事件發生地（LK-173 條件）
EXCLUDE_CONTEXT_RE = re.compile(
    r"履勘|座談|訪談|約詢|詢問|詢據|函詢|參訪|訪查|訪視|諮詢|赴|專家學者|邀請|出席|列席|表示"
)
CLAUSE_RE = re.compile(r"[^。；;,:!?！？]+")
CJK = r"\u4e00-\u9fff"
NAME_RE = re.compile(rf"[{CJK}]+$")
ALIAS_RE = re.compile(rf"^\(下稱([{CJK}]{{2,20}})\)")
ATTACH_SPLIT_RE = re.compile(r"(附設|附屬)")
MAX_NAME = 60
PAGE_NO_RE = re.compile(r"^\s*[-－]?\s*\d{1,3}\s*[-－]?\s*$")
COUNTY = r"(?:臺灣省|台灣省)?(?:[臺台]北|新北|桃園|[臺台]中|[臺台]南|高雄|基隆|新竹|嘉義|苗栗|彰化|南投|雲林|屏東|宜蘭|花蓮|[臺台]東|澎湖|金門|連江)[縣市]"
_CORE = rf"[{CJK}]{{1,15}}?{FACILITY_SUFFIX}"
_PARENT = rf"[{CJK}]{{2,30}}?(?:基金會|協會|教會|教區|福利會|總會|學會|慈善會|服務會|促進會|聯合會|中會)"
# 對不到組織時，認得出是「具名機構」的寫法（要整段寫在名稱尾端）：
#   法人＋上層組織＋附設＋（縣市）（私立）機構名 ｜ 法人＋（縣市或宗教別）私立＋機構名 ｜ 縣市＋私立＋機構名
NAMED_RES = (
    re.compile(rf"(?:財團|社團)法人{_PARENT}(?:附設|附屬)(?:{COUNTY})?(?:私立)?{_CORE}$"),
    re.compile(rf"(?:財團|社團)法人(?:{COUNTY}|[{CJK}]{{0,4}}?)私立{_CORE}$"),
    re.compile(rf"{COUNTY}(?:私立|公設民營){_CORE}$"),
)
NAME_START_RE = re.compile(rf"(?:財團|社團)法人|{COUNTY}|私立")
# 機構名稱裡不該有的字：代稱、連接詞、職稱（名稱切錯了，或夾到人名）
BAD_NAME_RE = re.compile(r"某|○|及|或|執行長|董事長|院長|主任|職位|接任|辦理|承辦|所設|經營|補助")


def _bare(name: str) -> str:
    """「財團法人臺灣省天主教會新竹教區附設苗栗縣私立聖方濟育幼院」→「聖方濟育幼院」：
    去掉法人類別，以及最後一個「附設／私立／公設民營」以前的字（含「某縣市」）。"""
    name = LEGAL_PREFIX_RE.sub("", name)
    name = re.split(r"附設|附屬|私立|公設民營|公立", name)[-1]
    return re.sub(r"^(?:臺灣省|台灣省)?(?:..[縣市])", "", name) if re.match(r"^(?:臺灣省|台灣省)?..[縣市].{3,}", name) else name


def document_text(pages: list[str]) -> tuple[str, list[int]]:
    """每頁去掉頁碼那一行、去掉空白後接起來（名稱常被斷在兩頁之間：「…附設苗栗縣私」「2」「立聖方濟育幼院」）。
    →（全文, 每頁在全文的起點）。"""
    starts, parts, pos = [], [], 0
    for page in pages:
        lines = [ln for ln in page.splitlines() if not PAGE_NO_RE.match(ln)]
        text = _squash("".join(lines))
        starts.append(pos)
        parts.append(text)
        pos += len(text)
    return "".join(parts), starts


def _page_of(starts: list[int], pos: int) -> int:
    page = 1
    for i, s in enumerate(starts, start=1):
        if s <= pos:
            page = i
    return page


@dataclass
class Mention:
    ubn: str
    facility: str
    name: str
    start: int
    end: int


class FacilityFinder:
    """在一段文字裡找具名的機構、對組織。

    全名：機構後綴（育幼院、少年之家…）往前取 3～60 個中文字的每一種切法，用 OrgMatcher 比（完全相同且唯一；
    「X附設Y」歸上層的 X），取最長對到的；「X附設Y」的 X 不在 OrgMatcher 認得的上層字尾（例「天主教福利會」）時，
    另外拿 X 單獨比一次。都對不到、但看得出是具名機構（有法人字樣或「私立」）的，回傳名稱、統編空白（進審核清單等管理員指定）。
    簡稱（bare=True，只給案由用）：去掉法人類別、附設與縣市私立後，跟站上組織的同樣簡稱比，唯一才算（例：「禪光育幼院」）。"""

    def __init__(self, orgs: Iterable[tuple[str, str]]):
        # 組織名稱也照案文的規則正規化（名冊寫「啓智」、案文寫「啟智」）
        orgs = [(ubn, normalize_text(name)) for ubn, name in orgs if ubn and name]
        self.matcher = OrgMatcher(orgs)
        by_bare: dict[str, set[str]] = defaultdict(set)
        for ubn, name in orgs:
            if ubn and name:
                bare = _bare(normalize(normalize_text(name)))
                if len(bare) >= 4 and FACILITY_END_RE.search(bare[-6:]):
                    by_bare[bare].add(ubn)
        self.by_bare = {k: next(iter(v)) for k, v in by_bare.items() if len(v) == 1}

    def _full(self, name: str) -> tuple[str, str] | None:
        hit = self.matcher.match(name)
        if hit is not None:
            return hit
        parts = ATTACH_SPLIT_RE.split(name, maxsplit=1)
        if len(parts) == 3 and (parent := self.matcher.match(parts[0])) is not None and not parent[1]:
            return parent[0], parts[2]
        return None

    def find(self, text: str, bare: bool = False) -> list[Mention]:
        found: list[Mention] = []
        for m in FACILITY_END_RE.finditer(text):
            end = m.end()
            head = NAME_RE.search(text[max(0, end - MAX_NAME):end])
            if head is None:
                continue
            phrase = head.group(0)
            if text[max(0, end - len(phrase) - 3):end - len(phrase)].endswith("(下稱") or len(phrase) <= len(m.group(0)):
                continue
            base = end - len(phrase)
            hit = None
            for i in range(len(phrase) - len(m.group(0))):  # 從最長的開始
                if i and ANON_RE.search(phrase[i - 1]):
                    continue
                if (r := self._full(phrase[i:])) is not None:
                    hit = Mention(r[0], r[1], phrase[i:], base + i, end)
                    break
            if hit is None and bare:
                # 簡稱：名稱從法人字樣、縣市、「私立」開始，或整段就是簡稱（「禪光育幼院」）；前一個字是代稱的不算
                starts = [x.start() for x in NAME_START_RE.finditer(phrase)]
                for i in sorted({*starts, *range(len(phrase) - 3)}):
                    if i and ANON_RE.search(phrase[i - 1]):
                        continue
                    if (ubn := self.by_bare.get(_bare(normalize(phrase[i:])))) is not None:
                        shown = min((s for s in starts if s <= i), default=i) if i in starts else i
                        hit = Mention(ubn, "", phrase[shown:], base + shown, end)
                        break
            if hit is None and (name := _named(phrase)):
                hit = Mention("", "", name, end - len(name), end)
            if hit is not None:
                found.append(hit)
        return found


def _named(phrase: str) -> str:
    """對不到組織時：照 NAMED_RES 的寫法認得出是具名機構才回傳名稱（取最長的那種寫法）；
    匿名、代稱、「某寺附設育幼院」、名稱裡夾了職稱或連接詞（切錯、或夾到人名）的都不算。"""
    best = ""
    for rx in NAMED_RES:
        for start in range(len(phrase)):
            m = rx.match(phrase, start)
            if m:
                if len(m.group(0)) > len(best):
                    best = m.group(0)
                break
    if not best or BAD_NAME_RE.search(best):
        return ""
    core = _bare(best)
    suffix = FACILITY_END_RE.search(core)
    if suffix is None or suffix.start() < 2 or ANON_RE.search(core[: suffix.start()][-1:]):
        return ""
    return best


@dataclass
class CaseHit:
    ubn: str
    facility: str
    name: str
    location: str  # summary｜body
    pages: list[int] = field(default_factory=list)


def _key(m: Mention) -> str:
    return m.ubn or normalize(m.name)


def find_hits(finder: FacilityFinder, summary: str, pages: list[str]) -> tuple[list[CaseHit], list[dict]]:
    """→（涉案的機構, 只在履勘／座談等子句出現而略過的機構）。

    涉案＝在案由，或在案文「不是調查程序」的子句裡寫出全名（或可對到的附設全名）。子句以。；,: 切；
    子句本身或緊接的下一個子句有 EXCLUDE_CONTEXT_RE 的字（履勘、座談、訪談、詢問、赴…）就不算。
    後文只用簡稱（下稱…）的提及只拿來記頁碼，不會讓一間機構變成涉案。
    提及位置：機構的簡稱（去掉法人、附設、縣市私立）出現在案由＝「案由」，否則＝「只在案文」。"""
    summary_sq = _squash(normalize_text(summary))
    hits: dict[str, CaseHit] = {}
    for m in finder.find(summary_sq, bare=True):
        hits.setdefault(_key(m), CaseHit(m.ubn, m.facility, m.name, "summary"))
    text, starts = document_text(pages)
    clauses = [(c.start(), c.group(0)) for c in CLAUSE_RE.finditer(text)]
    skipped: dict[str, dict] = {}
    aliases: dict[str, set[str]] = defaultdict(set)
    for idx, (offset, clause) in enumerate(clauses):
        nxt = clauses[idx + 1][1] if idx + 1 < len(clauses) else ""
        excluded = bool(EXCLUDE_CONTEXT_RE.search(clause) or EXCLUDE_CONTEXT_RE.search(nxt))
        for m in finder.find(clause):
            key = _key(m)
            page = _page_of(starts, offset + m.start)
            if a := ALIAS_RE.match(clause[m.end:]):
                aliases[key].add(a.group(1))
            if excluded:
                if key not in hits:
                    s = skipped.setdefault(key, {"ubn": m.ubn, "facility": m.facility, "name": m.name, "pages": []})
                    if page not in s["pages"]:
                        s["pages"].append(page)
                continue
            hit = hits.get(key)
            if hit is None:
                hit = hits[key] = CaseHit(m.ubn, m.facility, m.name, "body")
            elif len(m.name) > len(hit.name):
                hit.name, hit.facility = m.name, m.facility or hit.facility
            if page not in hit.pages:
                hit.pages.append(page)
    # 同一間機構對不到組織的另一種寫法（「苗栗縣私立德芳教養院」 vs 對到的全名）：簡稱一樣就併進去
    matched_bare = {_bare(normalize(h.facility or h.name)): k for k, h in hits.items() if h.ubn}
    for key in [k for k, h in hits.items() if not h.ubn]:
        target = matched_bare.get(_bare(normalize(hits[key].name)))
        if target is not None:
            dup = hits.pop(key)
            if dup.location == "summary":
                hits[target].location = "summary"
            hits[target].pages.extend(p for p in dup.pages if p not in hits[target].pages)
    by_bare: dict[str, str] = {}
    for key in sorted(hits, key=lambda k: -len(hits[k].name)):
        if hits[key].ubn:
            continue
        b = _bare(normalize(hits[key].name))
        if b in by_bare:
            dup = hits.pop(key)
            keep = hits[by_bare[b]]
            keep.pages.extend(p for p in dup.pages if p not in keep.pages)
            if dup.location == "summary":
                keep.location = "summary"
        else:
            by_bare[b] = key
    for key, hit in hits.items():
        short = _bare(hit.facility or hit.name)
        if hit.location == "body" and len(short) >= 4 and short in summary_sq:
            hit.location = "summary"
        for alias in aliases.get(key, ()):
            for m in re.finditer(re.escape(alias), text):
                if (page := _page_of(starts, m.start())) not in hit.pages:
                    hit.pages.append(page)
        hit.pages.sort()
    return list(hits.values()), [v for k, v in skipped.items() if k not in hits]


def to_item(row: CaseRow, hit: CaseHit, respondent: str, facilities_in_case: int = 1) -> Item:
    """只存結構化欄位：不存案由、案文原文（可能有人名）。"""
    key = hit.ubn or normalize(hit.name)
    return Item(
        kind="cy_case",
        ubn=hit.ubn,
        external_id=f"{row.case_no}|{key}"[:50],
        source_url=row.pdf_url or row.page_url,
        data={
            "org_name": hit.name,
            "facility": hit.facility,
            "case_no": row.case_no,
            "case_type": row.case_type,
            "decided_on": row.decided_on,
            "respondent": respondent,
            "location": hit.location,
            "pages": hit.pages[:20],
            "pdf_url": row.pdf_url,
            "page_url": row.page_url,
            # 這份案文一共寫到幾間機構（全名、不在履勘子句）：很多間的多半是列表或統計，審核時要特別確認
            "facilities_in_case": facilities_in_case,
        },
    )


@dataclass
class Stats:
    listed: int = 0
    candidates: int = 0
    downloaded: int = 0
    unreadable: int = 0
    cases_hit: int = 0
    items: int = 0
    context_skipped: list = field(default_factory=list)

    def note(self) -> str:
        """寫進執行紀錄的備註（後台「爬蟲執行紀錄」看得到）。"""
        return (f"列表 {self.listed} 筆、候選 {self.candidates} 件、下載案文 {self.downloaded} 份"
                + (f"（讀不到 {self.unreadable} 份）" if self.unreadable else "")
                + f"、寫到機構的 {self.cases_hit} 案 {self.items} 筆；只在履勘／座談等句子出現而略過的機構 {len(self.context_skipped)} 筆")


def list_rows(client: PoliteClient, lst: CaseList) -> Iterator[CaseRow]:
    page, last = 1, 1
    while page <= min(last, MAX_PAGES):
        html = client.get(LIST_URL.format(n=lst.n, csn=lst.csn, page=page, size=PAGE_SIZE)).text
        rows, last = parse_list(html, lst.case_type)
        if not rows:
            break
        yield from rows
        page += 1


def fetch(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = (),
          listed: list[int] | None = None, stats: Stats | None = None, pdf_cache=None) -> Iterator[Item]:
    """三種列表全抓 → 案由關鍵字篩候選 → 下載候選 PDF → 找機構。limit 算的是下載的 PDF 數（試跑用）。
    pdf_cache：測試與本機實跑可給 {pdf_url: bytes} 的快取（dict 介面），不重複下載。"""
    stats = stats if stats is not None else Stats()
    finder = FacilityFinder(orgs)
    candidates: list[CaseRow] = []
    for lst in LISTS:
        for row in list_rows(client, lst):
            stats.listed += 1
            if is_candidate(row.summary):
                candidates.append(row)
    if listed is not None:
        listed[0] += stats.listed
    stats.candidates = len(candidates)
    for row in candidates:
        if limit is not None and stats.downloaded >= limit:
            break
        if not row.pdf_url:
            pages: list[str] = []
        else:
            data = pdf_cache.get(row.pdf_url) if pdf_cache is not None else None
            if data is None:
                data = client.request("GET", row.pdf_url, max_bytes=MAX_PDF_BYTES).content
                if pdf_cache is not None:
                    pdf_cache[row.pdf_url] = data
            stats.downloaded += 1
            try:
                pages = pdf_pages(data)
            except Exception:  # noqa: BLE001 — 壞檔、不是 PDF：只用案由
                stats.unreadable += 1
                pages = []
        hits, skipped = find_hits(finder, row.summary, pages)
        for s in skipped:
            stats.context_skipped.append({"case_no": row.case_no, **s})
        if not hits:
            continue
        stats.cases_hit += 1
        respondent = respondents("\n".join(pages[:2])) if row.case_type == "correction" else ""
        for hit in hits:
            stats.items += 1
            yield to_item(row, hit, respondent, len(hits))
