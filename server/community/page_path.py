"""回報的「在哪一頁」只收本站路徑（LK-154）。

通知信用「網站網址＋page_url」組連結；page_url 是送出的人自由填的，
不限制的話就能讓信裡看起來是本站、實際指向外站的連結。
只收 / 開頭的站內路徑（不能是 // 或 /\ 開頭、不能有控制字元），只留 path＋query；不合格回空字串。
"""

from urllib.parse import urlsplit


def safe_page_path(value: str | None) -> str:
    text = (value or "").strip()
    if not text.startswith("/") or text.startswith(("//", "/\\")):
        return ""
    if "\\" in text or any(ord(c) < 0x20 or ord(c) == 0x7F for c in text):
        return ""
    try:
        parts = urlsplit(text)
    except ValueError:
        return ""
    if parts.scheme or parts.netloc or not parts.path.startswith("/"):
        return ""
    return parts.path + (f"?{parts.query}" if parts.query else "")
