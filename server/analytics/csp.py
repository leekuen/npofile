"""收瀏覽器送來的 CSP 違規回報（LK-202）。

兩種格式都收：舊的 `report-uri`（application/csp-report，{"csp-report": {...}}）
與新的 Reporting API（application/reports+json，[{"type": "csp-violation", "body": {...}}]）。
回報任何人都能偽造，所以：同一真實 IP 限次、只收本站頁面的回報、瀏覽器外掛造成的不記、
一天最多 MAX_ROWS_PER_DAY 種組合（超過只累加已有的），欄位都截短。
"""

import json
import re
from urllib.parse import urlsplit

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .models import CspReport
from .tracking import _bare, own_hosts

MAX_BODY = 16 * 1024
MAX_REPORTS_PER_REQUEST = 20
MAX_ROWS_PER_DAY = 500

DIRECTIVE_RE = re.compile(r"^[a-z-]{1,40}$")
# 瀏覽器外掛、翻譯工具自己塞的東西：跟本站無關，記了只會淹沒真正的問題
IGNORED_SCHEMES = {
    "chrome-extension", "moz-extension", "safari-extension", "safari-web-extension",
    "ms-browser-extension", "webkit-masked-url", "about",
}
KEYWORD_SOURCES = {"inline", "eval", "self", "data", "blob", "wasm-eval", "trusted-types-policy", "trusted-types-sink"}


def _items(data) -> list[dict]:
    """把兩種格式都整理成 [{document, directive, blocked}]。"""
    out = []
    if isinstance(data, dict) and isinstance(data.get("csp-report"), dict):
        r = data["csp-report"]
        out.append({
            "document": r.get("document-uri"),
            "directive": r.get("effective-directive") or r.get("violated-directive"),
            "blocked": r.get("blocked-uri"),
        })
    elif isinstance(data, list):
        for entry in data[:MAX_REPORTS_PER_REQUEST]:
            if not isinstance(entry, dict) or entry.get("type") != "csp-violation":
                continue
            body = entry.get("body")
            if not isinstance(body, dict):
                continue
            out.append({
                "document": body.get("documentURL") or entry.get("url"),
                "directive": body.get("effectiveDirective"),
                "blocked": body.get("blockedURL"),
            })
    return out


def clean_directive(raw) -> str:
    if not isinstance(raw, str):
        return ""
    # violated-directive 舊瀏覽器會帶整條規則（"script-src 'self' …"），只取名稱
    value = raw.strip().lower().split(" ")[0]
    return value if DIRECTIVE_RE.match(value) else ""


def clean_blocked(raw) -> str:
    """被擋的來源只留 scheme＋網域；inline／eval 這類關鍵字照原樣。外掛來源回空字串（不記）。"""
    if not isinstance(raw, str) or not raw.strip():
        return "inline"
    value = raw.strip()
    if value.lower() in KEYWORD_SOURCES:
        return value.lower()
    parts = urlsplit(value)
    scheme = (parts.scheme or "").lower()
    if scheme in IGNORED_SCHEMES:
        return ""
    if scheme in {"data", "blob"}:
        return scheme
    host = (parts.hostname or "").lower()
    if not scheme or not host:
        return value[:40].lower() if re.match(r"^[a-z-]+$", value.lower()) else "other"
    return f"{scheme}://{host}"[:200]


def clean_page(raw, own: set[str]) -> str:
    """頁面只留路徑；不是本站的頁面回空字串（不記）。數字段（統編、id）換成 :n，免得組合爆量。"""
    if not isinstance(raw, str):
        return ""
    parts = urlsplit(raw.strip())
    host = _bare(parts.hostname or "")
    if not host or not (host in own or any(host.endswith("." + h) for h in own)):
        return ""
    path = re.sub(r"/\d+(?=/|$)", "/:n", parts.path or "/")
    return path[:200]


def record_reports(request, data) -> int:
    """記下這次請求裡的違規，回傳記了幾筆。"""
    own = own_hosts(request)
    day = timezone.localdate()
    saved = 0
    for item in _items(data):
        directive = clean_directive(item["directive"])
        blocked = clean_blocked(item["blocked"])
        page = clean_page(item["document"], own)
        if not (directive and blocked and page):
            continue
        key = {"day": day, "directive": directive, "blocked": blocked, "page": page}
        if CspReport.objects.filter(**key).update(count=F("count") + 1):
            saved += 1
            continue
        if CspReport.objects.filter(day=day).count() >= MAX_ROWS_PER_DAY:
            continue
        try:
            with transaction.atomic():
                CspReport.objects.create(**key)
        except IntegrityError:  # 同時兩筆一樣的：另一筆先建了，改成累加
            CspReport.objects.filter(**key).update(count=F("count") + 1)
        saved += 1
    return saved


def parse_body(raw: bytes):
    try:
        return json.loads(raw or b"null")
    except (ValueError, UnicodeDecodeError):
        return None
