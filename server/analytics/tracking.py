"""把前台送來的一次瀏覽整理成一筆 PageView（LK-94）。

規則都在這裡，view 只負責收與回：
- 機器人（瀏覽器資訊有 bot、crawler、預覽抓取、無頭瀏覽器…）不記。
- 登入後台的管理員不記；前台開過 ?notrack=1 的瀏覽器根本不會送（LK-134）。
- 國家／城市取自 Cloudflare 標頭，IP 不存（LK-134）。
- 同一位訪客 10 秒內重送同一頁只記一次（重新整理、快速來回）。
- `/admin`、`/api` 不算前台頁面。
- 來源網站只存外站網域；站內點擊、搜尋引擎以外的空值都留白。
- 落地網址的 utm_source 只存合格的短標籤（LK-180，算「徽章帶來」）。
- 關鍵字搜尋另記一張表（LK-182，record_search）：同一訪客同一天同一字只記一次。
"""

import hashlib
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import caches
from django.db import IntegrityError, transaction
from django.utils import timezone

from npofile.ratelimit import client_ip

from .models import PageView, SearchQuery

DEDUPE_SECONDS = 10
MAX_QUERY = 100
MAX_RESULTS = 10_000_000
# 一天最多記幾筆搜尋（LK-203）：不用登入就能送，防有人灌假關鍵字把資料表撐大；正常流量遠低於此
MAX_SEARCHES_PER_DAY = 3000
SPACES_RE = re.compile(r"\s+")
HOURLY_CAP = 300
MAX_PATH = 300

BOT_RE = re.compile(
    r"bot|crawl|spider|slurp|scrape|fetch|preview|headless|lighthouse|pagespeed|phantom|"
    r"python-|curl/|wget/|httpx|axios|node-fetch|go-http|java/|facebookexternalhit|embedly|"
    r"monitor|uptime|check|validator",
    re.I,
)
TABLET_RE = re.compile(r"ipad|tablet|(android(?!.*mobile))", re.I)
MOBILE_RE = re.compile(r"mobi|iphone|ipod|android|phone", re.I)
UBN_RE = re.compile(r"^/orgs/(\d{8})(?:/|$)")
UTM_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")


def is_bot(user_agent: str) -> bool:
    return not user_agent or bool(BOT_RE.search(user_agent))


def device_of(user_agent: str) -> str:
    if TABLET_RE.search(user_agent):
        return PageView.Device.TABLET
    if MOBILE_RE.search(user_agent):
        return PageView.Device.MOBILE
    return PageView.Device.DESKTOP


def clean_path(raw: str) -> str | None:
    """只留路徑（去掉查詢字串與 #），不是前台頁面就回 None。"""
    if not isinstance(raw, str) or not raw.startswith("/"):
        return None
    path = urlsplit(raw).path or "/"
    if path.startswith(("/admin", "/api", "/_next")):
        return None
    if len(path) > 1:
        path = path.rstrip("/")
    return path[:MAX_PATH]


def kind_of(path: str) -> tuple[str, str]:
    """回傳 (頁面種類, 組織統編)。"""
    if path == "/":
        return PageView.Kind.HOME, ""
    m = UBN_RE.match(path)
    if m:
        return PageView.Kind.ORG, m.group(1)
    if path.startswith("/donors/"):
        return PageView.Kind.DONOR, ""
    if path.startswith("/categories"):
        return PageView.Kind.CATEGORY, ""
    if path in ("/orgs", "/donors", "/diamond"):
        return PageView.Kind.SEARCH, ""
    return PageView.Kind.OTHER, ""


def clean_utm(raw) -> str:
    """utm_source 只收短的小寫英數標籤（npofile-badge、chatgpt.com 這類），其他一律留白（LK-180）。"""
    value = raw.strip().lower() if isinstance(raw, str) else ""
    return value if UTM_RE.match(value) else ""


def _bare(host: str) -> str:
    host = (host or "").split(":")[0].strip().lower()
    return host[4:] if host.startswith("www.") else host


def own_hosts(request=None) -> set[str]:
    """本站自己的網域：ALLOWED_HOSTS（正式機有 npofile.leekuen.com）＋這次請求的 Host／X-Forwarded-Host。

    只看 request.get_host() 不夠：正式機是 Cloudflare → nginx → Next → Django，Django 收到的 Host 是內部名稱，
    站內來源會被當成外站（LK-94 上線後實測）。
    """
    hosts = {_bare(h.lstrip(".")) for h in settings.ALLOWED_HOSTS if h and h != "*"}
    hosts |= {"localhost", "127.0.0.1"}
    if request is not None:
        hosts.add(_bare(request.META.get("HTTP_X_FORWARDED_HOST", "").split(",")[0]))
        try:
            hosts.add(_bare(request.get_host()))
        except Exception:  # 不在 ALLOWED_HOSTS 的 Host 會丟 DisallowedHost
            pass
    hosts.discard("")
    return hosts


def referrer_host(raw, own: set[str]) -> str:
    if not isinstance(raw, str) or not raw:
        return ""
    host = _bare(urlsplit(raw).hostname or "")
    if not host or host in own or any(host.endswith("." + h) for h in own):
        return ""
    return host[:200]


def visitor_hash(ip: str, user_agent: str, day=None) -> str:
    day = day or timezone.localdate()
    salt = hashlib.sha256(f"{settings.SECRET_KEY}|pv|{day.isoformat()}".encode()).hexdigest()
    return hashlib.sha256(f"{salt}|{ip}|{user_agent}".encode()).hexdigest()[:16]


UNKNOWN_COUNTRIES = {"XX", "T1"}  # Cloudflare：XX＝查不到、T1＝Tor
COUNTRY_RE = re.compile(r"^[A-Z]{2}$")


def location_of(request) -> tuple[str, str]:
    """(國家 2 碼, 城市)：取自 Cloudflare 的 CF-IPCountry／CF-IPCity（LK-134）。

    城市要 Cloudflare 開「Add visitor location headers」才有。只存這兩個粗略欄位，IP 不存。
    """
    country = request.META.get("HTTP_CF_IPCOUNTRY", "").strip().upper()
    if not COUNTRY_RE.match(country) or country in UNKNOWN_COUNTRIES:
        return "", ""
    city = request.META.get("HTTP_CF_IPCITY", "").strip()[:80]
    return country, city


def is_staff(request) -> bool:
    """登入後台的管理員看前台不算訪客（LK-134）。beacon 與後台同網域，會帶登入 cookie。"""
    user = getattr(request, "user", None)
    return bool(user is not None and user.is_authenticated and user.is_staff)


def record(request, data) -> PageView | None:
    """記一筆；不該記的（機器人、管理員、不是前台頁、10 秒內重送）回 None。"""
    user_agent = request.META.get("HTTP_USER_AGENT", "")[:500]
    if is_bot(user_agent) or is_staff(request):
        return None
    path = clean_path(data.get("path") if isinstance(data, dict) else None)
    if path is None:
        return None
    visitor = visitor_hash(client_ip(request), user_agent)
    # 去重與每小時上限放自己的快取表（LK-151）：換瀏覽器資訊造很多訪客也擠不掉限次與首頁快取
    cache = caches["pageviews"]
    key = "pv:" + hashlib.sha1(f"{visitor}|{path}".encode()).hexdigest()
    if not cache.add(key, 1, DEDUPE_SECONDS):
        return None
    # 同一位訪客一小時最多記 HOURLY_CAP 筆：有人刻意灌假網址也灌不滿資料庫
    cap_key = f"pvcap:{visitor}"
    cache.add(cap_key, 0, 3600)
    try:
        if cache.incr(cap_key) > HOURLY_CAP:
            return None
    except ValueError:  # 剛好過期
        cache.set(cap_key, 1, 3600)
    kind, ubn = kind_of(path)
    country, city = location_of(request)
    return PageView.objects.create(
        country=country,
        city=city,
        path=path,
        kind=kind,
        org_ubn=ubn,
        referrer_host=referrer_host(data.get("referrer"), own_hosts(request)),
        device=device_of(user_agent),
        visitor=visitor,
        utm_source=clean_utm(data.get("utm")),
    )


def clean_query(raw) -> str:
    """關鍵字：去頭尾空白、中間連續空白併成一個、最多 100 字（LK-182）。不是字串回空字串。"""
    if not isinstance(raw, str):
        return ""
    return SPACES_RE.sub(" ", raw).strip()[:MAX_QUERY].strip()


def clean_count(raw) -> int | None:
    """結果筆數：0～一千萬的整數；其他（含 true/false、小數、字串）回 None 不記。"""
    if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw <= MAX_RESULTS:
        return None
    return raw


def record_search(request, data) -> SearchQuery | None:
    """記一筆關鍵字搜尋（LK-182）。規則照 record：機器人、管理員不記；不存 IP。
    同一位訪客同一天同一關鍵字只記一次（資料庫唯一限制擋，翻頁、換篩選、重新整理都不重複）。"""
    if not isinstance(data, dict):
        return None
    user_agent = request.META.get("HTTP_USER_AGENT", "")[:500]
    if is_bot(user_agent) or is_staff(request):
        return None
    query = clean_query(data.get("q"))
    count = clean_count(data.get("count"))
    if not query or count is None:
        return None
    day = timezone.localdate()
    if SearchQuery.objects.filter(day=day).count() >= MAX_SEARCHES_PER_DAY:
        return None
    visitor = visitor_hash(client_ip(request), user_agent, day)
    try:
        with transaction.atomic():
            return SearchQuery.objects.create(
                day=day, query=query, result_count=count, device=device_of(user_agent), visitor=visitor
            )
    except IntegrityError:  # 今天這位訪客已經搜過這個字
        return None
