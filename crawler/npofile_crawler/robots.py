"""看懂網站的規則檔 robots.txt（LK-329）：照網路標準 RFC 9309，判斷一個網址准不准程式自動打開。

不用 Python 內建的 urllib.robotparser：它遇到空行就丟掉後面的規則、認不出前面有隱藏字元的第一行、
不懂 * 和 $，好幾條都符合時用先寫的那條（標準是寫得最長的那條）。這些寫法都沒有錯，是它看不懂。

這裡只看文字、不連網；規則檔怎麼抓、抓不到怎麼辦，見 orgsite._Robots。
"""

from __future__ import annotations

import re
import string
from urllib.parse import quote, urlsplit

from .http import USER_AGENT

AGENT = USER_AGENT.split("/", 1)[0].lower()  # npofile-crawler
_HIDDEN = re.compile("^ï»¿|[\ufeff\u200b-\u200f\u2060]")  # 檔案開頭的 BOM（含讀錯編碼的樣子）與零寬字元
_ESCAPED = re.compile(r"%([0-9A-Fa-f]{2})")
_PLAIN = string.ascii_letters + string.digits + "-._~"  # 編碼過也要還原再比的字（RFC 3986 的 unreserved）


def _same_spelling(path: str) -> str:
    """同一個路徑的不同寫法變成一種：中文一律編碼、編碼過的英文數字還原、編碼一律大寫。"""
    path = quote(path, safe=string.punctuation, errors="replace")
    return _ESCAPED.sub(lambda m: c if (c := chr(int(m[1], 16))) in _PLAIN else m[0].upper(), path)


def _match(pattern: str, path: str) -> bool:
    """規則從路徑開頭比起：* 是任何字，結尾的 $ 是「網址到此為止」。
    一段一段往後找、不用正規式：別人的規則檔寫了一長串 * 也不會卡住。"""
    to_end = pattern.endswith("$")
    first, *rest = (pattern[:-1] if to_end else pattern).split("*")
    if not path.startswith(first):
        return False
    if not rest:
        return not to_end or path == first
    pos = len(first)
    for part in rest[:-1]:
        pos = path.find(part, pos)
        if pos < 0:
            return False
        pos += len(part)
    return path.endswith(rest[-1], pos) if to_end else path.find(rest[-1], pos) >= 0


class Rules:
    """一份規則檔。看不懂的行略過；沒寫到我們的就是准。"""

    def __init__(self, text: str):
        ours: list[tuple[bool, str]] = []  # 指名我們的那幾組，合在一起看
        everyone: list[tuple[bool, str]] = []  # User-agent: *
        named = in_rules = False
        targets: list[list[tuple[bool, str]]] = []  # 正在讀的這一組，規則要放進哪裡
        for line in _HIDDEN.sub("", text).splitlines():
            field, _, value = line.partition("#")[0].partition(":")
            field, value = field.strip().lower(), value.strip()
            if field == "user-agent":
                if in_rules:  # 規則寫完又出現 User-agent，才是新的一組；空行、Sitemap 都不算
                    targets, in_rules = [], False
                name = value.split("/", 1)[0].strip().lower()
                if name == "*":
                    targets.append(everyone)
                elif name and AGENT.startswith(name):  # 只寫 NPOFile 也算指名我們
                    targets.append(ours)
                    named = True
            elif field in ("allow", "disallow"):
                in_rules = True
                if value:  # 「Disallow:」後面空白＝沒有不准的
                    for rules in targets:
                        rules.append((field == "allow", _same_spelling(value)))
        self.rules = ours if named else everyone

    def allowed(self, url: str) -> bool:
        """准不准打開。好幾條都符合時寫得最長的算數，一樣長時准的算數。"""
        parts = urlsplit(url)
        path = _same_spelling((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
        hits = [(len(pattern), allow) for allow, pattern in self.rules if _match(pattern, path)]
        return max(hits)[1] if hits else True
