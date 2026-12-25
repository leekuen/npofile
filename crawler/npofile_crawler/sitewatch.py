"""組織官網有沒有換人（LK-317）：網域過期後常被別人拿去用（賭博、藥品、網域商頁面），本站卻照樣放連結、照樣抓內容。

每個官網只讀首頁，分成五類：
- suspect 疑似換人：找不到組織名稱，而且有賭博、出售、停放或封鎖字樣（錯誤頁上寫著網域已封鎖也算）
- review  待看：找不到組織名稱但沒有上述字樣；或名稱還在、但賭博字樣很多（疑似被植入廣告）
- dns     網域查不到：只認「沒有這個名稱」，暫時解析失敗不算
- unreadable 讀不到：擋機器人、逾時、錯誤頁、內文太短，看不出是誰的，不下判斷
- ok      找得到組織名稱

只憑關鍵字不能判定：都市改革組織的首頁在談博弈政策；只憑全名也不能：樂扶、香園的官網寫的是另一種名稱。
所以名稱比對放寬（mentions_name），字樣只在找不到名稱時才算數。這裡只判斷，要不要停止顯示與抓取由伺服器決定。
"""

from __future__ import annotations

import html as htmllib
import logging
import re
import socket
import ssl
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from .http import PoliteClient
from .orgsite import _host, _Robots, _same_org_site, is_challenge
from .websites import name_variants

log = logging.getLogger(__name__)

SUSPECT, REVIEW, DNS, UNREADABLE, OK = "suspect", "review", "dns", "unreadable", "ok"

TIMEOUT = 15.0
MAX_HTML_BYTES = 3 * 1024 * 1024
HEAD_TEXT = 3000  # 出售、停放頁的字樣都在最前面；整頁找會碰到正常網站頁尾的「Powered by GoDaddy」
MIN_CJK = 30  # 內文至少要有這麼多中文字、或 MIN_TEXT 個字元，才看得出是誰的網站
MIN_TEXT = 400
SHORT_TEXT = 600
INJECTED_GAMBLING = 10  # 名稱還在時，賭博字樣到這個數才列（談博弈政策的首頁 5 次、被植入廣告的 17 次）

GAMBLING_RE = re.compile(
    r"togel|slot ?(?:online|gacor|88)|gacor|\bcasino|娛樂城|百家樂|老虎機|博弈|博彩|投注|bet365|線上賭|六合彩|"
    r"成人(?:影片|視頻)|無碼|\bporn|\bviagra|威尼斯人|pg电子|电子游戏平台|棋牌|开云|澳门", re.I)
# 只在找不到組織名稱時才看：簡體的體育投注站、印尼的彩票站（天富注册、6686体育、KASKUSTOTO）。
# 有名稱的正常網站也會寫「体育」「注册」（簡體版頁面），所以不拿來判斷被植入廣告
GAMBLING_UNNAMED_RE = re.compile(
    GAMBLING_RE.pattern + r"|体育|注册|开户|彩票|球迷|\b\w*toto\b|\bsitus\b|\bbandar\b|\bjudi\b", re.I)
PARKED_RE = re.compile(
    r"domain (?:is|may be) for sale|buy this domain|this domain (?:has|is|was)\b|recently registered|"
    r"parked (?:free|domain)|hugedomains|\bafternic|域名出售|网域出售|網域(?:出售|已過期)|網域已經?遭到?封鎖|"
    r"domain (?:has )?expired|account (?:has been )?suspended|お名前\.com", re.I)
# 畫面靠程式碼產生的停放頁，內文幾乎是空的，要看原始碼
PARKED_RAW_RE = re.compile(r"""["'/]/?lander["'?]|sedoparking|parkingcrew|bodis\.com|hugedomains|//(?:www\.)?dan\.com|buy this domain""", re.I)

# 其他防護服務的驗證頁（Cloudflare 的由 orgsite.is_challenge 判斷）
CHALLENGE_TITLE_RE = re.compile(r"機器人|not a bot|captcha|crowdsec|challenge|security check|are you (?:a )?(?:human|robot)", re.I)

# 核心名稱：拿掉法人類別、縣市、通用詞，剩下的字才認得出是哪個組織
_GENERIC_RE = re.compile(
    r"財團法人|社團法人|中華民國|社會福利|慈善|事業|基金會|協會|文教|教育|臺灣|臺北市|新北市|桃園市|臺中市|臺南市|高雄市|"
    r"[^一-鿿]|[一-鿿]{1,2}[縣市]|私立|關懷|促進|發展|總會|學會|服務|附設|天主教|基督教")
_CJK_RE = re.compile(r"[一-鿿]")
_CHARSET_RE = re.compile(rb"""charset\s*=\s*["']?([\w-]+)""", re.I)


@dataclass(frozen=True)
class Page:
    """讀首頁的結果。error：dns、unreadable，讀得到（包括錯誤頁）是空字串。"""

    status: int = 0
    final_url: str = ""
    html: str = ""
    error: str = ""
    note: str = ""


@dataclass(frozen=True)
class Verdict:
    kind: str
    reason: str
    title: str = ""
    final_url: str = ""
    named: bool = False  # 首頁找得到組織名稱


# ── 讀首頁 ──


def _decode(resp: httpx.Response) -> str:
    """照標頭、再照頁面自己寫的編碼：舊網站常只在 <meta> 寫 big5，照 UTF-8 讀會整頁亂碼、變成找不到名稱。"""
    data = resp.content
    found = _CHARSET_RE.search(data[:3000])
    for enc in (resp.charset_encoding, found and found[1].decode("ascii", "ignore"), "utf-8"):
        if enc:
            try:
                return data.decode("big5hkscs" if enc.lower() == "big5" else enc, "replace")
            except LookupError:
                continue
    return data.decode("utf-8", "replace")


_NO_SUCH_NAME = {getattr(socket, n) for n in ("EAI_NONAME", "EAI_NODATA") if hasattr(socket, n)} | {-2, -5, 11001, 11004}


def _chain(exc: BaseException) -> Iterator[BaseException]:
    """這個例外與引發它的每一層。"""
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        yield cur
        seen.add(id(cur))
        cur = cur.__cause__ or cur.__context__


def bad_certificate(exc: BaseException) -> bool:
    return any(isinstance(e, ssl.SSLCertVerificationError) for e in _chain(exc))


def name_not_found(exc: BaseException, website: str) -> bool:
    """這個官網的網域不存在。暫時解析失敗（EAI_AGAIN）、連不上、轉去的另一個網域不存在都不算。"""
    try:
        asked = exc.request.url.host  # type: ignore[attr-defined]
    except (AttributeError, RuntimeError):
        asked = ""
    if asked and asked.lower() != (urlparse(website).hostname or "").lower():
        return False
    found = next((e for e in _chain(exc) if isinstance(e, socket.gaierror)), None)
    return found is not None and found.errno in _NO_SUCH_NAME


BAD_CERT = "憑證有問題"


def read_home(client: PoliteClient, website: str) -> Page:
    try:
        robots = _Robots(client, website)
        if isinstance(robots.error, httpx.HTTPStatusError):  # 伺服器出錯：有回應，網域是在的（LK-338）
            resp = robots.error.response
            return Page(resp.status_code, str(resp.url), error=UNREADABLE, note=f"規則檔讀不到（{resp.status_code}）")
        if robots.error is not None:  # 連不上：網域不存在、憑證有問題照下面分
            raise robots.error
        if not robots.allowed(website):
            return Page(error=UNREADABLE, note="robots.txt 不允許")
        try:
            resp = client.get(website, max_bytes=MAX_HTML_BYTES)
        except httpx.HTTPStatusError as exc:
            resp = exc.response
        if is_challenge(resp):
            return Page(resp.status_code, str(resp.url), error=UNREADABLE, note="機器人驗證頁")
        if "html" not in resp.headers.get("content-type", "html"):
            return Page(resp.status_code, str(resp.url), error=UNREADABLE, note="不是網頁")
        return Page(resp.status_code, str(resp.url), _decode(resp))
    except Exception as exc:  # 一個網站出錯不影響其他
        if name_not_found(exc, website):
            return Page(error=DNS, note="查不到這個網域")
        log.info("sitewatch: %s %s", website, exc)
        if bad_certificate(exc):
            return Page(error=UNREADABLE, note=BAD_CERT)
        return Page(error=UNREADABLE, note=f"讀不到（{type(exc).__name__}）")


def _read_host(min_interval: float, urls: list[str]) -> list[tuple[str, Page]]:
    with PoliteClient(min_interval=min_interval, timeout=TIMEOUT, retries=1) as client:
        out = {u: read_home(client, u) for u in urls}
    # 網域被封鎖、停放的頁面常用無效憑證：不驗證憑證再讀一次。只拿來判斷是誰的網站，不採用上面的資料
    if again := [u for u, page in out.items() if page.note == BAD_CERT]:
        with PoliteClient(min_interval=min_interval, timeout=TIMEOUT, retries=1, verify_tls=False) as client:
            out.update((u, read_home(client, u)) for u in again)
    return list(out.items())


def read_all(websites: Iterable[str], workers: int = 8, min_interval: float = 1.0) -> Iterator[tuple[str, Page]]:
    """同時讀好幾個網站；同一個主機的網址排在一起、每秒最多一個請求，同一個網址只讀一次。"""
    hosts: dict[str, list[str]] = {}
    for url in dict.fromkeys(websites):
        hosts.setdefault(_host(url), []).append(url)
    with ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="sitewatch") as pool:
        for fut in as_completed([pool.submit(_read_host, min_interval, urls) for urls in hosts.values()]):
            yield from fut.result()


# ── 判斷 ──


def _norm(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).replace("台", "臺").lower()


def _visible(html: str) -> str:
    text = re.sub(r"<(script|style|noscript)\b.*?</\1\s*>|<!--.*?-->", " ", html, flags=re.S | re.I)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def _title(html: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    return re.sub(r"\s+", " ", htmllib.unescape(m[1])).strip() if m else ""


def mentions_name(html: str, visible: str, name: str, aliases: Iterable[str] = ()) -> bool:
    """首頁有沒有這個組織的名稱：全名、簡稱、別名任一個出現；或核心名稱的兩字片段命中一半以上。
    中文名稱連標籤屬性一起找（圖片替代文字、描述）；英文縮寫只看畫面上的字，免得對到程式碼。"""
    raw, shown = _norm(htmllib.unescape(html)), _norm(visible)
    for n in {_norm(v) for v in (name, *name_variants(name), *aliases)}:
        if _CJK_RE.search(n):
            if len(n) >= 2 and n in raw:
                return True
        elif len(n) >= 3 and n in shown:
            return True
    full = name.replace("台", "臺")
    core = _GENERIC_RE.sub("", full)
    keys = [core[i:i + 2] for i in range(len(core) - 1)] or [_norm(full)[-6:]]
    return sum(k in raw for k in keys) >= max(1, len(keys) * 0.5)


def judge(page: Page, website: str, name: str, aliases: Iterable[str] = ()) -> Verdict:
    if page.error:
        return Verdict(page.error, page.note, final_url=page.final_url)
    visible, title = _visible(page.html), _title(page.html)
    text = f"{title} {visible}".replace("台", "臺")
    named = mentions_name(page.html, text, name, aliases)
    moved = bool(page.final_url) and not _same_org_site(page.final_url, website)

    def out(kind: str, reason: str) -> Verdict:
        if moved and kind != OK:
            reason += f"；網址轉到 {_host(page.final_url)}"
        return Verdict(kind, reason, title[:200], page.final_url, named)

    parked = PARKED_RE.search(text[:HEAD_TEXT]) or (len(visible) < SHORT_TEXT and PARKED_RAW_RE.search(page.html))
    if parked and not named:
        return out(SUSPECT, f"找不到組織名稱，頁面有網域出售、停放或封鎖字樣「{parked[0].strip()}」")
    if page.status != 200:
        return out(UNREADABLE, f"網站回應 {page.status}")
    hits = [m[0] for m in GAMBLING_RE.finditer(text)]
    words = "、".join(list(dict.fromkeys(hits))[:3])
    if named:
        if len(hits) >= INJECTED_GAMBLING:
            return out(REVIEW, f"有組織名稱，但賭博字樣出現 {len(hits)} 次（{words}），可能被植入廣告")
        return out(OK, "")
    hits = [m[0] for m in GAMBLING_UNNAMED_RE.finditer(text)]
    words = "、".join(list(dict.fromkeys(hits))[:3])
    if len(hits) >= 2 or GAMBLING_RE.search(title):
        return out(SUSPECT, f"找不到組織名稱，賭博或色情字樣出現 {len(hits)} 次（{words}）")
    if CHALLENGE_TITLE_RE.search(title):
        return out(UNREADABLE, "機器人驗證頁")
    if len(_CJK_RE.findall(visible)) < MIN_CJK and len(visible) <= MIN_TEXT:
        return out(UNREADABLE, "首頁文字太少，看不出是誰的網站")
    return out(REVIEW, "首頁找不到組織名稱")
