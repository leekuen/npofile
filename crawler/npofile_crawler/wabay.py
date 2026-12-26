"""挖貝 WaBay 群眾集資平台 wabay.tw 的集資專案（LK-15）。

只照 robots.txt 抓 `/projects` 列表與 `/projects/<代號>` 專案頁（`/organizations/`、`/api/` 禁止，不碰）。
服務條款禁止重製網站內容，所以只取事實欄位：名稱、提案者統編、金額、人次、期間、網址；不取介紹文案與圖片。

公開列表只列進行中的專案，已結束的要靠後端記得代號（`revisit`），在結束後回頭再看幾次。

要先確認年齡才能看的專案不讀（不按「我已滿 18 歲」、不繞過），略過並記在 `skipped`；
其他讀不到的專案頁先跳過、其餘照讀，全部讀完再以失敗結束（LK-344）。
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date

import httpx
from bs4 import BeautifulSoup

from .http import PoliteClient
from .items import Item, money

BASE = "https://wabay.tw"
INDEX_URL = BASE + "/projects?locale=zh-TW&page={page}"
PROJECT_URL = BASE + "/projects/{slug}"
SOURCE_NAME = "挖貝 WaBay 群眾集資"
CHANNEL = "crowdfunding"
MAX_PAGES = 50
AGE_GATE = "/adult_restricted"  # 要先確認年齡的專案會被轉到這個網址（實測回 406、沒有內容）
GIVE_UP_AFTER = 3  # 連續這麼多個專案頁讀不到就停，不對出狀況的網站一直敲門

log = logging.getLogger(__name__)

# 列表卡片的連結都帶 ?context=…；分類、排序那些是 /projects?…，不會對到
SLUG_RE = re.compile(r'href="/projects/([A-Za-z0-9][A-Za-z0-9_-]{0,49})\?context=')
UBN_RE = re.compile(r"^\d{8}$")
DATE_RE = re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})")
BACKERS_RE = re.compile(r"^([\d,]+)\s*人參與$")  # 結束後人次寫成一行「5,072 人參與」，進行中分兩行


class ProjectsUnread(RuntimeError):
    """有專案頁讀不到：讀得到的都已經回傳，整輪仍要算失敗，訊息列出是哪幾個。"""


def list_slugs(html: str) -> list[str]:
    """列表頁上的專案代號（保持出現順序、去重）。"""
    return list(dict.fromkeys(SLUG_RE.findall(html)))


def _lines(soup: BeautifulSoup) -> list[str]:
    for tag in soup(["script", "style"]):
        tag.decompose()
    return [t for t in (x.strip() for x in soup.get_text("\n").split("\n")) if t]


def _after(lines: list[str], label: str, start: int = 0) -> tuple[int, str]:
    """label 那一行的位置，與下一行的內容；找不到回 (-1, "")。"""
    try:
        i = lines.index(label, start)
    except ValueError:
        return -1, ""
    return i, lines[i + 1] if i + 1 < len(lines) else ""


def _date(text: str) -> date | None:
    m = DATE_RE.search(text or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


@dataclass
class Project:
    slug: str
    name: str
    proposer: str
    ubn: str
    tags: list[str]
    start_date: date | None
    end_date: date | None
    long_term: bool
    target: int | None         # 一次性目標；有定期定額的專案目標是每月的，不記
    raised: int | None         # 一次性的募得：沒有定期定額＝已募集；有＝單次贊助
    monthly: int | None        # 每月定期定額
    backers: int | None

    @property
    def url(self) -> str:
        return PROJECT_URL.format(slug=self.slug)

    def description(self) -> str:
        """我們自己組的一句話（不放抓取日期：內容沒變就不產生新的待審資料）。"""
        parts = []
        if self.monthly is not None:
            parts.append(f"定期定額每月 {self.monthly:,} 元")
            if self.raised is not None:
                parts.append(f"單次贊助 {self.raised:,} 元")
        elif self.raised is not None:
            parts.append(f"已募集 {self.raised:,} 元")
        text = "、".join(parts)
        if self.backers is not None:
            text += f"，{self.backers:,} 人參與" if text else f"{self.backers:,} 人參與"
        return f"挖貝群眾集資：{text}（挖貝頁面顯示的即時金額）"


def _amount_start(lines: list[str]) -> int:
    """金額那一區從第幾行開始；認不出來回 -1。

    進行中、以及結束後沒有定期定額的：「已募集」。
    結束後有定期定額的沒有「已募集」，順序是 定期定額 → 單次贊助 → 專案紀錄 → 專案人次，從「專案紀錄」往回找「定期定額」。
    只有「專案紀錄」的不收：那一格不是我們要的口徑（有定期定額時是換算成每月的）。"""
    top, _ = _after(lines, "已募集")
    if top >= 0:
        return top
    record, _ = _after(lines, "專案紀錄")
    for i in range(record - 1, max(record - 10, -1), -1):
        if lines[i] == "定期定額":
            return i
    return -1


def parse_project(html: str, slug: str) -> Project | None:
    """專案頁 → Project；頁面結構認不出來回 None。"""
    soup = BeautifulSoup(html, "html.parser")
    name = ""
    for node in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(node.string or "")
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("@type") == "CreativeWork":
            name = (data.get("name") or "").strip()
    lines = _lines(soup)

    top = _amount_start(lines)
    if top < 0:
        return None
    if not name:
        name = lines[top - 2] if top >= 2 else ""

    # 進行中：已募集、目標 TWD$ X（/ 月）、TWD$ Y（/ 月）、N 人參與、（定期定額 TWD$ / 月、單次贊助 TWD$）、專案時間
    # 結束後：（已募集 TWD$｜定期定額 TWD$ / 月、單次贊助 TWD$）、專案紀錄 TWD$（不取）、專案人次、N 人參與、專案時間
    end_i, period = _after(lines, "專案時間", top)
    block = lines[top:end_i if end_i > 0 else top + 30]
    target_text = next((l for l in block if l.startswith("目標")), "")
    monthly_i, monthly_text = _after(block, "定期定額")
    once_i, once_text = _after(block, "單次贊助")
    has_monthly = monthly_i >= 0

    amounts = [i for i, l in enumerate(block) if l.startswith("TWD$")]
    headline = money(block[amounts[0]]) if amounts else None
    backers_i, _ = _after(block, "人參與")
    backers = money(block[backers_i - 1]) if backers_i > 0 else None
    if backers is None:
        backers = next((money(m.group(1)) for l in block if (m := BACKERS_RE.match(l))), None)

    if has_monthly:
        raised = money(once_text) if once_i >= 0 else None
        monthly = money(monthly_text)
        target = None
    else:
        raised, monthly = headline, None
        target = money(target_text)

    start, _, end = period.partition("~")
    long_term = "長期集資" in end

    proposer_i, proposer = _after(lines, "提案者名稱")
    _, ubn = _after(lines, "統一編號", max(proposer_i, 0))
    tags = []
    # 標籤接在「集資」後面；結束的頁面在它前面多一段「給贊助者的話」，裡面的 # 不是標籤
    for l in lines[lines.index("集資") if "集資" in lines[:top] else 0:top]:
        if l == "►":
            break
        if l.startswith("#") and l[1:] not in tags:
            tags.append(l[1:])

    return Project(
        slug=slug, name=name, proposer=proposer, ubn=ubn if UBN_RE.match(ubn) else "", tags=tags,
        start_date=_date(start), end_date=None if long_term else _date(end), long_term=long_term,
        target=target, raised=raised, monthly=monthly, backers=backers,
    )


def to_item(p: Project) -> Item:
    # 頁面寫明「長期集資」才帶這個記號：後端看到才把舊的結束日拿掉（LK-346）。讀不出日期的不帶，舊的留著。
    long_term = {"long_term": True} if p.long_term else {}
    return Item(
        kind="project",
        ubn=p.ubn,
        external_id=p.slug,
        source_url=p.url,
        data={
            "name": p.name,
            "channel": CHANNEL,
            "category": "、".join(p.tags)[:100],
            "start_date": p.start_date,
            "end_date": p.end_date,
            "target": p.target,
            "raised": p.raised,
            "monthly_raised": p.monthly,
            "backers": p.backers,
            "description": p.description(),
            **long_term,
        },
        extra={"proposer": p.proposer},
    )


def _why(exc: httpx.HTTPError) -> str:
    """寫進執行紀錄的原因。"""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "逾時"
    return type(exc).__name__


def fetch(client: PoliteClient, limit: int | None = None, revisit: Iterable[str] = (),
          skipped: list[str] | None = None) -> Iterator[Item]:
    """翻完進行中的列表，再補看 revisit（後端給：已收過、還沒結束太久的專案代號）。
    提案者沒有統編的不回傳（多半是個人提案）；統編在不在資料庫由後端判斷。limit 算專案數。
    skipped 記「要確認年齡、不讀」與「頁面認不出來」的專案代號，寫進執行紀錄。
    其他讀不到的專案頁先跳過，最後丟 ProjectsUnread；連續 GIVE_UP_AFTER 個讀不到、或對方要求放慢（429）就當場停。"""
    slugs: list[str] = []
    for page in range(1, MAX_PAGES + 1):
        found = [s for s in list_slugs(client.get(INDEX_URL.format(page=page)).text) if s not in slugs]
        if not found:
            break
        slugs.extend(found)
    slugs.extend(s for s in dict.fromkeys(revisit) if s not in slugs)

    notes = skipped if skipped is not None else []
    unread: list[str] = []
    in_a_row = 0
    count = 0
    for slug in slugs:
        if limit is not None and count >= limit:
            break
        error: httpx.HTTPError | None = None
        try:
            resp = client.get(PROJECT_URL.format(slug=slug) + "?locale=zh-TW")
        except httpx.HTTPStatusError as exc:
            resp, error = exc.response, exc
        except httpx.HTTPError as exc:  # 逾時、連不上、檔案過大
            resp, error = None, exc
        if resp is not None and resp.url.path.endswith(AGE_GATE):
            notes.append(f"要先確認年齡才能看的專案 {slug}（不讀）")
            in_a_row = 0
            continue
        if error is not None:
            status = resp.status_code if resp is not None else None
            # 專案被下架（404）不算整個來源失敗，跳過這一個
            if status == 404:
                log.warning("wabay project gone: %s", slug)
                in_a_row = 0
                continue
            unread.append(f"{slug}（{_why(error)}）")
            in_a_row += 1
            if status == 429 or in_a_row >= GIVE_UP_AFTER:
                reason = "對方要求放慢" if status == 429 else f"連續 {in_a_row} 個專案讀不到"
                raise ProjectsUnread(f"{reason}，這一輪先停；讀不到的專案：{'、'.join(unread)}") from error
            continue
        in_a_row = 0
        count += 1
        project = parse_project(resp.text, slug)
        if project is None:
            log.warning("wabay project page not recognised: %s", slug)
            notes.append(f"認不出來的專案頁 {slug}")
            continue
        if not project.ubn:
            continue
        yield to_item(project)
    if unread:
        raise ProjectsUnread(f"{len(unread)} 個專案讀不到（其餘都讀完了）：{'、'.join(unread)}")
