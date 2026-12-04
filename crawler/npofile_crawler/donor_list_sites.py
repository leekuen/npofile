"""清冊網址的站別讀法（LK-124）：通用讀法（donor_list_urls.find_lists）找不到清冊、或看不出接受／支付的基金會，
逐站寫怎麼找到每一年的清冊檔、是哪一種清冊。後台「清冊網址」每一筆可以指定讀法，沒指定照通用讀法。

- 只讀不必登入、不必申請、robots.txt 沒擋的公開頁；頁面要 JavaScript 才載入的，讀頁面自己呼叫的那個公開資料網址
  （跟一般瀏覽器開這一頁時送的請求一樣），不跑瀏覽器、不改識別字串。
- 找到的每一份檔都帶著方向（接受／支付）：方向來自該站頁面固定寫明的字（下拉選單的檔名、分頁的欄名、資料夾名），
  檔案裡的標題看得出方向時仍以檔案為準（orgsite.download_list），兩者都看不出就不收。
- 讀檔、個人門檻、去重同 annual_donors（LK-48）與 donor_list_urls（LK-111）。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from urllib.parse import quote, unquote, urljoin, urlparse

from bs4 import BeautifulSoup

from . import annual_donors, orgsite
from .http import PoliteClient

RECEIVE, PAY = annual_donors.RECEIVE, annual_donors.PAY
YEARS_BACK = 6  # 往回找幾個年度（揭露指數看近五年，多一年緩衝）
MAX_LIST_PAGES = 10  # 清冊列表最多翻幾頁

Finder = Callable[[PoliteClient, str, str], list[orgsite.DocLink]]
Fixer = Callable[[annual_donors.Parsed, bytes, orgsite.DocLink], annual_donors.Parsed]


@dataclass(frozen=True)
class SiteReader:
    label: str
    find: Finder  # (client, 登記的網址, 統編) → 清冊檔
    fix: Fixer | None = None  # 讀完檔之後的站別修正（分表定方向、濾掉「無」那類列）


def this_roc() -> int:
    return date.today().year - 1911


def roc_year(text: str) -> int | None:
    """民國年；西元年沒寫「年」（「2025捐款清冊」）也換算。"""
    if y := orgsite.find_year(text):
        return y
    m = re.search(r"(?<!\d)(19[5-9]\d|20\d\d)(?!\d)", text)
    return int(m.group(1)) - 1911 if m else None


def _doc(year: int, direction: str, title: str, url: str, found_on: str) -> orgsite.DocLink:
    label = "接受捐贈名單清冊" if direction == RECEIVE else "支付獎助、捐贈名單清冊"
    return orgsite.DocLink(year, orgsite.LIST_PREFIX + direction, (title or f"{year}年度{label}")[:200], url, found_on)


def _origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def _soup(client: PoliteClient, url: str) -> tuple[BeautifulSoup, str]:
    from .donor_list_urls import html_text  # 避免循環匯入

    resp = client.get(url)
    return BeautifulSoup(html_text(resp), "html.parser"), str(getattr(resp, "url", url))


def _sorted(docs: list[orgsite.DocLink]) -> list[orgsite.DocLink]:
    seen: dict[str, orgsite.DocLink] = {}
    for d in docs:
        seen.setdefault(d.url, d)
    return sorted(seen.values(), key=lambda d: (-d.year, d.url))


# ── 台新銀行公益慈善（25689722）：頁面用 JavaScript 依年度呼叫 /do/getPublicFileName.php ─────────────
TAISHIN_TYPES = ((0, RECEIVE, "捐贈人名冊"), (1, PAY, "受獎助名冊"))


def find_taishin(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    base = _origin(url)
    docs = []
    for roc in range(this_roc(), this_roc() - YEARS_BACK, -1):
        for type_, direction, label in TAISHIN_TYPES:
            try:
                resp = client.post(f"{base}/do/getPublicFileName.php", data={"year": str(roc + 1911), "type": str(type_)})
                files = json.loads(resp.text).get("files") or []
            except Exception:  # 那一年沒有檔、或回應不是 JSON
                continue
            for f in files:
                name = str(f.get("filename") or "").strip()
                if not name or "/" in name or "\\" in name:
                    continue
                year = roc_year(name) or roc
                docs.append(_doc(year, direction, name.rsplit(".", 1)[0], f"{base}/upload/public_info/{quote(name)}", url))
    return _sorted(docs)


# ── 張榮發慈善（97991371）：「救助支出明細」頁＝支付、「受贈名冊」頁＝接受（檔名寫「受贈」，內容是捐贈人名冊）─────
CYFF_CHARITY_PAGES = (("info_expenditure.php", PAY), ("info_receipt.php", RECEIVE))


def find_cyff_charity(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    base = url.rsplit("/", 1)[0] + "/"
    docs = []
    for page, direction in CYFF_CHARITY_PAGES:
        todo, seen = [base + page], set()
        while todo and len(seen) < MAX_LIST_PAGES:
            page_url = todo.pop(0)
            seen.add(page_url)
            try:
                soup, final = _soup(client, page_url)
            except Exception:
                continue
            base_tag = soup.find("base", href=True)
            root = urljoin(final, base_tag["href"]) if base_tag else final
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                text = " ".join([a.get("download") or "", a.get_text(" "), a.get("title") or ""])
                if orgsite.is_list_file(href) and (year := roc_year(text)):
                    docs.append(_doc(year, direction, orgsite._clean(a.get("download") or ""), urljoin(root, href), page_url))
                elif re.search(r"[?&]page=\d+", href) and page in href:
                    nxt = urljoin(root, href)
                    if nxt not in seen and nxt not in todo:
                        todo.append(nxt)
    return _sorted(docs)


LEADING_MONTH_RE = re.compile(r"^\s*(?:19|20)\d\d[./-]\d{1,2}(?:[./-]\d{1,2})?\s*")


def fix_leading_month(parsed: annual_donors.Parsed, body: bytes, d: orgsite.DocLink) -> annual_donors.Parsed:
    """救助支出明細的月份欄（「2025.12」）跟受贈單位黏成一格：去掉開頭的年月，名稱才對得上站上的組織。"""
    rows = [replace(r, name=LEADING_MONTH_RE.sub("", r.name)) for r in parsed.rows]
    return replace(parsed, rows=[r for r in rows if r.name])


# ── 國泰世華銀行文教（04138604）：清冊在下拉選單的 <option value="…pdf"> ─────────────────────────────
def find_cathay(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    soup, final = _soup(client, url)
    docs = []
    for opt in soup.find_all("option", value=True):
        href, text = opt["value"].strip(), orgsite._clean(opt.get_text(" "))
        if not orgsite.is_list_file(href) or not (year := roc_year(text)):
            continue
        if "DonorRoster" in href or "捐贈人名冊" in text:
            direction = RECEIVE
        elif "AwardedDonation" in href or "受獎助" in text:
            direction = PAY
        else:
            continue
        docs.append(_doc(year, direction, text, urljoin(final, href), url))
    return _sorted(docs)


# ── 富邦慈善（01051934）：頁內 `var $OpenInfo = [...]`，分頁欄名「捐款清冊」＝接受、「補助清冊」＝支付 ─────────
FUBON_THEADS = {"捐款清冊": RECEIVE, "補助清冊": PAY}


def find_fubon(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    from .donor_list_urls import html_text

    html = html_text(client.get(url))
    m = re.search(r"var\s+\$OpenInfo\s*=\s*", html)
    if not m:
        return []
    data, _ = json.JSONDecoder().raw_decode(html[m.end():])
    docs = []
    for group in data:
        for tab in group if isinstance(group, list) else [group]:
            direction = FUBON_THEADS.get(str(tab.get("thead", "")).strip())
            if direction is None:
                continue
            for f in tab.get("tbody") or []:
                href, name = str(f.get("file_pdf") or ""), str(f.get("name") or "")
                if href and (year := roc_year(name)):
                    docs.append(_doc(year, direction, name, urljoin(url, href), url))
    return _sorted(docs)


# ── 張榮發基金會（00985768）：Nuxt 頁面資料（__NUXT_DATA__）每年一筆，三個檔案欄位 ─────────────────
# 網頁表頭寫「捐贈／受贈／補助」容易看反：donate＝收到的捐款（接受）、receive＝基金會捐出去的（支付）、subsidy＝收到的補助（接受）
CYFF_FIELDS = (("file_donate_link", RECEIVE, "捐贈名單清冊"), ("file_receive_link", PAY, "支付獎助、捐贈名單清冊"),
               ("file_subsidy_link", RECEIVE, "接受補助名單清冊"))


def find_cyff(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    from .donor_list_urls import html_text

    html = html_text(client.get(url))
    m = re.search(r"<script[^>]*id=[\"']__NUXT_DATA__[\"'][^>]*>(.*?)</script>", html, re.S)
    if not m:
        return []
    flat = json.loads(m.group(1))

    def val(v):
        return flat[v] if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < len(flat) else v

    docs = []
    for obj in flat:
        if not isinstance(obj, dict) or "file_donate_link" not in obj:
            continue
        ad = val(obj.get("year"))
        if not isinstance(ad, int) or ad < 1912:
            continue
        for field, direction, label in CYFF_FIELDS:
            href = val(obj.get(field))
            if isinstance(href, str) and href.startswith("http"):
                docs.append(_doc(ad - 1911, direction, f"{ad - 1911}年度{label}", href, url))
    return _sorted(docs)


# ── 冠德玉山教育（38529164）：每年一頁「{民國年}年度基金會捐款徵信」，頁上兩張表：捐贈人＝接受、受贈人＝支付 ──────
def find_kindom(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    base = _origin(url)
    docs = []
    for roc in range(this_roc(), this_roc() - YEARS_BACK, -1):
        page = f"{base}/aboutkindom/{quote(f'{roc}年度基金會捐款徵信')}/"
        try:
            client.get(page)  # 還沒公告的年度是 404
        except Exception:
            continue
        docs.append(orgsite.DocLink(roc, orgsite.LIST_PREFIX + "unknown", f"{roc}年度基金會捐款徵信", page, url))
    return _sorted(docs)


def fix_tables_by_header(parsed: annual_donors.Parsed, body: bytes, d: orgsite.DocLink) -> annual_donors.Parsed:
    """網頁上接受、支付兩張表放在同一頁：每張表照自己的表頭（捐贈人／受贈人）分段。"""
    if parsed.format != "html":
        return parsed
    soup = BeautifulSoup(body.decode("utf-8", errors="replace"), "html.parser")
    rows: list[annual_donors.RawRow] = []
    for t in soup.find_all("table"):
        headers: list[str] = []
        got, _ = annual_donors.rows_from_table(
            ([c.get_text(" ") for c in tr.find_all(["td", "th"])] for tr in t.find_all("tr")), headers)
        direction = headers[0] if headers else None
        rows.extend(r if r.section else annual_donors.RawRow(r.name, r.amount, direction) for r in got)
    return replace(parsed, rows=rows)


# ── 臺北市林芳郁教授醫學教育衛生（00598215）：下載專區「捐款」＝接受、「補助」＝支付 ─────────────────────
LINFANGYUE_PAGES = (("/download/4/1", RECEIVE), ("/download/5/1", PAY))


def find_linfangyue(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    base = _origin(url)
    docs = []
    for path, direction in LINFANGYUE_PAGES:
        try:
            soup, final = _soup(client, base + path)
        except Exception:
            continue
        for a in soup.find_all("a", href=True):
            text = orgsite._clean(" ".join([a.get_text(" "), a.get("title") or ""]))
            if "downloadfile" not in a["href"] or "聲明" in text or not re.search(r"明細|清冊|名冊", text):
                continue
            if year := roc_year(text):
                docs.append(_doc(year, direction, a.get("title") or text, urljoin(final, a["href"]), base + path))
    return _sorted(docs)


# ── 金鴻兒童文教（97978975）：清冊列表（List.aspx?tid=114，分頁）→ 每份清冊一頁網頁表格（OnePage.aspx）─────────
def find_happynet(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    m = re.search(r"[?&]tid=(\d+)", url)
    tid = m.group(1) if m else "114"
    todo, seen, docs = [url], set(), []
    while todo and len(seen) < MAX_LIST_PAGES:
        page = todo.pop(0)
        seen.add(page)
        try:
            soup, final = _soup(client, page)
        except Exception:
            continue
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if re.search(rf"OnePage\.aspx\?tid={tid}&(amp;)?id=\d+", href):
                text = orgsite._clean(" ".join([a.get("alt") or "", a.get("title") or "", a.get_text(" ")]))
                text = re.sub(r"-?更多.*$", "", text)
                direction = annual_donors.direction(text)
                if direction in (RECEIVE, PAY) and (year := roc_year(text)):
                    docs.append(_doc(year, direction, text, urljoin(final, href), page))
            elif re.search(rf"List\.aspx\?.*tid={tid}", href) and "nowPage=" in href:
                nxt = urljoin(final, href)
                if nxt not in seen and nxt not in todo:
                    todo.append(nxt)
    return _sorted(docs)


# ── 統一企業社會福利慈善（73677401）：報告頁的「專案補助/捐贈名冊」＝支付（急難救助受助名冊全是個人，不讀）─────
def find_uni_president(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    soup, final = _soup(client, url)
    docs = []
    for a in soup.find_all("a", href=True):
        text = orgsite._clean(a.get_text(" "))
        if not orgsite.is_list_file(a["href"]) or not re.search(r"補助.{0,3}捐贈名冊", text):
            continue
        if year := roc_year(text):
            docs.append(_doc(year, PAY, f"{year}年度專案補助/捐贈名冊", urljoin(final, a["href"]), url))
    return _sorted(docs)


# ── 玉山文教（01033134）與玉山志工（94997324）：兩家共用一頁，檔案資料夾分家；accept＝接受、inventory＝支付 ───────
ESUN_FOLDERS = {"01033134": "education", "94997324": "volunteer"}
ESUN_FILE_RE = re.compile(r"/(education|volunteer)/(accept|inventory)/(\d{3})(?:accept|donation)?[^/]*\.pdf$", re.I)


def find_esun(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    folder = ESUN_FOLDERS.get(ubn)
    if folder is None:
        return []
    soup, final = _soup(client, url)
    docs = []
    for a in soup.find_all("a", href=True):
        full = urljoin(final, a["href"].strip())
        m = ESUN_FILE_RE.search(unquote(urlparse(full).path))
        if not m or m.group(1).lower() != folder:
            continue
        direction = RECEIVE if m.group(2).lower() == "accept" else PAY
        docs.append(_doc(int(m.group(3)), direction, "", full, url))
    return _sorted(docs)


EMPTY_NAMES = frozenset({"無", "none", "n/a", "-"})


def fix_drop_empty(parsed: annual_donors.Parsed, body: bytes, d: orgsite.DocLink) -> annual_donors.Parsed:
    """「本年度無接受捐贈」那種只有一列「無」的清冊：不留那一列。"""
    return replace(parsed, rows=[r for r in parsed.rows if r.name.strip().lower() not in EMPTY_NAMES])


# ── LK-111 補做：LK-124 留下要另寫版面規則的 6 家（董氏、中華景康、金融聯合徵信中心、信義公益、高雄銀行、微風）─────
# 這幾家的清冊沒有通用讀法認得的「名稱欄＋金額欄」表頭，讀檔後改用該站固定的版面逐行讀。
# 折行沒接好只剩下尾巴的名稱（「事務所」「基金會」）：認不出是誰，不收
BARE_SUFFIXES = frozenset({"基金會", "事務所", "公司", "(股)公司", "股份有限公司", "有限公司", "協會", "學會", "醫院"})
ANON_PLACEHOLDERS = frozenset({"捐款人", "捐贈人", "受捐助人", "受獎助人", "受贈人", "不具名", "不具名者"})
MONEY_TOKEN_RE = re.compile(r"^(?:NT\$|\$)?\s*(\d{1,3}(?:,\d{3})+|\d+)$")


def _money(text: str) -> int | None:
    m = MONEY_TOKEN_RE.match(text.strip())
    return int(m.group(1).replace(",", "")) if m else None


def _pdf_line_cells(body: bytes) -> list[list[str]]:
    """PDF 文字層的每一行（照檔案裡的文字順序，不看座標：這幾家的欄距很窄，用座標分格會把相鄰兩欄黏在一起），
    每一行用空白切成格子。讀不了回空的。"""
    try:
        import pypdfium2

        pdf = pypdfium2.PdfDocument(body)
        out = []
        for i in range(min(len(pdf), annual_donors.MAX_PDF_PAGES)):
            text = pdf[i].get_textpage().get_text_range()
            out.extend(annual_donors.fold_compat(line).split() for line in text.splitlines())
        return out
    except Exception:
        return []


def _anon(name: str) -> str:
    """清冊把名字換成「捐款人」「受捐助人」「不具名」：當匿名（只記筆數與金額）。"""
    return "不公開" if name.strip() in ANON_PLACEHOLDERS else name


def _row(name: str, amount: int | None, section: str | None = None) -> annual_donors.RawRow | None:
    name = re.sub(r"\s+", " ", name or "").strip()
    if amount is None or amount <= 0 or not annual_donors._name_ok(name) or name in BARE_SUFFIXES:
        return None
    return annual_donors.RawRow(_anon(name), amount, section)


# 董氏（14104483）：公開頁的「NNN年度捐款資訊」PDF＝全年捐款收入明細表（接受）；一頁三組「姓名｜金額」並排
def find_jtf(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    soup, final = _soup(client, url)
    docs = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        name = unquote(href.rsplit("/", 1)[-1])
        if not href.lower().endswith(".pdf") or "捐款" not in name or "章程" in name:
            continue
        year = roc_year(name)
        if not year or year <= this_roc() - YEARS_BACK:
            continue
        try:  # 舊站的檔名是 Big5：照 Big5 編網址，不然伺服器找不到檔
            encoded = quote(href.encode("cp950"), safe="/:._-")
        except UnicodeEncodeError:
            encoded = quote(href, safe="/:._-")
        docs.append(_doc(year, RECEIVE, name.rsplit(".", 1)[0], urljoin(final, encoded), url))
    return _sorted(docs)


PAIR_HEADER_RE = re.compile(r"姓\s*名.*金\s*額")
MAX_CARRY = 60
PAGE_FOOTER_RE = re.compile(r"第\s*\d+\s*頁|單位\s*[:：]|明細表$")


def fix_name_amount_pairs(parsed: annual_donors.Parsed, body: bytes, d: orgsite.DocLink) -> annual_donors.Parsed:
    """表頭是好幾組「姓名｜金額」並排：每一列由左到右，名字後面接的金額就是這個名字的。
    緊接在金額後面的純數字（「88886666」這種捐款人代號）當名字、不當金額（通用規則認不出是誰，最後不收）。"""
    if parsed.format != "pdf":
        return parsed
    rows: list[annual_donors.RawRow] = []
    started = False
    carry = ""  # 第一欄的長名稱折成好幾行：沒有金額的行接到下一行開頭
    for cells in _pdf_line_cells(body):
        joined = " ".join(cells)
        if PAIR_HEADER_RE.search(joined):
            started, carry = True, ""
            continue
        if not started or not cells or PAGE_FOOTER_RE.search(joined):
            continue
        if all(_money(c) is None for c in cells):
            carry = (carry + "".join(cells))[:MAX_CARRY]
            continue
        buf: list[str] = [carry] if carry else []
        glue = bool(carry)  # 折行接回去的那一格跟下一格之間沒有空白
        carry = ""
        for c in cells:
            amount = _money(c)
            if amount is not None and buf:
                if r := _row(" ".join(buf), amount):
                    rows.append(r)
                buf, glue = [], False
            elif glue:
                buf[-1] += c
                glue = False
            else:
                buf.append(c)
    return replace(parsed, rows=rows)


# 中華景康藥學（00965952）：「捐補助芳名錄」頁每年一份 PDF。第一張表（捐(補)助人）＝接受、「■支付捐補助名錄」＝支付，
# 中間的「■酬勞婉謝芳名錄」是婉拒的鐘點費，不算捐款，不收；外幣列不收（金額不是新台幣）
def find_ckf(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    soup, final = _soup(client, url)
    docs = []
    for a in soup.find_all("a", href=True):
        text = orgsite._clean(a.get_text(" "))
        if not re.fullmatch(r"\d{2,3}\s*年度", text) or not a["href"].lower().endswith(".pdf"):
            continue
        year = roc_year(text)
        if year and year > this_roc() - YEARS_BACK:
            docs.append(orgsite.DocLink(year, orgsite.LIST_PREFIX + annual_donors.UNKNOWN, f"{year}年度捐補助芳名錄",
                                        urljoin(final, a["href"].strip()), url))
    return _sorted(docs)


DATED_ROW_RE = re.compile(r"^(\d{2,4}/\d{1,2}/\d{1,2})\s+(.+?)\s+(新?台幣|美金|美元|人民幣|日幣|歐元)\s+([\d,]+)(?:\s|$)")


def fix_ckf(parsed: annual_donors.Parsed, body: bytes, d: orgsite.DocLink) -> annual_donors.Parsed:
    if parsed.format != "pdf":
        return parsed
    rows: list[annual_donors.RawRow] = []
    section: str | None = RECEIVE
    for cells in _pdf_line_cells(body):
        joined = " ".join(cells)
        if "■" in joined:
            section = PAY if "支付" in joined else None
            continue
        m = DATED_ROW_RE.match(joined)
        if not m or section is None or "台幣" not in m.group(3):
            continue
        if r := _row(m.group(2), _money(m.group(4)), section):
            rows.append(r)
    return replace(parsed, rows=rows)


# 金融聯合徵信中心（00999340）：「獎助捐贈名單」頁每年一份 PDF，「一、接受…」是一段敘述、「二、支付…」是沒有表頭的
# 「名稱 金額」逐行；名稱太長折到下一行的接回去。名稱後面的計畫名（「…」、~…）拿掉，才對得上站上的組織
def find_jcic(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    soup, final = _soup(client, url)
    docs = []
    for a in soup.find_all("a", href=True):
        text = orgsite._clean(" ".join([a.get_text(" "), a.get("title") or ""]))
        if "獎助捐贈名單" not in text or "fileRename" not in a["href"]:
            continue
        year = roc_year(text)
        if year and year > this_roc() - YEARS_BACK:
            docs.append(orgsite.DocLink(year, orgsite.LIST_PREFIX + annual_donors.UNKNOWN, f"{year}年度獎助捐贈名單",
                                        urljoin(final, a["href"].strip()), url))
    return _sorted(docs)


TRAILING_AMOUNT_RE = re.compile(r"^(.*?)\s*((?:\d{1,3}(?:,\d{3})+)|\d{4,})$")
PROGRAM_SUFFIX_RE = re.compile(r"\s*(?:「[^」]*」.*|~.*|～.*)$")


def _strip_program(name: str) -> str:
    return PROGRAM_SUFFIX_RE.sub("", name).strip() or name


def fix_jcic(parsed: annual_donors.Parsed, body: bytes, d: orgsite.DocLink) -> annual_donors.Parsed:
    if parsed.format != "pdf":
        return parsed
    rows: list[annual_donors.RawRow] = []
    section: str | None = None
    carry = ""
    for cells in _pdf_line_cells(body):
        joined = " ".join(cells)
        if re.match(r"^[一二三四]、", joined):
            section = PAY if "支付" in joined else (RECEIVE if "接受" in joined else None)
            carry = ""
            continue
        if section != PAY:  # 接受那一段是敘述句（多為政府補助，不算捐款人），不讀
            continue
        m = TRAILING_AMOUNT_RE.match(joined)
        if not m:
            carry = (carry + joined)[:200]
            continue
        name, carry = (carry + m.group(1)).strip(), ""
        if r := _row(_strip_program(name), _money(m.group(2)), PAY):
            rows.append(r)
    return replace(parsed, rows=rows)


# 信義公益（42307349）：頁面用 JavaScript 呼叫公開的 /about/revealDatalist 取「捐贈受贈明細表」；
# 一份 PDF 前段「受捐贈名單清冊」＝接受、後段「捐助及獎助名單清冊」＝支付；名字遮成「捐款人」「受捐助人」的當匿名
SINYI_API = "https://api.sinyicharity.org.tw/about/revealDatalist?skip=0&take=20&classify=1"


def find_sinyi(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    data = json.loads(client.get(SINYI_API).text).get("data") or {}
    docs = []
    for f in data.get("Data") or []:
        title = str(f.get("Title") or "")
        href = str(f.get("FileUrl") or "")
        year = roc_year(title)
        if href.startswith("https://") and year and year > this_roc() - YEARS_BACK:
            docs.append(orgsite.DocLink(year, orgsite.LIST_PREFIX + annual_donors.UNKNOWN, title[:200], href, url))
    return _sorted(docs)


def fix_sections_dated(parsed: annual_donors.Parsed, body: bytes, d: orgsite.DocLink) -> annual_donors.Parsed:
    """逐行「日期 名稱 金額」，段落標題（「…受捐贈名單清冊」「…捐助及獎助名單清冊」）定接受或支付。"""
    if parsed.format != "pdf":
        return parsed
    rows: list[annual_donors.RawRow] = []
    section: str | None = None
    for cells in _pdf_line_cells(body):
        joined = " ".join(cells)
        if re.search(r"清冊|名冊", joined) and not re.match(r"^\d", joined):
            section = PAY if re.search(r"支付|捐助及獎助|獎助名單", joined) else (
                RECEIVE if re.search(r"受捐贈|接受", joined) else None)
            continue
        m = re.match(r"^(\d{2,4}/\d{1,2}/\d{1,2})\s+(.+?)\s+([\d,]+)$", joined)
        if m and section and (r := _row(m.group(2), _money(m.group(3)), section)):
            rows.append(r)
    return replace(parsed, rows=rows)


# 高雄銀行社會福利慈善（10211187）：「捐助統計表」每年一則公告，公告頁的「檔案下載」是 PDF「捐助金額統計表」（支付）：
# 每筆是「序號、活動敘述（受捐機構夾在句子裡）、金額、備註」；從敘述開頭取機構名稱，取不出的（自辦捐血活動）不收
def find_bok(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    soup, final = _soup(client, url)
    docs, seen = [], set()
    for a in soup.find_all("a", href=True):
        text = orgsite._clean(a.get_text(" "))
        m = re.match(r"^((?:19|20)\d\d)\s*年.*捐助金額統計", text)
        if not m or (year := int(m.group(1)) - 1911) <= this_roc() - YEARS_BACK or year in seen:
            continue
        try:
            page, page_url = _soup(client, urljoin(final, a["href"]))
        except Exception:
            continue
        for b in page.find_all("a", href=True):
            if "檔案下載" in b.get_text() and "/documents/" in b["href"]:
                seen.add(year)
                docs.append(_doc(year, PAY, f"{year}年度捐助金額統計表", urljoin(page_url, b["href"].strip()), page_url))
                break
    return _sorted(docs)


# 機構名稱（括號不算在名稱裡：備註「…決議辦理(本基金會年度業務計畫)」不會被當成新的一筆）
ORG_AT_START_RE = re.compile(
    r"^((?:財團法人|社團法人)?[一-鿿A-Za-z0-9．・]{2,40}?"
    r"(?:基金會|協會|總會|聯合會|展望會|促進會|學會|公會|醫院|大學|學校|國小|國中|高中|小學|中學|教會|社會局|扶輪社|獅子會))")
COMMA_MONEY_RE = re.compile(r"^\d{1,3}(?:,\d{3})+$")


def amount_in(cells: list[str]) -> int | None:
    return next((_money(c) for c in cells if COMMA_MONEY_RE.match(c)), None)


def fix_bok(parsed: annual_donors.Parsed, body: bytes, d: orgsite.DocLink) -> annual_donors.Parsed:
    """以機構名稱開頭的行開始一筆，敘述可以折好幾行，遇到第一個金額（有千分位逗號）結束；
    金額後面的備註（「1.本案係依…」）不收，直到下一個機構名稱開頭的行。"""
    if parsed.format != "pdf":
        return parsed
    rows: list[annual_donors.RawRow] = []
    org: str | None = None  # 目前這一筆的受捐機構（還沒遇到金額）
    pending = ""  # 機構名稱折行的前半
    started = False
    for cells in _pdf_line_cells(body):
        joined = " ".join(cells)
        if not started:
            started = "金" in joined and "額" in joined and "名稱" in joined  # 表頭「活動名稱(或受捐助機構) 金 額 備註」
            continue
        if re.match(r"^二、", joined):
            break  # 第二段起是自辦活動支出（捐血活動），不是捐給別的單位
        if "合計" in joined:
            org = None
            continue
        text = re.sub(r"^\d{1,3}\s+", "", joined)  # 2025 年版每筆前面有序號
        text = re.sub(r"^捐助", "", text.replace(" ", ""))
        if pending:  # 上一行「財團法人華山社會福利慈善事業基」折到這一行「金會…」
            text, pending = pending + text, ""
        if m := ORG_AT_START_RE.match(text):
            org = m.group(1)
        elif re.match(r"^(?:財團法人|社團法人)", text) and amount_in(cells) is None:
            pending = text[:60]
            continue
        elif (q := re.search(r"「((?:財團法人|社團法人)[^」]*)$", text)) and amount_in(cells) is None:
            pending = q.group(1)[:60]  # 「高雄市那瑪夏「社團法人高雄市原」折到下一行「住民婦女永續發展協會」…」
            continue
        if org is None:
            continue
        amount = amount_in(cells)
        if amount is not None:
            if r := _row(org, amount, PAY):
                rows.append(r)
            org = None
    return replace(parsed, rows=rows)


# 微風慈善（26393557）：「捐款&徵信」一頁列出每半年兩塊網頁表格（日期｜捐助人｜金額）。內層標題「捐款收入資料」「捐助收入
# 明細表」＝接受、「捐助明細表」＝支付（兩塊的外層標題都寫「捐助人」欄，不可靠）；同一個半年兩塊內層標題一樣（114 下半年）
# 分不出哪塊是哪一種，兩塊都不收。物資（「白米240包」）沒有金額，不收。一頁含各年度：每年一份，網址加「#年度」區分
BREEZE_HEAD_RE = re.compile(r"^(\d{3})\s*年(?:度)?\s*([上下])?\s*半?年?度?.*(?:明細|資料)")
BREEZE_DATE_RE = re.compile(r"^\d{3}/\d{1,2}(?:[-~]\d{1,3}(?:/\d{1,2})?)?$")


def _breeze_blocks(html: str) -> list[tuple[int, str, str, list[str]]]:
    """[(民國年, 上/下, 方向或 UNKNOWN, 那一塊的文字)…]"""
    lines = BeautifulSoup(html, "html.parser").get_text("\n", strip=True).split("\n")
    heads = [i for i, line in enumerate(lines) if (m := BREEZE_HEAD_RE.match(line)) and "半" in line]
    blocks = []
    for a, b in zip(heads, heads[1:] + [len(lines)]):
        m = BREEZE_HEAD_RE.match(lines[a])
        inner = lines[a + 1] if a + 1 < b else ""
        if "收入" in inner:
            direction = RECEIVE
        elif "捐助明細" in inner:
            direction = PAY
        else:
            direction = annual_donors.UNKNOWN
        half = "上" if "上半" in lines[a] else "下"
        blocks.append((int(m.group(1)), half, direction, lines[a + 2:b]))
    return blocks


def find_breeze(client: PoliteClient, url: str, ubn: str) -> list[orgsite.DocLink]:
    soup, final = _soup(client, url)
    years = {y for y, _, _, _ in _breeze_blocks(str(soup))}
    return _sorted([orgsite.DocLink(y, orgsite.LIST_PREFIX + annual_donors.UNKNOWN, f"{y}年度捐款收入及捐助明細",
                                    f"{final.split('#', 1)[0]}#{y}", url)
                    for y in years if y > this_roc() - YEARS_BACK])


def fix_breeze(parsed: annual_donors.Parsed, body: bytes, d: orgsite.DocLink) -> annual_donors.Parsed:
    if parsed.format != "html":
        return parsed
    blocks = [b for b in _breeze_blocks(body.decode("utf-8", errors="replace")) if b[0] == d.year]
    rows: list[annual_donors.RawRow] = []
    for year, half, direction, lines in blocks:
        same_half = [b[2] for b in blocks if b[1] == half]
        if direction == annual_donors.UNKNOWN or same_half.count(direction) > 1:
            continue  # 同一個半年兩塊方向一樣：分不出哪塊是接受哪塊是支付
        for k, line in enumerate(lines[:-2]):
            if BREEZE_DATE_RE.match(line) and (r := _row(lines[k + 1], _money(lines[k + 2]), direction)):
                rows.append(r)
    return replace(parsed, rows=rows)


READERS: dict[str, SiteReader] = {
    "taishin": SiteReader("台新銀行公益慈善：依年度查公開資訊檔名", find_taishin),
    "cyff_charity": SiteReader("張榮發慈善：救助支出／受贈名冊頁", find_cyff_charity, fix_leading_month),
    "cathay": SiteReader("國泰世華文教：下拉選單的清冊檔", find_cathay),
    "fubon": SiteReader("富邦慈善：公開資訊頁的捐款／補助清冊", find_fubon),
    "cyff": SiteReader("張榮發基金會：頁面資料的三種清冊檔", find_cyff),
    "kindom": SiteReader("冠德玉山：每年一頁、兩張表", find_kindom, fix_tables_by_header),
    "linfangyue": SiteReader("林芳郁基金會：下載專區捐款／補助", find_linfangyue),
    "happynet": SiteReader("金鴻兒童文教：清冊列表頁", find_happynet),
    "uni_president": SiteReader("統一企業慈善：專案補助/捐贈名冊", find_uni_president),
    "esun": SiteReader("玉山文教／志工：共用頁依資料夾分組織", find_esun, fix_drop_empty),
    "jtf": SiteReader("董氏：捐款資訊 PDF，三組姓名｜金額並排", find_jtf, fix_name_amount_pairs),
    "ckf": SiteReader("中華景康：捐補助芳名錄，捐助與支付兩段", find_ckf, fix_ckf),
    "jcic": SiteReader("金融聯合徵信中心：獎助捐贈名單逐行", find_jcic, fix_jcic),
    "sinyi": SiteReader("信義公益：明細表 API，受捐贈與捐助兩段", find_sinyi, fix_sections_dated),
    "bok": SiteReader("高雄銀行慈善：捐助金額統計表公告", find_bok, fix_bok),
    "breeze": SiteReader("微風慈善：每半年捐款收入／捐助網頁表格", find_breeze, fix_breeze),
}
