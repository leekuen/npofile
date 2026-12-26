"""組織近期動態（LK-69）：官網上的社群帳號連結，與「最新消息」列表的文章標題。

只記：
- 社群帳號網址（Facebook 粉專、Instagram、YouTube），從官網首頁（多半在頁尾）與聯絡頁的連結讀。
- 文章標題、日期、一句摘要（列表上原文的前 60 字）、原文網址。

不記：任何圖片（og:image、內文圖、活動照片都不抓）、文章內文。著作權與受助者肖像的考量見票 LK-69。
Facebook、Instagram 的頁面一律不讀（只看官網上的連結）；YouTube 帳號網址不是 /channel/UC… 時，
讀一次頻道頁的 canonical 連結拿頻道 ID（前台嵌入「最新影片」播放清單要用），不讀影片內容。

找官網與禮貌爬取沿用 orgsite（LK-17：同一套 is_crawlable_site、robots.txt）。
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from bs4 import BeautifulSoup

from .http import PoliteClient
from .orgsite import _clean, _host, _Robots, is_crawlable_site, same_site

log = logging.getLogger(__name__)

WINDOW_DAYS = 365   # 只收近 12 個月的文章
MAX_POSTS = 5       # 每個組織最多幾則
CANDIDATES = 10     # 多留幾則候補：管理員隱藏的不佔名額
MAX_LIST_PAGES = 2  # 首頁以外最多再讀幾個「最新消息」列表頁
SUMMARY_LEN = 60
MAX_TITLE = 100
MAX_BLOCK_LINKS = 3
CONTEXT_LEVELS = 5  # 從連結往上找日期最多幾層
CONTEXT_MAX = 800   # 一則文章的區塊超過這麼多字，就不是一則（是整個列表）

# 日期：西元 2025-11-30／2025/11/30／2025.11.30／2025年11月30日，或民國 114-11-30／114 年 11 月 30 日
# 英文月份：Sep. 30. 2026／Nov 19, 2026；WordPress 中文版的「26 11 月, 2026」（日 月 月, 年）
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
DATE_RE = re.compile(
    r"(?<!\d)(20\d{2}|1[01]\d)\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})(?!\d)(?:\s*日)?"
    r"|(?<![a-z])(" + "|".join(MONTHS) + r")[a-z]*\.?\s*(\d{1,2})(?:st|nd|rd|th)?[.,]?\s*(20\d{2})(?!\d)"
    r"|(?<!\d)(\d{1,2})\s+(\d{1,2})\s*月\s*,?\s*(20\d{2})(?!\d)",
    re.I,
)
# 「看更多」這類連結文字不是標題
GENERIC_RE = re.compile(
    r"^(?:more\+?|read ?more|read|詳細內容|詳全文|全文|閱讀更多|閱讀全文|閱讀|看更多|觀看更多|觀看|更多|更多消息|了解更多|了解詳情|"
    r"繼續閱讀|查看|查看更多|查看詳情|看詳情|詳情|看全文|more ?info|detail|details|›|»|>|→|\.\.\.|…)$",
    re.I,
)
# 分類、標籤、作者頁不是文章（WordPress 的 /category/…、/tag/…）
ARCHIVE_RE = re.compile(r"/(?:category|tag|tags|author|page)/", re.I)
URL_RE = re.compile(r"https?://\S+")
LABEL_RE = re.compile(r"^\S{0,2}(?:消息|活動|公告|新聞|動態|訊息|花絮)$")
# 標題後面接的活動欄位（「※ 活動時間：… ※ 活動地點：…」）
FIELDS_RE = re.compile(r"\s※|\s(?:活動)?(?:時間|日期|地點|地址)[:：]")
FILE_RE = re.compile(r"\.(?:pdf|docx?|xlsx?|pptx?|jpe?g|png|gif|webp|zip|mp4)$", re.I)
# 「最新消息」這類列表頁（分數高的先讀）
LIST_PATTERNS = (
    (3, re.compile(r"最新消息|最新動態|news", re.I)),
    (2, re.compile(r"活動成果|成果分享|活動花絮|活動紀實|工作紀實|近期活動|活動訊息|消息|動態|新聞", re.I)),
    (1, re.compile(r"blog|story|stories|events?|部落格|故事", re.I)),
)
SKIP_LIST_RE = re.compile(r"捐款|捐贈|donat|徵才|招募|職缺|career|登入|login|隱私|privacy|購物|shop|新聞稿", re.I)
CONTACT_RE = re.compile(r"聯絡|聯繫|contact", re.I)

# ── 社群帳號 ────────────────────────────────────────────────────────────

FB_HOSTS = ("facebook.com", "fb.com", "fb.me")
IG_HOSTS = ("instagram.com",)
YT_HOSTS = ("youtube.com",)
# 不是粉專本身的網址（分享鈕、外掛、單篇內容、社團）
FB_SKIP = {"sharer", "sharer.php", "share", "share.php", "dialog", "plugins", "tr", "login", "login.php", "groups",
           "events", "watch", "hashtag", "photo", "photo.php", "story.php", "permalink.php", "help", "policies",
           "privacy", "l.php", "home.php", "media", "reel", "video.php", "people", "search", "gaming"}
IG_SKIP = {"p", "reel", "reels", "explore", "accounts", "stories", "tv", "share", "direct", "about", "legal"}
YT_SKIP = {"watch", "embed", "playlist", "shorts", "results", "feed", "live", "redirect", "account", "premium",
           "about", "t", "howyoutubeworks", "signin", "logout", "hashtag", "post"}
CHANNEL_ID_RE = re.compile(r"^UC[\w-]{22}$")
CANONICAL_RE = re.compile(r'<link[^>]+rel="canonical"[^>]+href="https://www\.youtube\.com/channel/(UC[\w-]{22})"')


def _on(host: str, hosts: Iterable[str]) -> bool:
    return any(host == h or host.endswith("." + h) for h in hosts)


def normalize_social(url: str) -> tuple[str, str] | None:
    """社群網址 → （平台, 帳號首頁網址）；分享鈕、單篇貼文、影片、社團回 None。"""
    try:
        p = urlparse(url.strip())
    except ValueError:
        return None
    host = (p.hostname or "").lower()
    segs = [unquote(s) for s in p.path.split("/") if s]
    if _on(host, FB_HOSTS):
        if not segs:
            return None
        first = segs[0]
        if first.lower() == "profile.php":
            ids = parse_qs(p.query).get("id")
            return ("facebook", f"https://www.facebook.com/profile.php?id={ids[0]}") if ids and ids[0].isdigit() else None
        if first.lower() == "pages" and len(segs) >= 3:
            return "facebook", "https://www.facebook.com/" + "/".join(segs[:3])
        if first.lower() in FB_SKIP or first.lower() == "pages" or not re.fullmatch(r"[\w.\-]+", first):
            return None
        return "facebook", f"https://www.facebook.com/{first}"
    if _on(host, IG_HOSTS):
        if not segs or segs[0].lower() in IG_SKIP or not re.fullmatch(r"[\w.]+", segs[0]):
            return None
        return "instagram", f"https://www.instagram.com/{segs[0]}/"
    if _on(host, YT_HOSTS):
        if not segs or segs[0].lower() in YT_SKIP:
            return None
        if segs[0].startswith("@"):
            return "youtube", f"https://www.youtube.com/{segs[0]}"
        if segs[0] in ("channel", "c", "user") and len(segs) >= 2:
            return "youtube", f"https://www.youtube.com/{segs[0]}/{segs[1]}"
        if len(segs) == 1 and re.fullmatch(r"[\w.\-]+", segs[0]):  # 舊式自訂網址 youtube.com/名稱
            return "youtube", f"https://www.youtube.com/{segs[0]}"
        return None
    return None


def social_links(html: str, page_url: str) -> dict[str, str]:
    """頁面上的社群帳號：每個平台取出現最多次的那個帳號（同樣多取先出現的）。"""
    soup = BeautifulSoup(html, "html.parser")
    found: dict[str, Counter] = {}
    order: dict[str, list[str]] = {}
    for a in soup.find_all("a", href=True):
        hit = normalize_social(urljoin(page_url, a["href"]))
        if hit is None:
            continue
        platform, url = hit
        found.setdefault(platform, Counter())[url] += 1
        if url not in order.setdefault(platform, []):
            order[platform].append(url)
    out = {}
    for platform, counts in found.items():
        top = max(counts.values())
        out[platform] = next(u for u in order[platform] if counts[u] == top)
    return out


def youtube_channel_id(url: str) -> str:
    """網址本身就看得出頻道 ID（/channel/UC…）時回傳，否則回空字串。"""
    segs = [s for s in urlparse(url).path.split("/") if s]
    if len(segs) >= 2 and segs[0] == "channel" and CHANNEL_ID_RE.match(segs[1]):
        return segs[1]
    return ""


def resolve_youtube_channel(client: PoliteClient, url: str) -> str:
    """@帳號、/c/、/user/ 網址：讀一次頻道頁，從 canonical 連結拿頻道 ID；讀不到回空字串（前台就只放連結）。"""
    if cid := youtube_channel_id(url):
        return cid
    try:
        resp = client.get(url, headers={"Accept-Language": "zh-TW"})
    except Exception as exc:
        log.info("orgposts: youtube %s (%s)", url, exc)
        return ""
    m = CANONICAL_RE.search(resp.text)
    return m.group(1) if m else ""


# ── 官網文章 ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Post:
    title: str
    url: str
    published_on: date
    summary: str = ""
    found_on: str = ""

    def as_dict(self) -> dict:
        return {"title": self.title, "url": self.url, "published_on": self.published_on.isoformat(),
                "summary": self.summary, "found_on": self.found_on}


def parse_date(text: str) -> date | None:
    m = DATE_RE.search(text)
    if not m:
        return None
    if m.group(4):
        y, mo, d = int(m.group(6)), MONTHS.index(m.group(4).lower()) + 1, int(m.group(5))
    elif m.group(7):
        y, mo, d = int(m.group(9)), int(m.group(8)), int(m.group(7))
    else:
        y, mo, d = (int(g) for g in m.groups()[:3])
    if y < 1000:
        y += 1911
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def _dates(text: str) -> set[date]:
    out = set()
    for m in DATE_RE.finditer(text):
        d = parse_date(m.group(0))
        if d:
            out.add(d)
    return out


def _text(node) -> str:
    """區塊文字；<time datetime> 的日期也算進去（有些網站畫面上只寫「3 天前」）。"""
    parts = [node.get_text(" ")]
    for t in node.find_all("time") if hasattr(node, "find_all") else []:
        if t.get("datetime"):
            parts.append(t["datetime"][:10])
    return _clean(" ".join(parts))


def _same_site(url: str, page_url: str) -> bool:
    return same_site(url, page_url)  # Google Sites 要同一個網站路徑（LK-297）


def _link_url(a, page_url: str) -> str | None:
    href = a["href"].strip()
    if href.startswith(("mailto:", "tel:", "javascript:", "#")):
        return None
    url = urljoin(page_url, href).split("#", 1)[0]
    if not url.startswith(("http://", "https://")) or not _same_site(url, page_url):
        return None
    if FILE_RE.search(urlparse(url).path):
        return None
    return url


def _strip(text: str, *remove: str) -> str:
    for r in remove:
        if r:
            text = text.replace(r, " ")
    text = DATE_RE.sub(" ", text)
    text = URL_RE.sub(" ", text)  # 圖片路徑之類跑進文字的網址
    text = re.sub(r"(?:中華)?民國(?=\s)", " ", text)  # 「本會於中華民國 115 年 11 月 16 日」扣掉日期剩下的
    words = [w for w in _clean(text).split(" ") if not GENERIC_RE.match(w)]
    # 頭尾的分類標籤（「最新活動」「活動消息」「即時公告」）不是標題的一部分
    while len(words) > 1 and LABEL_RE.match(words[0]):
        words.pop(0)
    while len(words) > 1 and LABEL_RE.match(words[-1]):
        words.pop()
    return _clean(" ".join(words)).strip(" ｜|-–—:：")


def _no_nul(text: str) -> str:
    return text.replace("\x00", "")


def _heading(container) -> str:
    for tag in container.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "strong"]):
        t = _clean(tag.get_text(" "))
        if t and not GENERIC_RE.match(t) and not DATE_RE.fullmatch(t):
            return t
    return ""


def list_links(html: str, page_url: str) -> list[str]:
    """首頁上的「最新消息」這類列表頁（同站），分數高的在前；同分照出現順序。"""
    soup = BeautifulSoup(html, "html.parser")
    scored: dict[str, tuple[int, int]] = {}
    for i, a in enumerate(soup.find_all("a", href=True)):
        url = _link_url(a, page_url)
        if url is None or url.rstrip("/") == page_url.rstrip("/"):
            continue
        text = _clean(" ".join([a.get_text(" "), a.get("title", "")]))
        # 只看選單文字：文章的網址也常帶 news，文章的圖片連結、「看更多」也沒有選單字樣
        if not text or len(text) > 20 or GENERIC_RE.match(text):
            continue
        hay = text
        if SKIP_LIST_RE.search(hay):
            continue
        score = next((s for s, p in LIST_PATTERNS if p.search(hay)), 0)
        if score and (url not in scored or scored[url][0] < score):
            scored[url] = (score, scored.get(url, (0, i))[1])
    return [u for u, _ in sorted(scored.items(), key=lambda kv: (-kv[1][0], kv[1][1]))]


def contact_link(html: str, page_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        url = _link_url(a, page_url)
        text = _clean(a.get_text(" "))
        if url and len(text) <= 12 and CONTACT_RE.search(f"{text} {urlparse(url).path}"):
            return url
    return None


def parse_posts(html: str, page_url: str, skip: Iterable[str] = ()) -> list[Post]:
    """列表上的文章：同站連結，往上幾層內的區塊只講這一篇（只有這個網址、只有一個日期）而且有日期。
    標題取連結文字；連結文字是「看更多」時取區塊裡的小標，再不行取區塊扣掉日期的文字。
    摘要取區塊扣掉標題與日期後的前 60 字（不到 10 字就不放）。skip：列表頁本身這類不是文章的網址。"""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(["script", "style", "noscript", "img", "picture", "svg", "iframe"]):
        tag.decompose()
    skip_set = {s.rstrip("/") for s in skip} | {page_url.rstrip("/")}
    posts: dict[str, Post] = {}
    ranks: dict[str, int] = {}
    for a in soup.find_all("a", href=True):
        url = _link_url(a, page_url)
        if url is None or url.rstrip("/") in skip_set or ARCHIVE_RE.search(unquote(urlparse(url).path)):
            continue
        own = _clean(a.get_text(" ") or a.get("title", ""))
        node, container = a, None
        for _ in range(CONTEXT_LEVELS):
            ctx = _text(node)
            if len(ctx) > CONTEXT_MAX:
                break
            if DATE_RE.search(ctx):
                container = node
                break
            node = node.parent
            if node is None or node.name in ("body", "html", "[document]"):
                break
        if container is None:
            continue
        ctx = _text(container)
        found = _dates(ctx)
        if len(found) != 1:
            continue
        others = {u for x in container.find_all("a", href=True)
                  if (u := _link_url(x, page_url)) and u != url and not GENERIC_RE.match(_clean(x.get_text(" ")))}
        if others:
            continue
        # 標題的可信度：連結文字本身（2）＞區塊裡的小標（1）＞區塊文字（0）；同一篇有好幾個連結，取最可信的
        own_title = "" if (not own or GENERIC_RE.match(own) or DATE_RE.fullmatch(own)) else _strip(own)
        heading = _strip(_heading(container))
        if own_title and len(own_title) <= MAX_TITLE:
            rank, title = 2, own_title
        elif heading:  # 連結是「看更多」或圖片，或連結把標題和摘要包在一起
            rank, title = 1, heading
        else:
            rank, title = 0, (own_title or _strip(ctx))
        title = FIELDS_RE.split(title, 1)[0].strip()
        title = title[:MAX_TITLE]
        if len(title) < 4 or LABEL_RE.match(title):  # 只有「活動訊息」這種分類名
            continue
        # 摘要不收別的連結的字（「線上捐款」「分享」這類按鈕）
        elsewhere = [_clean(x.get_text(" ")) for x in container.find_all("a", href=True)
                     if urljoin(page_url, x["href"]).split("#", 1)[0] != url]
        summary = _strip(ctx, own if rank == 2 else "", title, *elsewhere)
        # 區塊裡一堆按鈕（捐款、分享）的，摘要多半是按鈕字，不放
        if len(summary) < 10 or len(container.find_all(["a", "button"])) > MAX_BLOCK_LINKS:
            summary = ""
        summary = summary[:SUMMARY_LEN]
        # 網頁裡偶爾夾著 NUL 字元，PostgreSQL 文字欄位收不下（2026-11-30 正式站第一輪整批中斷）
        post = Post(_no_nul(title), _no_nul(url), next(iter(found)), _no_nul(summary), _no_nul(page_url))
        if url not in ranks or rank > ranks[url]:
            posts[url], ranks[url] = post, rank
    return list(posts.values())


def recent(posts: Iterable[Post], today: date, limit: int = MAX_POSTS) -> list[Post]:
    """近 12 個月（不收未來的日期，容許差一天的時區）、新到舊，同網址只留一則，最多 limit 則。"""
    since = today - timedelta(days=WINDOW_DAYS)
    seen: set[str] = set()
    out = []
    for p in sorted(posts, key=lambda p: p.published_on, reverse=True):
        # 同一篇放在兩個網址（活動頁＋消息頁）：同標題只留一則
        if not (since <= p.published_on <= today + timedelta(days=1)) or p.url in seen or p.title in seen:
            continue
        seen.update((p.url, p.title))
        out.append(p)
    return out[:limit]


@dataclass
class Result:
    social: dict[str, str] = field(default_factory=dict)
    youtube_channel_id: str = ""
    posts: list[Post] = field(default_factory=list)
    pages: list[str] = field(default_factory=list)


def collect(client: PoliteClient, website: str, today: date) -> Result | None:
    """讀官網首頁、最多兩個「最新消息」列表頁（首頁沒有社群連結時再讀聯絡頁），整理成 Result。
    首頁打不開、被 robots.txt 擋、或轉到別的網站（臉書之類）回 None。"""
    if not is_crawlable_site(website):
        return None
    robots = _Robots(client, website)
    if not robots.allowed(website):
        return None
    try:
        resp = client.get(website)
    except Exception as exc:
        log.info("orgposts: skip %s (%s)", website, exc)
        return None
    if "html" not in resp.headers.get("content-type", "html"):
        return None
    home = str(resp.url)
    if _host(home) != _host(website) and not is_crawlable_site(home):
        return None
    result = Result(pages=[home])
    result.social = social_links(resp.text, home)
    lists = list_links(resp.text, home)
    posts = parse_posts(resp.text, home, skip=lists)
    for url in lists[:MAX_LIST_PAGES]:
        if not robots.allowed(url):
            continue
        try:
            page = client.get(url)
        except Exception as exc:
            log.info("orgposts: skip %s (%s)", url, exc)
            continue
        if "html" not in page.headers.get("content-type", "html"):
            continue
        result.pages.append(str(page.url))
        posts += parse_posts(page.text, str(page.url), skip=lists)
        for platform, link in social_links(page.text, str(page.url)).items():
            result.social.setdefault(platform, link)
    if len(result.social) < 3 and (contact := contact_link(resp.text, home)) and robots.allowed(contact):
        try:
            page = client.get(contact)
            result.pages.append(str(page.url))
            for platform, link in social_links(page.text, str(page.url)).items():
                result.social.setdefault(platform, link)
        except Exception as exc:
            log.info("orgposts: skip %s (%s)", contact, exc)
    result.posts = recent(posts, today, limit=CANDIDATES)
    if yt := result.social.get("youtube"):
        result.youtube_channel_id = resolve_youtube_channel(client, yt)
    return result
