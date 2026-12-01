"""教育部「教育基金會資訊網」的年度捐贈名單清冊（LK-110）。

教育部主管的財團法人把《財團法人法》第 25 條的「接受補助、捐贈名單清冊」「支付獎助、捐贈名單清冊」
上傳到這個平台，一次列出七百多家。一般使用者的操作順序（2026-12-01 看頁面前端程式確認）：
1. 開 /PublicData/DonationData（拿到一般瀏覽的工作階段 cookie）
2. 選年度 → 前端用 axios 呼叫 /PublicData/DonationData/{年}（JSON：每家兩種清冊的 dataId 與公開狀態）
3. 按「查看」→ /PublicData/DonationData/{年}/Detail?hash={dataId}（JSON：公開方式、官網、檔名、fileHash）
4. 按「下載檔案」→ /PublicData/DonationData/{年}/File?hash={fileHash}（PDF）；
   舊資料直接給檔案的走 /File/Static?hash={url}
不用登入、沒有驗證碼；robots.txt 只擋 /login、/forgot。直接呼叫 Detail 沒有工作階段與 axios 的標頭會回 400，
所以照上面順序、帶同樣的標頭（X-Requested-With、Referer）。dataId 每次工作階段都不同，不能當編號。

只收公開狀態是「公開」「部份公開」的；「不公開」與沒填的不查明細、不下載。基金會名稱對不到站上組織的不收
（平台沒有統編，名稱比對同政府補助）。讀檔、分類、個人門檻沿用 annual_donors（LK-48）。

還沒收到檔的清冊（「只寫官網、沒上傳檔」的，和新出現的）每週查一次就好（使用者 2026-12-01）：平台沒有不查明細
就知道有沒有檔的辦法，每晚全部重查要約 1.5 小時。做法是依編號分成 7 組、每晚只查當天那一組；已收過的本來就不再下載。
"""

from __future__ import annotations

import logging
import re
import time
import zlib
from collections.abc import Callable, Iterable, Iterator
from datetime import date

import httpx

from . import annual_donors
from .grants import OrgMatcher
from .http import PoliteClient
from .items import Item

log = logging.getLogger(__name__)

SOURCE_NAME = "教育部教育基金會資訊網"
BASE = "https://foundation.moe.edu.tw"
PAGE = BASE + "/PublicData/DonationData"
YEARS_API = BASE + "/api/PublocYearList"
XHR = {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json, text/plain, */*", "Referer": PAGE}
# 平台的兩種清冊 → 方向（檔案裡的標題另外看得出方向時以檔案為準，同 LK-48）
KINDS = {"acceptSubsidy": annual_donors.RECEIVE, "grantsPayment": annual_donors.PAY}
PUBLIC, NOT_PUBLIC, PARTLY_PUBLIC = 1, 2, 3
COLLECT = {PUBLIC, PARTLY_PUBLIC}
MAX_FILE_BYTES = 40 * 1024 * 1024
FILE_YEAR_RE = re.compile(r"(\d{2,3})\s*年")
# 每秒一個請求時，平台查了幾十份就回 429 Too Many Requests（2026-12-01 實測）：每個請求至少隔 3 秒；
# 還是被擋就照 Retry-After（沒給等 60 秒）等過再試，連續擋 RETRIES_429 次就停，下次接著抓
INTERVAL = 3.0
WAIT_429 = 60.0
RETRIES_429 = 2
# 還沒收到檔的清冊幾天查一次（分成這麼多組，每晚查一組）
RECHECK_DAYS = 7


class RateLimited(Exception):
    """平台一直回 429：這次先停。"""


def _polite_get(client: PoliteClient, url: str, sleep: Callable[[float], None] = time.sleep, **kwargs):
    for attempt in range(RETRIES_429 + 1):
        sleep(max(0.0, INTERVAL - getattr(client, "min_interval", 0.0)))  # client 本身已經隔了 min_interval
        try:
            return client.get(url, **kwargs)
        except httpx.HTTPStatusError as exc:
            if exc.response is None or exc.response.status_code != 429:
                raise
            if attempt == RETRIES_429:
                raise RateLimited(url) from exc
            retry = exc.response.headers.get("retry-after", "")
            sleep(float(retry) if retry.isdigit() else WAIT_429)


def list_url(platform_year: int, direction: str) -> str:
    """一份清冊在站上的網址：平台的檔案網址要工作階段才開得了，存平台的清單頁（同一家同年度接受／支付各一個）。"""
    return f"{PAGE}#{platform_year}-{direction}"


def external_id(platform_year: int, direction: str, name: str) -> str:
    return f"{platform_year}-{direction}-{name}"[:200]


def data_year(file_name: str, platform_year: int) -> int:
    """清冊的年度：檔名寫的（「…_113年接受補助、捐贈名單清冊.pdf」）；沒寫就是平台年度的前一年（114 年平台放 113 年的清冊）。"""
    m = FILE_YEAR_RE.search(file_name or "")
    if m and 90 <= int(m.group(1)) <= platform_year:
        return int(m.group(1))
    return platform_year - 1


def due(ext_id: str, weekday: int, recheck_days: int = RECHECK_DAYS) -> bool:
    """還沒收到檔的這份清冊今晚要不要查：依編號固定分到一週的某一天（同一份每週查一次）。"""
    return zlib.crc32(ext_id.encode("utf-8")) % recheck_days == weekday % recheck_days


def wanted(entry: dict | None) -> bool:
    """公開或部份公開才收；不公開、沒填的不查明細、不下載。"""
    return bool(entry) and entry.get("publicCondition") in COLLECT


def _file(client: PoliteClient, platform_year: int, entry: dict, sleep) -> tuple[bytes, str, str] | None:
    """照前台的順序拿檔案：明細 → 下載。回傳（檔案內容, content-type, 檔名）；沒有上傳檔（只寫官網或刊物）回 None。"""
    if "url" in entry:  # 平台直接給檔案的舊資料
        resp = _polite_get(client, f"{PAGE}/{platform_year}/File/Static", sleep, params={"hash": entry["url"]}, headers=XHR)
        return resp.content, resp.headers.get("content-type", ""), entry.get("fileName") or ""
    detail = _polite_get(client, f"{PAGE}/{platform_year}/Detail", sleep, params={"hash": entry["dataId"]}, headers=XHR).json()
    if not detail.get("fileHash"):
        return None
    resp = _polite_get(client, f"{PAGE}/{platform_year}/File", sleep, params={"hash": detail["fileHash"]}, headers=XHR)
    return resp.content, resp.headers.get("content-type", ""), detail.get("fileName") or ""


def to_items(ubn: str, platform_year: int, direction: str, foundation: str, content: bytes, ctype: str,
             file_name: str) -> list[Item]:
    """一份清冊檔 → annual_list（欄位同 orgsite.download_list）。格式讀不了回空的；掃描檔照樣回傳。
    方向以檔案裡的標題為準，看不出來用平台上按的那一種；一份檔裡接受、支付兩段接著放的拆成兩份。"""
    parsed = annual_donors.parse(file_name or "x.pdf", content, ctype)
    if parsed is None:
        return []
    title = re.sub(r"\.\w{2,4}$", "", file_name) or f"{foundation} {platform_year - 1} 年{annual_donors.DIRECTION_LABELS[direction]}清冊"
    items = []
    for final, rows in annual_donors.by_direction(parsed, direction):
        url = list_url(platform_year, direction) + ("" if final == direction else f"-{final}")
        items.append(Item(
            "annual_list", ubn,
            {"year": data_year(file_name, platform_year), "direction": final, "title": title[:200], "url": url,
             "found_on": PAGE, "format": parsed.format, "scanned": parsed.scanned,
             **annual_donors.summarize(final, rows)},
            source_url=url, external_id=external_id(platform_year, direction, foundation),
        ))
    return items


def fetch(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
          orgs: Iterable[tuple[str, str]] = (), have: Iterable[str] = (), listed: list[int] | None = None,
          sleep: Callable[[float], None] = time.sleep, weekday: int | None = None,
          recheck_days: int = RECHECK_DAYS) -> Iterator[Item]:
    """since_roc：只收這個年度起的清冊（平台年度＝清冊年度＋1）。have：已收過的（平台年度-方向-基金會名稱），不再下載。
    還沒收到的只查今天那一組（weekday 預設今天星期幾；recheck_days=1 就全部都查）。
    limit 算的是清冊份數（查過明細的）。listed[0]：平台上列了幾家（給 crawl 判斷網站改版）。
    平台一直回 429 就停（已抓到的照存），沒抓的下次接著抓。"""
    matcher = OrgMatcher(orgs)
    done = set(have)
    weekday = date.today().weekday() if weekday is None else weekday
    client.get(PAGE)  # 一般瀏覽的工作階段
    years = sorted((int(y) for y in _polite_get(client, YEARS_API, sleep, headers=XHR).json()), reverse=True)
    checked = 0
    unmatched: set[str] = set()
    for platform_year in years:
        if since_roc is not None and platform_year - 1 < since_roc:
            continue
        rows = _polite_get(client, f"{PAGE}/{platform_year}", sleep, headers=XHR).json()
        if listed is not None:
            listed[0] = max(listed[0], len(rows))
        for row in rows:
            name = (row.get("foundationName") or "").strip()
            todo = [(k, d) for k, d in KINDS.items()
                    if wanted(row.get(k)) and external_id(platform_year, d, name) not in done
                    and due(external_id(platform_year, d, name), weekday, recheck_days)]
            if not todo:
                continue
            hit = matcher.match(name)
            if hit is None or hit[1]:  # 對不到站上組織（或只對到上層法人的附設單位）不收
                unmatched.add(name)
                continue
            for key, direction in todo:
                if limit is not None and checked >= limit:
                    return
                checked += 1
                try:
                    got = _file(client, platform_year, row[key], sleep)
                except RateLimited:
                    log.warning("moe_foundations: rate limited (429), stop here; next run continues")
                    return
                except Exception as exc:  # 一份壞掉不影響其他
                    log.info("moe_foundations: %s %s %s failed: %s", platform_year, name, key, exc)
                    continue
                if got is None or len(got[0]) > MAX_FILE_BYTES:
                    continue
                yield from to_items(hit[0], platform_year, direction, name, *got)
    if unmatched:
        log.info("moe_foundations: %d foundations not matched to an organization", len(unmatched))
