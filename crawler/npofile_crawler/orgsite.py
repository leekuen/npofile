"""組織官網：找近 5 年的財務報告、年報、工作／成果報告（LK-17）。

從官網首頁出發，跟著「財務、年報、資訊公開、徵信」這類連結最多走兩層、每個網站最多讀 MAX_PAGES 頁，
只在同一個網站裡往下走；遵守 robots.txt。找到的 PDF／Google 雲端檔案依標題與網址判斷年度與種類。
檔案所在網站的規則檔不准程式打開的（LK-329）：標題和連結照列，不下載、不讀數字，請管理員自己看。
年報／工作報告做成網頁的也收（網址就是那個網頁，不下載、不讀數字）；報告連結是短網址的，追一次轉址再判斷（LK-89）。
同組織的部落格子網域（blog.）也走；Blogger 網站讀公開的文章 feed；<iframe> 嵌入的雲端檔案也收，雲端網址統一寫法（LK-206）。
給了 extractor（financials.ClaudeExtractor 走 API、ClaudeCodeExtractor 走訂閱帳號）才會下載報告、讀出年度財務數字。

Item 種類：
- document：{year, doc_kind, title, url, found_on}
- annual_list：財團法人年度接受／支付捐贈名單清冊（LK-48）{year, direction, title, url, found_on, format, scanned,
  rows: [{name, kind, amount}], summary}；讀檔與分類見 annual_donors.py
- financial：{year, audited, <financials.AMOUNT_FIELDS>…, document_url, document_title, method}
"""

from __future__ import annotations

import hashlib
import html as html_lib
import json
import logging
import re
from datetime import date
from collections.abc import Callable, Iterable, Iterator, Mapping, Set
from dataclasses import dataclass, replace
from itertools import groupby
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from . import annual_donors, drive, financials
from .http import PoliteClient
from .items import Item
from .robots import Rules
from .website import DIRECTORY_HOSTS

log = logging.getLogger(__name__)

SOURCE_NAME = "組織官網"
MAX_PAGES = 20
MAX_DEPTH = 2
MAX_PDF_BYTES = 20 * 1024 * 1024  # Claude 一個請求最多 32MB，base64 會再大三分之一

# 組織自己聲明不准自動化探勘的官網（LK-213）：robots.txt 雖然放行，但使用者決定尊重聲明、不爬。
# 官網報告、宗旨、影響力、標誌爬蟲都經過 is_crawlable_site，加在這裡就全部不碰；人工補的資料不受影響。
NO_AUTOMATION_HOSTS = (
    "twreporter.org",  # 報導者 42334269：robots.txt 檔頭註解「未經書面許可，禁止以自動化方式探勘內容」
)

# 社群、表單、短網址、第三方名錄頁（website.DIRECTORY_HOSTS）：不是組織自己的網站，不爬
SKIP_HOSTS = (
    "facebook.com", "fb.com", "fb.me", "instagram.com", "line.me", "lin.ee", "youtube.com", "youtu.be",
    "twitter.com", "x.com", "linktr.ee", "forms.gle", "threads.net", "medium.com",
    *DIRECTORY_HOSTS,
    *NO_AUTOMATION_HOSTS,
)

# 往下走的連結：導覽到「資訊公開」那一類頁面
NAV_RE = re.compile(
    r"財務|財報|年報|年度報告|徵信|資訊公開|公開資訊|資訊揭露|透明|決算|工作報告|成果報告|成果|影響力|關於|"
    r"annual|financ|report|disclosure|transparen|about",
    re.I,
)
# 文件種類：先排除「打算做的」與捐款名單，再依序判斷
EXCLUDE_RE = re.compile(
    r"工作計[畫劃]|預算|計畫書|徵信|名單|名冊|清冊|捐贈人|捐款人|芳名|收據|募款活動|勸募活動|章程|budget|plan", re.I
)
KIND_PATTERNS = (
    ("financial", re.compile(r"財務|財報|查核|決算|收支|資產負債|audit|financ", re.I)),
    ("annual", re.compile(r"年報|年度報告|annual", re.I)),
    # 「業務執行報告書」（樂扶 40765190，LK-294）也是工作報告
    ("work", re.compile(r"工作報告|成果報告|成果|服務報告|活動報告|業務(?:執行)?報告|影響力報告|impact", re.I)),
)
KIND_LABELS = {"financial": "財務報告", "annual": "年報", "work": "工作／成果報告"}
ROC_YEAR_RE = re.compile(r"(?<!\d)(?:民國\s*)?(1[01]\d)\s*(?:年|學年)")
# 兩年度比較式財報「114及113年度」「112、113年度」：歸較後的那一年（LK-294，同人工補資料的規則）
ROC_PAIR_RE = re.compile(r"(?<!\d)(?:民國\s*)?(1[01]\d)\s*(?:年度?)?\s*(?:及|與|和|暨|、)\s*(1[01]\d)\s*(?:年|學年)")
# 「113勸募收支彙總表」這種開頭就是民國年、後面直接接中文的標題
LEADING_ROC_RE = re.compile(r"^(1[01]\d)(?=[\u4e00-\u9fff])")
AD_YEAR_RE = re.compile(r"(?<!\d)(20[0-3]\d)(?!\d)")
# 「2025年度」「2024-2025 年」（跨年度取第一年，同 LK-83 雙年報告）
AD_YEAR_NIAN_RE = re.compile(r"(?<!\d)(20[0-3]\d)(?:\s*[-~～–—至到]\s*20[0-3]\d)?\s*(?:年|學年)")
# 網址的日期資料夾 /2026/03/、/2026/03/15/：上傳日期（LK-98）
DATE_PATH_RE = re.compile(r"/20[0-3]\d/(?:0[1-9]|1[0-2])(?:/(?:0[1-9]|[12]\d|3[01]))?/")
# 沒寫「年」的民國年：前面是開頭、空白或分隔符號，後面緊接中英文字、分隔符號、句點或結尾（LK-98）。
# 「第112期」（前面是中文字）、「服務 105 位」（後面是空白）不算；範圍只收 ROC_TOKEN_MIN～今年＋1。
ROC_TOKEN_RE = re.compile(r"(?:^|(?<=[\s_\-(（/]))(1[01]\d)(?=[一-鿿A-Za-z_\-)）.]|$)")
ROC_TOKEN_MIN = 100
# 年度捐贈名單清冊可以是 PDF、Excel、ODS（舊版 .xls 讀不了，照樣不收）
LIST_FILE_RE = re.compile(r"\.(?:pdf|xlsx|ods)$", re.I)
LIST_PREFIX = "donor_"  # DocLink.doc_kind：donor_receive / donor_pay / donor_unknown（看不出方向，LK-166）
# 清冊頁（LK-166）：連結字像清冊總表或財團法人法公開專區、但不是檔案的同站網頁。另外給 LIST_PAGES 頁、可以多走一層，
# 不占原本找報告的 MAX_PAGES（原本收的報告不會因此少收）
# 「政府指定應公開事項」「依法公開資訊」這類法定公開專區（海洋保育與漁業永續基金會）也走
LIST_NAV_RE = re.compile(r"清冊|名單名冊|(?:捐贈|受贈|獎助|補助|捐助)名[單冊]|財團法人法|第\s*25\s*條|應公開|(?:法定|依法)公開")
LIST_PAGES = 10
ANY_FILE_RE = re.compile(r"\.(?:pdf|xlsx?|ods|docx?|odt|jpe?g|png|gif|zip|rar|7z|pptx?)$", re.I)  # 清冊頁不往檔案走
# 看起來是清冊、連結字卻看不出接受還是支付的檔案（「捐贈名冊清單」「受捐贈及獎助名冊」，LK-166）：
# 下載後看檔案標題或表頭，還是看不出就不收（沿用 LK-111）
LIST_LINK_RE = re.compile(r"清冊|(?:捐|贈|獎助|補助|捐助).{0,6}名[單冊]")
NOT_LIST_LINK_RE = re.compile(r"芳名|得獎|獲獎|錄取|物資|物品|申請|勸募|徵信|表單|簡章|辦法|說明|財產|不動產|機構清冊|員工|收據")
# 看不出方向的那種另外再嚴一點：用引號標出活動名稱（「萬點繁星」捐款人名冊）的是單一活動的名單，不是年度清冊（尤努斯，LK-166）
CAMPAIGN_RE = re.compile(r"[「『].+?[」』]")
DRIVE_FILE_RE = re.compile(r"drive\.google\.com/(?:file/d/|open\?id=|uc\?)", re.I)
# 雲端檔案的 id（LK-206）：同一份檔案有 /view?usp=sharing、/preview（iframe 嵌入）、open?id=、uc?id= 幾種寫法，
# 一律存成 /file/d/<id>/view，人工補的與爬到的才對得上（寫入時也用 id 比對，見 ingest）
DRIVE_ID_RE = re.compile(r"drive\.google\.com/(?:file/d/([\w-]+)|(?:open|uc)\?(?:[^#]*&)?id=([\w-]+))", re.I)
# 連結字明講是報告／財務／資訊公開的導覽頁先讀（LK-206：報導者「影響力報告」在首頁頁尾，排在幾十篇文章後面就讀不到）
STRONG_NAV_RE = re.compile(
    r"財務|財報|年報|年度報告|徵信|資訊公開|公開資訊|資訊揭露|決算|工作報告|成果報告|影響力報告|"
    r"annual[\s_-]*report|impact[\s_-]*report|financ|disclosure",
    re.I,
)
# 同組織的部落格子網域（blog.ocf.tw）也走：報告常發在部落格文章裡（LK-206）；其他子網域（商店、活動）不走
BLOG_HOST_RE = re.compile(r"^blog\.")
# Blogger 網站（LK-206）：Dynamic Views 版型的文章內文是瀏覽器端從 feed 載入，靜態網頁讀不到；
# robots.txt 不讓讀 /search，所以改讀公開的文章 feed 搜報告（每個網站一次、最多 BLOGGER_QUERIES 個請求）
BLOGGER_RE = re.compile(
    r"<meta[^>]+(?:content=['\"]blogger['\"][^>]+name=['\"]generator['\"]|name=['\"]generator['\"][^>]+content=['\"]blogger['\"])"
    r"|name=['\"]blogger-template['\"]",
    re.I,
)
BLOGGER_QUERIES = ("財務報表", "工作報告", "年報")
BLOGGER_MAX_RESULTS = 25
# 多項合訂的標題「工作報告及財務報表、接受補助清冊」：拆開來一段一段看（LK-206，只用在 iframe 嵌入的檔案）
PARTS_RE = re.compile(r"[、，,；;及暨&＆]")
# 電子書（LK-83）：報告放在 heyzine 翻頁電子書，官網只連到電子書頁（常常寫在頁面的資料區、不是 <a>）。
# 電子書頁的 <title> 是報告名稱，頁裡有原始 PDF 的網址。
FLIPBOOK_RE = re.compile(r"https?://(?:www\.)?heyzine\.com/flip-book/[\w-]+\.html", re.I)
FLIPBOOK_PDF_RE = re.compile(r"https://cdnm\.heyzine\.com/files/uploaded/[\w/-]+\.pdf", re.I)
FLIPBOOK_TITLE_SUFFIX = re.compile(r"\s*\|\s*PDF to Flipbook\s*$", re.I)
MAX_FLIPBOOKS = 10  # 每個網站最多看幾本電子書
# 網頁形式的年報／工作報告（LK-89）：官網把年報做成網頁（例：均一 /2025-annual-report/「2025 年度影響力報告」）。
# 連結要明講是「報告」才收，免得「成果展」「年度活動」這類網頁被當成報告；財務報告只收檔案（要能讀數字）。
WEB_REPORT_RE = re.compile(
    r"年報|年度報告|影響力報告|成果報告|工作報告|服務報告|annual[\s_-]*report|impact[\s_-]*report", re.I
)
WEB_REPORT_KINDS = ("annual", "work")
# 短網址（LK-89）：報告連結是組織自己的短網址（link.junyiacademy.org/…）或常見短網址服務，轉址後才是雲端檔案。
SHORTENER_HOSTS = (
    "bit.ly", "reurl.cc", "tinyurl.com", "pse.is", "lihi.cc", "lihi1.cc", "lihi1.com", "lihi.io", "ppt.cc",
    "goo.gl", "t.ly", "rebrand.ly", "is.gd", "cutt.ly", "s.yam.com",
)
MAX_RESOLVE = 10  # 每個網站最多追幾個轉址連結
# 不是 .pdf 結尾的下載網址（LK-218）：downloadfile/23/1、UploadURL.aspx?uid=…、File/download?fileUUID=…。
# 連過去看伺服器回的是不是 PDF 才當報告檔（可以讀數字），不是就照舊當網頁形式的報告或不收。
# E-SHOW 架站系統的 /cht/module/dfile-541637.html：副檔名是 .html，伺服器回 PDF 附件（樂扶 40765190，LK-294）。
# 這種網址一律是檔案下載，同一站確認過一個是 PDF，其他的就不再逐一連過去（一頁常有十幾個，超過 MAX_PROBE）。
# 一般的下載網址（downloadfile/9/1）同一種寫法也可能是網頁，照舊逐一確認。
ESHOW_DFILE_RE = re.compile(r"/module/dfile-\d+\.html?$", re.I)
DOWNLOAD_RE = re.compile(
    r"download|upload|attach|getfile|showfile|file[_/]?(?:id|uuid)?[=/]|\.ashx\b|/files?/\d|/dfile-\d+\.html?\b", re.I
)
MAX_PROBE = 10  # 每個網站最多連幾個下載網址確認
# 網頁形式的年報／財報往下跟一層（LK-218）：頁裡連到組織自己網域或雲端硬碟的 PDF，當那一年的報告檔讀數字
FOLLOW_KINDS = ("financial", "annual")
MAX_FOLLOW = 5  # 每個網站最多打開幾個網頁形式的報告
MAX_FOLLOW_FILES = 5  # 每頁最多看幾個檔
MAX_BACKLOG_DOWNLOAD_FAILS = 20  # 讀積壓的報告時，下載失敗的份數加上讀不到規則檔的主機數（LK-338）到幾個就停（官網掛了一堆時不要耗掉整晚）
# 官網讀不到的原因（LK-146）：起點頁（存的網址與同網域首頁）全都讀不到時才記，前台只顯示提示句。
# 不繞過任何機器人驗證：遇到就停、記下來，請組織到工具包貼報告網址。
BLOCKED = "blocked"  # 機器人驗證頁（Cloudflare「Just a moment...」）、403／429 拒絕、robots.txt 不讓讀
UNREACHABLE = "unreachable"  # 連線失敗、逾時、伺服器一直回 5xx
# 只認驗證頁本身的特徵：一般頁面也可能帶 Cloudflare 的 challenge-platform 腳本或表單的 reCAPTCHA，不能拿來判斷
CHALLENGE_RE = re.compile(r"<title>\s*(?:Just a moment|Attention Required|請稍候)|_cf_chl_opt|cf-chl-", re.I)


@dataclass(frozen=True)
class DocLink:
    """doc_kind：financial | annual | work（報告），或 donor_receive | donor_pay（年度捐贈名單清冊，LK-48）"""

    year: int  # 民國
    doc_kind: str
    title: str
    url: str
    found_on: str
    resolve: bool = False  # 短網址：網址還要追一次轉址才知道是不是報告檔（LK-89；discover 追完就清掉）
    probe: bool = False  # 不是 .pdf 結尾的下載網址：要連過去看是不是 PDF（LK-218；discover 看完就清掉）
    # 可以讀數字的檔案網址（LK-218）：下載網址確認是 PDF → 就是 url；網頁形式的報告頁裡找到的 PDF → 那個檔
    file_url: str = ""
    # 下載網址連過去不是 PDF 時，看這段字決定要不要照舊列成網頁形式的報告（LK-273 前的標題算法；不進資料內容）
    probe_hint: str = ""
    # 檔案所在網站的規則檔不准程式打開（LK-329）：只列標題和連結，不下載
    off_limits: bool = False
    # 這次讀不到檔案所在網站的規則檔（LK-338）：先不打開，下次再看；照樣佔住那一年，不改讀同一年的別份
    later: bool = False

    @property
    def is_file(self) -> bool:
        """讀得到數字的報告檔（PDF／雲端檔案，或確認過是 PDF 的下載網址、頁裡有 PDF 的網頁報告）；
        其他網頁形式的報告（LK-89）不下載、不讀數字。"""
        return is_document_url(self.url) or bool(self.file_url)

    @property
    def read_url(self) -> str:
        """讀數字時下載的網址。"""
        return self.file_url or self.url

    @property
    def is_donor_list(self) -> bool:
        return self.doc_kind.startswith(LIST_PREFIX)

    def item(self, ubn: str) -> Item:
        return Item(
            "document", ubn,
            {"year": self.year, "doc_kind": self.doc_kind, "title": self.title, "url": self.url, "found_on": self.found_on,
             **({"file_url": self.file_url} if self.file_url else {})},
            source_url=self.found_on, external_id=url_id(self.url),
        )


def url_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:20]


def _host(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


# Google Sites：很多組織共用 sites.google.com 這個網域，一個網站是網址路徑的前兩段（LK-297）
GOOGLE_SITES_HOST = "sites.google.com"


def _gsites_root(url: str) -> str | None:
    """Google Sites 網址屬於哪一個網站：/view/<名稱>、/site/<名稱>、/<自訂網域>/<名稱>、/a/<網域>/<名稱>。
    只有 https://sites.google.com/ 首頁或認不出來的回 None（不是哪個組織的網站）。"""
    segs = [s for s in unquote(urlparse(url).path).lower().split("/") if s]
    if len(segs) >= 2 and segs[0] in ("view", "site"):
        return "/".join(segs[:2])
    if len(segs) >= 3 and segs[0] == "a" and "." in segs[1]:
        return "/".join(segs[:3])
    if len(segs) >= 2 and "." in segs[0]:
        return "/".join(segs[:2])
    return None


def same_site(url: str, page_url: str) -> bool:
    """兩個網址是不是同一個網站：網域相同；Google Sites 還要是同一個網站路徑（LK-297）。"""
    host = _host(url)
    if host != _host(page_url):
        return False
    if host == GOOGLE_SITES_HOST:
        root = _gsites_root(url)
        return root is not None and root == _gsites_root(page_url)
    return True


def _site_key(host: str) -> str:
    """同一個組織的網域：official.junyiacademy.org、link.junyiacademy.org → junyiacademy.org；xx.org.tw 留三段。"""
    labels = host.split(".")
    if len(labels) >= 3 and labels[-2] in ("org", "com", "edu", "gov", "net", "idv") and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _same_org_site(a: str, b: str) -> bool:
    ha, hb = _host(a), _host(b)
    return bool(ha) and _site_key(ha) == _site_key(hb)


def is_crawlable_site(url: str) -> bool:
    if not url or not url.lower().startswith(("http://", "https://")):
        return False
    host = _host(url)
    if not host or "@" in url.split("//", 1)[1].split("/", 1)[0]:
        return False
    if host == GOOGLE_SITES_HOST:
        return _gsites_root(url) is not None  # 組織自己架的 Google Sites 可以爬，只認它自己那段路徑（LK-297）
    if host == "docs.google.com" or host.endswith("google.com"):
        return False
    return not any(host == h or host.endswith("." + h) for h in SKIP_HOSTS)


def find_year(text: str) -> int | None:
    """回傳民國年度；同時有民國與西元時以民國為準（標題多半寫民國，網址常帶上傳日期的西元）。

    網址裡的日期資料夾（WordPress /uploads/2026/03/）是上傳日期、不是報告年度，先拿掉；
    標題的民國年沒寫「年」（「financial-report-114」「114基金會財務報表」）也認得，優先於西元年（LK-98）。"""
    m = ROC_PAIR_RE.search(text)
    if m:
        return max(int(m.group(1)), int(m.group(2)))
    m = ROC_YEAR_RE.search(text)
    if m:
        return int(m.group(1))
    m = AD_YEAR_NIAN_RE.search(text)  # 「2025年度服務成果報告」：寫了「年」的西元年跟民國年一樣算數
    if m:
        return int(m.group(1)) - 1911
    text = DATE_PATH_RE.sub("/", text)
    m = LEADING_ROC_RE.match(text.strip())
    if m:
        return int(m.group(1))
    latest = date.today().year - 1911 + 1
    for m in ROC_TOKEN_RE.finditer(text):
        year = int(m.group(1))
        if ROC_TOKEN_MIN <= year <= latest:
            return year
    m = AD_YEAR_RE.search(text)
    if m:
        return int(m.group(1)) - 1911
    return None


def campaign_post(page_url: str) -> bool:
    """勸募活動的結案公告文章：部落格文章網址（/2025/11/13/…）而且網址寫了「勸募」（例：國際人道建築與教育協會
    「無盡之愛II：土耳其台灣中心勸募計畫」成果報告及公開徵信）。只看文章網址，資訊公開頁、分類頁不算。"""
    path = unquote(urlparse(page_url).path)
    return bool(DATE_PATH_RE.search(path)) and "勸募" in path


def classify(text: str) -> str | None:
    if EXCLUDE_RE.search(text):
        return None
    for kind, pattern in KIND_PATTERNS:
        if pattern.search(text):
            # 公益勸募的收支表只算單一勸募活動，不是整個組織的財報：當成成果報告列出、不讀數字
            return "work" if kind == "financial" and "勸募" in text else kind
    return None


# 財報與工作報告的合訂本（LK-122）：「114年工作報告及財務報告」「年報暨經費決算」——分類照舊歸財務報告，
# 但也算年報／工作報告。只看標題（網址常帶 annual 之類的資料夾名，不準）；「財務成果報告」是財報，不算。
ALSO_REPORT_RE = re.compile(r"年報|年度報告|工作報告|成果報告|服務報告|影響力報告|annual[\s_-]*report|impact[\s_-]*report", re.I)
NOT_REPORT_RE = re.compile(r"財務成果報告|收支成果報告")


def also_report(title: str) -> bool:
    """財務報告的標題也說它是年報或工作／成果報告（合訂本，LK-122）。"""
    return bool(ALSO_REPORT_RE.search(title)) and not NOT_REPORT_RE.search(title)


def drive_id(url: str) -> str | None:
    """Google 雲端檔案的 id；不是雲端檔案回 None。"""
    m = DRIVE_ID_RE.search(url or "")
    return (m.group(1) or m.group(2)) if m else None


def canonical_url(url: str) -> str:
    """報告網址的統一寫法：雲端檔案一律 https://drive.google.com/file/d/<id>/view（LK-206），其他照舊。"""
    file_id = drive_id(url)
    return f"https://drive.google.com/file/d/{file_id}/view" if file_id else url


def classify_parts(text: str) -> str | None:
    """整段看不出（或被「清冊」「工作計畫」這段排除）時，拆成幾段各自看；有財報就是財報（LK-206）。
    「115年度工作計畫及經費預算」每段都被排除 → 照樣不收。"""
    kind = classify(text)
    if kind is not None:
        return kind
    kinds = {k for part in PARTS_RE.split(text) if (k := classify(part))}
    return min(kinds, key=KIND_PRIORITY.__getitem__) if kinds else None


def is_list_file(url: str) -> bool:
    return bool(LIST_FILE_RE.search(urlparse(url).path)) or bool(DRIVE_FILE_RE.search(url))


def is_document_url(url: str) -> bool:
    path = urlparse(url).path.lower()
    return path.endswith(".pdf") or bool(DRIVE_FILE_RE.search(url))


def find_flipbooks(html: str) -> list[str]:
    """頁面裡（連結或資料區）出現的電子書網址，依出現順序、不重複。"""
    text = html.replace("\\/", "/").replace("\\u002F", "/")  # JSON 裡跳脫過的斜線
    return list(dict.fromkeys(FLIPBOOK_RE.findall(text)))


def flipbook_doc(client: PoliteClient, url: str, found_on: str) -> DocLink | None:
    """讀電子書頁：標題看得出年度與種類、頁裡有 PDF 網址才收；網址存 PDF（跟其他報告一樣可以直接下載）。"""
    try:
        resp = client.get(url)
    except Exception as exc:
        log.info("orgsite: flipbook skip %s (%s)", url, exc)
        return None
    soup = BeautifulSoup(resp.text, "html.parser")
    title = _clean(FLIPBOOK_TITLE_SUFFIX.sub("", soup.title.get_text() if soup.title else ""))
    pdf = FLIPBOOK_PDF_RE.search(resp.text)
    if not title or pdf is None:
        return None
    year, kind = find_year(title), classify(title)
    if year is None or kind is None:
        return None
    return DocLink(year, kind, (clean_title(title) or title)[:200], pdf.group(0), found_on)


def _clean(text: str) -> str:
    text = re.sub("[\u200b-\u200f\ufeff]", "", text or "")  # 編輯器留下的零寬字元
    return re.sub(r"\s+", " ", text).strip()


GENERIC_TITLES = re.compile(r"^(pdf|下載|點我下載|點此下載|檔案下載|按此下載|詳全文|全文|download|more|查看|連結)$", re.I)
CONTEXT_LEVELS = 4
CONTEXT_MAX = 200


def _context(a, year: int | None, kind: str | None) -> tuple[int | None, str | None, str]:
    """連結文字只寫「PDF」「2023」時，往外一層一層看（表格列、區塊標題）補年度與種類。

    例：「財務報表 2023 2024 2022」這一塊裡的「2023」連結 → 2023 年的財務報告。
    外層字太多（整頁導覽列）就停；種類在哪一層看到排除字（工作計畫、預算）就整個不收。"""
    ctx = ""
    for depth, parent in enumerate(a.parents):
        if depth >= CONTEXT_LEVELS or parent.name in ("body", "html", "[document]"):
            break
        text = _clean(parent.get_text(" "))
        if len(text) > CONTEXT_MAX:
            break
        ctx = ctx or text
        if year is None:
            year = find_year(text)
        if kind is None:
            if EXCLUDE_RE.search(text):
                return year, None, ctx
            kind = classify(text)
        if year is not None and kind is not None:
            break
    return year, kind, ctx


def _year_kind(a, own: str, url_text: str, own_all: str) -> tuple[int | None, str | None]:
    """報告檔連結的年度與種類。年度照舊看整串（連結字、檔名、路徑），看不出來才看外層。
    種類先看連結字與檔名，再看外層的欄位標題，最後才看整段網址路徑（LK-293）：
    有些架站平台把所有 PDF 都放在 /assets/upload/financial/，路徑的 financial 不代表是財報——
    例：天主教中華聖母基金會「年度服務成果報告」欄的連結只寫「111 年度」，被路徑判成財務報告。
    只有資料夾說得出種類的（/storage/annual-reports/…/annual.pdf）照舊靠路徑。"""
    year = find_year(own_all)
    kind = classify(f"{own} {url_text.rsplit('/', 1)[-1]}")
    if year is None or kind is None:
        year, kind, _ = _context(a, year, kind)
    if kind is None:
        kind = classify(own_all)
    return year, kind


def _title(own: str, url_text: str, year: int, label: str) -> str:
    """own 是連結字（parse_links 給的是 _link_title 挑過、清過的那一段）；不能用就退回檔名，再退回「YYYY 年度○○」。"""
    filename = url_text.rsplit("/", 1)[-1]
    stem, _, ext = filename.rpartition(".")
    stem = clean_title(stem)
    if _usable_title(own):
        title = own
    elif stem and ext.lower() in ("pdf", "xlsx", "ods") and not re.fullmatch(r"[\d_\-]+", stem):
        title = stem
    else:
        title = f"{year} 年度{label}"
    return title[:200]


def _raw_title(own: str, url_text: str, year: int, label: str) -> str:
    """LK-273 以前的標題算法（三段接起來的整串、不清），只給 probe_links 判斷用，不顯示。"""
    filename = url_text.rsplit("/", 1)[-1]
    stem, _, ext = filename.rpartition(".")
    if own and not GENERIC_TITLES.match(own) and not re.fullmatch(r"[\d\s年度]+", own):
        return own[:200]
    if stem and ext.lower() in ("pdf", "xlsx", "ods") and not re.fullmatch(r"[\d_\-]+", stem):
        return stem[:200]
    return f"{year} 年度{label}"


# 報告標題的清法（LK-273）：官網連結常把檔案格式徽章（PDF）、下載按鈕的字（點選下載…PDF檔案）跟報告名稱寫在一起
_FORMAT_WORD = r"(?:pdf|docx?|xlsx?|ods|odt)"
_DOWNLOAD_WORD = r"(?:(?:另)?開啟?新視窗[，,]?(?:到|下載|前往|連結至)?|點擊將下載檔案|點選下載|點此下載|點我下載|按此下載|檔案下載|下載檔案|\[下載\]|\[另開新視窗\])"
_TITLE_SEP = r"[\s:：_\-|｜>＞›»➤📥]*"
_TITLE_HEAD_RE = re.compile(
    rf"^[\s📥➤]*(?:{_FORMAT_WORD}(?![a-z])(?!\s*版)|{_DOWNLOAD_WORD}|下載|按此閱讀|點此閱讀"
    rf"|size:\s*[\d.]+\s*[kmg]?b(?:\s*\d{{4}}-\d{{1,2}}-\d{{1,2}})?){_TITLE_SEP}", re.I)  # 檔案清單的「Size: 2 MB 2023-06-09」
_TITLE_TAIL_RE = re.compile(
    rf"[\s_\-.,，、|｜]*(?:[(（]\s*(?:{_FORMAT_WORD}\s*檔?|另開新視窗|開新視窗|新視窗(?:開啟)?|[^()（）]*\.{_FORMAT_WORD})\s*[)）]"
    rf"|(?:(?<![a-z]){_FORMAT_WORD})?\s*請(?:點此|點選|點我|按此)?下載"  # 「年報PDF請點此下載」；「補助申請」的請不動
    rf"|{_FORMAT_WORD}\s*檔案?|(?<![a-z]){_FORMAT_WORD}|檔案)$", re.I)
_TITLE_BRACKETS = {"[": "]", "〖": "〗", "【": "】", "「": "」"}
_NAME_THEN_SAME_RE = re.compile(rf"(.+?)(?:\.{_FORMAT_WORD})?\s*[(（]\1[)）]", re.I)
_CJK = "\u4e00-\u9fff"
_TITLE_UNDERSCORE_RE = re.compile(rf"(?<=[{_CJK}])_+|_+(?=[{_CJK}])")
_TITLE_MIDDLE_DOWNLOAD_RE = re.compile(rf"\s*[請將]?(?<![(（])(?<![(（]另){_DOWNLOAD_WORD}{_TITLE_SEP}|\s+下載(?=\S)")  # 「(另開新視窗)」不切
STORED_TITLE_MIN = 4  # 舊標題清完太短（「成果」「附件」）就不改：本來就看不出是什麼，改了也沒比較好


def _unwrap(text: str) -> str:
    """整段用括號包起來的拿掉外層：「〖 2023年報PDF請點此下載 〗」。"""
    return text[1:-1].strip() if len(text) > 1 and _TITLE_BRACKETS.get(text[0]) == text[-1] else text


def clean_title(text: str) -> str:
    """去掉開頭、結尾的檔案格式字、下載用語、「(pdf檔)」「(另開新視窗)」；只清頭尾，名稱中間的字不動。
    中文字旁邊的底線：「114年_年度」拿掉，其他換成空白（「財務報表_大龍峒」→「財務報表 大龍峒」）。
    例：「PDF 中華民國114年_年度收支決算」→「中華民國114年年度收支決算」；清完可能是空的（整段都是按鈕字）。"""
    text = _clean(text)
    while True:
        text = _unwrap(text)
        cleaned = _TITLE_TAIL_RE.sub("", _TITLE_HEAD_RE.sub("", text)).lstrip(" :：|｜>＞›»➤📥，,").rstrip(" ，,、").strip()
        if repeat := _NAME_THEN_SAME_RE.fullmatch(cleaned):
            cleaned = repeat.group(1)  # 「X.pdf(X)」：括號裡又寫一次名稱
        if cleaned == text:
            break
        text = cleaned
    text = re.sub(r"年_+", "年", text)
    return _clean(_TITLE_UNDERSCORE_RE.sub(" ", text))


def _same_twice(text: str) -> str | None:
    """「X X.pdf」「X X(pdf檔)」：連結字跟 title 屬性是同一個名稱，留一個。"""
    for i, ch in enumerate(text):
        if ch == " ":
            left, right = clean_title(text[:i]), clean_title(text[i + 1:])
            if left and left == right:
                return left
    return None


def clean_stored_title(text: str) -> str:
    """已經存下來的標題（以前是連結字、title、aria-label 接在一起，LK-273）：在中間的下載用語切開，
    每段各自清過；兩段一樣（或一段包含另一段）留長的那段，不然留看得出年度的那段、再不然第一段。
    清完太短、或只剩「PDF」「查看」這種字就原樣不動。
    例：「PDF 中華民國114年_年度報告 點選下載 中華民國114年_年度報告 PDF檔案」→「中華民國114年年度報告」。"""
    original = _clean(text)
    parts = [p for p in (_same_twice(p) or clean_title(p) for p in _TITLE_MIDDLE_DOWNLOAD_RE.split(_unwrap(original))) if p]
    if not parts:
        return original
    pick = parts[0]
    for other in parts[1:]:
        if other in pick:
            continue
        if pick in other:
            pick = other
        elif find_year(pick) is None and find_year(other) is not None:
            pick = other
    pick = _same_twice(pick) or pick
    return pick if _usable_title(pick) and len(pick) >= STORED_TITLE_MIN else original


def _usable_title(text: str) -> bool:
    return bool(text) and not GENERIC_TITLES.match(text) and not re.fullmatch(r"[\d\s年度]+", text)


def _link_title(a) -> str:
    """連結要顯示的標題：先用連結自己的字，不能用（清完是空的、只寫「PDF」「下載」或數字）才看 title 屬性、再看 aria-label。
    能用的有好幾個時，挑第一個看得出年度的（連結字只寫「年度報告」、title 才寫「2023年度報告」）。都不能用回空字串。
    年度與種類照舊看三段接起來的整串，這裡只決定標題（LK-273）。"""
    usable = [t for t in (clean_title(a.get_text(" ")), clean_title(a.get("title", "")), clean_title(a.get("aria-label", "")))
              if _usable_title(t)]
    return next((t for t in usable if find_year(t) is not None), usable[0] if usable else "")


def parse_links(html: str, page_url: str, list_nav: list[str] | None = None) -> tuple[list[DocLink], list[str]]:
    """一頁裡的（報告檔、要往下走的同站連結）。年度與種類先看連結自己的字和網址，看不出來才看外面那一層。
    list_nav：給了就把清冊頁的連結（同站、不是檔案；LK-166）加進去，_walk 另外給頁數去看。"""
    soup = BeautifulSoup(html, "html.parser")
    docs: dict[str, DocLink] = {}
    strong: list[str] = []
    nav: list[str] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        url = urljoin(page_url, href).split("#", 1)[0]
        own = _clean(" ".join([a.get_text(" "), a.get("title", ""), a.get("aria-label", "")]))
        name = _link_title(a)  # 標題另外挑（LK-273）；年度、種類照舊看 own
        url_text = unquote(urlparse(url).path)
        # 檔名放在整段路徑前面：連結字沒寫年度時，先看檔名的年度，資料夾（/report/2025/、/June2024/）
        # 常是上架那年、不是報告年度（LK-107：「聖道兒童之家2024服務成果報告」放在 /report/2025/）
        own_all = f"{own} {url_text.rsplit('/', 1)[-1]} {url_text}"
        list_dir = annual_donors.direction(own_all)
        same_host = same_site(url, page_url)
        if list_dir and url not in docs and (is_list_file(url) or same_host):
            # 年度捐贈名單清冊（LK-48）：檔案或同站的網頁表格；標題要看得出年度，看不出來的不收
            year = find_year(own_all)
            if year is None:
                year, _, _ = _context(a, None, "skip")
            if year is not None:
                docs[url] = DocLink(year, LIST_PREFIX + list_dir, _title(name, url_text, year, "捐贈名單清冊"), url, page_url)
            if list_nav is not None and same_host and not ANY_FILE_RE.search(urlparse(url).path):
                list_nav.append(url)  # 清冊總表頁、或清冊網頁裡其實只放檔案連結（LK-166）：往下看
            continue
        if (list_nav is not None and url not in docs and LIST_LINK_RE.search(own_all)
                and (is_list_file(url) or (same_host and not ANY_FILE_RE.search(urlparse(url).path)))
                and not NOT_LIST_LINK_RE.search(own_all) and not CAMPAIGN_RE.search(own_all)
                and not annual_donors.not_annual(own_all)):
            # 像清冊、看不出接受或支付的檔案或同站網頁（下載程式 UploadURL.aspx?… 也算，LK-166）：只在走官網時收
            # （list_nav 有給），下載後看檔案標題或表頭；網頁沒有表格、或還是看不出方向就不收
            year = find_year(own_all)
            if year is None:
                year, _, _ = _context(a, None, "skip")
            if year is not None:
                docs[url] = DocLink(year, LIST_PREFIX + annual_donors.UNKNOWN,
                                    _title(name, url_text, year, "捐贈名單清冊"), url, page_url)
                continue
        if (list_nav is not None and same_host and not ANY_FILE_RE.search(urlparse(url).path) and LIST_NAV_RE.search(own)
                and not NOT_LIST_LINK_RE.search(own) and not annual_donors.not_annual(own)):
            list_nav.append(url)
        if is_document_url(url):
            url = canonical_url(url)  # 雲端檔案統一寫法（LK-206）
            if url in docs:
                continue
            if EXCLUDE_RE.search(own_all):
                continue
            year, kind = _year_kind(a, own, url_text, own_all)
            if year is None or kind is None:
                continue
            if kind == "financial" and campaign_post(page_url):
                kind = "work"  # 勸募活動結案文章裡的「收支表」只算那一檔活動，不是整個組織的財報（LK-170）
            docs[url] = DocLink(year, kind, _title(name, url_text, year, KIND_LABELS[kind]), url, page_url)
            continue
        if url not in docs and _download_candidate(url, page_url):
            # 不是 .pdf 結尾的下載網址（LK-218）：年度與種類跟檔案一樣看（連結字、檔名、外層），之後連過去確認是不是 PDF
            if EXCLUDE_RE.search(own_all):
                continue
            year, kind = _year_kind(a, own, url_text, own_all)
            if year is not None and kind is not None:
                if kind == "financial" and campaign_post(page_url):
                    kind = "work"
                docs[url] = DocLink(year, kind, _title(name, url_text, year, KIND_LABELS[kind]), url, page_url, probe=True,
                                    probe_hint=_raw_title(own, url_text, year, KIND_LABELS[kind]))
                continue
        if url not in docs:
            web = _web_report(own, url_text, url, page_url, name)
            if web is not None:
                docs[url] = web
        parts = urlparse(url)
        if same_site(url, page_url):
            # 網址只看路徑與查詢字串，不看網域：twreporter.org 含「report」，不能讓整站每個連結都算導覽頁（LK-206）
            if STRONG_NAV_RE.search(own):
                strong.append(url)  # 明講是報告／財務的先讀
            elif NAV_RE.search(own) or NAV_RE.search(unquote(f"{parts.path}?{parts.query}")):
                nav.append(url)  # 網頁形式的報告照樣往下走：報告頁裡常有財報檔
        elif BLOG_HOST_RE.match(_host(url)) and _same_org_site(url, page_url) and is_crawlable_site(url):
            nav.append(f"{parts.scheme}://{parts.netloc}/")  # 同組織的部落格：從部落格首頁走（LK-206）
    for d in _embedded_docs(soup, page_url):
        docs.setdefault(d.url, d)
    return list(docs.values()), strong + nav


def _page_title(soup: BeautifulSoup) -> str:
    """頁面（文章）標題：og:title、<title>、第一個 <h1>。"""
    og = soup.find("meta", attrs={"property": "og:title"})
    if og is not None and og.get("content"):
        return _clean(og["content"])
    if soup.title is not None and soup.title.get_text(strip=True):
        return _clean(soup.title.get_text())
    h1 = soup.find("h1")
    return _clean(h1.get_text(" ")) if h1 is not None else ""


def _embedded_docs(soup: BeautifulSoup, page_url: str) -> list[DocLink]:
    """<iframe> 嵌入的雲端檔案（LK-206：開放文化基金會部落格文章裡只有 iframe、沒有連結）。
    年度與種類看 iframe 的 title、往外幾層的文字，最後看文章標題；標題用文章標題（看得出種類時），否則用找到種類的那段字。"""
    out: list[DocLink] = []
    page_title: str | None = None
    for frame in soup.find_all("iframe", src=True):
        src = urljoin(page_url, frame["src"].strip())
        if drive_id(src) is None:
            continue
        own = _clean(frame.get("title", ""))
        texts = [own] if own else []
        for depth, parent in enumerate(frame.parents):
            if depth >= CONTEXT_LEVELS or parent.name in ("body", "html", "[document]"):
                break
            text = _clean(parent.get_text(" "))
            if len(text) > CONTEXT_MAX:
                break
            if text:
                texts.append(text)
        if page_title is None:
            page_title = _page_title(soup)
        if page_title:
            texts.append(page_title)
        year = next((y for text in texts if (y := find_year(text)) is not None), None)
        kind_text = next((text for text in texts if classify_parts(text)), None)
        if year is None or kind_text is None:
            continue
        kind = classify_parts(kind_text)
        if kind == "financial" and campaign_post(page_url):
            kind = "work"  # 勸募活動結案文章（同 LK-170）
        title = page_title if page_title and classify_parts(page_title) else (own or kind_text)
        out.append(DocLink(year, kind, (clean_title(title) or title)[:200], canonical_url(src), page_url))
    return out


def is_blogger(html: str) -> bool:
    return bool(BLOGGER_RE.search(html[:50000]))


def blogger_feed_url(root: str, query: str) -> str:
    """Blogger 公開的文章 feed（JSON），q 是站內搜尋字；root 是部落格首頁（結尾有 /）。"""
    return f"{root}feeds/posts/default?alt=json&max-results={BLOGGER_MAX_RESULTS}&q={quote(query)}"


def blogger_posts(text: str) -> list[tuple[str, str, str]]:
    """feed 裡的文章：（標題, 文章網址, 內文 HTML）。讀不懂回空的。"""
    try:
        entries = json.loads(text).get("feed", {}).get("entry", [])
    except (ValueError, AttributeError):
        return []
    posts = []
    for e in entries:
        try:
            title = e["title"]["$t"]
            content = e.get("content", {}).get("$t", "")
            url = next(link["href"] for link in e.get("link", []) if link.get("rel") == "alternate")
        except (KeyError, TypeError, StopIteration):
            continue
        posts.append((title, url, content))
    return posts


def blogger_docs(client: PoliteClient, robots, root: str, seen: set[str]) -> list[DocLink]:
    """Blogger 網站：用 feed 搜報告文章，每篇文章當一頁解析（文章標題放 <title>）。同一個部落格只搜一次。"""
    key = f"blogger:{root}"
    if key in seen:
        return []
    seen.add(key)
    found: list[DocLink] = []
    for query in BLOGGER_QUERIES:
        feed = blogger_feed_url(root, query)
        if feed in seen or not robots.allowed(feed):
            continue
        seen.add(feed)
        try:
            resp = client.get(feed)
        except Exception as exc:
            log.info("orgsite: blogger feed skip %s (%s)", feed, exc)
            continue
        for title, url, content in blogger_posts(resp.text):
            page = f"<html><head><title>{html_lib.escape(title)}</title></head><body><div>{content}</div></body></html>"
            docs, _ = parse_links(page, url)
            found.extend(docs)
    return found


def _web_report(own: str, url_text: str, url: str, page_url: str, name: str | None = None) -> DocLink | None:
    """不是檔案網址的報告連結（LK-89）：同站網頁 → 網頁形式的年報／工作報告；同組織網域的其他主機或短網址服務
    → 先記下、discover 再追一次轉址。年度與種類只看連結自己的字與網址（不看外層），總列表頁看不出年度就不收。"""
    own_all = f"{own} {url_text}"
    if EXCLUDE_RE.search(own_all):
        return None
    year, kind = find_year(own_all), classify(own_all)
    if year is None or kind is None:
        return None
    # own 拿來判斷年度、種類；標題用 name（_link_title 挑過的連結字，LK-273），沒給就清 own
    title = _title(clean_title(own) if name is None else name, url_text, year, KIND_LABELS[kind])
    if same_site(url, page_url):
        # 年度寫在連結字上：導覽列「年度報告」連到最新一期、網址帶西元的，標題不清楚；WordPress 文章網址的日期也不算
        # 「報告」也要寫在連結字上：網址分類叫 annual-report 的雙月大事紀不算（向陽協會 /news/annual-report/）
        if kind in WEB_REPORT_KINDS and WEB_REPORT_RE.search(own) and find_year(own) is not None:
            return DocLink(year, kind, title, url, page_url)
        return None
    host = _host(url)
    if is_crawlable_site(url) and (_same_org_site(url, page_url) or host in SHORTENER_HOSTS):
        return DocLink(year, kind, title, url, page_url, resolve=True)
    return None


def _download_candidate(url: str, page_url: str) -> bool:
    """同組織網站上、不是 .pdf 結尾、看起來是下載程式的網址（LK-218）；有其他副檔名（.docx、.jpg…）的不算。"""
    parts = urlparse(url)
    if is_document_url(url) or ANY_FILE_RE.search(parts.path) or not _same_org_site(url, page_url):
        return False
    return bool(DOWNLOAD_RE.search(unquote(f"{parts.path}?{parts.query}")))


def _is_pdf_response(resp) -> bool:
    ctype = resp.headers.get("content-type", "").lower()
    disposition = unquote(resp.headers.get("content-disposition", "")).lower()
    return "application/pdf" in ctype or ".pdf" in disposition


def is_pdf_url(client: PoliteClient, url: str) -> bool | None:
    """連過去看是不是 PDF（LK-218）：先 HEAD，看不出再用 GET 讀開頭幾個位元組。連不上回 None。"""
    try:
        resp = client.request("HEAD", url)
        if _is_pdf_response(resp):
            return True
    except Exception:
        pass
    try:
        resp = client.get(url, max_bytes=MAX_PDF_BYTES)
    except Exception as exc:  # 含超過大小上限
        log.info("orgsite: probe failed %s (%s)", url, exc)
        return None
    return _is_pdf_response(resp) or resp.content[:5] == b"%PDF-"


def _url_shape(url: str) -> str | None:
    """E-SHOW 的 dfile 網址樣式：數字換成 N（dfile-541637.html 與 dfile-12.html 同一種）；其他網址回 None（LK-294）。"""
    parts = urlparse(url)
    if parts.query or not ESHOW_DFILE_RE.search(parts.path):
        return None
    return re.sub(r"\d+", "N", f"{parts.netloc.lower()}{parts.path}")


def probe_links(client: PoliteClient, robots: _RobotsByHost, docs: Iterable[DocLink]) -> list[DocLink]:
    """不是 .pdf 結尾的下載網址（LK-218）：是 PDF → 報告檔（file_url＝網址）；不是 PDF、但連結字明講是年報／工作報告
    → 照舊當網頁形式的報告（LK-89 的規則）；其他不收。每個網站最多連 MAX_PROBE 個，超過的照舊規則處理。
    規則檔不准的不連過去、也不佔 MAX_PROBE（LK-329）：連結字看得出年度和種類的照列，看不出的（只寫「點我」）不收。
    這次讀不到規則檔的也不連過去，跟連過去卻連不上一樣處理（LK-338）。"""
    out: list[DocLink] = []
    tried = 0
    pdf_shapes: set[str] = set()
    for d in docs:
        if not d.probe:
            out.append(d)
            continue
        hint = d.probe_hint or d.title
        unread = robots.error(d.url) is not None
        if not unread and not robots.file_allowed(d.url):
            if find_year(hint) is not None and classify(hint) is not None:
                out.append(replace(d, probe=False, probe_hint="", off_limits=True))
            continue
        is_pdf = None
        shape = _url_shape(d.url)
        if shape is not None and shape in pdf_shapes:
            is_pdf = True  # 同一種網址樣式已確認是 PDF，不再逐一連過去（樂扶一頁 18 個，LK-294）
        elif not unread and tried < MAX_PROBE:
            tried += 1
            is_pdf = is_pdf_url(client, d.url)
            if is_pdf and shape is not None:
                pdf_shapes.add(shape)
        if is_pdf:
            out.append(replace(d, probe=False, probe_hint="", file_url=d.url))
        elif d.doc_kind in WEB_REPORT_KINDS and WEB_REPORT_RE.search(hint) and find_year(hint) is not None:
            out.append(replace(d, probe=False, probe_hint=""))  # 跟以前一樣列成網頁形式的報告
    return out


def _report_files(html: str, page_url: str, year: int) -> list[DocLink]:
    """網頁形式的報告頁裡，組織自己網域或雲端硬碟上的 PDF（LK-218）；依挑法排好：財報先、同年度先、照出現順序。"""
    soup = BeautifulSoup(html, "html.parser")
    files: dict[str, DocLink] = {}
    for a in soup.find_all("a", href=True):
        url = urljoin(page_url, a["href"].strip()).split("#", 1)[0]
        if not is_document_url(url) or not (drive_id(url) or _same_org_site(url, page_url)):
            continue
        url = canonical_url(url)
        url_text = unquote(urlparse(url).path)
        own = _clean(" ".join([a.get_text(" "), a.get("title", "")]))
        own_all = f"{own} {url_text.rsplit('/', 1)[-1]}"
        if url in files or EXCLUDE_RE.search(own_all):
            continue
        kind = classify(own_all)
        file_year = find_year(own_all)
        if file_year is not None and file_year != year:
            continue  # 別年度的檔（頁尾的歷年報告）
        files[url] = DocLink(year, kind or "annual", _title(_link_title(a), url_text, year, "報告"), url, page_url)
        if len(files) >= MAX_FOLLOW_FILES:
            break
    return sorted(files.values(), key=lambda d: (d.doc_kind != "financial", _partial_statement(d.title)))


def _followable(d: DocLink) -> bool:
    return not d.is_file and not d.is_donor_list and not d.probe and not d.resolve and d.doc_kind in FOLLOW_KINDS


def follow_web_reports(client: PoliteClient, robots, docs: Iterable[DocLink], walked: set[str] = frozenset()) -> list[DocLink]:
    """網頁形式的年報／財報往下跟一層（LK-218）：頁裡有組織自己網域或雲端硬碟上的 PDF，就把第一份記成 file_url；
    報告清單照舊只列網頁那一筆。走官網時已經打開過的頁（walked）在那時就找過了，不再開；每個網站最多打開 MAX_FOLLOW 頁。"""
    out: list[DocLink] = []
    opened = 0
    for d in docs:
        if not _followable(d) or d.url in walked or opened >= MAX_FOLLOW or not robots.allowed(d.url):
            out.append(d)
            continue
        opened += 1
        try:
            resp = client.get(d.url)
        except Exception as exc:
            log.info("orgsite: follow failed %s (%s)", d.url, exc)
            out.append(d)
            continue
        if is_challenge(resp) or "html" not in resp.headers.get("content-type", "html"):
            out.append(d)
            continue
        files = _report_files(resp.text, str(resp.url), d.year)
        out.append(replace(d, file_url=files[0].url) if files else d)
    return out


def _final_url(client: PoliteClient, url: str) -> str | None:
    """追轉址拿最後的網址：先用 HEAD（不下載內容），不支援再用 GET。"""
    try:
        return str(client.request("HEAD", url).url)
    except Exception:
        pass
    try:
        return str(client.get(url).url)
    except Exception as exc:
        log.info("orgsite: resolve failed %s (%s)", url, exc)
        return None


def resolve_links(client: PoliteClient, docs: Iterable[DocLink]) -> list[DocLink]:
    """短網址追一次轉址（LK-89）：轉到 PDF／雲端檔案 → 當報告檔；轉到組織自己網站上明講是報告的網頁 → 網頁形式的報告；
    其他（首頁、表單、外站）不收。每個網站最多追 MAX_RESOLVE 個。"""
    out: list[DocLink] = []
    tried = 0
    for d in docs:
        if not d.resolve:
            out.append(d)
            continue
        if tried >= MAX_RESOLVE:
            continue
        tried += 1
        final = _final_url(client, d.url)
        if not final:
            continue
        if is_document_url(final):
            out.append(replace(d, url=final, resolve=False))
        elif (d.doc_kind in WEB_REPORT_KINDS and WEB_REPORT_RE.search(d.title) and _same_org_site(final, d.found_on)
              and (WEB_REPORT_RE.search(path := unquote(urlparse(final).path)) or find_year(path) is not None)):
            # 轉到的網頁網址本身也要看得出是報告或年度：轉到首頁、捐款頁的不算
            out.append(replace(d, url=final, resolve=False))
    return out


ROBOTS_UNREAD = "這次讀不到網站的規則檔，先不打開"


class _Robots:
    """一個網域的規則檔；怎麼看懂它見 robots.Rules（LK-329）。

    照 RFC 9309 第 2.3.1 節（LK-338）：回 4xx、轉址壞掉（一直轉圈、沒寫轉去哪）＝沒有規則檔，准；
    伺服器出錯（5xx）或連不上＝不知道准不准，這次先不打開。error：讀不到時的原始例外，其他情況是 None。"""

    def __init__(self, client: PoliteClient, site: str):
        self.rules: Rules | None = None
        self.error: Exception | None = None
        root = f"{urlparse(site).scheme}://{urlparse(site).netloc}/robots.txt"
        try:
            self.rules = Rules(client.get(root).text)
        except httpx.TooManyRedirects:
            pass
        except Exception as exc:
            if not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code >= 500:
                log.info("orgsite: robots.txt unreadable %s (%s)", root, exc)
                self.error = exc

    def allowed(self, url: str) -> bool:
        """准不准打開；這次讀不到規則檔的也是不准，要分開處理的看 error。"""
        return self.error is None and (self.rules is None or self.rules.allowed(url))


class _RobotsByHost:
    """每個網域各自的 robots.txt（LK-206：會走到同組織的部落格子網域），第一次碰到那個網域才讀。
    pasted：有人在工具包貼來請我們看的網址（LK-329），只有它本身照開；從它再找到的網址照規則檔走。"""

    def __init__(self, client: PoliteClient, pasted: Iterable[str] = ()):
        self.client = client
        self.pasted = set(pasted)
        self.hosts: dict[str, _Robots] = {}

    def _of(self, url: str) -> _Robots:
        u = urlparse(url)
        key = f"{u.scheme}://{u.netloc}"
        if key not in self.hosts:
            self.hosts[key] = _Robots(self.client, url)
        return self.hosts[key]

    def allowed(self, url: str) -> bool:
        return url in self.pasted or self._of(url).allowed(url)

    def file_allowed(self, url: str) -> bool:
        """准不准打開這份檔（LK-329）。雲端硬碟看的是組織公開的分享頁（/file/d/…/view），不是下載用的網址。"""
        return url in self.pasted or self.allowed(canonical_url(url))

    def error(self, url: str) -> Exception | None:
        """這次讀不到這個網址的規則檔（LK-338）：回原始例外；讀到了、沒有規則檔、貼上的網址回 None。"""
        return None if url in self.pasted else self._of(canonical_url(url)).error

    @property
    def unread_hosts(self) -> int:
        """這次有幾個主機讀不到規則檔；每個主機只試一次，所以照主機算，不照份數。"""
        return sum(h.error is not None for h in self.hosts.values())

    def mark(self, d: DocLink) -> DocLink:
        """標上這份檔能不能打開：規則檔不准的 off_limits，這次讀不到規則檔的 later。"""
        if self.error(d.read_url) is not None:
            return replace(d, later=True)
        return d if self.file_allowed(d.read_url) else replace(d, off_limits=True)


def is_challenge(resp: httpx.Response) -> bool:
    """回應是機器人驗證頁（LK-146）：Cloudflare 標頭 cf-mitigated: challenge，或頁面是驗證頁本身。"""
    if resp.headers.get("cf-mitigated", "").lower() == "challenge":
        return True
    return "html" in resp.headers.get("content-type", "") and bool(CHALLENGE_RE.search(resp.text[:20000]))


def failure_reason(exc: Exception) -> str | None:
    """起點頁讀不到的原因：BLOCKED（驗證頁、401／403／429）、UNREACHABLE（連不上、一直 5xx），其他（404 之類）不算。"""
    if isinstance(exc, httpx.HTTPStatusError):
        if is_challenge(exc.response) or exc.response.status_code in (401, 403, 429):
            return BLOCKED
        return UNREACHABLE if exc.response.status_code >= 500 else None
    if isinstance(exc, httpx.TransportError):
        return UNREACHABLE
    return None


def home_page(website: str) -> str | None:
    """存的官網是深層頁（/about/accountability/…）時，同網域的首頁；本來就是首頁回 None（LK-146）。"""
    u = urlparse(website)
    if _host(website) == GOOGLE_SITES_HOST:
        # Google Sites 的首頁是該網站路徑，不是 sites.google.com/（那是 Google 自己的頁，LK-297）
        root = _gsites_root(website)
        home = f"{u.scheme}://{u.netloc}/{root}/" if root else None
        return None if home is None or website.rstrip("/").lower() == home.rstrip("/").lower() else home
    if u.path.strip("/") == "" and not u.query:
        return None
    return f"{u.scheme}://{u.netloc}/"


class _OffSite(Exception):
    """起點頁轉到臉書之類，不是組織自己的網站。"""


def _walk(client: PoliteClient, robots: _RobotsByHost, start: str, since_roc: int | None, max_pages: int,
          seen: set[str], found: dict[str, DocLink], flipbooks: dict[str, str]) -> str | None:
    """從一個起點往下走；回傳起點頁讀不到的原因（讀到了是空字串、None 表示原因不算數）。
    清冊頁（LK-166）另外排一列、另外算頁數（LIST_PAGES），可以比一般頁多走一層。"""
    queue: list[tuple[str, int]] = [(start, 0)]
    list_queue: list[tuple[str, int]] = []
    pages = list_pages = 0
    start_reason: str | None = None
    while True:
        if list_queue and list_pages < LIST_PAGES:
            (url, depth), from_list = list_queue.pop(0), True
        elif queue and pages < max_pages:
            (url, depth), from_list = queue.pop(0), False
        else:
            break
        if url in seen:
            continue
        if not robots.allowed(url):
            if depth == 0:  # 規則檔連不上、伺服器出錯，就是官網連不上，不是擋自動讀取（LK-338）
                error = robots.error(url)
                start_reason = BLOCKED if error is None else failure_reason(error) or UNREACHABLE
            continue
        seen.add(url)
        try:
            resp = client.get(url)
        except Exception as exc:
            log.info("orgsite: skip %s (%s)", url, exc)
            if depth == 0:
                start_reason = failure_reason(exc)
            continue
        if from_list:
            list_pages += 1
        else:
            pages += 1
        if is_challenge(resp):  # 200 回驗證頁：不繞過，這頁當作讀不到
            if depth == 0:
                start_reason = BLOCKED
            continue
        if depth == 0:
            start_reason = ""
        if "html" not in resp.headers.get("content-type", "html"):
            continue
        page_url = str(resp.url)
        if depth == 0 and not same_site(page_url, start) and not is_crawlable_site(page_url):
            raise _OffSite
        list_nav: list[str] = []
        docs, nav = parse_links(resp.text, page_url, list_nav)
        if is_blogger(resp.text):
            u = urlparse(page_url)
            docs = docs + blogger_docs(client, robots, f"{u.scheme}://{u.netloc}/", seen)
        for d in docs:
            if since_roc is None or d.year >= since_roc:
                found.setdefault(d.url, d)
        # 這頁本身是網頁形式的年報／財報（前面的頁連過來的）：順便找頁裡的 PDF，不用之後再開一次（LK-218）
        for key in dict.fromkeys((url, page_url)):
            web = found.get(key)
            if web is not None and _followable(web) and (files := _report_files(resp.text, page_url, web.year)):
                found[key] = replace(web, file_url=files[0].url)
        for fb in find_flipbooks(resp.text):
            flipbooks.setdefault(fb, page_url)
        if depth < MAX_DEPTH:
            queue.extend((n, depth + 1) for n in nav if n not in seen)
        if depth < MAX_DEPTH + 1:
            list_queue.extend((n, depth + 1) for n in dict.fromkeys(list_nav) if n not in seen)
    return start_reason


def discover(client: PoliteClient, website: str, since_roc: int | None = None, max_pages: int = MAX_PAGES,
             status: dict | None = None, robots: _RobotsByHost | None = None) -> list[DocLink]:
    """走官網找報告；同一份檔案只留一筆。單頁讀不到就略過那一頁，不讓整個網站失敗。

    存的網址是深層頁時，先照舊從它走，再從同網域首頁另外走一輪（各自最多 max_pages 頁），原本找得到的照樣找得到（LK-146）。
    status：給了就寫 status["unreadable"]——起點頁全都讀不到時是 BLOCKED／UNREACHABLE，有一頁讀到就是空字串。
    robots：好幾家一起爬時共用同一份，同一個網域的規則檔只抓一次。
    回傳的報告檔與清冊，規則檔不准打開的已標 off_limits（LK-329），這次讀不到規則檔的已標 later（LK-338）。"""
    robots = robots or _RobotsByHost(client)
    seen: set[str] = set()
    found: dict[str, DocLink] = {}
    flipbooks: dict[str, str] = {}  # 電子書網址 → 在哪一頁看到
    reasons: list[str | None] = []
    try:
        for start in filter(None, (website, home_page(website))):
            reasons.append(_walk(client, robots, start, since_roc, max_pages, seen, found, flipbooks))
    except _OffSite:
        return []  # 首頁轉到臉書之類
    if status is not None:
        status["unreadable"] = "" if "" in reasons else (
            BLOCKED if BLOCKED in reasons else UNREACHABLE if UNREACHABLE in reasons else "")
    resolved = follow_web_reports(client, robots, probe_links(client, robots, resolve_links(client, found.values())), seen)
    found = {}
    for d in resolved:
        found.setdefault(d.url, d)  # 短網址轉到的檔案跟直接連的同一份，只留一筆
    for fb, page_url in list(flipbooks.items())[:MAX_FLIPBOOKS]:
        d = flipbook_doc(client, fb, page_url) if robots.allowed(fb) else None
        if d is not None and (since_roc is None or d.year >= since_roc):
            found.setdefault(d.url, d)

    def mark(d: DocLink) -> DocLink:
        return robots.mark(d) if d.is_file or d.is_donor_list else d  # 之後會下載來讀的才看

    return sorted(map(mark, found.values()), key=lambda d: (-d.year, d.doc_kind, d.url))


def _download_id(url: str) -> str:
    """要下載的雲端檔案編號；不是雲端檔案回空字串。"""
    if "drive.google.com" not in url:
        return ""
    m = re.search(r"/file/d/([\w-]+)", url)
    return m.group(1) if m else (parse_qs(urlparse(url).query).get("id") or [""])[0]


def _usercontent_id(url: str) -> str:
    """/uc 轉址後的下載網址（drive.usercontent.google.com/download?id=…，規則檔全部不准）裡的檔案編號。"""
    u = urlparse(url)
    return (parse_qs(u.query).get("id") or [""])[0] if u.hostname == "drive.usercontent.google.com" else ""


def download_url(url: str) -> str:
    """Google 雲端的檢視頁換成直接下載的網址（沒設雲端硬碟金鑰時用，見 drive）。"""
    file_id = _download_id(url)
    return f"https://drive.google.com/uc?export=download&id={file_id}" if file_id else url


def _get_file(client: PoliteClient, url: str) -> httpx.Response | None:
    """下載一份檔，超過 MAX_PDF_BYTES 就中止（LK-155）。雲端硬碟的走 Google 官方服務，下載不到回 None（LK-337）；
    沒設金鑰時照舊用原本的網址。其他網站下載失敗會丟例外。"""
    file_id = _download_id(url)
    if drive.api_key() and (file_id := file_id or _usercontent_id(url)):
        return drive.fetch_file(client, file_id, MAX_PDF_BYTES)
    if file_id:
        drive.used_old_way(client)
    return client.get(download_url(url), max_bytes=MAX_PDF_BYTES)


def download_list(client: PoliteClient, d: DocLink, fix=None) -> list[Item]:
    """下載一份年度捐贈名單清冊、讀出名稱與金額（LK-48）。下載失敗、格式讀不了回空的；掃描檔照樣回傳（scanned）。
    一份檔裡接受、支付兩段接著放的，拆成兩份（第二段的網址加上「#方向」，LK-110）。
    fix：清冊網址的站別讀法讀完檔之後的修正（parsed, 檔案內容, d）→ parsed（LK-124）。"""
    try:
        resp = _get_file(client, d.url)
    except Exception as exc:  # 含超過上限（ResponseTooLarge）
        log.info("orgsite: list download failed %s (%s)", d.url, exc)
        return []
    if resp is None:
        return []
    body = resp.content
    if len(body) > MAX_PDF_BYTES:  # 測試用的假 client 不會中止，這裡再擋一次
        return []
    parsed = annual_donors.parse(d.url, body, resp.headers.get("content-type", ""))
    if parsed is None:
        return []
    if fix is not None:
        parsed = fix(parsed, body, d)
    if parsed.format == "html" and not parsed.rows:
        return []  # 網頁上沒有清冊表格：多半是放清冊檔連結的頁（檔案另外收，LK-166），不記成一份 0 列的清冊
    # 以檔案裡的標題為準（連結文字可能寫錯方向，見 annual_donors.Parsed.heading_direction）
    groups = annual_donors.by_direction(parsed, d.doc_kind[len(LIST_PREFIX):])
    items = []
    groups = [(direction, rows) for direction, rows in groups if direction != annual_donors.UNKNOWN]
    if not groups:
        log.info("orgsite: list direction unknown, skip %s", d.url)  # 檔案標題與表頭也看不出：不收（LK-111、LK-166）
    for n, (direction, rows) in enumerate(groups):
        url = d.url if n == 0 else f"{d.url}#{direction}"
        items.append(Item(
            "annual_list", "",
            {"year": d.year, "direction": direction, "title": d.title, "url": url, "found_on": d.found_on,
             "format": parsed.format, "scanned": parsed.scanned, **annual_donors.summarize(direction, rows)},
            source_url=url, external_id=url_id(url),
        ))
    return items


def download_pdf(client: PoliteClient, url: str) -> bytes | None:
    """下載報告 PDF；下載失敗、太大、不是 PDF 回 None。"""
    try:
        resp = _get_file(client, url)
    except Exception as exc:  # 含超過上限（ResponseTooLarge）
        log.info("orgsite: download failed %s (%s)", url, exc)
        return None
    if resp is None:
        return None
    body = resp.content
    if not body.startswith(b"%PDF") or len(body) > MAX_PDF_BYTES:
        return None  # 雲端的病毒掃描確認頁、太大的檔、其實不是 PDF
    return body


KIND_PRIORITY = {"financial": 0, "annual": 1, "work": 2}
# 財報拆成好幾個檔放（LK-214，例：司改會一年放收支、資產負債、淨值變動、現金流量四個檔）：
# 只有資產負債表／淨值變動表／現金流量表／財產目錄／附註的那份讀不到收入和支出，同一年有別份就不挑它
PARTIAL_STATEMENT_RE = re.compile(r"資產負債|淨值變動|現金流量|財產目錄|附註")
WHOLE_STATEMENT_RE = re.compile(r"收支|損益|餘絀|收入|財務報[表告]|財報|決算報告|查核|財簽")


def _partial_statement(title: str) -> bool:
    return bool(PARTIAL_STATEMENT_RE.search(title)) and not WHOLE_STATEMENT_RE.search(title)


# 這個組織的這份檔讀出過哪幾年的數字（LK-323）；空集合＝對這個組織不採用（被管理員退回、或不是它整年的財報）
ReadYears = Mapping[str, Set[int]]


def pick_for_extraction(docs: Iterable[DocLink], read_years: ReadYears | None = None) -> list[DocLink]:
    """每年挑一份來讀數字：財務報告優先，其次年報，都沒有才挑工作／成果報告。規則檔不准打開的不挑（LK-329）。
    這次讀不到規則檔的（later）照挑，挑中的由呼叫的人跳過、下次再讀：改讀同一年的別份會把數字換掉（LK-338）。
    同種類有好幾份時，只有資產負債表這類（讀不到收支）的排最後，其餘照找到的順序（LK-214）。

    read_years：{檔案網址: 讀出過的年度}（LK-323），網址要先經過 canonical_url。其他條件一樣時，已經讀出這一年數字的優先——
    挑中了、因為讀過就不再讀，所以同一年不會又讀同級的別份、把對的數字蓋掉；較正式的還是會勝出。
    讀出來是別的年度的、對這個組織不採用的（空集合），對這一年沒有用，先拿掉，不擋住這一年真正的財報。"""
    best: dict[int, DocLink] = {}

    def years_read(d: DocLink) -> Set[int] | None:
        return read_years.get(canonical_url(d.read_url)) if read_years else None

    def rank(d: DocLink) -> tuple[int, bool, bool]:
        return KIND_PRIORITY[d.doc_kind], _partial_statement(d.title), years_read(d) is None

    for d in docs:
        if d.doc_kind not in KIND_PRIORITY:  # 捐贈名單清冊另外讀
            continue
        if not d.is_file or d.off_limits:  # 網頁形式的年報（LK-89）不下載、不讀數字
            continue
        years = years_read(d)
        if years is not None and d.year not in years:
            continue
        cur = best.get(d.year)
        if cur is None or rank(d) < rank(cur):
            best[d.year] = d
    return [best[y] for y in sorted(best, reverse=True)]


Extractor = Callable[[bytes, int, str, str], "dict | None"]  # (PDF, 網站標示的年度, 標題, 組織名稱)

# 共用官網的報告是誰的（LK-283，fetch 的 judge 回傳）
DOC_OWN, DOC_OTHER, DOC_UNCLEAR = "own", "other", "unclear"
# on_read 的結果：規則檔不准程式打開、那一年也沒有別份可以讀，請管理員自己看（LK-329）；其他結果見 financials
ROBOTS = "robots"


def new_read_stats() -> dict:
    """這次讀報告數字的統計（LK-218），寫進執行紀錄：讀了幾份、讀出數字、沒讀出數字、不是整個組織整年的（LK-323）、
    讀取失敗、下載失敗、這次讀不到規則檔所以先不打開（LK-338）。"""
    return {"read": 0, "found": 0, "empty": 0, "partial": 0, "error": 0, "download_failed": 0, "later": 0}


def _read_doc(client: PoliteClient, ubn: str, d: DocLink, extractor: Extractor, since_roc: int | None,
              on_read: Callable[..., None] | None, stats: dict | None, org: str = "") -> Item | None:
    """下載一份報告、讀數字（LK-218）。讀過卻沒讀出數字（或讀出的年度在近 5 年以前）→ 回報 on_read(統編, 網址, "empty")；
    不是整個組織整年的財報 → on_read(統編, 網址, "partial", 原因)（LK-323）；兩種之後都不再讀。
    下載失敗、讀取出錯、名額用完 → 什麼都不記，下次再試。org：組織名稱，讓模型判斷這份報告是不是它的。"""
    url = d.read_url
    pdf = download_pdf(client, url)
    if pdf is None:
        if stats is not None:
            stats["download_failed"] += 1
        return None
    data = extractor(pdf, d.year, d.title, org)
    result = financials.outcome(extractor, data)
    if result == financials.QUOTA:
        return None
    if stats is not None:
        stats["read"] += 1
    if result == financials.ERROR:
        if stats is not None:
            stats["error"] += 1
        return None
    if result == financials.PARTIAL:
        if stats is not None:
            stats["partial"] += 1
        if on_read is not None:
            on_read(ubn, url, financials.PARTIAL, financials.reason(extractor))
        return None
    year = (data or {}).pop("year", None) or d.year
    if not data or (since_roc is not None and year < since_roc):
        if stats is not None:
            stats["empty"] += 1
        if on_read is not None:
            on_read(ubn, url, financials.EMPTY)
        return None
    if stats is not None:
        stats["found"] += 1
    return Item(
        "financial", ubn,
        {"year": year, **data, "document_url": url, "document_title": d.title},
        source_url=url, external_id=str(year),
    )


def fetch(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
          targets: Iterable[tuple[str, str]] = (), extractor: Extractor | None = None,
          seen_docs: frozenset[str] | set[str] = frozenset(), skipped_docs: list[int] | None = None,
          site_status: Callable[[str, str], None] | None = None,
          backlog: Iterable[tuple[str, DocLink]] = (), on_read: Callable[..., None] | None = None,
          read_stats: dict | None = None, empty_docs: frozenset[str] | set[str] = frozenset(),
          judge: Callable[[str, DocLink], tuple[str, str]] | None = None,
          org_name: Callable[[str], str] | None = None, read_years: Mapping[str, ReadYears] | None = None,
          settled: Set[tuple[str, int]] = frozenset(), blank: Set[tuple[str, int]] = frozenset()) -> Iterator[Item]:
    """targets：（統編, 官網）依序爬；limit 算的是組織數。seen_docs：已經讀過數字（或讀過沒讀出數字）的檔案網址，不再讀。

    backlog：（統編, 報告）之前爬到、還沒讀過數字的報告，已排好先後（LK-218：沒有任何財務數字的組織先）；
    同一家同一年有好幾份的要排在一起，這裡看過規則檔再挑一份（LK-329）。
    有 extractor 時一開始先讀，名額用完或連續下載失敗太多就停，剩下的名額才給這次爬到的新報告。
    on_read：讀過卻沒讀出數字時呼叫 (統編, 網址, "empty")，不是整個組織整年的財報時呼叫 (統編, 網址, "partial", 原因)
    （LK-323）；伺服器記下來之後不再讀（LK-218）。規則檔不准打開、要請管理員自己看的呼叫 (統編, 網址, "robots")；
    規則檔每次都重看，網站改成准就會讀（LK-329）。這次讀不到規則檔的不打開、也不請管理員看，下次再讀（LK-338）。
    read_stats：new_read_stats() 的統計，寫進執行紀錄。
    empty_docs：讀過卻沒讀出數字的檔案網址（也在 seen_docs 裡）：挑每年要讀哪一份時先拿掉，同一年有別份就讀別份。
    skipped_docs：沒有 extractor（沒設讀取報告的金鑰）時，把「本來要讀數字、這次跳過」的報告份數加在 [0]（LK-53），
    給執行紀錄寫「跳過 N 份」。
    site_status：每家爬完呼叫一次 (統編, 讀不到的原因)，原因是 BLOCKED／UNREACHABLE，讀得到是空字串（LK-146）。
    judge：官網和別的組織共用時（LK-283），(統編, 報告) → (DOC_OWN|DOC_OTHER|DOC_UNCLEAR, 說明)：
    DOC_OWN 照舊；DOC_OTHER（兄弟組織的）不收；DOC_UNCLEAR（看不出是誰的）報告照收、資料帶 shared_site＝說明
    （伺服器留給管理員審核；說明空白就不帶），不讀數字也不讀清冊。
    org_name：統編 → 組織名稱（可附別名），讀報告時告訴模型這是哪個組織（LK-323）。
    read_years：{統編: {檔案網址: 讀出過的年度}}，見 pick_for_extraction；網址要先經過 canonical_url。
    settled：（統編, 年度）已有政府決算或管理員鎖定的數字：讀了也不會採用，不讀（LK-323）。
    blank：（統編, 年度）管理員鎖定了、但沒有數字：一樣不讀，規則檔不准的照樣請管理員看（LK-329）。"""
    seen_docs = {canonical_url(u) for u in seen_docs}  # 舊紀錄的雲端網址寫法不同（LK-206）
    empty_docs = {canonical_url(u) for u in empty_docs}
    read_years = {ubn: dict(files) for ubn, files in (read_years or {}).items()}
    robots = _RobotsByHost(client)  # 整晚共用
    waiting: set[str] = set()  # 這次讀不到規則檔、先不打開的報告（積壓的和這次爬到的可能是同一份）

    def wait(d: DocLink) -> None:
        waiting.add(canonical_url(d.read_url))
        if read_stats is not None:
            read_stats["later"] = len(waiting)

    def ask_person(ubn: str, docs: Iterable[DocLink], picked: Iterable[DocLink]) -> None:
        """規則檔不准打開的報告：那一年沒有別份可以讀、也沒讀出過數字的，請管理員自己看（LK-329）。"""
        if on_read is None:
            return
        known = read_years.get(ubn, {})  # 以前讀過的檔（那時誤判成准的也算）
        shut = [d for d in docs if d.off_limits and d.doc_kind in KIND_PRIORITY]
        done = {d.year for d in picked}.union(*(known.get(canonical_url(d.read_url), ()) for d in shut))
        for d in shut:
            if d.year not in done and canonical_url(d.read_url) not in known:
                on_read(ubn, d.read_url, ROBOTS)

    def read_doc(ubn: str, d: DocLink) -> Item | None:
        item = _read_doc(client, ubn, d, extractor, since_roc, on_read, read_stats, org_name(ubn) if org_name is not None else "")
        if item is not None:  # 這次讀出來的也算讀過：剛讀完積壓的報告，接著爬到同一家時不再讀同一年的別份（LK-323）
            read_years.setdefault(ubn, {})[canonical_url(d.read_url)] = {item.data["year"]}
        return item

    if extractor is not None:
        downloads_failed = 0
        for (ubn, _), rows in groupby(backlog, key=lambda row: (row[0], row[1].year)):
            if financials.exhausted(extractor) or downloads_failed + robots.unread_hosts >= MAX_BACKLOG_DOWNLOAD_FAILS:
                break
            docs = [robots.mark(d) for _, d in rows]
            picked = pick_for_extraction(docs, read_years.get(ubn))
            ask_person(ubn, docs, picked)
            for d in picked:
                if d.read_url in seen_docs or (ubn, d.year) in blank:
                    continue
                if d.later:
                    wait(d)
                    continue
                seen_docs.add(d.read_url)  # 同一份檔不在這次爬到時又讀一次
                before = (read_stats or {}).get("download_failed", 0)
                item = read_doc(ubn, d)
                if read_stats is not None and read_stats["download_failed"] > before:
                    downloads_failed += 1
                if item is not None:
                    yield item
    done = 0
    for ubn, website in targets:
        if limit is not None and done >= limit:
            return
        if not is_crawlable_site(website):
            continue
        done += 1
        status: dict = {}
        try:
            docs = discover(client, website, since_roc, status=status, robots=robots)
        except Exception as exc:  # 某個網站整個掛掉不影響其他組織
            log.warning("orgsite: %s %s failed: %s", ubn, website, exc)
            continue
        if site_status is not None and "unreadable" in status:
            site_status(ubn, status["unreadable"])
        if judge is not None:  # 共用官網（LK-283）：兄弟組織的不收；看不出來的照收、留給管理員，不讀數字
            verdicts = {id(d): judge(ubn, d) for d in docs}
            unclear = {id(d): note for d in docs for v, note in [verdicts[id(d)]] if v == DOC_UNCLEAR}
            docs = [d for d in docs if verdicts[id(d)][0] != DOC_OTHER]
        else:
            unclear = {}
        for d in docs:
            if id(d) in unclear:
                if not d.is_donor_list:
                    item = d.item(ubn)
                    if unclear[id(d)]:  # 說明留空＝這家身上已經有，不再送審
                        item.data["shared_site"] = unclear[id(d)]
                    yield item
                continue
            if not d.is_donor_list:
                yield d.item(ubn)
                continue
            if d.off_limits or d.later:  # 清冊不打開就沒有內容，不收（LK-329）
                continue
            for item in download_list(client, d):
                item.ubn = ubn
                yield item
        # 讀過沒讀出數字的檔先拿掉再挑，同一年還有別份就讀別份；挑到已經讀出數字的就跳過（同一年不重複花錢）
        readable = [d for d in docs if d.read_url not in empty_docs and id(d) not in unclear and (ubn, d.year) not in settled]
        picked = pick_for_extraction(readable, read_years.get(ubn))
        ask_person(ubn, readable, picked)
        picked = [d for d in picked if (ubn, d.year) not in blank]
        if extractor is None:
            if skipped_docs is not None:
                skipped_docs[0] += sum(1 for d in picked if d.read_url not in seen_docs)
            continue
        for d in picked:
            if d.read_url in seen_docs:
                continue
            if d.later:
                wait(d)
                continue
            if financials.exhausted(extractor):
                break  # 名額用完：不再下載（沒讀的下次從積壓的報告讀）
            seen_docs.add(d.read_url)
            item = read_doc(ubn, d)
            if item is not None:
                yield item
