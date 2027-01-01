"""伺服器決定一個判讀結果能不能不經管理員、直接設成別名（LK-316）。

搜尋紀錄任何人都能送（POST /api/sq 免登入），網頁也任何人都能架，所以不看 Claude 自稱多有把握：
出處要在這個組織登記的官網上，伺服器自己重抓那一頁，確認這個字與組織全名（或統編）真的都在。
任何一項沒過就列「等你看」。
"""

from __future__ import annotations

import logging
import re
from urllib.parse import parse_qsl, unquote, urlparse

from npofile_crawler import orgsite

from community.triage.fetch import page_text
from crawling import site_watch
from orgs import name_search, search_suggest
from orgs.aliases import GENERIC
from orgs.models import OrgAlias, Organization
from orgs.name_key import name_key

from .claude import Answer

log = logging.getLogger(__name__)

OWN_RELATIONS = ("name", "abbreviation", "own_brand")
MIN_KEY = 3  # 2 個字的太容易撞到別的意思，一律等管理員看
MAX_PAGE_BYTES = 5 * 1024 * 1024
_HOME = re.compile(r"((index|default|home|main)(\.\w+)?)?")
_SEARCH_PATH = re.compile(r"(^|/)(search|tags?|label)([/.]|$)", re.I)
_DOC_NO = re.compile(r"字第?\d+號?|第\d+號")


def is_number(term: str) -> bool:
    """純數字（統編、電話）或公文文號。"""
    return bool(name_search.digits_of(term) or _DOC_NO.search(name_key(term)))


def term_ok(term: str) -> bool:
    """字本身適不適合當別名：3～50 字、不是純數字（統編、電話）或文號、不是「基金會」「臺北市」這種通稱。"""
    key = name_key(term)
    return (MIN_KEY <= len(key) and len(term) <= OrgAlias._meta.get_field("name").max_length
            and not is_number(term)
            and term not in GENERIC and bool(search_suggest.core_of(term)))


def _section(url: str) -> str:
    """官網登記的網址是哪一段路徑：根目錄、/index.html 這類首頁回空字串。"""
    first = unquote(urlparse(url).path).lower().strip("/").split("/")[0]
    return "" if _HOME.fullmatch(first) else first


def on_own_site(url: str, org: Organization) -> bool:
    """網址在組織登記的官網上：同一個主機或它的子網域；臉書這類共用平台不算。

    登記的網址帶路徑時（blog.yam.com/某帳號、新聞網站的某一篇）可能是很多人共用的平台，只認同一段路徑底下的頁。"""
    site = org.website or ""
    if site_watch.is_held(org):  # 官網疑似換人（LK-317）：上面寫什麼都不能當出處
        return False
    if not orgsite.is_crawlable_site(site) or not orgsite.is_crawlable_site(url):
        return False
    if orgsite._host(site) == orgsite.GOOGLE_SITES_HOST:
        return orgsite.same_site(url, site)
    if section := _section(site):
        return orgsite.same_site(url, site) and _section(url) == section
    return orgsite.same_site(url, site) or orgsite._host(url).endswith("." + orgsite._host(site))


def echoes(url: str, term: str) -> bool:
    """站內搜尋結果頁會把任何搜尋字原樣印出來，不能當出處：網址參數裡有這個字，或路徑是搜尋頁。"""
    u = urlparse(url)
    values = [name_key(v) for _, v in parse_qsl(u.query)] + [name_key(unquote(u.fragment))]
    return any(name_key(term) in v for v in values) or bool(_SEARCH_PATH.search(unquote(u.path)))


def site_shared(org: Organization) -> bool:
    """別的組織也登記同一個主機當官網：分不出那一頁是誰的（LK-283）。"""
    host = orgsite._host(org.website or "")
    if not host:
        return False
    others = Organization.objects.filter(website__icontains=host).exclude(pk=org.pk).values_list("website", flat=True)
    return any(orgsite.same_site(w, org.website) for w in others)


def page_has(client, url: str, term: str, quote: str, org: Organization) -> tuple[bool, bool, bool]:
    """重抓出處，回（最後停在官網上而且有這個字, 引用的原文在頁面上且含這個字, 有組織全名或統編）。打不開、不是網頁都算沒有。"""
    try:
        resp = client.get(url, max_bytes=MAX_PAGE_BYTES)
        final = str(resp.url)
        if "html" not in resp.headers.get("content-type", "") or not on_own_site(final, org) or echoes(final, term):
            return False, False, False
        title, text = page_text(resp.text)
    except Exception as exc:
        log.info("search_terms: evidence %s unreadable (%s)", url, exc)
        return False, False, False
    lines = [title, *text.splitlines()]
    key, quoted, whole = name_key(term), name_key(quote), name_key("".join(lines))
    return (any(key in name_key(line) for line in lines), key in quoted and quoted in whole,
            name_key(org.name) in whole or org.ubn in whole)


def collides(term: str, org: Organization) -> bool:
    """別的組織的名稱或別名已經含這個字。"""
    return name_search.search(Organization.objects.exclude(pk=org.pk), term, synonyms=True).exists()


def _valid_url(url: str) -> bool:
    """網址解得開。Claude 給的壞網址（http://[x）會讓 urlparse 丟例外，不能因此中斷整輪。"""
    try:
        return bool(urlparse(url).hostname)
    except ValueError:
        return False


def check(term: str, a: Answer, org: Organization | None, client) -> list[dict]:
    """逐項檢查；全部 ok 才可以直接生效。前面沒過就不去抓網頁。
    出處網頁的規則檔不准、或這次讀不到規則檔，就不打開（LK-338）：停在那一項，不列後面三項——沒看過那一頁，不能說上面沒有。"""
    url_ok = _valid_url(a.evidence_url)
    out = [
        ("組織在名冊裡，而且這次查過", org is not None and org.ubn in a.seen_ubns),
        ("是組織的本名、簡稱或自有品牌", a.relation in OWN_RELATIONS),
        ("沒有其他可能", not a.ambiguous),
        ("字適合當別名（3～50 字、不是數字或通稱）", term_ok(term)),
        ("沒跟其他組織的名稱或別名相撞", org is not None and not collides(term, org)),
        ("出處在組織登記的官網", org is not None and url_ok and on_own_site(a.evidence_url, org) and not site_shared(org)),
        ("出處不是搜尋結果頁", url_ok and not echoes(a.evidence_url, term)),
    ]
    ready = all(ok for _, ok in out)
    may_open = ready and orgsite._RobotsByHost(client).allowed(a.evidence_url)
    out.append(("出處網頁的規則檔准程式打開", may_open))
    found = (False, False, False)
    if may_open:
        found = page_has(client, a.evidence_url, term, a.quote, org)
    if may_open or not ready:
        out += zip(("出處頁面上有這個字", "引用的原文在頁面上", "出處頁面上有組織全名或統編"), found)
    return [{"label": label, "ok": bool(ok)} for label, ok in out]
