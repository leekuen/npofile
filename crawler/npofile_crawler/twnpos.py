"""台灣公益團體自律聯盟「好事大平台」會員財務報告（LK-25）。

自律聯盟會員每年 6 月繳交前一年度財務報告，聯盟放在各會員頁「瀏覽財務報告」連到的公開 Google 雲端資料夾，
檔名固定為「{民國年度}_financial-report_{會員編號}[_NN].pdf」。報告是各會員自己的財務報表（多半是會計師查核報告），
格式不一、多數是掃描檔：先讀 PDF 文字，讀不到再用影像辨識（OCR）。

找「捐款收入／捐贈收入」（有「…合計」優先）、「收入合計／收入總計」與「支出合計／費用總計」三行，取最左邊的金額（本年度欄）；
捐款大於收入合計就整頁不採用；讀不到的欄位留空，不猜，也不自己加總（公司格式的損益表沒有合計行，就只有捐款）。
支出合計常印在下一頁，捐款那頁沒有就看下一頁（LK-74）。

網站前台資料來源：
- 會員清單：`https://api.oen.tw/api/donee/twnpos/articles?tags=…&limit=500`（網站自己一次要 500 筆）
- 會員頁：`https://twnpos.org.tw/team/{id}?_data=routes/team.$articleId`（Remix 的頁面資料）
- 雲端資料夾檔案清單、下載：Google 官方服務（drive.py，LK-337）。沒設金鑰時照舊用
  `https://drive.google.com/embeddedfolderview?id={資料夾}` 與 `https://drive.google.com/uc?export=download&id={檔案}`

會員桑基圖背後的試算表不公開，不從那裡取資料。
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from urllib.parse import quote

from pdfminer.high_level import extract_pages
from pdfminer.pdfparser import PDFSyntaxError
from pdfminer.psparser import PSException

from . import drive
from .grants import OrgMatcher
from .http import PoliteClient
from .items import Item
from .swft import _words
from .website import clean as clean_website

SITE = "https://twnpos.org.tw"
SITE_URL = SITE + "/team"
SOURCE_NAME = "台灣公益團體自律聯盟 好事大平台"
TAGS = ("一般民眾,中介團體&急難救助,老人,身心障礙者,兒童&青少年,心理衛生,成癮者,受刑人/更生人,原住民,LGBTQ+,"
        "家庭,疾病患者,婦女,環境保護&動物保護,街友")
LIST_URL = "https://api.oen.tw/api/donee/twnpos/articles?tags={tags}&locale=zh-TW&limit=500"
DRIVE_RE = re.compile(r"https://drive\.google\.com/[^\"'<> ]+")
DRIVE_ID_RE = re.compile(r"(?:/folders/|/file/d/|[?&]id=)([\w-]{10,})")
FILE_RE = re.compile(r"^(\d{3})_financial-report_([A-Z]\d{3,5})(?:_(\d+))?\.pdf$", re.I)
MAX_PDF_BYTES = 80_000_000   # 太大的檔（多半是整本年報掃描）不下載
OCR_PAGES = 15               # 影像辨識最多看前幾頁找收支表
# 解析規則的版本：改了讀數字的規則就加一，舊版讀過的報告下次會重新下載、重新解析（LK-74）
# 1＝捐款收入、收入合計（LK-25）；2＝加讀支出合計；3＝會計師報告的「經費收入合計／經費支出合計」（LK-214）
PARSER_VERSION = 3

# 影像辨識常把繁體認成簡體，比對科目名稱前先換回來
S2T = str.maketrans({"计": "計", "赠": "贈", "总": "總", "额": "額", "费": "費", "业": "業", "务": "務",
                     "补": "補", "损": "損", "资": "資", "际": "際", "项": "項", "经": "經", "净": "淨", "会": "會"})
# 教會等宗教團體的捐款科目叫「奉獻收入」（辨識常多認一個字，例「奉獻献收入」）
# 財團法人常寫「受贈收入」；有的表在「收入」底下只寫「捐贈」兩個字（LK-280，2026-12-11 抽樣自律聯盟掃描財報）
DONATION_RE = re.compile(r"^(?:(?:捐(?:款|贈|助)|受(?:贈|捐)|奉獻.?)收入(?:合計|總計)?|捐(?:款|贈))$")
# 辨識常把「合計」多認一個字（「支出合計计」）；預算對照表叫「本會經費收入／支出」；「本期收入／支出」是現金出納表的，不收
# 公司格式（財團法人會計處理準則）的收支表叫「收益合計／費損合計」（LK-280）
TOTAL_RE = re.compile(r"^(?:(?:本期)?收入(?:合計|總計|總額|淨額)計?|收益(?:合計|總計)計?|總收入|經費總收入(?:合計)?計?|經費收入(?:合計|總計)計?|本會(?:經費)?收入)$")
EXPENSE_RE = re.compile(r"^(?:(?:支出|費用|費損|成本及費用)(?:合計|總計|總額)計?|總支出|經費總支出(?:合計)?計?|經費支出(?:合計|總計)計?|本會(?:經費)?支出)$")
# 科目後面的附註（「捐贈收入（附註三及十五）」）比對前拿掉
NOTE_RE = re.compile(r"[（(][^（()）]*[）)]$")
# 金額要有正確的千分位（辨識雜訊常把數字拆錯）；小於 1,000 的不算
AMOUNT_RE = re.compile(r"^\(?-?\d{1,3}(?:,\d{3})+\)?$")


@dataclass(frozen=True)
class Member:
    id: str
    no: str      # 會員編號，例 F0366
    name: str


@dataclass(frozen=True)
class ReportFile:
    year: int    # 民國年度
    file_id: str
    name: str

    @property
    def view_url(self) -> str:
        return f"https://drive.google.com/file/d/{self.file_id}/view"


def list_members(client: PoliteClient) -> list[Member]:
    data = client.get(LIST_URL.format(tags=quote(TAGS, safe=","))).json()
    out = []
    for a in (data.get("data") or {}).get("articles") or []:
        no = (a.get("subtitle") or "").replace("會員編號：", "").strip()
        if a.get("id") and a.get("title"):
            out.append(Member(id=a["id"], no=no, name=re.sub(r"\s+", "", a["title"])))
    return out


PROFILE_TITLES = ("組織介紹", "服務宗旨")
WEBSITE_RE = re.compile(r"官方網站\s*[:：]?\s*(?:<[^>]+>\s*)*?<a[^>]+href=\"(https?://[^\"]+)\"")


def _plain(html: str) -> str:
    from bs4 import BeautifulSoup

    return re.sub(r"\s+", " ", BeautifulSoup(html or "", "html.parser").get_text(" ")).strip()


def member_profile(client: PoliteClient, member: Member) -> tuple[str, str]:
    """會員頁的（官方網站, 「組織介紹」＋「服務宗旨」原文）（LK-65）；沒有就是空字串。組織自己填在自律聯盟的。"""
    post = client.get(f"{SITE}/team/{member.id}", params={"_data": "routes/team.$articleId"}).json().get("post") or {}
    website, parts = "", []
    for s in (post.get("i18nData") or {}).get("sections") or []:
        c = s.get("content") or {}
        if s.get("type") != "pureText":
            continue
        html = c.get("text") or ""
        if not website and (m := WEBSITE_RE.search(html)):
            website = clean_website(m.group(1))
        if (c.get("title") or "").strip() in PROFILE_TITLES:
            text = _plain(html)
            if text:
                parts.append(f"{c['title'].strip()}：{text}")
    return website, "\n".join(parts)


def report_link(client: PoliteClient, member: Member) -> str | None:
    """會員頁「瀏覽財務報告」的連結；短網址（supr.link）的頁面裡才有真正的雲端網址。"""
    post = client.get(f"{SITE}/team/{member.id}", params={"_data": "routes/team.$articleId"}).json().get("post") or {}
    for s in (post.get("i18nData") or {}).get("sections") or []:
        c = s.get("content") or {}
        if s.get("type") == "callToAction" and "財務" in (c.get("text") or "") and c.get("link"):
            link = c["link"]
            if "drive.google.com" not in link:
                m = DRIVE_RE.search(client.get(link).text)
                link = m.group(0) if m else None
            return link
    return None


def _folder_files(client: PoliteClient, folder_id: str) -> list[tuple[str, str]]:
    """資料夾裡的檔案 [(檔案編號, 檔名)]；讀不到回空的，原因在執行紀錄（drive.note）。"""
    if drive.api_key():
        return drive.list_folder(client, folder_id) or []
    drive.used_old_way(client)
    html = client.get("https://drive.google.com/embeddedfolderview", params={"id": folder_id}).text
    ids = re.findall(r'href="https://drive\.google\.com/file/d/([\w-]+)/view', html)
    return list(zip(ids, re.findall(r'class="flip-entry-title">([^<]+)<', html)))


def list_reports(client: PoliteClient, link: str) -> list[ReportFile]:
    m = DRIVE_ID_RE.search(link or "")
    if not m:
        return []
    best: dict[int, tuple[int, ReportFile]] = {}
    for fid, name in _folder_files(client, m.group(1)):
        f = FILE_RE.match(name.strip())
        if not f:
            continue
        year, suffix = int(f.group(1)), int(f.group(3) or 0)
        # 同一年有「_01」等多份時取沒有編號的（正本），否則取編號最大的
        rank = 1000 if suffix == 0 else suffix
        if year not in best or rank > best[year][0]:
            best[year] = (rank, ReportFile(year=year, file_id=fid, name=name.strip()))
    return [rf for _, rf in sorted(best.values(), key=lambda x: -x[1].year)]


# ── 解析 ───────────────────────────────────────────────────────────────────


def _clean(tokens: Iterable[tuple[float, float, float, str]]) -> list[tuple[float, float, float, str]]:
    out = []
    for r, a, b, t in tokens:
        t = re.sub(r"\s", "", t.translate(S2T))
        out.append((r, a, b, NOTE_RE.sub("", t) if not AMOUNT_RE.match(t) else t))
    return out


# 同一行右邊又出現別的科目（左右兩欄的表：「收入合計 … 支出合計 …」），金額只算到那裡為止
OTHER_LABEL_RE = re.compile(r"收入|收益|支出|費用|費損|成本|餘絀")


def _value(toks: list, pattern: re.Pattern, row_tol: float, prefer_subtotal: bool = False) -> int | None:
    """科目那一行、科目右邊最左邊的金額（本年度欄）；括號（負數寫法）拿掉。"""
    labels = [t for t in toks if pattern.match(t[3])]
    if prefer_subtotal:
        labels = [t for t in labels if t[3].endswith(("合計", "總計"))] or labels
    for lab in labels:
        row = [t for t in toks if abs(t[0] - lab[0]) <= row_tol and t[1] > lab[2]]
        stop = min((t[1] for t in row if OTHER_LABEL_RE.search(t[3])), default=float("inf"))
        nums = sorted((t for t in row if AMOUNT_RE.match(t[3]) and t[1] < stop), key=lambda t: t[1])
        if nums:
            return int(nums[0][3].strip("()").replace(",", ""))
    return None


def pick_expense(tokens: Iterable[tuple[float, float, float, str]], row_tol: float, donation: int,
                 income_total: int | None) -> int | None:
    """一頁的支出合計；跟收入差太多（五倍以上）多半是對錯行或讀到別張表，不收。"""
    expense = _value(_clean(tokens), EXPENSE_RE, row_tol)
    if expense is None or expense <= 0:
        return None
    if income_total is not None and not income_total / 5 <= expense <= income_total * 5:
        return None
    if expense < donation / 5:
        return None
    return expense


def pick_values(tokens: Iterable[tuple[float, float, float, str]], row_tol: float) -> dict[str, int] | None:
    """一頁的詞（行座標, 左, 右, 文字）→ 捐款收入、收入合計、支出合計（本年度＝同一行最左邊的金額）。

    找不到捐款收入回 None；收入合計、支出合計讀不到可以留空（有些表沒有這行、在下一頁，或辨識漏掉），
    但捐款大於收入合計就整頁不採用。"""
    toks = _clean(tokens)
    donation, total = _value(toks, DONATION_RE, row_tol, True), _value(toks, TOTAL_RE, row_tol)
    if donation is None:
        return None
    if total is not None and donation > total:  # 對錯行了，整頁不採用
        return None
    return {"donation": donation, "income_total": total, "expense_total": pick_expense(toks, row_tol, donation, total)}


def _text_pages(pdf: bytes) -> Iterator[list]:
    for page in extract_pages(io.BytesIO(pdf)):
        yield _words(page)


CJK_RE = re.compile(r"^[一-鿿]+$")


def merge_chars(tokens: Iterable[tuple[float, float, float, str]], row_tol: float) -> list[tuple[float, float, float, str]]:
    """把影像辨識拆開的單字接回一個詞（LK-280）。

    會計師報告常把科目排成「捐　贈　收　入」，影像辨識一個字認成一塊，拿整個詞比對永遠對不上。
    同一行、左右緊鄰（間距不超過字寬約 2 倍，框稍微重疊也算）的單一中文字接起來；
    辨識本來就認成一整塊的詞不再往後接字，免得把右邊附註欄的「三」「十五」接進科目名稱。"""
    rows: list[list] = []
    for t in sorted(tokens, key=lambda t: t[0]):
        if rows and abs(t[0] - rows[-1][0][0]) <= row_tol:
            rows[-1].append(t)
        else:
            rows.append([t])
    out = []
    for row in rows:
        merged: list[tuple[tuple, bool]] = []  # (詞, 是不是由單字接成的)
        for t in sorted(row, key=lambda t: t[1]):
            single = len(t[3]) == 1 and CJK_RE.match(t[3]) is not None
            if merged and single:
                (r, a, b, text), from_singles = merged[-1]
                width = t[2] - t[1]  # 一個字的寬度（接成的詞越來越長，不能拿它當字寬）
                if from_singles and -width / 2 <= t[1] - b <= width * 2:
                    merged[-1] = ((r, a, t[2], text + t[3]), True)
                    continue
            merged.append((t, single))
        out += [t for t, _ in merged]
    return out


def _ocr_pages(pdf: bytes) -> Iterator[list]:
    # 影像辨識的套件較大，只有遇到掃描檔才載入
    import pypdfium2 as pdfium
    from rapidocr_onnxruntime import RapidOCR

    engine = RapidOCR()
    doc = pdfium.PdfDocument(pdf)
    for i in range(min(len(doc), OCR_PAGES)):
        result, _ = engine(doc[i].render(scale=2).to_numpy())
        yield merge_chars([((b[0][1] + b[2][1]) / 2, b[0][0], b[1][0], t) for b, t, _conf in result or []], row_tol=18)


EMPTY = {"donation": None, "income_total": None, "expense_total": None, "method": ""}


def _scan(pages: Iterator[list], row_tol: float) -> dict | None:
    """第一個讀得到捐款的頁；那頁沒有支出合計就看下一頁（收支表常跨頁）。"""
    found = None
    for words in pages:
        if found is not None:
            found["expense_total"] = pick_expense(words, row_tol, found["donation"], found["income_total"])
            return found
        if values := pick_values(words, row_tol):
            if values["expense_total"] is not None:
                return values
            found = values
    return found


def parse_report(pdf: bytes, ocr: bool = True) -> dict:
    """→ {"donation", "income_total", "expense_total", "method"}；讀不到的數字是 None。"""
    try:
        if values := _scan(_text_pages(pdf), row_tol=3):
            return {**values, "method": "文字"}
    except (PDFSyntaxError, PSException, ValueError, KeyError):
        pass
    if ocr:
        try:
            if values := _scan(_ocr_pages(pdf), row_tol=18):
                return {**values, "method": "影像辨識"}
        except Exception:  # noqa: BLE001 — 單一檔案辨識失敗不中斷整批
            pass
    return dict(EMPTY)


# ── 抓取 ───────────────────────────────────────────────────────────────────


def download(client: PoliteClient, file_id_or_url: str) -> bytes | None:
    """下載雲端檔（給檔案編號或 /file/d/… 網址）；不是 PDF 或太大的回 None。"""
    m = DRIVE_ID_RE.search(file_id_or_url)
    file_id = m.group(1) if m else file_id_or_url
    if drive.api_key():
        resp = drive.fetch_file(client, file_id, MAX_PDF_BYTES)
        pdf = resp.content if resp is not None else b""
    else:
        drive.used_old_way(client)
        pdf = client.get("https://drive.google.com/uc", params={"export": "download", "id": file_id}).content
    return pdf if len(pdf) <= MAX_PDF_BYTES and pdf[:4] == b"%PDF" else None


def report_id(member: Member, year: int) -> str:
    return f"{member.no or member.id}-{year}"


def fetch(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
          orgs: Iterable[tuple[str, str]] = (), have: Iterable[str] = (),
          listed: list[int] | None = None) -> Iterator[Item]:
    """近 5 年每位會員每年一份財務報告，對到組織的一筆一個 Item。limit 算的是下載的報告份數。

    have：已經收過的來源編號（例 F0366-114），不再下載；名稱對不到組織的會員整位跳過。
    listed：給一個 [0]，會加上會員名單讀到幾位（含對不到的），沒有新報告時 crawl 看這個判斷網站有沒有改版（LK-60）。"""
    matcher = OrgMatcher(orgs)
    done = set(have)
    count = 0
    members = list_members(client)
    if listed is not None:
        listed[0] += len(members)
    for m in members:
        hit = matcher.match(m.name)
        if hit is None or hit[1]:
            continue
        link = report_link(client, m)
        if not link:
            continue
        reports = list_reports(client, link)
        if drive.usage(client).stopped:
            return
        for rf in reports:
            if since_roc is not None and rf.year < since_roc:
                continue
            if report_id(m, rf.year) in done:
                continue
            if limit is not None and count >= limit:
                return
            count += 1
            pdf = download(client, rf.file_id)
            if pdf is None and drive.is_later(client, rf.file_id):
                # 暫時下載不到：記了就算收過、以後不再下載，所以先不記（LK-337）
                if drive.usage(client).stopped:
                    return  # 雲端硬碟這次不能用了，其他會員也讀不到
                continue
            values = parse_report(pdf) if pdf else dict(EMPTY)
            yield Item(
                kind="financial",
                ubn=hit[0],
                external_id=report_id(m, rf.year),
                source_url=rf.view_url,
                data={
                    "year": rf.year,
                    "contributions": values["donation"],
                    "total_revenue": values["income_total"],
                    "total_expenses": values["expense_total"],
                    "document_url": rf.view_url,
                    "document_title": f"{m.name} {rf.year} 年度財務報告（自律聯盟）",
                    # 年度財務的「怎麼來的」：讀 PDF 文字＝text、影像辨識＝ocr、都讀不到就只留報告連結
                    "method": {"文字": "text", "影像辨識": "ocr"}.get(values["method"], "text"),
                    "notes": "掃描檔用影像辨識讀出，可能有誤" if values["method"] == "影像辨識" else "",
                    "filer_name": m.name,
                    "filer_no": m.no,
                    "parser": PARSER_VERSION,
                },
            )
