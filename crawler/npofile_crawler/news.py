"""近期新聞（LK-55）：讀媒體公開的 RSS，標題或前言提到組織名稱的，記下標題、媒體、日期、連結。

來源與條款（2026-11-28 查，細節見 tickets/LK-55〈開發備註〉）：
- 中央社 RSS：明文同意「個人、非營利組織之非商業用途」，要標「中央通訊社」、不得引用全文。
- 自由時報 RSS：明文同意「非營利機構網站、個人及 Blog 在非商業用途前提下」免費使用，須標明出處。
- Google News RSS 不用：robots.txt 對所有爬蟲 Disallow /（含 /rss/），feed 內文限「personal, non-commercial use」。
- 新頭殼 RSS 不用：限讀者個人閱讀、不得串接到其他公開平台。
- 報導者 RSS（LK-232，2026-12-06 查）：全站 CC BY-NC-ND 3.0 台灣，非商業、標示來源、不改作即可；只列標題與連結回原文。
  評論專欄、照片圖表影音不在 CC 內——本站本來就不存這些。條款另寫「不授權政黨或政治人物使用」，本站不是。
- LK-232 另查了公視、聯合、ETtoday、TVBS、Yahoo、風傳媒、上報、鏡、NOWnews、華視、台視、央廣等：
  要事先授權、只限個人、條款不清楚、robots 擋或沒有 RSS，都不用（細節：docs/research/LK-232-新聞來源RSS條款盤點.md）。

只存標題、媒體、日期、連結；內文、前言、圖片都不存（前言只在記憶體裡拿來比對名稱）。
不判斷正負面。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
from xml.etree import ElementTree

from .http import PoliteClient

CNA = "中央通訊社"
LTN = "自由時報"
TWREPORTER = "報導者"


@dataclass(frozen=True)
class Feed:
    media: str
    url: str


# 跟非營利組織比較有關的分類；體育、娛樂、國際、兩岸不抓（提到國內組織的少、同名誤判多）
FEEDS: tuple[Feed, ...] = (
    *(Feed(CNA, f"https://feeds.feedburner.com/rsscna/{c}") for c in
      ("social", "lifehealth", "local", "culture", "politics", "finance", "technology")),
    *(Feed(LTN, f"https://news.ltn.com.tw/rss/{c}.xml") for c in
      ("all", "society", "life", "local", "art", "opinion", "politics", "business")),
    Feed(TWREPORTER, "https://www.twreporter.org/a/rss2.xml"),
)

# RSS 太大就不讀（正常一份幾十 KB）
MAX_FEED_BYTES = 5_000_000


@dataclass(frozen=True)
class Entry:
    title: str
    url: str
    media: str
    published: datetime | None
    # 前言只用來比對名稱，不往資料庫存
    summary: str = ""


TAG_RE = re.compile(r"<[^>]+>")


def _text(el: ElementTree.Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return " ".join(unescape(TAG_RE.sub(" ", el.text)).split())


def parse_feed(content: bytes, media: str) -> list[Entry]:
    """RSS 2.0 → Entry；壞掉的檔回空清單（一份壞掉不影響其他份）。"""
    if len(content) > MAX_FEED_BYTES or b"<!ENTITY" in content[:4096]:
        return []
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError:
        return []
    out = []
    for item in root.iter("item"):
        title, url = _text(item.find("title")), _text(item.find("link"))
        if not title or not url.startswith(("https://", "http://")):
            continue
        published = None
        if raw := _text(item.find("pubDate")):
            try:
                published = parsedate_to_datetime(raw)
            except (TypeError, ValueError):
                published = None
            if published is not None and (published.tzinfo is None or published.year < 2000):
                published = None
        out.append(Entry(title[:300], url[:500], media, published, _text(item.find("description"))[:2000]))
    return out


def fetch_entries(client: PoliteClient, feeds: Iterable[Feed] = FEEDS) -> tuple[list[Entry], list[str]]:
    """逐份讀 RSS（PoliteClient 控制每秒最多一個請求）。回傳（去掉重複連結的新聞, 讀失敗的網址）。"""
    seen: dict[str, Entry] = {}
    failed = []
    for feed in feeds:
        try:
            resp = client.get(feed.url)
        except Exception:  # noqa: BLE001 — 一份讀不到不影響其他份
            failed.append(feed.url)
            continue
        for e in parse_feed(resp.content, feed.media):
            seen.setdefault(e.url, e)
    return list(seen.values()), failed


# ── 名稱比對 ──────────────────────────────────────────────────────────

# 法人類別字樣：新聞裡幾乎不寫，比對前先拿掉
LEGAL_PREFIX_RE = re.compile(r"^(財團法人|社團法人)")
# 名稱後面的括號附註（「…教保服務中心（委託社團法人…辦理）」「…長期照顧中心（養護型）」）
PAREN_RE = re.compile(r"[（(][^（）()]*[)）]")
# 拿掉這些字之後要還剩下專有的部分，才算「不是太常見的名稱」
GENERIC_RE = re.compile(
    r"中華民國|中華|台灣省|台灣|全國|國際|亞洲|世界|"
    r"(台北|新北|桃園|台中|台南|高雄|基隆|新竹|嘉義)[市縣]|(苗栗|彰化|南投|雲林|屏東|宜蘭|花蓮|台東|澎湖|金門|連江)縣|"
    r"私立|社會福利|慈善事業|慈善|公益|文教|教育|文化|藝術|發展|促進|推展|推廣|關懷|服務|協進|聯合|總|分|"
    r"基金會|協會|學會|公會|商會|工會|促進會|聯誼會|研究會|會|中心|團體|社區|事業"
)
# 比對用的名稱至少幾個字：短的（「愛心協會」）太容易跟別的東西撞
MIN_KEY_CHARS = 6
# 拿掉常見字之後至少要剩幾個字
MIN_DISTINCT_CHARS = 2

TOO_SHORT, TOO_GENERIC, SAME_NAME = "too_short", "too_generic", "same_name"
SKIP_LABELS = {
    TOO_SHORT: f"名稱去掉「財團法人／社團法人」後不到 {MIN_KEY_CHARS} 個字",
    TOO_GENERIC: "名稱只有地名與常見字（協會、基金會、社會福利…）",
    SAME_NAME: "有別的組織用同一個名稱",
}


# 比對時不看的字：空白與名稱裡常見的間隔號（「看見・齊柏林基金會」也寫成「看見齊柏林基金會」）
IGNORED_RE = re.compile(r"[\s·・･•‧∙]")


def fold(text: str) -> str:
    """比對用：全形轉半形、台當臺、去掉空白與間隔號。"""
    text = unicodedata.normalize("NFKC", text or "").replace("臺", "台")
    return IGNORED_RE.sub("", text)


def search_key(name: str) -> str:
    """組織名稱 → 在新聞裡找的字串：去掉法人類別字樣與括號附註。"""
    key = fold(name)
    key = PAREN_RE.sub("", key)
    return LEGAL_PREFIX_RE.sub("", key)


def skip_reason(key: str) -> str | None:
    if len(key) < MIN_KEY_CHARS:
        return TOO_SHORT
    if len(GENERIC_RE.sub("", key)) < MIN_DISTINCT_CHARS:
        return TOO_GENERIC
    return None


@dataclass
class NameIndex:
    """要找新聞的組織：比對字串 → 統編。skipped 記下每個沒列入的組織與原因（給管理指令報數字）。"""

    keys: dict[str, str]
    skipped: dict[str, str]
    # 比對字串 → 包含它的其他組織名稱：新聞寫的是長的那個時，不算成短的（「台灣基督長老教會」≠「台灣基督長老教會原美教會」）
    longer: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def match(self, text: str) -> dict[str, str]:
        """文字裡出現了哪些組織 → {統編: 比到的字串}。

        一段被別的組織的較長名稱涵蓋時只算長的；長的那個不在找新聞的名單裡就都不算
        （「台灣基督長老教會原美教會」不算成「台灣基督長老教會」）。
        """
        folded = fold(text)
        hits: list[tuple[int, int, str, str | None]] = []

        def find_all(key: str, ubn: str | None) -> None:
            start = folded.find(key)
            while start != -1:
                hits.append((start, start + len(key), key, ubn))
                start = folded.find(key, start + 1)

        for key, ubn in self.keys.items():
            if key in folded:
                find_all(key, ubn)
                for other in self.longer.get(key, ()):
                    if other not in self.keys:
                        find_all(other, None)
        out: dict[str, str] = {}
        for s, e, key, ubn in hits:
            if ubn is None or any(s2 <= s and e <= e2 and (e2 - s2) > (e - s) for s2, e2, _, _ in hits):
                continue
            out.setdefault(ubn, key)
        return out


def build_index(targets: Iterable[tuple[str, str]], all_names: Iterable[str]) -> NameIndex:
    """targets＝要找新聞的（統編, 名稱）；all_names＝全部組織的名稱（用來找同名）。"""
    count: dict[str, int] = {}
    for name in all_names:
        k = search_key(name)
        count[k] = count.get(k, 0) + 1
    keys, skipped = {}, {}
    for ubn, name in targets:
        k = search_key(name)
        reason = skip_reason(k) or (SAME_NAME if count.get(k, 0) > 1 else None)
        if reason:
            skipped[ubn] = reason
        else:
            keys[k] = ubn
    longer: dict[str, list[str]] = {}
    if keys:
        # 一次比完十萬個名稱：長的先試，才找得到被包住的短名稱
        pattern = re.compile("|".join(sorted(map(re.escape, keys), key=len, reverse=True)))
        for other in count:
            for k in set(pattern.findall(other)):
                if k != other:
                    longer.setdefault(k, []).append(other)
    return NameIndex(keys, skipped, {k: tuple(v) for k, v in longer.items()})


def matches(entries: Iterable[Entry], index: NameIndex) -> Iterator[tuple[str, str, Entry]]:
    """（統編, 比到的字串, 新聞）：標題或前言提到組織名稱。"""
    for e in entries:
        for ubn, key in index.match(f"{e.title}\n{e.summary}").items():
            yield ubn, key, e
