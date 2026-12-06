"""從公開名冊補組織官網（LK-121）。

很多組織在財政部名冊裡沒有官網，但其他政府開放資料或 Wikidata 有。這裡把幾份「有網址欄」的名冊讀進來，
對到組織（有統編用統編，沒有就名稱完全相同而且唯一），然後**每一個都連上去驗證**：
首頁打得開、而且首頁（標題或內文）寫著這個組織的名稱，才當成它的官網。名冊常有填錯的
（青年署名錄裡「青年和平團」的網址是食物銀行），沒寫名稱的寧可不收。

來源（都是政府資料開放授權條款第 1 版，Wikidata 是 CC0）：
- 經濟部 社會創新組織登錄（data.gov.tw 168969）：有統編；官方網站欄，沒有的話用組織自己網域的 email 推網址。
  下載網址（sme.gov.tw）在 Cloudflare 驗證後面，程式常下載不到——不繞過，改用 data/sic_168969.csv 快照
  （2026-12-01 取得；只留組織名稱、類型、統編、官網、email 網域，公司行號與負責人、電話、email 帳號都不存）
- 環境部 環境保護財團法人名單（9147，網址寫在地址欄）、教育部青年發展署 青年發展事務財團法人名錄（9794）、
  運動部 全國性財團法人體育基金會（41892）、花蓮縣 社會福利慈善事業基金會（159536）、
  臺中市 經管財團法人名冊（159789，有統編）、文化部 國內佛學團體網址（10110）
- Wikidata：國家是臺灣、有官方網站（P856）的項目，用中文名稱對；有填統一編號（P7729）的用統編

LK-219 加的（專補沒官網的財團法人；盤點見票的開發備註）：
- 教育部「教育基金會資訊網」：基金會上傳年度清冊時選「公開在官網」會自己填官網網址。每家只查最近一年的一份明細
  （平台每個請求要隔 3 秒，連續 429 就停，同 LK-110）；沒填的不猜
- 教育部 主管教育財團法人基本資料（117679）：沒有網址欄，用聯絡人信箱的網域（只留網域，不存信箱）
- 國科會 主管財團法人資訊（7612；主機的 TLS 太舊，程式常連不上，用 data/nstc_7612.csv 快照，2026-12-06 取得，
  只留名稱與網址）、國家通訊傳播委員會 監督之財團法人（99061，有統編）、
  臺中市 全國性身心障礙福利基金會（84089）、臺北市 兒少安置機構（129113）、僑委會 海外信用保證基金（108772）
- 信箱推網址時，.gov.tw／.edu.tw 的信箱是上層機關或學校的，不推（基金會掛在學校底下的官網要名冊明寫才收）

Item 種類：website {website, list_name, list_url, evidence}
"""

from __future__ import annotations

import csv
import io
import logging
import re
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from . import moe_foundations
from .grants import OrgMatcher, _key
from .http import PoliteClient
from .items import Item
from .orgsite import _Robots, is_crawlable_site
from .website import clean, email_domain

log = logging.getLogger(__name__)

SOURCE_NAME = "公開名冊上的組織官網"
VERIFY_TIMEOUT = 15.0
PAGE_TEXT_MAX = 60_000
# 教育部平台往回看幾個年度（平台年度＝清冊年度＋1；最近一年多半還沒上傳完）
MOE_YEARS = 3


@dataclass(frozen=True)
class OpenList:
    key: str
    name: str
    page: str  # 資料集頁（給人看出處）
    url: str  # 下載網址
    name_col: str
    web_col: str = ""
    ubn_col: str = ""
    email_col: str = ""
    web_in_col: str = ""  # 網址寫在別的欄位裡（「網址：…」）
    domain_col: str = ""  # 快照裡已經只留 email 網域
    snapshot: str = ""  # 下載不到時用 data/ 下的這份快照


LISTS = (
    OpenList("sic", "經濟部 社會創新組織登錄", "https://data.gov.tw/dataset/168969",
             "https://www.sme.gov.tw/files/4536/854768B7-540B-479B-AF38-3AA96EB82AA3",
             name_col="組織名稱", web_col="官方網站", ubn_col="統一編號", email_col="電子信箱Email",
             domain_col="電子信箱網域", snapshot="sic_168969.csv"),
    OpenList("yda", "教育部青年發展署 青年發展事務財團法人基金會名錄", "https://data.gov.tw/dataset/9794",
             "https://www.yda.gov.tw/fileRename/fileRename.aspx?uid=30313&fid=14901&kid=2&site_id=1",
             name_col="基金會名稱", web_col="基金會網址"),
    OpenList("sports", "運動部 全國性財團法人體育基金會資訊", "https://data.gov.tw/dataset/41892",
             "https://ws.sports.gov.tw/FS01/FilePath/1/relfile/164/10298/863a1e5b-cd4c-428d-8a51-cbe89fb4307e.csv",
             name_col="名稱", web_col="網站"),
    OpenList("hualien", "花蓮縣 社會福利慈善事業基金會", "https://data.gov.tw/dataset/159536",
             "https://ws.hl.gov.tw/001/Upload/518/relfile/23071/104507/966f2f6c-6bd6-414e-b403-a50aad1768b8.csv",
             name_col="辦理單位", web_col="相關網址", email_col="電子郵件"),
    OpenList("taichung", "臺中市 經管財團法人名冊", "https://data.gov.tw/dataset/159789",
             "https://newdatacenter.taichung.gov.tw/api/v1/no-auth/resource.download?rid=a38553af-6bb3-441f-a210-1969c8b98d78",
             name_col="基金會名稱", web_col="官方網站", ubn_col="基金會統一編號"),
    OpenList("buddhist", "文化部 國內佛學團體網址連結一覽表", "https://data.gov.tw/dataset/10110",
             "https://themefile.culture.tw/file/2018-08-17/8f61b443-d09b-4f78-894c-9e4fb0f0f6e3/"
             "%E5%9C%8B%E5%85%A7%E4%BD%9B%E5%AD%B8%E5%9C%98%E9%AB%94%E7%B6%B2%E5%9D%80%E9%80%A3%E7%B5%90%E4%B8%80%E8%A6%BD%E8%A1%A8.csv",
             name_col="佛學團體名稱", web_col="網址"),
    # ── LK-219 ──
    OpenList("moe_edu", "教育部 主管教育財團法人基本資料", "https://data.gov.tw/dataset/117679",
             "https://ws.moe.edu.tw/Download.ashx?u=LzAwMS9VcGxvYWQvNi9yZWxmaWxlLzc4NTYvOTQ5NDYvNjIxYTk4ZjYtYzFlMC00MjQ4LTg1ZTAtODFkZmU2N2Y1NTVhLmNzdg%3D%3D"
             "&n=5YWo5ZyL5oCn5pWZ6IKy5rOV5Lq65Z%2B65pys6LOH5paZLmNzdg%3D%3D&icon=..csv",
             name_col="基金會名稱", email_col="聯絡人電子郵件"),
    OpenList("nstc", "國家科學及技術委員會 主管財團法人資訊", "https://data.gov.tw/dataset/7612",
             "https://mas.nstc.gov.tw/OPENDATA/GetFile?format=csv&serialno=47&fileodr=0",
             name_col="標題", web_col="連結網址", snapshot="nstc_7612.csv"),
    OpenList("ncc", "國家通訊傳播委員會 監督之財團法人基本資料", "https://data.gov.tw/dataset/99061",
             "https://api.ncc.gov.tw/uploaddowndoc?file=datagov/1407628355192229888.csv&filedisplay=foundation.csv&flag=doc",
             name_col="財團法人名稱", web_col="官方網址", ubn_col="財團法人統一編號"),
    OpenList("taichung_disability", "臺中市 全國性身心障礙福利基金會", "https://data.gov.tw/dataset/84089",
             "https://newdatacenter.taichung.gov.tw/api/v1/no-auth/resource.download?rid=69db8238-7aa7-472c-a15f-28b6813eb108",
             name_col="基金會名稱", web_col="相關網址"),
    OpenList("taipei_child", "臺北市 兒少安置機構收容暨空位狀態", "https://data.gov.tw/dataset/129113",
             "https://data.taipei/api/dataset/a5658ecc-ed0b-41b3-8b2a-301c6d6c298b/resource/b3231553-b8b3-4e51-90fd-2cd1a4d8a656/download",
             name_col="機構名稱", web_col="網址"),
    OpenList("ocac_guarantee", "僑務委員會 財團法人海外信用保證基金資料集", "https://data.gov.tw/dataset/108772",
             "https://oas.ocac.gov.tw/OCAC_openDATA/API/CSV_EXPORT?TableID=A0108772",
             name_col="基金會名稱", web_col="網址"),
)
# 教育部教育基金會資訊網上基金會自己填的官網（LK-219）
MOE_LIST_NAME = "教育部教育基金會資訊網（基金會填的官網）"
MOENV = OpenList("moenv", "環境部 核准成立之環境保護財團法人名單", "https://data.gov.tw/dataset/9147",
                 "https://data.moenv.gov.tw/api/v2/epao_p_01?limit=1000&format=CSV&api_key={key}",
                 name_col="fundname", web_in_col="fundaddress")

WIKIDATA_ENDPOINT = "https://query.wikidata.org/sparql"
# Wikidata 規定自動程式的 User-Agent 要附聯絡方式，不然回 403：附本站網址
WIKIDATA_UA = "NPOFile-crawler/0.1 (public-data transparency project; +https://npofile.leekuen.com)"
WIKIDATA_PAGE = "https://www.wikidata.org/"
# 國家是臺灣（Q865）、有官方網站的項目；中文標籤（繁中優先）、統一編號（P7729，少數有填）
WIKIDATA_QUERY = """
SELECT ?item ?label ?site ?gui WHERE {
  ?item wdt:P17 wd:Q865; wdt:P856 ?site.
  ?item rdfs:label ?label. FILTER(LANG(?label) IN ("zh-tw", "zh-hant", "zh"))
  FILTER(REGEX(?label, "基金會|協會|學會|聯盟|促進會|公會|總會|聯合會|法人|慈善|教會|研究院"))
  OPTIONAL { ?item wdt:P7729 ?gui. }
}
"""


@dataclass(frozen=True)
class Candidate:
    ubn: str
    website: str
    list_name: str
    list_url: str
    how: str  # "官網欄" | "email 網域" | "Wikidata"


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp950", "big5hkscs"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def rows(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    return [{(k or "").strip().lstrip("﻿"): (v or "").strip() for k, v in r.items()} for r in reader]


def web_from_text(text: str) -> str:
    m = re.search(r"網址[:：]\s*(\S+)", text or "")
    return clean(m.group(1)) if m else ""


# 政府機關、學校的信箱：基金會的聯絡人用上層機關或學校的信箱，網域不是基金會的（LK-219）
# HiNet 的 msNN.hinet.net 是個人信箱主機，也不是組織網域
PARENT_MAIL_RE = re.compile(r"(?:^|\.)(?:gov\.tw|edu\.tw|hinet\.net)$")


def row_domain(spec: OpenList, r: dict[str, str]) -> str:
    """組織自己網域的 email 推出的網域（免費信箱、政府機關與學校的信箱不算）；快照裡已經只留網域。"""
    domain = ""
    if spec.email_col:
        domain = email_domain(r.get(spec.email_col, ""))
    if not domain and spec.domain_col and r.get(spec.domain_col):
        domain = email_domain("x@" + r[spec.domain_col])
    return "" if PARENT_MAIL_RE.search(domain) else domain


def list_candidates(spec: OpenList, records: Iterable[dict[str, str]], matcher: OrgMatcher,
                    known: set[str]) -> Iterator[Candidate]:
    for r in records:
        name = r.get(spec.name_col, "")
        ubn = re.sub(r"\D", "", r.get(spec.ubn_col, "")) if spec.ubn_col else ""
        if not (len(ubn) == 8 and ubn in known):
            hit = matcher.match(name) if name else None
            if hit is None or hit[1]:  # 附設單位（「X附設Y」）的網址不一定是 X 的，不收
                continue
            ubn = hit[0]
        site = clean(r.get(spec.web_col, "")) if spec.web_col else ""
        if not site and spec.web_in_col:
            site = web_from_text(r.get(spec.web_in_col, ""))
        if site and is_crawlable_site(site):
            yield Candidate(ubn, site, spec.name, spec.page, "官網欄")
        elif domain := row_domain(spec, r):
            yield Candidate(ubn, f"https://{domain}/", spec.name, spec.page, "email 網域")


def wikidata_candidates(bindings: Iterable[dict], matcher: OrgMatcher, known: set[str]) -> Iterator[Candidate]:
    for b in bindings:
        label = b.get("label", {}).get("value", "")
        site = clean(b.get("site", {}).get("value", ""))
        gui = re.sub(r"\D", "", b.get("gui", {}).get("value", ""))
        item = b.get("item", {}).get("value", WIKIDATA_PAGE)
        if not site or not is_crawlable_site(site):
            continue
        ubn = gui if len(gui) == 8 and gui in known else ""
        if not ubn:
            hit = matcher.match(label)
            if hit is None or hit[1]:
                continue
            ubn = hit[0]
        yield Candidate(ubn, site, "Wikidata", item, "Wikidata")


def moe_candidates(client: PoliteClient, matcher: OrgMatcher, need: set[str],
                   sleep: Callable[[float], None] = time.sleep) -> Iterator[Candidate]:
    """教育部教育基金會資訊網：基金會上傳年度清冊時填的官網（LK-219）。

    只替還沒有官網的組織查；每家只看最近一個有「公開／部份公開」清冊的年度、一份明細（接受補助那份優先）。
    請求順序與間隔照 LK-110（先開頁面拿工作階段、XHR 標頭、每個請求隔 3 秒）；連續 429 就停，已拿到的照用。"""
    try:
        client.get(moe_foundations.PAGE)
        years = sorted((int(y) for y in moe_foundations._polite_get(
            client, moe_foundations.YEARS_API, sleep, headers=moe_foundations.XHR).json()), reverse=True)
        latest: dict[str, tuple[int, dict]] = {}  # 統編 → （平台年度, 清冊項目）
        for year in years[:MOE_YEARS]:
            for row in moe_foundations._polite_get(client, f"{moe_foundations.PAGE}/{year}", sleep,
                                                   headers=moe_foundations.XHR).json():
                entries = [row.get(k) for k in moe_foundations.KINDS]
                entry = next((e for e in entries if moe_foundations.wanted(e) and e.get("dataId")), None)
                if entry is None:
                    continue
                hit = matcher.match((row.get("foundationName") or "").strip())
                if hit is None or hit[1] or hit[0] not in need or hit[0] in latest:
                    continue
                latest[hit[0]] = (year, entry)
    except Exception as exc:
        log.warning("websites: moe platform list failed: %s", exc)
        return
    for ubn, (year, entry) in latest.items():
        try:
            detail = moe_foundations._polite_get(client, f"{moe_foundations.PAGE}/{year}/Detail", sleep,
                                                 params={"hash": entry["dataId"]}, headers=moe_foundations.XHR).json()
        except moe_foundations.RateLimited:
            log.warning("websites: moe platform rate limited (429), stop here")
            return
        except Exception as exc:  # 一家查不到不影響其他
            log.info("websites: moe detail %s failed: %s", ubn, exc)
            continue
        site = clean(detail.get("offcialWebsite") or "")  # 平台的欄位名稱就是這樣拼
        if site and is_crawlable_site(site):
            yield Candidate(ubn, site, MOE_LIST_NAME, moe_foundations.PAGE, "官網欄")


# ── 驗證：首頁寫著組織名稱 ─────────────────────────────────────────────

GENERIC_RE = re.compile(r"社會福利慈善事業|社會福利|慈善事業|文教|文化藝術|公益")
PREFIX_RE = re.compile(r"^(?:(?:醫療|學校|宗教|社會福利)?(?:財團|社團)法人|中華民國|臺灣|台灣|中華|社會團體)+")


def _norm(text: str) -> str:
    return re.sub(r"[\s　·．.、()（）「」]", "", (text or "").replace("台", "臺"))


def name_variants(name: str) -> list[str]:
    """首頁上會怎麼寫這個組織：全名、去掉法人類別與「中華民國／臺灣」的名稱、再去掉「社會福利慈善事業」這類通用詞的簡稱。
    太短（4 個字以下）的不用，免得「門諾」這種兩個字到處都對得上。"""
    full = _norm(name)
    legal = re.sub(r"^(?:醫療|學校|宗教|社會福利)?(?:財團|社團)法人", "", full)
    bare = PREFIX_RE.sub("", full)
    short = GENERIC_RE.sub("", bare)
    out = []
    for v in (full, legal, bare, short):
        if len(v) >= 4 and v not in out:
            out.append(v)
    return out


def page_mentions(html: str, name: str) -> str:
    """首頁寫著組織名稱時回傳對到的那個寫法；沒有回空字串。看標題、meta 描述與內文。"""
    soup = BeautifulSoup(html[:2_000_000], "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    parts = [soup.title.get_text() if soup.title else ""]
    for meta in soup.find_all("meta"):
        if (meta.get("property") or meta.get("name") or "").lower() in {"og:title", "og:site_name", "description",
                                                                         "og:description", "application-name"}:
            parts.append(meta.get("content") or "")
    for img in soup.find_all("img", alt=True)[:50]:
        parts.append(img["alt"])
    parts.append(soup.get_text(" ")[:PAGE_TEXT_MAX])
    text = _norm(" ".join(parts))
    for v in name_variants(name):
        if v in text:
            return v
    return ""


def verify(client: PoliteClient, cand: Candidate, name: str) -> tuple[str, str] | None:
    """打開候選網址；回傳（實際首頁網址, 對到的名稱寫法），不是這個組織的官網回 None。"""
    robots = _Robots(client, cand.website)
    if not robots.allowed(cand.website):
        return None
    try:
        resp = client.get(cand.website)
    except Exception as exc:
        log.info("websites: %s %s unreachable: %s", cand.ubn, cand.website, exc)
        return None
    if "html" not in resp.headers.get("content-type", "html"):
        return None
    final = str(resp.url)
    if not is_crawlable_site(final):  # 轉到臉書、Google 網站這類就不是自己的官網
        return None
    found = page_mentions(resp.text, name)
    if not found:
        return None
    # 收「實際打開的首頁」：http→https、加 www 這類轉址照著換；轉到別的路徑就回網域根目錄
    p = urlparse(final)
    home = f"{p.scheme}://{p.netloc}/" if p.path not in ("", "/") and urlparse(cand.website).path in ("", "/") else final
    return home, found


def _verify_own_client(min_interval: float, cand: Candidate, name: str) -> tuple[Candidate, tuple[str, str] | None]:
    with PoliteClient(min_interval=min_interval, timeout=VERIFY_TIMEOUT, retries=1) as client:
        try:
            return cand, verify(client, cand, name)
        except Exception as exc:  # 一個網站出錯不影響其他
            log.info("websites: verify %s failed: %s", cand.website, exc)
            return cand, None


def fetch(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = (),
          website_needed: set[str] | None = None, moenv_api_key: str = "", workers: int = 1,
          sleep: Callable[[float], None] = time.sleep) -> Iterator[Item]:
    """orgs：（統編, 名稱）全部組織；website_needed：還沒有能爬的官網的統編（只替這些組織找）。
    limit 算的是要驗證的候選網址數。"""
    names: dict[str, str] = {}
    pairs = []
    for ubn, name in orgs:
        names[ubn] = name
        pairs.append((ubn, name))
    matcher = OrgMatcher(pairs)
    known = set(names)
    need = website_needed if website_needed is not None else known

    cands: list[Candidate] = []
    specs = list(LISTS) + ([MOENV] if moenv_api_key else [])
    for spec in specs:
        url = spec.url.format(key=moenv_api_key) if spec is MOENV else spec.url
        try:
            data = client.get(url).content
        except Exception as exc:  # 某份名冊下載不到：有快照用快照，沒有就跳過，其他照做
            log.warning("websites: %s download failed: %s", spec.key, exc)
            if not spec.snapshot:
                continue
            data = (Path(__file__).parent / "data" / spec.snapshot).read_bytes()
        got = list(list_candidates(spec, rows(decode(data)), matcher, known))
        log.info("websites: %s → %d candidates", spec.key, len(got))
        cands += got
    got = list(moe_candidates(client, matcher, need, sleep))
    log.info("websites: moe platform → %d candidates", len(got))
    cands += got
    try:
        resp = client.get(WIKIDATA_ENDPOINT, params={"query": WIKIDATA_QUERY, "format": "json"},
                          headers={"Accept": "application/sparql-results+json", "User-Agent": WIKIDATA_UA})
        got = list(wikidata_candidates(resp.json()["results"]["bindings"], matcher, known))
        log.info("websites: wikidata → %d candidates", len(got))
        cands += got
    except Exception as exc:
        log.warning("websites: wikidata failed: %s", exc)

    # 同一個組織、同一個網址只驗證一次；只替還沒有官網的組織找
    seen: set[tuple[str, str]] = set()
    todo = []
    for c in cands:
        host = (urlparse(c.website).hostname or "").removeprefix("www.")
        if c.ubn not in need or (c.ubn, host) in seen:
            continue
        seen.add((c.ubn, host))
        todo.append(c)
    order = {"官網欄": 0, "Wikidata": 1, "email 網域": 2}  # 名冊明寫的網址先驗，email 推的最後
    todo.sort(key=lambda c: order[c.how])
    if limit is not None:
        todo = todo[:limit]

    done_ubns: set[str] = set()

    def emit(cand: Candidate, result: tuple[str, str] | None) -> Item | None:
        if result is None or cand.ubn in done_ubns:
            return None
        done_ubns.add(cand.ubn)
        home, found = result
        return Item("website", cand.ubn, {
            "website": home, "list_name": cand.list_name, "list_url": cand.list_url, "how": cand.how,
            "evidence": f"首頁寫著「{found}」",
        }, external_id=cand.ubn)

    if workers <= 1 or not isinstance(client, PoliteClient):
        for cand in todo:
            if cand.ubn in done_ubns:
                continue
            try:
                result = verify(client, cand, names[cand.ubn])
            except Exception as exc:
                log.info("websites: verify %s failed: %s", cand.website, exc)
                result = None
            if item := emit(cand, result):
                yield item
        return
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="websites") as pool:
        futures = [pool.submit(_verify_own_client, client.min_interval, c, names[c.ubn]) for c in todo]
        for fut in futures:  # 照候選順序收：官網欄 > email 網域 > Wikidata 的先後不變
            cand, result = fut.result()
            if item := emit(cand, result):
                yield item
