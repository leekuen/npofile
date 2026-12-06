"""政治人物名冊（LK-227）：現任立委（立法院開放資料）＋最近一次地方選舉的縣市長、議員當選人（中選會選舉資料庫）。

只存姓名、身分、選區或縣市、政黨、屆別與出處；出生年、學歷、照片、得票數一律不存。
名冊只拿來判斷「新聞裡以公職身分出現的人是誰」（LK-227），以及政治獻金申報人的頁面（LK-226）。

也放「新聞裡這個名字是不是以公職身分出現」的判斷（mentions_role / pick），讓後端只管資料庫。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from .http import PoliteClient

LY_URL = "https://data.ly.gov.tw/odw/ID16Action.action?name=&sex=&party=&partyGroup=&areaName=&term={term}&fileType=json"
LY_PAGE = "https://www.ly.gov.tw/Pages/List.aspx?nodeid=109"
CEC_BASE = "https://db.cec.gov.tw/static/elections"
CEC_PAGE = "https://db.cec.gov.tw/ElecTable/Election?type=Mayor"

LEGISLATOR, MAYOR, COUNCILOR = "legislator", "mayor", "councilor"
# 中選會的選舉類別：C1 直轄市長、C2 縣市長、T1 直轄市議員、T2 縣市議員（議員各有區域／平原／山原三個 legislator_type）
CEC_SUBJECTS = {"C1": MAYOR, "C2": MAYOR, "T1": COUNCILOR, "T2": COUNCILOR}


@dataclass(frozen=True)
class Person:
    name: str
    role: str  # LEGISLATOR | MAYOR | COUNCILOR
    area: str  # 選區（立委）或縣市（首長、議員）
    party: str
    term: str  # 立委屆別「11」；地方選舉的民國年「115」
    source_url: str

    @property
    def county(self) -> str:
        """選區所在的縣市（「臺南市第6選舉區」→「臺南市」）；全國不分區、原住民立委是空字串。"""
        m = re.match(r"(.{2}[縣市])", self.area)
        return m.group(1) if m and not self.area.startswith(("全國", "平地", "山地")) else ""


def clean_name(name: str) -> str:
    # 中選會原住民候選人的名字會帶族語拼音（「高金素梅 Ciwas Ali」），只留中文名比對
    name = unicodedata.normalize("NFKC", name or "").strip()
    m = re.match(r"[一-鿿‧．·]+", name)
    return (m.group(0) if m else name).replace("．", "‧").replace("·", "‧")


# ── 立法院 ────────────────────────────────────────────────────────────


def parse_legislators(data: dict, term: int) -> list[Person]:
    """立法院 ID16 的 JSON：離職（leaveFlag＝是）的不收。"""
    out = []
    for x in data.get("dataList", []):
        if (x.get("leaveFlag") or "").strip() == "是":
            continue
        name = clean_name(x.get("name", ""))
        if name:
            out.append(Person(name, LEGISLATOR, (x.get("areaName") or "").strip(), (x.get("party") or "").strip(),
                              str(term), LY_PAGE))
    return out


def fetch_legislators(client: PoliteClient, term: int) -> list[Person]:
    resp = client.get(LY_URL.format(term=term))
    resp.raise_for_status()
    import json

    return parse_legislators(json.loads(resp.content.decode("utf-8-sig")), term)


# ── 中選會 ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Theme:
    subject: str  # C1 C2 T1 T2
    legislator_type: str  # 00（首長）；T1 T2 T3（議員區域／平原／山原）
    theme_id: str
    session: int  # 民國年


def parse_themes(subject: str, data: list) -> list[Theme]:
    out = []
    for area in data:
        for t in area.get("theme_items", []):
            if t.get("has_data") and t.get("session"):
                out.append(Theme(subject, t.get("legislator_type_id") or "00", t["theme_id"], int(t["session"])))
    return out


def latest_session(themes: Iterable[Theme]) -> int | None:
    return max((t.session for t in themes), default=None)


def parse_winners(subject: str, data: dict, session: int) -> list[Person]:
    """一份開票結果 JSON：is_victor 有標記的才收。首長的縣市在 area_name；議員檔是一個縣市一份，area_name 是縣市。"""
    out = []
    for rows in data.values():
        for x in rows:
            if not (x.get("is_victor") or "").strip():
                continue
            name = clean_name(x.get("cand_name", ""))
            if name:
                out.append(Person(name, CEC_SUBJECTS[subject], (x.get("area_name") or "").strip(),
                                  (x.get("party_name") or "").strip(), str(session), CEC_PAGE))
    return out


def _json(client: PoliteClient, url: str):
    import json

    resp = client.get(url)
    resp.raise_for_status()
    return json.loads(resp.content.decode("utf-8-sig"))


def fetch_local_winners(client: PoliteClient, session: int | None = None) -> list[Person]:
    """最近一次（或指定民國年）地方選舉的直轄市長、縣市長、議員當選人。"""
    themes = [t for s in CEC_SUBJECTS for t in parse_themes(s, _json(client, f"{CEC_BASE}/list/ELC_{s}.json"))]
    session = session or latest_session(t for t in themes if t.subject in ("C1", "C2"))
    out: list[Person] = []
    for t in themes:
        if t.session != session:
            continue
        path = f"ELC/{t.subject}/{t.legislator_type}/{t.theme_id}"
        if t.subject in ("C1", "C2"):  # 首長：全國一份
            out += parse_winners(t.subject, _json(client, f"{CEC_BASE}/data/tickets/{path}/C/00_000_00_000_0000.json"), session)
            continue
        areas = _json(client, f"{CEC_BASE}/data/areas/{path}/C/00_000_00_000_0000.json")["00_000_00_000_0000"]
        for a in areas:  # 議員：一個縣市一份
            key = f"{a['prv_code']}_{a['city_code']}_00_000_0000"
            data = _json(client, f"{CEC_BASE}/data/tickets/{path}/A/{key}.json")
            out += [Person(p.name, p.role, a["area_name"], p.party, p.term, p.source_url)
                    for p in parse_winners(t.subject, data, session)]
    return out


# ── 新聞裡的名字是不是以公職身分出現 ──────────────────────────────────

# 名字前面或後面緊接著這些字，才算新聞以公職或參選人身分寫他（「議員王小明」「王小明議員」「立委王小明」）
ROLE_WORDS = {
    LEGISLATOR: ("立法委員", "立委", "委員"),
    MAYOR: ("市長", "縣長", "準市長", "準縣長"),
    COUNCILOR: ("市議員", "縣議員", "議員"),
}
ANY_ROLE = ("參選人", "候選人", "當選人")
_ROLE_ALTERNATION = "|".join(sorted({w for ws in ROLE_WORDS.values() for w in ws} | set(ANY_ROLE), key=len, reverse=True))
_GAP = r"[\s「」『』、]{0,2}"


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").replace("台", "臺")


def roles_mentioned(text: str, name: str) -> set[str]:
    """新聞文字裡，這個名字緊鄰的身分字代表哪些身分（LEGISLATOR／MAYOR／COUNCILOR；「參選人」這類回傳 "any"）。"""
    text, name = _fold(text), _fold(name)
    found: set[str] = set()
    pattern = re.compile(rf"(?:({_ROLE_ALTERNATION}){_GAP}{re.escape(name)}|{re.escape(name)}{_GAP}({_ROLE_ALTERNATION}))")
    for m in pattern.finditer(text):
        word = m.group(1) or m.group(2)
        if word in ANY_ROLE:
            found.add("any")
        for role, words in ROLE_WORDS.items():
            if word in words:
                found.add(role)
    return found


def pick(text: str, name: str, candidates: list[tuple[int, Person]]) -> int | None:
    """名冊上同名的人裡，新聞指的是哪一位；新聞沒以公職身分寫他、或分不出是哪一位，回 None。

    candidates：(名冊 id, Person)。規則（LK-227〈需求細節〉）：
    1. 名字旁邊要有身分字；身分字是「立委、議員、市長」這類時，只留身分對得上的人。
    2. 剩兩人以上，看新聞裡有沒有其中恰好一人的縣市；還是分不出就不收。
    """
    roles = roles_mentioned(text, name)
    if not roles:
        return None
    specific = roles - {"any"}
    pool = [(pk, p) for pk, p in candidates if not specific or p.role in specific]
    if len(pool) > 1:
        folded = _fold(text)
        local = [(pk, p) for pk, p in pool if p.county and _fold(p.county) in folded
                 or p.role != LEGISLATOR and _fold(p.area) in folded]
        pool = local
    return pool[0][0] if len(pool) == 1 else None


def all_people(client: PoliteClient, legislator_term: int, local_session: int | None = None) -> Iterator[Person]:
    yield from fetch_legislators(client, legislator_term)
    yield from fetch_local_winners(client, local_session)
