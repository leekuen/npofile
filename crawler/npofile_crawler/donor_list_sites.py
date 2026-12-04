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
}
