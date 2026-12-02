"""組織官網網址整理（LK-121）：各名冊填的「網址」五花八門，存進組織之前先整理成一個能連的首頁網址。

- 空的、「無」「null」「-」這類 → ""
- 沒寫 http 的網域（www.abc.org.tw）→ 補 http://
- 寫成 email（service@abc.org.tw）→ 不當官網（email 網域另外由 email_domain() 取，要驗證過才用）
- 多個網址或說明文字擠在一格 → 取第一個（LK-169）
- 第三方名錄／公司查詢頁（DIRECTORY_HOSTS）→ ""，不是組織的官網（LK-169）
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

EMPTY = {"", "無", "无", "null", "none", "n/a", "na", "-", "--", "—", "x", "暫無", "尚無", "未設置", "未設立", "http://", "https://"}
URL_RE = re.compile(r"(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:/[^\s，、；;,<>\"']*)?", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@((?:[a-z0-9-]+\.)+[a-z]{2,})", re.I)
# 免費信箱的網域不是組織的官網
FREE_MAIL = {
    "gmail.com", "yahoo.com.tw", "yahoo.com", "hotmail.com", "hotmail.com.tw", "msa.hinet.net", "ms1.hinet.net",
    "outlook.com", "livemail.tw", "pchome.com.tw", "seed.net.tw", "ms.hinet.net", "icloud.com", "kimo.com",
    "so-net.net.tw", "url.com.tw", "giga.net.tw", "tpts1.seed.net.tw", "msn.com", "live.com", "qq.com", "163.com",
}
# 第三方名錄／公司查詢網站：上面的頁面不是組織自己的官網（LK-169）。發現同類的加在這裡，爬蟲也一起跳過
DIRECTORY_HOSTS = ("org.twincn.com",)
# 一格擠了好幾個網址或說明文字時的分隔
SEPARATOR_RE = re.compile(r"[\s、，；;,]")


def is_directory(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in DIRECTORY_HOSTS)


def clean(raw: str | None) -> str:
    url = _first_url(raw)
    return "" if is_directory(url) else url


def _first_url(raw: str | None) -> str:
    text = (raw or "").strip()
    if text.lower().strip("/") in EMPTY or text.lower() in EMPTY:
        return ""
    if EMAIL_RE.fullmatch(text.removeprefix("mailto:")):
        return ""
    text = re.sub(r"^(https?:)/{1,}(?=[^/])", r"\1//", text, flags=re.I)  # http:///www… 多打或少打的斜線
    if text.lower().startswith(("http://", "https://")):
        # 完整網址：原樣保留（中文網域、帶查詢字串的都不動），後面接著別的東西就只留第一段；只擋掉網域不像網域的
        first = SEPARATOR_RE.split(text, 1)[0]
        parsed = urlparse(first)
        host = (parsed.hostname or "").lower()
        ok = host not in {"", "null", "none", "localhost"} and "." in host and not parsed.username
        if ok:
            return first[:500]
        if first == text:
            return ""
    m = URL_RE.search(text)
    if not m or "@" in text[max(0, m.start() - 1):m.start() + 1]:
        return ""
    url = m.group(0).rstrip(".)）")
    if not url.lower().startswith(("http://", "https://")):
        url = "http://" + url
    host = (urlparse(url).hostname or "").lower()
    if not host or host in {"null", "none", "localhost"} or "." not in host:
        return ""
    return url[:500]


def email_domain(raw: str | None) -> str:
    """組織自己網域的 email（service@abc.org.tw → abc.org.tw）；免費信箱回空字串。"""
    m = EMAIL_RE.search(raw or "")
    if not m:
        return ""
    domain = m.group(1).lower()
    if domain in FREE_MAIL or any(domain.endswith("." + f) for f in FREE_MAIL):
        return ""
    return domain
