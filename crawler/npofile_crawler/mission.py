"""組織官網：成立宗旨與一句話介紹（LK-54）。

從官網首頁找「關於我們／宗旨／緣起／理念」這類同站連結，最多讀 MAX_ABOUT_PAGES 頁；找官網與禮貌爬取沿用
orgsite（LK-17：同一套 is_crawlable_site、robots.txt）。每頁先找「宗旨／使命／理念」標題底下那一段，
沒有再找寫著「本會／本基金會…致力」的段落，都沒有才用首頁的 meta description。

一句話介紹（40 字內）：給了 summarizer（ClaudeSummarizer，要 ANTHROPIC_API_KEY）就請 Claude 濃縮，
沒給或 Claude 失敗就取原文第一句（first_sentence）。

Item 種類：
- mission：{text, summary, summary_method: claude | first_sentence, page_url}；external_id 固定 "mission"
"""

from __future__ import annotations

import hashlib
import html as htmllib
import json
import logging
import re
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from urllib.parse import unquote, urljoin, urlparse

from bs4 import BeautifulSoup

from .http import PoliteClient
from .items import Item
from .orgsite import _clean, _host, _Robots, is_crawlable_site, same_site

log = logging.getLogger(__name__)

SOURCE_NAME = "組織官網（成立宗旨）"
MAX_ABOUT_PAGES = 4
MAX_TEXT = 1000
SUMMARY_MAX = 40
MIN_TEXT = 15

# 要點進去看的連結（分數高的先讀）
ABOUT_PATTERNS = (
    (3, re.compile(r"宗旨|使命|理念|緣起|成立目的|mission", re.I)),
    (2, re.compile(r"關於|簡介|介紹|認識|沿革|願景|about|who-?we-?are|intro|vision", re.I)),
)
# 段落標題：底下那一段就是宗旨
HEAD_RE = re.compile(r"(?:成立)?宗旨|使命|理念|緣起|成立目的|設立目的|mission", re.I)
# 同一行「宗旨：……」
INLINE_RE = re.compile(r"(?:成立宗旨|本會宗旨|宗旨|使命|理念|成立目的|設立目的)\s*[:：為是]\s*(.{%d,})" % MIN_TEXT)
# 沒有標題時，像在介紹自己的段落
SELF_RE = re.compile(r"本會|本協會|本基金會|本學會|本中心|我們|致力|宗旨|成立於|創立於|服務")
# 不是在講組織在做什麼的段落
NOISE_RE = re.compile(r"版權|copyright|cookie|隱私|地址|電話|傳真|e-?mail|統一編號|捐款專線|劃撥|帳號|登入|訂閱|瀏覽人次", re.I)
# 官網公告與客服文字（LK-87）：「若接到請打 165 反詐騙…☎ 03-…」、商品「出貨前…退換貨」。
# 只列這幾種寫法：「反詐騙聯盟」這種以防詐為宗旨的組織，介紹裡會有「詐騙」但不會叫人打 165。
JUNK_RE = re.compile(r"☎|打\s*165|出貨|退換貨|訂單|購物車")
DROP_TAGS = ("script", "style", "noscript", "nav", "footer", "form", "aside", "iframe", "svg")
# <header> 只刪頁首那種；主文（<main>／<article>）裡的 <header> 常放標題＋引言，有的網站把宗旨整段寫在裡面（LK-103）
CONTENT_TAGS = ("main", "article")
HEAD_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "dt", "th", "legend")
BLOCK_TAGS = ("p", "div", "li", "dd", "td", "section", "article", "span")
SENTENCE_END = "。！？!?；;\n"


@dataclass(frozen=True)
class Mission:
    text: str
    page_url: str


def about_links(html: str, page_url: str) -> list[str]:
    """首頁上要點進去看的同站連結，分數高的在前；同分照出現順序。"""
    soup = BeautifulSoup(html, "html.parser")
    scored: dict[str, tuple[int, int]] = {}
    for i, a in enumerate(soup.find_all("a", href=True)):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        url = urljoin(page_url, href).split("#", 1)[0]
        if not same_site(url, page_url) or url.rstrip("/") == page_url.rstrip("/"):
            continue
        if re.search(r"\.(?:pdf|docx?|xlsx?|jpe?g|png|zip)$", urlparse(url).path, re.I):
            continue
        text = _clean(" ".join([a.get_text(" "), a.get("title", "")]))
        if len(text) > 30:  # 一整段文章裡的連結，不是選單
            text = ""
        hay = f"{text} {unquote(urlparse(url).path)}"
        score = next((s for s, p in ABOUT_PATTERNS if p.search(hay)), 0)
        if score and (url not in scored or scored[url][0] < score):
            scored[url] = (score, scored.get(url, (0, i))[1])
    return [u for u, _ in sorted(scored.items(), key=lambda kv: (-kv[1][0], kv[1][1]))]


def _menu_like(text: str) -> bool:
    """「認識創世 創世故事 創世宗旨 組織架構 …」：一串短詞，是選單不是一段話。"""
    words = text.split()
    return len(words) >= 5 and sum(map(len, words)) / len(words) < 7


def _link_heavy(el) -> bool:
    """大部分的字都是連結（選單、相關文章列表）。"""
    total = len(_clean(el.get_text(" ")))
    linked = sum(len(_clean(a.get_text(" "))) for a in el.find_all("a"))
    return total > 0 and linked / total > 0.5


def _usable(text: str) -> bool:
    return len(text) >= MIN_TEXT and not NOISE_RE.search(text) and not JUNK_RE.search(text) and not _menu_like(text)


def _after_heading(head) -> str:
    """標題後面的文字：同一層往後讀，讀到下一個標題或夠長就停；標題自己在一段裡（「宗旨：…」）就取那一段。"""
    parent = head.parent
    if parent is not None and parent.name in ("p", "li", "dd", "td"):
        label = _clean(head.get_text(" "))
        rest = _clean(parent.get_text(" ")).split(label, 1)[-1].lstrip(" :：")
        if _usable(rest):
            return rest
    parts: list[str] = []
    inside = set(map(id, head.descendants))
    for sib in head.find_all_next(limit=60):
        if id(sib) in inside:
            continue
        if sib.name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            if parts:
                break
            continue
        if sib.name not in ("p", "li", "dd", "td", "div", "span"):
            continue
        if sib.find(["p", "li", "dd", "div"]):  # 外層容器：讓裡面那幾段自己被讀
            continue
        if _link_heavy(sib):
            continue
        text = _clean(sib.get_text(" "))
        if parts and any(text in p for p in parts):  # span 在已讀過的 p 裡
            continue
        if not text or text in parts:
            continue
        if NOISE_RE.search(text) or JUNK_RE.search(text):
            break
        if parts and len(text) < 15 and not re.search(r"[，。；、,.;]", text):
            break  # 段落後面的短字（「立即參加」按鈕、沒用 h 標籤的小標題）：宗旨段落到此為止
        parts.append(text)
        if sum(len(p) for p in parts) >= 300:
            break
    return _clean(" ".join(parts))


def extract(html: str) -> str | None:
    """一頁裡的宗旨原文；找不到回 None。"""
    text = _extract(html)
    if text is None:
        return None
    # 有些網站把實體字元多跳脫一次（&amp;nbsp;），解析後還留著「&nbsp」
    return _clean(htmllib.unescape(text))[:MAX_TEXT] or None


def _extract(html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    description = _clean(meta.get("content", "")) if meta else ""
    for tag in soup.find_all(DROP_TAGS):
        tag.decompose()
    for tag in soup.find_all("header"):
        if tag.find_parent(CONTENT_TAGS) is None:
            tag.decompose()
    # 1. 「宗旨」「使命」標題底下那一段
    for head in soup.find_all(HEAD_TAGS):
        label = _clean(head.get_text(" "))
        if not label or len(label) > 20 or not HEAD_RE.search(label):
            continue
        text = _after_heading(head)
        if _usable(text):
            return text[:MAX_TEXT]
    # 2. 同一段裡寫「宗旨：……」
    for block in soup.find_all(BLOCK_TAGS):
        if block.find(BLOCK_TAGS):
            continue
        m = INLINE_RE.search(_clean(block.get_text(" ")))
        if m and _usable(m.group(1)):
            return m.group(1)[:MAX_TEXT]
    # 3. 像在介紹自己的段落（夠長、不是頁尾資訊）
    for p in soup.find_all(["p", "div"]):
        if p.find(["p", "div"]) or _link_heavy(p):
            continue
        text = _clean(p.get_text(" "))
        if 30 <= len(text) and SELF_RE.search(text) and _usable(text):
            return text[:MAX_TEXT]
    # 4. 首頁的 meta description
    if len(description) >= 20 and _usable(description):
        return description[:MAX_TEXT]
    return None


LABEL_RE = re.compile(r"^(?:(?:本會|本協會|本基金會)?(?:成立)?(?:宗旨|使命|理念|緣起)\s*[:：]\s*|關於\S{1,10}\s+)")


def first_sentence(text: str, limit: int = SUMMARY_MAX) -> str:
    """原文第一句（沒設金鑰時的一句話介紹）；超過 limit 字截斷、補「…」。"""
    text = LABEL_RE.sub("", _clean(text))
    cut = next((i for i, ch in enumerate(text) if ch in SENTENCE_END), len(text))
    sentence = text[:cut].strip(" ，,、")
    if len(sentence) > limit:
        sentence = sentence[: limit - 1].rstrip(" ，,、") + "…"
    return sentence


INTRO_LINES = 3
INTRO_LINE_MAX = 45

PROMPT = """以下是「{name}」的自我介紹或成立宗旨（來源：{origin}）。請幫一般捐款人整理成好懂的介紹，只根據原文，不要加原文沒有的事。

回 JSON：
- about_org：原文真的是在介紹這個組織（宗旨、使命、在做什麼）就是 true；是新聞、單一活動公告、募款文案、網站說明或看不出組織在做什麼就是 false
- summary：一句話（不超過 {limit} 個中文字），說這個組織在做什麼、幫助誰；不要用組織名稱開頭
- intro：{lines} 行以內、每行不超過 {line_max} 個中文字，依序講「想達成什麼（願景、使命）」「主要做哪些事」「幫助誰、在哪裡」；不要重複 summary 那句話，用白話，不用條列符號；原文沒寫到的那一項就整行省略，不要寫「原文未說明」這類句子
about_org 是 false 時 summary 留空、intro 給空陣列。

原文：
{text}"""

SCHEMA = {
    "type": "object",
    "properties": {
        "about_org": {"type": "boolean"},
        "summary": {"type": "string"},
        "intro": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["about_org", "summary", "intro"],
    "additionalProperties": False,
}

BULLET_RE = re.compile(r"^(?:[-•・*]|\d{1,2}[.、）)]|[一二三四五][、.])\s*")
NOT_ABOUT = "not_about"  # Claude 判斷原文不是在介紹組織：這一筆不產生介紹
# 寫給整理的人看、不是給捐款人看的句子（「原文未說明服務地區」）：整行不要
META_RE = re.compile(r"原文(?:未|沒有|並未|中未|無)")


def drop_meta(line: str) -> str:
    """拿掉一行裡「原文未說明…」那一小句；整行都是就回空字串。"""
    if not META_RE.search(line):
        return line
    parts = re.split(r"(?<=[；;，,。])", line)
    kept = "".join(p for p in parts if not META_RE.search(p))
    return kept.rstrip("；;，,。 ")


def build_prompt(name: str, text: str, origin: str = "組織官網") -> str:
    return PROMPT.format(name=name, origin=origin, limit=SUMMARY_MAX, lines=INTRO_LINES, line_max=INTRO_LINE_MAX,
                         text=text[:MAX_TEXT])


def _loads(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        raw = json.loads(m.group(0) if m else text)
    except (ValueError, TypeError):
        return None
    return raw if isinstance(raw, dict) else None


def check(raw) -> dict | str | None:
    """Claude 的回覆 → {"summary", "intro": [行…]}；判斷不是介紹回 NOT_ABOUT；格式不對、太長回 None（改取第一句）。
    舊介面只回一句話字串也收。"""
    if isinstance(raw, str):
        raw = {"about_org": True, "summary": raw, "intro": []}
    if not isinstance(raw, dict):
        return None
    if raw.get("about_org") is False:
        return NOT_ABOUT
    summary = _clean(str(raw.get("summary") or "")).strip("「」\"' ")
    if not summary or len(summary) > SUMMARY_MAX + 5:
        return None
    lines = []
    for line in raw.get("intro") or []:
        line = BULLET_RE.sub("", _clean(str(line))).strip("「」\"' ")
        line = drop_meta(line)
        if not line:
            continue
        if len(line) > INTRO_LINE_MAX + 10:  # 一行太長：整段不採用（不截斷，避免斷在半句）
            return None
        lines.append(line)
    return {"summary": summary, "intro": lines[:INTRO_LINES]}


class ClaudeSummarizer:
    """走 API（ANTHROPIC_API_KEY）。summarizer(組織名稱, 原文, 來源) → check() 的結果；出錯回 None，不中斷爬蟲。"""

    method = "claude"

    def __init__(self, client=None, model: str = "claude-haiku-5-5", max_calls: int | None = None):
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client = client
        self.model = model
        self.max_calls = max_calls
        self.calls = 0

    def __call__(self, name: str, text: str, origin: str = "組織官網"):
        if self.max_calls is not None and self.calls >= self.max_calls:
            return None
        self.calls += 1
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=600,
                messages=[{"role": "user", "content": build_prompt(name, text, origin)}],
                output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
            )
        except Exception as exc:  # 金鑰錯、額度用完：這一筆改用第一句
            log.warning("mission: summary failed for %s: %s", name, exc)
            return None
        if response.stop_reason == "refusal":
            return None
        text_out = next((b.text for b in response.content if b.type == "text"), "")
        raw = _loads(text_out)
        return check(raw if raw is not None else text_out)


class ClaudeCodeSummarizer:
    """用這台機器上登入的 Claude Code（`claude -p`，走 CLAUDE_CODE_OAUTH_TOKEN 訂閱帳號），跟 LK-59 同一套做法：
    不開任何工具、不載入設定檔與 MCP、在空的暫存資料夾裡跑，原文裡藏的指令沒有東西可用。"""

    method = "claude"

    def __init__(self, command: str = "claude", model: str = "claude-haiku-5-5", timeout: int = 180,
                 max_calls: int | None = None, run=None):
        self.command = command
        self.model = model
        self.timeout = timeout
        self.max_calls = max_calls
        self.run = run or subprocess.run
        self.calls = 0

    def args(self) -> list[str]:
        return [
            self.command, "-p",
            "--output-format", "json",
            "--json-schema", json.dumps(SCHEMA),
            "--model", self.model,
            "--tools", "",
            "--strict-mcp-config", "--setting-sources", "",
            "--no-session-persistence",
        ]

    def __call__(self, name: str, text: str, origin: str = "組織官網"):
        if self.max_calls is not None and self.calls >= self.max_calls:
            return None
        self.calls += 1
        with tempfile.TemporaryDirectory(prefix="npofile-mission-") as folder:
            try:
                proc = self.run(self.args(), cwd=folder, input=build_prompt(name, text, origin), capture_output=True,
                                text=True, encoding="utf-8", timeout=self.timeout)
            except (OSError, subprocess.TimeoutExpired) as exc:
                log.warning("mission: claude CLI failed for %s: %s", name, exc)
                return None
        try:
            out = json.loads(proc.stdout)
        except (ValueError, TypeError):
            log.warning("mission: claude CLI exit %s for %s: %s", proc.returncode, name, (proc.stderr or proc.stdout or "")[-300:])
            return None
        if out.get("is_error") or proc.returncode != 0:
            log.warning("mission: claude CLI error for %s: %s", name, str(out.get("result"))[:300])
            return None
        raw = out.get("structured_output")
        return check(raw if isinstance(raw, dict) else _loads(out.get("result") or ""))


Summarizer = Callable[..., "dict | str | None"]


def summarize(name: str, text: str, summarizer: Summarizer | None, origin: str = "組織官網"):
    """（一句話介紹, 幾行介紹, 摘要方式）；Claude 判斷不是在介紹組織回 None（這一筆不產生介紹）。"""
    if summarizer is not None:
        out = summarizer(name, text, origin)
        out = out if out == NOT_ABOUT else check(out)
        if out == NOT_ABOUT:
            return None
        if out:
            return out["summary"], out["intro"], getattr(summarizer, "method", "claude")
    return first_sentence(text), [], "first_sentence"


def text_hash(text: str) -> str:
    return hashlib.sha1(_clean(text).encode("utf-8")).hexdigest()[:20]


def discover(client: PoliteClient, website: str) -> Mission | None:
    """首頁＋最多 MAX_ABOUT_PAGES 個關於頁；關於頁找得到就用關於頁的，都沒有才用首頁自己的。"""
    robots = _Robots(client, website)
    if not robots.allowed(website):
        return None
    try:
        resp = client.get(website)
    except Exception as exc:
        log.info("mission: skip %s (%s)", website, exc)
        return None
    if "html" not in resp.headers.get("content-type", "html"):
        return None
    home_url = str(resp.url)
    if _host(home_url) != _host(website) and not is_crawlable_site(home_url):
        return None  # 首頁轉到臉書之類
    home_html = resp.text
    for url in about_links(home_html, home_url)[:MAX_ABOUT_PAGES]:
        if not robots.allowed(url):
            continue
        try:
            page = client.get(url)
        except Exception as exc:
            log.info("mission: skip %s (%s)", url, exc)
            continue
        if "html" not in page.headers.get("content-type", "html"):
            continue
        text = extract(page.text)
        if text:
            return Mission(text, str(page.url))
    text = extract(home_html)
    return Mission(text, home_url) if text else None


ORIGIN_LABELS = {"registry": "主管機關名冊", "twnpos": "台灣公益資訊中心會員頁", "website": "組織官網",
                 "five_ten": "台灣一起夢想公益協會的機構頁"}
TWNPOS_SOURCE = "台灣公益資訊中心（會員介紹）"


def _item(ubn: str, name: str, text: str, origin: str, source_name: str, url: str, summarizer, website: str = "") -> Item | None:
    picked = summarize(name, text, summarizer, ORIGIN_LABELS.get(origin, origin)) if text else None
    if picked is None and not website:
        return None  # Claude 判斷不是在介紹組織，也沒有官網要補
    data = {"origin": origin, "source_name": source_name, "page_url": url, "website": website}
    if picked is not None:
        summary, intro, method = picked
        data.update({"text": text, "summary": summary, "intro": intro, "summary_method": method})
    return Item("mission", ubn, data, source_url=url, external_id="mission")


def twnpos_raw(client: PoliteClient, orgs: Iterable[tuple[str, str]]) -> Iterator[tuple[str, str, str, str, str]]:
    """台灣公益資訊中心（自律聯盟）會員頁：（統編, 名稱, 介紹原文, 官方網站, 會員頁網址）；名稱對不到組織的跳過。"""
    from . import twnpos
    from .grants import OrgMatcher

    matcher = OrgMatcher(orgs)
    for m in twnpos.list_members(client):
        hit = matcher.match(m.name)
        if hit is None or hit[1]:
            continue
        try:
            website, text = twnpos.member_profile(client, m)
        except Exception as exc:  # 一頁壞掉不影響其他會員
            log.warning("mission: twnpos %s failed: %s", m.name, exc)
            continue
        if website and not is_crawlable_site(website):
            website = ""
        yield hit[0], m.name, text[:MAX_TEXT], website, f"{twnpos.SITE}/team/{m.id}"


def fetch(client: PoliteClient, limit: int | None = None, mission_targets: Iterable[tuple[str, str, str]] = (),
          summarizer: Summarizer | None = None, mission_seen: Mapping[str, str] | None = None,
          mission_raw: Iterable[Mapping[str, str]] = (), orgs: Iterable[tuple[str, str]] | None = None) -> Iterator[Item]:
    """三種來源依序做，同一個組織前面的有了，後面就不再找（LK-65）：
    1. mission_raw：主管機關名冊的宗旨 {ubn, name, text, source_name, source_url}，不用上網，直接整理
    2. orgs（給了才做）：台灣公益資訊中心會員頁的介紹與官方網站，用名稱對組織
    3. mission_targets：（統編, 名稱, 官網）到官網找關於頁（LK-54）
    limit 算組織數。mission_seen：{統編: 上次整理過的原文 text_hash}；原文沒變就不再整理、不再送出。"""
    seen = mission_seen or {}
    handled: set[str] = set()
    done = 0

    def room() -> bool:
        return limit is None or done < limit

    for row in mission_raw:
        if not room():
            return
        ubn, text = row["ubn"], _clean(row.get("text") or "")[:MAX_TEXT]
        if len(text) < MIN_TEXT:
            continue
        handled.add(ubn)
        if seen.get(ubn) == text_hash(text):
            continue
        done += 1
        item = _item(ubn, row["name"], text, "registry", row.get("source_name", ""), row.get("source_url", ""), summarizer)
        if item:
            yield item
    if orgs is not None:
        try:
            members = list(twnpos_raw(client, orgs))
        except Exception as exc:  # 會員清單整個拿不到：只做官網
            log.warning("mission: twnpos list failed: %s", exc)
            members = []
        for ubn, name, text, website, url in members:
            if not room():
                return
            if ubn in handled:
                continue
            usable = len(text) >= MIN_TEXT
            if usable:
                handled.add(ubn)
            if usable and seen.get(ubn) == text_hash(text):
                text = ""  # 介紹整理過了；官網還是送（ingest 只補空白的）
            if not text and not website:
                continue
            done += 1
            item = _item(ubn, name, text if usable else "", "twnpos", TWNPOS_SOURCE, url, summarizer, website)
            if item:
                yield item
    for ubn, name, website in mission_targets:
        if not room():
            return
        if ubn in handled or not is_crawlable_site(website):
            continue
        done += 1
        try:
            found = discover(client, website)
        except Exception as exc:  # 某個網站整個掛掉不影響其他組織
            log.warning("mission: %s %s failed: %s", ubn, website, exc)
            continue
        if found is None or seen.get(ubn) == text_hash(found.text):
            continue
        item = _item(ubn, name, found.text, "website", SOURCE_NAME, found.page_url, summarizer)
        if item:
            yield item
