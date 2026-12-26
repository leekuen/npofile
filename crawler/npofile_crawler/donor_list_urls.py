"""管理員登記的「清冊網址」（LK-111）：資助型基金會公開年度清冊的那一頁（或那個檔），定期回去看有沒有新年度的檔。

官網爬蟲（orgsite）是從首頁自己找連結，大型企業基金會的清冊常藏在找不到的地方；這裡是人工確認過的網址。
- 網址是檔案（PDF／Excel／ODS）：直接讀。
- 網址是網頁：先用官網爬蟲的規則找清冊連結（連結字看得出接受／支付）；連結字只寫「補助及捐贈清冊」「捐贈名冊」
  這類看不出方向的，管理員已經確認這一頁是清冊頁，照樣下載，方向看檔案裡的標題，標題也看不出就不收
  （把接受清冊當支付清冊讀，會把捐款人記成受捐組織）。
- 登記的那一頁、頁上的檔，網站規則檔不准程式打開的都不讀（LK-329）；已經收過的留著。
- 已經收過的檔（同一個網址）不再下載；例外：有指定站別讀法、收過的那份記在別的組織名下（LK-124 修正）。讀檔、分類、個人門檻同 annual_donors（LK-48），
  所以清冊後段的個人獎助學金名單不會留下姓名或紀錄。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Iterator, Mapping
from urllib.parse import unquote, urljoin, urlparse

from bs4 import BeautifulSoup

from . import annual_donors, donor_list_sites, orgsite
from .http import PoliteClient
from .items import Item

log = logging.getLogger(__name__)

SOURCE_NAME = "清冊網址（管理員登記）"
# 連結字或檔名看起來像年度清冊（方向另外看檔案）
LIST_WORD_RE = re.compile(r"清冊|名冊|名單|捐贈明細|獎助明細|補助明細|芳名錄")
# 清冊頁上也常放別的檔：工作計畫、預算、報告、財報、章程、聲明、申請表（只看連結字與檔名，不看資料夾名）
OTHER_DOC_RE = re.compile(
    r"工作計[畫劃]|預算|報告|報表|財務|財報|決算|查核|簽證|章程|聲明|申請|表單|簡章|辦法|要點|須知|董[事監]|監察|會議|"
    r"budget|plan|report|financ|statement", re.I
)
# 連結字看不出「接受／支付」時的線索：受助、受贈、獎助是支付；捐款人、捐助單位是接受。兩種都有就看檔案
PAY_HINT_RE = re.compile(r"受[獎補]?助|受贈|受捐|受獎|賑助|獎助")  # 只寫「補助及捐贈」看不出：接受清冊也叫「接受補助」
RECEIVE_HINT_RE = re.compile(r"捐[款贈助]人|捐[款贈助]者|捐[款贈助]單位|捐款名|捐款芳名")
UNKNOWN = "unknown"
MAX_PAGE_LINKS = 40  # 同站、不是檔案的清冊連結（清冊放在子頁）最多跟幾個


def hinted_direction(*texts: str) -> str | None:
    for text in texts:
        if d := annual_donors.direction(text):
            return d
        t = re.sub(r"\s", "", text or "")
        pay, receive = PAY_HINT_RE.search(t), RECEIVE_HINT_RE.search(t)
        if pay and not receive:
            return annual_donors.PAY
        if receive and not pay:
            return annual_donors.RECEIVE
    return None


def _file_url(url: str) -> bool:
    return orgsite.is_list_file(url)


def find_lists(html: str, page_url: str) -> list[orgsite.DocLink]:
    """清冊頁上的清冊。管理員已經確認這一頁放的是清冊，所以比官網爬蟲寬：
    頁上的文件檔（PDF／Excel／ODS）只要看得出年度、不是工作計畫、報告、財報那類就算；同站的子頁連結要寫明清冊。
    方向：連結字看得出就用（「受助單位清單」＝支付），看不出來記 donor_unknown，下載後看檔案裡的標題。"""
    found = {d.url: d for d in orgsite.parse_links(html, page_url)[0] if d.is_donor_list}
    soup = BeautifulSoup(html, "html.parser")
    # 連結字只寫「114年度」時，頁面標題（「捐款芳名錄」）是最後的線索
    page_heading = " ".join(h.get_text(" ") for h in soup.find_all(["title", "h1", "h2"])[:6])
    pages = 0
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        url = urljoin(page_url, href).split("#", 1)[0]
        if url in found or url.rstrip("/") == page_url.split("#", 1)[0].rstrip("/"):
            continue
        own = orgsite._clean(" ".join([a.get_text(" "), a.get("title", "")]))
        url_text = unquote(urlparse(url).path)
        filename = url_text.rsplit("/", 1)[-1]
        own_all = f"{own} {filename}"
        if OTHER_DOC_RE.search(own) or OTHER_DOC_RE.search(filename):
            continue
        if annual_donors.not_annual(own_all):
            continue  # 每月徵信、每季名單、收據
        _, _, ctx = orgsite._context(a, None, "skip")
        if _file_url(url):
            pass
        elif (orgsite._same_org_site(url, page_url) and LIST_WORD_RE.search(own_all) and pages < MAX_PAGE_LINKS):
            pages += 1  # 清冊放在子頁或下載程式（fileRename.aspx?…）：下載後看內容是 PDF 還是網頁表格
        else:
            continue
        year = orgsite.find_year(own_all) or orgsite.find_year(ctx)
        if year is None:
            continue
        kind = hinted_direction(own_all, page_heading) or UNKNOWN
        found[url] = orgsite.DocLink(year, orgsite.LIST_PREFIX + kind,
                                     orgsite._title(orgsite._link_title(a), url_text, year, "捐贈名單清冊"), url, page_url)
    return sorted(found.values(), key=lambda d: (-d.year, d.url))


def download(client: PoliteClient, d: orgsite.DocLink, reader: str = "") -> list[Item]:
    """下載一份清冊；連結看不出方向、檔案標題也看不出的那一段不收（把接受清冊當支付讀，會把捐款人記成受捐組織）。
    reader：站別讀法（donor_list_sites.READERS），有讀完檔後的修正就套上。"""
    site = donor_list_sites.READERS.get(reader)
    items = []
    for item in orgsite.download_list(client, d, fix=site.fix if site else None):
        if item.data["direction"] == UNKNOWN:
            log.info("donor_list_urls: direction unknown, skip %s", d.url)
            continue
        items.append(item)
    return items


META_CHARSET_RE = re.compile(rb"""<meta[^>]+charset=["']?([\w-]+)""", re.I)


def html_text(resp) -> str:
    """網頁文字：標頭沒寫編碼的舊網站（董氏是 Big5，只寫在 <meta>）照 <meta> 的編碼解，不然檔名變亂碼、連結全壞。"""
    body = getattr(resp, "content", b"") or b""
    if not body or "charset" in resp.headers.get("content-type", "").lower():
        return resp.text
    m = META_CHARSET_RE.search(body[:4096])
    for enc in ([m.group(1).decode("ascii")] if m else []) + ["utf-8", "cp950"]:
        try:
            return body.decode("cp950" if enc.lower() in ("big5", "big-5") else enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return resp.text


def lists_at(client: PoliteClient, url: str, reader: str = "", ubn: str = "") -> list[orgsite.DocLink]:
    """登記的網址上有哪些清冊。網址本身是檔案就是那一份（年度看網址）。
    reader：後台指定的站別讀法（LK-124）；沒指定或不認得的照通用讀法。"""
    if site := donor_list_sites.READERS.get(reader):
        return site.find(client, url, ubn)
    if not _file_url(url):
        resp = client.get(url)
        ctype = resp.headers.get("content-type", "")
        if "html" in ctype or annual_donors.file_format(url, resp.content, ctype) in (None, "html"):
            return find_lists(html_text(resp), str(getattr(resp, "url", url)))
    # 檔案（含沒有副檔名的下載網址）：年度與方向先看網址，方向再以檔案裡的標題為準
    text = unquote(url)
    year = orgsite.find_year(text)
    kind = annual_donors.direction(text) or UNKNOWN
    return [orgsite.DocLink(year, orgsite.LIST_PREFIX + kind, text.rsplit("/", 1)[-1][:200], url, url)] if year else []


def fetch(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
          list_urls: Iterable[tuple[str, ...]] = (), have: Iterable[str] = (),
          have_ubns: Mapping[str, Iterable[str]] | None = None) -> Iterator[Item]:
    """list_urls：（統編, 網址）或（統編, 網址, 讀法）；limit 算的是網址數。have：已收過的檔（orgsite.url_id），不再下載。
    have_ubns：已收過的檔記在哪些統編名下。有指定站別讀法、收過的檔卻不在這個組織名下時照樣下載，
    才能把記錯組織的檔改記回來（LK-124：玉山文教的清冊 12-01 用通用讀法記在玉山志工名下，之後一直被當成收過）。"""
    done = set(have)
    owners = {k: set(v) for k, v in (have_ubns or {}).items()}
    robots = orgsite._RobotsByHost(client)
    for n, entry in enumerate(list_urls):
        if limit is not None and n >= limit:
            return
        ubn, url, reader = (tuple(entry) + ("",))[:3]
        if not robots.file_allowed(url):
            log.info("donor_list_urls: robots.txt %s %s %s", "unreadable" if robots.error(url) else "disallows", ubn, url)
            continue
        try:
            docs = lists_at(client, url, reader or "", ubn)
        except Exception as exc:  # 某個網站掛掉不影響其他
            log.warning("donor_list_urls: %s %s failed: %s", ubn, url, exc)
            continue
        for d in docs:
            if since_roc is not None and d.year < since_roc:
                continue
            uid = orgsite.url_id(d.url)
            if uid in done and not (reader and uid in owners and ubn not in owners[uid]):
                continue
            if not robots.file_allowed(d.url):
                continue
            done.add(uid)
            owners.setdefault(uid, set()).add(ubn)
            for item in download(client, d, reader or ""):
                item.ubn = ubn
                if reader:  # 站別讀法認定這份檔是這個組織的（LK-124）：官網爬蟲記在別的組織名下的同一份檔，改記這裡
                    item.data["reader"] = reader
                yield item
