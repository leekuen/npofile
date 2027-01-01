"""台灣世界展望會公開徵信（LK-118）：官網「年度徵信」頁背後的公開資料，每月一份、只有捐款人名稱與金額。

一個月約 11.8 萬列，幾乎都是個人全名。隱私規則（票 LK-118〈需求細節〉）：
- **個人在這裡就丟**：只留名稱有法人字樣（公司、企業、銀行、基金會、協會…，或結尾是行、社、廠、店、寺、宮、廟）
  **而且**對得到站上組織或財政部營業人名冊（企業名冊）的列；其餘不往下游傳、不存、不寫進紀錄檔，連筆數都不存。
- 獨資商號（「○○行」「○○商店」）名稱常等於負責人，對不到營業人名冊的一樣丟。
- 被丟掉的名字只在讀頁的那一刻在記憶體裡，不進任何錯誤訊息或 log（錯誤訊息只寫頁碼與狀態碼）。

禮貌：每秒最多 1 次請求、每頁 100 列（API 上限，請求數是預設 30 列的三分之一）；對方回錯誤或回應變慢就整個停，
這個月份下次重抓（抓一半的月份不送出，避免只寫進半個月）。徵信只到月份，日期用該月最後一天，後端標示「只有月份」。
"""

from __future__ import annotations

import re
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from datetime import date, timedelta

import httpx

from . import donors, fia_business
from .grants import OrgMatcher
from .items import Item, money

SOURCE_NAME = "台灣世界展望會公開徵信"
PAGE_URL = "https://www.worldvision.org.tw/year-record"
API = "https://www.worldvision.org.tw/api/public-donations"
ORG_UBN = "04124664"  # 財團法人台灣世界展望會
PER_PAGE = 100  # API 允許的上限（「limit 不可大於 100」）
MIN_INTERVAL = 1.0  # 每秒最多 1 次請求
SLOW_SECONDS = 15.0  # 單一請求（不含排隊等候）超過這麼久就當成對方變慢，停手
LOOKBACK_MONTHS = 4  # 從上個月往回找最新一個已公布的月份（研究時 12 月初最新是 9 月）
KIND = "monthly_donations"

# 法人字樣：名稱裡有這些字（票列的「公司、企業、銀行、基金會、協會、學會、學校、教會、工會、公會…」）
LEGAL_WORD_RE = re.compile(r"公司|企業|銀行|基金會|協會|學會|學校|教會|工會|公會|商會|農會|漁會|合作社|醫院|股份|有限")
# 或結尾是這些字（「藍天冷凍冷氣行」「○○商店」「○○寺」）；人名也可能以「行」結尾（「林志行」），
# 所以只看結尾的至少要 4 個字，而且一樣要對得到名冊才收
LEGAL_SUFFIX_RE = re.compile(r"(?:行|社|廠|店|寺|宮|廟)$")
MIN_SUFFIX_NAME = 4
# 遮蔽過的名字（王○明）不還原、不收
MASK_RE = re.compile(r"[○〇◯Ｏ＊*×✕●◎□]|(?<=[一-鿿])[Oo](?=[一-鿿]|$)")


class SourceStopped(RuntimeError):
    """對方回錯誤、連不上或變慢：整個停手，這個月份下次重抓。訊息只寫頁碼與狀態，不含任何名字。"""


def legal_looking(name: str) -> bool:
    n = donors.normalize(name)
    if not n or MASK_RE.search(n):
        return False
    if LEGAL_WORD_RE.search(n):
        return True
    return bool(LEGAL_SUFFIX_RE.search(n)) and len(n) >= MIN_SUFFIX_NAME


def month_end(year: int, month: int) -> date:
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def months_back(today: date, n: int) -> Iterator[tuple[int, int]]:
    """上個月、上上個月…（西元年, 月）。"""
    y, m = today.year, today.month
    for _ in range(n):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        yield y, m


def external_id(year: int, month: int) -> str:
    return f"{year}-{month:02d}"


def page_url(year: int, month: int, page: int) -> str:
    return f"{API}?filter[year]={year}&filter[month]={month}&limit={PER_PAGE}&page={page}"


def _get(client, url: str, page: int) -> httpx.Response | None:
    """一頁。對方說月份還沒公布（422「search range has been exceeded」）回 None；其他錯誤、太慢都停手。"""
    start = time.monotonic()
    try:
        resp = client.get(url)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 422:
            return None
        raise SourceStopped(f"第 {page} 頁對方回 {exc.response.status_code}，停止，這個月份下次重抓") from None
    except httpx.TransportError as exc:
        raise SourceStopped(f"第 {page} 頁連線失敗（{type(exc).__name__}），停止，這個月份下次重抓") from None
    took = time.monotonic() - start - getattr(client, "min_interval", 0.0)  # 扣掉排隊等候的時間
    if took > SLOW_SECONDS:
        raise SourceStopped(f"第 {page} 頁花了 {took:.0f} 秒，對方變慢，停止，這個月份下次重抓")
    return resp


def _body(resp: httpx.Response, page: int) -> dict:
    try:
        body = resp.json()
    except ValueError:
        raise SourceStopped(f"第 {page} 頁不是 JSON，網站可能改版，停止") from None
    if not isinstance(body, dict) or not isinstance(body.get("data"), list) or not isinstance(body.get("meta"), dict):
        raise SourceStopped(f"第 {page} 頁格式不對（沒有 data／meta），網站可能改版，停止")
    return body


def _candidates(rows: Iterable[dict], stats: dict) -> list[tuple[str, int]]:
    """一頁的列 → 名稱像法人的（名稱, 金額）；其他列只加進計數就丟。"""
    out = []
    for row in rows:
        stats["total_rows"] += 1
        name = donors.normalize(str((row or {}).get("donor_name") or ""))
        if not legal_looking(name):
            continue
        out.append((name, money(str(row.get("total_amount") or "")) or 0))
    return out


# 名冊查詢：{比對用名稱} → {比對用名稱: {統編…}}（只回傳對得到的）
RegistryLookup = Callable[[set[str]], dict[str, set[str]]]


def registry_from_fia(client) -> RegistryLookup:
    """財政部全國營業(稅籍)登記資料集（約 66 MB 壓縮檔，逐列讀、不整份留在記憶體）當企業名冊：
    公司、商號（獨資、合夥）都在裡面。只回傳要查的那幾個名稱。"""

    def lookup(keys: set[str]) -> dict[str, set[str]]:
        found: dict[str, set[str]] = defaultdict(set)
        if not keys:
            return found
        data = client.get(fia_business.SOURCE_URL, timeout=600).content
        for row in fia_business.csv_rows(data):
            if len(row) <= fia_business.NAME:
                continue
            k = donors.identity_key(row[fia_business.NAME])
            if k in keys:
                found[k].add((row[fia_business.HQ_UBN] or row[fia_business.UBN]).strip())
        return found

    return lookup


def match_rows(candidates: list[tuple[str, int]], orgs: Iterable[tuple[str, str]],
               registry: RegistryLookup, self_ubn: str = ORG_UBN) -> list[dict]:
    """名稱像法人的列 → 對得到站上組織或企業名冊的才留下（附統編與對到哪裡）。對不到的不回傳。
    self_ubn：收到捐款的組織自己（不當成捐款人對到的組織）。"""
    matcher = OrgMatcher(orgs, loose_prefix=True)
    kept: list[dict] = []
    rest: list[tuple[str, int]] = []
    for name, amount in candidates:
        kind = donors.classify(name)
        if kind == donors.ANONYMOUS:  # 「便利商店」「LINE PAY」：通路併成的小額捐款，不是誰捐的
            continue
        hit = matcher.match(name)
        if hit and hit[0] != self_ubn:
            kept.append({"name": name, "amount": amount, "kind": donors.GROUP if kind == donors.INDIVIDUAL else kind,
                         "ubn": hit[0], "matched": "org"})
        else:
            rest.append((name, amount))
    found = registry({donors.identity_key(n) for n, _ in rest}) if rest else {}
    for name, amount in rest:
        ubns = found.get(donors.identity_key(name))
        if not ubns:
            continue  # 對不到名冊（含對不到的獨資商號）：丟
        kind = donors.classify(name)
        kept.append({"name": name, "amount": amount, "kind": donors.COMPANY if kind == donors.INDIVIDUAL else kind,
                     # 商號名稱只在同一縣市不重複：好幾家同名就不認統編，但確定是登記過的商號
                     "ubn": next(iter(ubns)) if len(ubns) == 1 else "", "matched": "registry"})
    return kept


def new_stats() -> dict:
    return {"month": "", "pages_total": 0, "pages_read": 0, "total_rows": 0, "legal_looking": 0, "kept": 0, "dropped": 0}


def fetch(client, limit: int | None = None, orgs: Iterable[tuple[str, str]] = (), have: Iterable[str] = (),
          listed: list[int] | None = None, today: date | None = None, registry: RegistryLookup | None = None,
          stats: dict | None = None) -> Iterator[Item]:
    """找最新一個已公布、還沒收過的月份，整個月讀完再送出一筆 Item（只含留下的法人列）。
    limit＝最多讀幾頁（抽樣試跑用；沒讀完的月份編號後面加「-partial」，下次照樣重抓完整的）。
    stats：給試跑看的計數（總列數、留下、丟掉），只在記憶體，不存。"""
    if hasattr(client, "min_interval"):
        client.min_interval = max(client.min_interval, MIN_INTERVAL)
    if hasattr(client, "retries"):
        client.retries = 0  # 對方回錯誤就停，不重試
    stats = stats if stats is not None else new_stats()
    have = set(have)
    today = today or date.today()
    registry = registry or registry_from_fia(client)
    for year, month in months_back(today, LOOKBACK_MONTHS):
        ext = external_id(year, month)
        if ext in have:  # 最新一個公布的月份已經收過：不用再讀
            if listed is not None:
                listed[0] = 1
            return
        resp = _get(client, page_url(year, month, 1), 1)
        if resp is None:
            continue  # 這個月還沒公布，往前一個月找
        body = _body(resp, 1)
        if listed is not None:
            listed[0] = 1  # 有讀到（不記筆數：個人筆數不存）
        yield from _crawl_month(client, year, month, body, limit, list(orgs), registry, stats)
        return


def _crawl_month(client, year: int, month: int, first: dict, limit: int | None, orgs: list[tuple[str, str]],
                 registry: RegistryLookup, stats: dict) -> Iterator[Item]:
    last = int(first["meta"].get("last_page") or 1)
    pages = min(last, limit) if limit else last
    stats.update(month=external_id(year, month), pages_total=last)
    candidates = _candidates(first["data"], stats)
    stats["pages_read"] = 1
    for page in range(2, pages + 1):
        resp = _get(client, page_url(year, month, page), page)
        if resp is None:
            raise SourceStopped(f"第 {page} 頁對方回 422，停止，這個月份下次重抓")
        candidates.extend(_candidates(_body(resp, page)["data"], stats))
        stats["pages_read"] = page
    stats["legal_looking"] = len(candidates)
    rows = match_rows(candidates, orgs, registry)
    del candidates  # 對不到的名字到這裡就沒有了
    stats["kept"] = len(rows)
    stats["dropped"] = stats["total_rows"] - len(rows)
    complete = pages >= last
    yield Item(
        kind=KIND, ubn=ORG_UBN, source_url=PAGE_URL,
        external_id=external_id(year, month) + ("" if complete else "-partial"),
        data={"year": year, "month": month, "donated_on": month_end(year, month), "complete": complete, "rows": rows},
    )
