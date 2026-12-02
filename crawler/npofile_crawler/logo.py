"""組織官網的標誌（LK-68）：只讀官網首頁，挑一張標誌、在這裡縮成小圖。

用途是讓捐款人一眼認出是哪個組織（指示性使用）。只抓標誌：活動照片、橫幅、人物照一律不抓——
受助者的肖像不能由我們轉貼，所以 og:image 看起來像照片就不用。

挑選順序（前面的有可用的就停）：
1. 頁面上明確標成標誌的圖：img 的 class／id／alt／檔名有 logo；外層連結或區塊的 class／id 有 logo 也算。
   組織頁放在募款平台子網域（xxx.oen.tw）時，先用頁面資料裡的組織頭像（LK-177）。
   alt 是組織名稱（最多再多幾個字）也算，但只靠 alt 對上的要再過照片判斷（LK-129：雅文的捐款海報 alt 是
   「財團法人雅文…基金會「…捐款專案」海報：一名佩戴助聽輔具的幼童…」，被當成標誌，轉貼了受助兒童的照片）
2. apple-touch-icon
3. og:image：只在看起來是方形的標誌時（長寬比接近 1、不是照片，而且網址寫明 logo／icon 或顏色極少）——
   og:image 多半是主視覺插畫或活動照，插畫的顏色也不多，所以要兩道都過
4. favicon：最長邊 ≥ 64px 才用

架站／募款平台自己的圖（平台圖示、預設分享圖、地圖截圖，PLATFORM_ASSET_RE）不收；平台子網域上的網站圖示也不收（LK-177）。

下載後縮成最長邊 THUMB_MAX 的 WebP，只回傳縮圖（不留原尺寸）。SVG 讀不了，跳過換下一張。
遵守 robots.txt；請求間隔由 PoliteClient 控制（每秒一個）。

Item 種類：logo {image_b64, sha256, width, height, format, method, image_url, page_url}
"""

from __future__ import annotations

import base64
import hashlib
import io
import itertools
import logging
import re
from collections.abc import Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from dataclasses import dataclass
from urllib.parse import unquote, urljoin, urlparse

from bs4 import BeautifulSoup

from .http import PoliteClient
from .items import Item
from .orgsite import _Robots, is_crawlable_site

log = logging.getLogger(__name__)

SOURCE_NAME = "組織官網（標誌）"
THUMB_MAX = 256
MIN_SIDE = 64  # 最長邊小於這個看不清楚（favicon 多半是 16、32）
MAX_RATIO = 6.0  # 官網的標誌多半是橫的（圖案＋名稱，3～5:1）；比 6:1 還扁的多半是整條橫幅
MAX_IMAGE_BYTES = 3 * 1024 * 1024
# 平行找標誌時每個網站的逾時：掛掉的官網不要一個請求卡 30 秒（LK-121）
SITE_TIMEOUT = 15.0
MAX_LOGO_IMGS = 3  # 頁面上標成標誌的圖最多試幾張
# alt 以組織名稱開頭時，後面最多再幾個字（「伊甸基金會 logo」可以；海報的長描述不行）
ALT_NAME_EXTRA = 8
# og:image：長寬比在這之間才算方形；縮成 64×64、每色 4 位元後超過這麼多種顏色就當成照片
SQUARE_RANGE = (0.8, 1.25)
PHOTO_COLORS = 600
# og:image 網址沒寫明是 logo／icon 時，顏色要少到這個數以下才算標誌（實測主視覺插畫約 70 色、單色標誌 2～20 色）
OG_FLAT_COLORS = 32
OG_LOGO_URL_RE = re.compile(r"logo|icon|標誌|商標|會徽", re.I)
# 白色標誌（透明底）：不透明的部分平均亮度超過這個，放在白底上看不到
LIGHT_LUMA = 235

LOGO_RE = re.compile(r"logo|標誌|商標|會徽|徽章|識別", re.I)
# 架站／募款平台自己的圖（LK-177）：平台的圖示、預設分享圖、地圖截圖——放在每個用這個平台的組織頁上都一樣，不是組織的標誌
PLATFORM_ASSET_RE = re.compile(
    r"gstatic\.com/images/branding/"  # Google 協作平台的圖示
    r"|//(www\.)?wix\.com/favicon"  # Wix
    r"|strikinglycdn\.com/images/(ecommerce|fb_images)/"  # Strikingly 商店頁尾標誌、預設分享圖
    r"|//s\d\.wp\.com/i/blank"  # WordPress.com 預設分享圖
    r"|framerusercontent\.com/sites/icons/default"  # Framer 預設圖示
    r"|/views_ugiving/images/"  # 愛心捐款平台 eoffering（ugiving）的圖示、預設分享圖
    r"|maps\.googleapis\.com/maps/|//maps\.google\.",  # 地圖截圖（alt 寫組織名稱，會被當成標誌）
    re.I,
)
# 組織頁放在這些平台的子網域上（xxx.oen.tw）：網站圖示、og:image 是平台的，組織的標誌在頁面資料的頭像欄位
PLATFORM_SITE_HOSTS = ("oen.tw",)
OEN_AVATAR_RE = re.compile(r'avatarUrl\\?"\s*,\s*\\?"(https://static-assets\.oen\.tw/[^"\\\s]+)')
# 明顯不是標誌的圖：橫幅、輪播、活動照片、社群按鈕、贊助／合作單位
NOT_LOGO_RE = re.compile(
    r"banner|slide|carousel|swiper|hero|活動|花絮|照片|photo|facebook|fb[-_]|line[-_]|instagram|youtube|"
    r"sponsor|partner|贊助|合作|協辦|指導單位|qrcode|qr[-_]?code|barcode|條碼|愛心碼|捐贈碼",
    re.I,
)


@dataclass(frozen=True)
class Candidate:
    url: str
    method: str  # logo_img | logo_alt（只有 alt 對上組織名稱）| platform_avatar | apple_touch_icon | og_image | favicon


@dataclass(frozen=True)
class Logo:
    data: bytes  # 縮好的 WebP
    width: int
    height: int
    method: str
    image_url: str
    page_url: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    def item(self, ubn: str) -> Item:
        return Item(
            "logo", ubn,
            {"image_b64": base64.b64encode(self.data).decode("ascii"), "sha256": self.sha256, "width": self.width,
             "height": self.height, "format": "webp", "method": self.method, "image_url": self.image_url,
             "page_url": self.page_url},
            source_url=self.page_url, external_id=ubn,
        )


def _attrs_text(tag) -> str:
    parts = [tag.get("alt") or "", tag.get("title") or "", tag.get("id") or "", " ".join(tag.get("class") or [])]
    return " ".join(parts)


def _img_src(img) -> str:
    for key in ("src", "data-src", "data-lazy-src", "data-original"):
        value = (img.get(key) or "").strip()
        if value and not value.startswith("data:"):
            return value
    srcset = (img.get("srcset") or "").strip()
    return srcset.split(",")[0].strip().split(" ")[0] if srcset else ""


def _on_platform_site(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host.endswith("." + h) for h in PLATFORM_SITE_HOSTS)


def is_platform_asset(url: str) -> bool:
    """平台自己的圖（LK-177）：用這個平台的每個組織都是同一張。"""
    return bool(PLATFORM_ASSET_RE.search(url))


def _is_svg(url: str) -> bool:
    return urlparse(url).path.lower().endswith((".svg", ".svgz"))


def _short_names(name: str) -> list[str]:
    """alt 比對用的組織名稱：全名，和去掉「財團法人」「社團法人」「台灣／臺灣」這類前綴的短名。"""
    name = (name or "").strip()
    if not name:
        return []
    short = re.sub(r"^(財團法人|社團法人|中華民國|台灣|臺灣|台北市|臺北市|新北市)+", "", name)
    short = re.sub(r"(基金會|協會|學會|促進會|聯合會|總會)$", "", short)
    return [n for n in {name, short} if len(n) >= 2]


def _alt_is_name(alt: str, names: list[str]) -> bool:
    """alt 就是組織名稱，或名稱後面只多幾個字；描述圖片內容的長 alt 不算。"""
    return any(alt.startswith(n) and len(alt) - len(n) <= ALT_NAME_EXTRA for n in names)


def logo_imgs(soup: BeautifulSoup, base: str, org_name: str = "") -> list[tuple[str, str]]:
    """頁面上標成標誌的 img（在 header／nav 裡的排前面）；明顯是橫幅、活動照、社群按鈕的不算。
    回傳（網址, method）：有 logo 字樣的是 logo_img，只靠 alt 對上組織名稱的是 logo_alt。"""
    names = _short_names(org_name)
    scored: list[tuple[int, int, str, str]] = []
    for i, img in enumerate(soup.find_all("img")):
        src = _img_src(img)
        if not src:
            continue
        own = _attrs_text(img)
        path = unquote(urlparse(src).path)
        near = [p for _, p in zip(range(3), img.parents)]  # 只看最近三層：再外面多半是整頁的版面區塊
        wrappers = " ".join(_attrs_text(p) for p in near if getattr(p, "name", None) in ("a", "div", "span", "h1", "header", "figure"))
        if NOT_LOGO_RE.search(own) or NOT_LOGO_RE.search(path) or NOT_LOGO_RE.search(wrappers):
            continue
        alt = (img.get("alt") or "").strip()
        if LOGO_RE.search(own) or LOGO_RE.search(path) or LOGO_RE.search(wrappers):
            method = "logo_img"
        elif alt and _alt_is_name(alt, names):
            method = "logo_alt"
        else:
            continue
        in_header = any(getattr(p, "name", None) in ("header", "nav") for p in img.parents)
        scored.append((0 if in_header else 1, i, urljoin(base, src), method))
    out: list[tuple[str, str]] = []
    for _, _, url, method in sorted(scored):
        if all(url != u for u, _ in out):
            out.append((url, method))
    return out[:MAX_LOGO_IMGS]


def _link_hrefs(soup: BeautifulSoup, base: str, rels: tuple[str, ...]) -> list[str]:
    out = []
    for link in soup.find_all("link"):
        rel = " ".join(link.get("rel") or []).lower()
        href = (link.get("href") or "").strip()
        if href and not href.startswith("data:") and rel in rels:
            out.append(urljoin(base, href))
    return out


def candidates(html: str, page_url: str, org_name: str = "") -> list[Candidate]:
    """依挑選順序列出要試的圖；同一張圖只列一次。"""
    soup = BeautifulSoup(html, "html.parser")
    base_tag = soup.find("base", href=True)
    base = urljoin(page_url, base_tag["href"]) if base_tag else page_url
    out: list[Candidate] = []
    platform_site = _on_platform_site(page_url)
    if platform_site and (m := OEN_AVATAR_RE.search(html)):
        out.append(Candidate(m.group(1), "platform_avatar"))
    for url, method in logo_imgs(soup, base, org_name):
        out.append(Candidate(url, method))
    for url in _link_hrefs(soup, base, ("apple-touch-icon", "apple-touch-icon-precomposed")):
        out.append(Candidate(url, "apple_touch_icon"))
    for meta in soup.find_all("meta"):
        key = (meta.get("property") or meta.get("name") or "").lower()
        if key in ("og:image", "og:image:url", "og:image:secure_url") and (meta.get("content") or "").strip():
            out.append(Candidate(urljoin(base, meta["content"].strip()), "og_image"))
    icons = _link_hrefs(soup, base, ("icon", "shortcut icon"))
    for url in icons or [urljoin(page_url, "/favicon.ico")]:
        out.append(Candidate(url, "favicon"))
    seen: set[str] = set()
    unique = []
    for c in out:
        if c.url in seen or _is_svg(c.url) or not c.url.lower().startswith(("http://", "https://")):
            continue
        if is_platform_asset(c.url):
            continue
        if platform_site and c.method in ("apple_touch_icon", "og_image", "favicon"):
            continue  # 平台子網域上的網站圖示、分享圖是平台的（oen 應援的閃電圖示）
        seen.add(c.url)
        unique.append(c)
    return unique


def color_count(image) -> int:
    """縮成 64×64、每色留 4 位元後有幾種顏色。取樣不平均（NEAREST）：平均會把照片的細節抹成一片。"""
    from PIL import Image

    small = image.convert("RGB").resize((64, 64), Image.Resampling.NEAREST).point(lambda v: v & 0xF0)
    return len(small.getcolors(64 * 64) or [])


def is_light_on_transparent(image) -> bool:
    """透明底的白色（或很淺的）標誌：官網放在深色頁首上，到了我們的白底就看不見。"""
    if "A" not in image.getbands() and image.mode != "P":
        return False
    rgba = image.convert("RGBA")
    rgba.thumbnail((64, 64))
    alpha = rgba.getchannel("A")
    if alpha.getextrema()[0] > 200:  # 幾乎沒有透明的地方：有自己的底色，看得到
        return False
    mask = alpha.point(lambda a: 255 if a > 128 else 0)
    if not mask.getbbox():
        return True  # 整張透明
    from PIL import ImageStat

    luma = ImageStat.Stat(rgba.convert("L"), mask).mean[0]
    return luma > LIGHT_LUMA


def looks_like_photo(image) -> bool:
    """顏色很多＝照片（活動照、人物照）。標誌多半是幾種顏色加上邊緣的漸層。"""
    return color_count(image) > PHOTO_COLORS


def rejection(image, method: str, url: str = "") -> str | None:
    """這張圖不能當標誌的原因；可以用回 None。image 是 PIL 圖，url 是圖片網址（og:image 要看）。"""
    w, h = image.size
    if not w or not h:
        return "讀不到尺寸"
    if max(w, h) < MIN_SIDE:
        return f"太小（{w}×{h}，最長邊不到 {MIN_SIDE}px）"
    ratio = w / h
    if ratio > MAX_RATIO or ratio < 1 / MAX_RATIO:
        return f"太扁或太長（{w}×{h}）"
    if method == "logo_alt" and looks_like_photo(image):
        return "只有 alt 寫組織名稱、圖看起來是照片（海報、活動照），不用"
    if method == "platform_avatar" and looks_like_photo(image):
        return "平台頁的頭像是照片，不是標誌，不用"
    if method == "og_image":
        if not (SQUARE_RANGE[0] <= ratio <= SQUARE_RANGE[1]):
            return f"og:image 不是方形（{w}×{h}），多半是活動照片或橫幅"
        if looks_like_photo(image):
            return "og:image 看起來是照片，不用"
        if not OG_LOGO_URL_RE.search(unquote(urlparse(url).path)) and color_count(image) > OG_FLAT_COLORS:
            return "og:image 網址沒寫明是標誌、顏色也不少，多半是主視覺插畫，不用"
    if is_light_on_transparent(image):
        return "透明底的白色標誌，放在白底看不到"
    return None


def thumbnail(image) -> tuple[bytes, int, int]:
    """縮成最長邊 THUMB_MAX（小圖不放大），存 WebP；保留透明背景。"""
    from PIL import Image

    img = image.convert("RGBA") if image.mode not in ("RGBA", "RGB") else image.copy()
    img.thumbnail((THUMB_MAX, THUMB_MAX), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=90, method=6)
    return buf.getvalue(), img.width, img.height


def open_image(data: bytes):
    """讀成 PIL 圖；ICO 取裡面最大的一張。讀不了回 None。"""
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(data))
        if img.format == "ICO" and getattr(img, "ico", None):
            sizes = sorted(img.ico.sizes(), key=lambda s: s[0] * s[1])
            if sizes:
                img.size = sizes[-1]
        img.load()
        if getattr(img, "n_frames", 1) > 1:
            img.seek(0)
        return img
    except Exception:
        return None


def pick(client: PoliteClient, website: str, org_name: str = "", robots: _Robots | None = None) -> Logo | None:
    """讀官網首頁、依序試候選圖，回傳第一張可用的縮圖；都不行回 None。"""
    robots = robots or _Robots(client, website)
    if not robots.allowed(website):
        return None
    resp = client.get(website)
    page_url = str(resp.url)
    if "html" not in resp.headers.get("content-type", "html"):
        return None
    for cand in candidates(resp.text, page_url, org_name):
        if not robots.allowed(cand.url):
            continue
        try:
            got = client.get(cand.url, max_bytes=MAX_IMAGE_BYTES)  # 超過上限中途就中止（LK-155）
        except Exception as exc:  # 一張圖讀不到（含太大）就試下一張
            log.info("logo: %s %s failed: %s", cand.method, cand.url, exc)
            continue
        if len(got.content) > MAX_IMAGE_BYTES or "svg" in got.headers.get("content-type", ""):
            continue
        image = open_image(got.content)
        if image is None:
            continue
        if (why := rejection(image, cand.method, cand.url)) is not None:
            log.info("logo: skip %s %s: %s", cand.method, cand.url, why)
            continue
        data, w, h = thumbnail(image)
        method = "logo_img" if cand.method in ("logo_alt", "platform_avatar") else cand.method  # 存檔時兩種都算「首頁標成 logo 的圖」
        return Logo(data, w, h, method, cand.url, page_url)
    return None


def _pick_safely(client: PoliteClient, ubn: str, name: str, website: str) -> Logo | None:
    try:
        return pick(client, website, name)
    except Exception as exc:  # 某個網站整個掛掉不影響其他組織
        log.warning("logo: %s %s failed: %s", ubn, website, exc)
        return None


def _pick_own_client(min_interval: float, ubn: str, name: str, website: str) -> Logo | None:
    """平行時每個網站一個自己的連線：同一個網站仍是每秒最多一個請求，不同網站同時進行（LK-121）。"""
    with PoliteClient(min_interval=min_interval, timeout=SITE_TIMEOUT) as client:
        return _pick_safely(client, ubn, name, website)


def fetch(client: PoliteClient, limit: int | None = None, logo_targets: Iterable[tuple[str, str, str]] = (),
          workers: int = 1) -> Iterator[Item]:
    """logo_targets：（統編, 名稱, 官網）；limit 算組織數。找不到可用的標誌就不送（組織頁不放圖）。

    workers > 1（而且是真的 PoliteClient）時同時找好幾個網站：每個網站各自每秒一個請求，
    所以對單一網站的禮貌不變，只是不用排隊等別的網站。名單只在呼叫端的執行緒讀（會寫資料庫）。"""
    targets = (
        (ubn, name, website) for ubn, name, website in logo_targets if is_crawlable_site(website)
    )
    if limit is not None:
        targets = itertools.islice(targets, limit)
    if workers <= 1 or not isinstance(client, PoliteClient):
        for ubn, name, website in targets:
            if (logo := _pick_safely(client, ubn, name, website)) is not None:
                yield logo.item(ubn)
        return
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="logo") as pool:
        running: dict = {}
        try:
            for ubn, name, website in targets:
                running[pool.submit(_pick_own_client, client.min_interval, ubn, name, website)] = ubn
                if len(running) < workers:
                    continue
                done, _ = wait(running, return_when=FIRST_COMPLETED)
                for fut in done:
                    if (logo := fut.result()) is not None:
                        yield logo.item(running[fut])
                    del running[fut]
            for fut in as_completed(list(running)):
                if (logo := fut.result()) is not None:
                    yield logo.item(running[fut])
        finally:  # 呼叫端時間到先停：還沒開始的取消，跑到一半的等它收尾（每站最多幾十秒）
            for fut in running:
                fut.cancel()
