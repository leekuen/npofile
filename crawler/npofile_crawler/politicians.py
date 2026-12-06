"""政治人物名冊（LK-227）：現任立委（立法院開放資料）＋最近一次地方選舉的縣市長、議員當選人（中選會選舉資料庫）。

LK-231 擴大：鄉鎮市長、直轄市山地原住民區長；前一屆（上一次地方選舉當選人、上一屆立委）標「前任」；
最近一次選舉的未當選參選人（立委、地方）標「參選人」。不分區立委落選名單中選會只有政黨票、沒有人名，不收。
LK-241：再加村里長、鄉鎮市民代表、直轄市山地原住民區民代表（現任、參選人、前任，規則同上）。
LK-242：上一次地方選舉（111 年）沒當選的也收，標「參選人」（屆別寫 111，稱呼帶年份）。

只存姓名、身分、選區或縣市、政黨、屆別與出處；出生年、學歷、照片、得票數一律不存。
名冊只拿來判斷「新聞裡以公職身分出現的人是誰」（LK-227），以及政治獻金申報人的頁面（LK-226）。

也放「新聞裡這個名字是不是以公職身分出現」的判斷（mentions_role / pick），讓後端只管資料庫。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace

from .http import PoliteClient

LY_URL = "https://data.ly.gov.tw/odw/ID16Action.action?name=&sex=&party=&partyGroup=&areaName=&term={term}&fileType=json"
LY_PAGE = "https://www.ly.gov.tw/Pages/List.aspx?nodeid=109"
CEC_BASE = "https://db.cec.gov.tw/static/elections"
CEC_PAGE = "https://db.cec.gov.tw/ElecTable/Election"

LEGISLATOR, MAYOR, COUNCILOR = "legislator", "mayor", "councilor"
TOWNSHIP, DISTRICT = "township", "district"  # LK-231 鄉鎮市長、直轄市山地原住民區長
VILLAGE, DELEGATE = "village", "delegate"  # LK-241 村里長、鄉鎮市民代表（含直轄市山地原住民區民代表）
# 中選會的選舉類別：C1 直轄市長、C2 縣市長、T1 直轄市議員、T2 縣市議員（議員各有區域／平原／山原三個 legislator_type）；
# LK-231：D1 直轄市（山地原住民）區長、D2 鄉鎮市長、L0 立委（L1 區域、L2 平地原住民、L3 山地原住民；L4 不分區只有政黨票）
# LK-241：V0 村里長（開票檔一個縣市一份、列的是村里名，鄉鎮市區名另讀 D 層區域檔）、R1 直轄市區民代表、R2 鄉鎮市民代表
CEC_SUBJECTS = {"C1": MAYOR, "C2": MAYOR, "T1": COUNCILOR, "T2": COUNCILOR, "D1": DISTRICT, "D2": TOWNSHIP,
                "V0": VILLAGE, "R1": DELEGATE, "R2": DELEGATE}
LOCAL_HEADS = ("C1", "C2")  # 用首長選舉判斷「最近一次地方選舉」是哪一年
CEC_LEGISLATOR_AREA = {"L2": "平地原住民", "L3": "山地原住民"}
# 名冊上的身分狀態（LK-231）：現任＝最近一次當選；前任＝上一次當選；參選人＝最近一次沒當選
CURRENT, FORMER, CANDIDATE = "current", "former", "candidate"
STANDING_ORDER = {CURRENT: 0, FORMER: 1, CANDIDATE: 2}


_SELECT_RE = re.compile(r"(?:第\d+)?選舉區$")  # 金門、連江、蘭嶼一鄉一區，寫「金城鎮選舉區」
_VILLAGE_RE = re.compile(r"^(.+?[鄉鎮市區])(.+[村里])$")


@dataclass(frozen=True)
class Person:
    name: str
    role: str  # LEGISLATOR | MAYOR | COUNCILOR
    area: str  # 選區（立委）或縣市（首長、議員）
    party: str
    term: str  # 立委屆別「11」；地方選舉的民國年「115」
    source_url: str
    standing: str = CURRENT  # CURRENT | FORMER | CANDIDATE（LK-231）

    @property
    def county(self) -> str:
        """選區所在的縣市（「臺南市第6選舉區」→「臺南市」）；全國不分區、原住民立委是空字串。"""
        m = re.match(r"(.{2}[縣市])", self.area)
        return m.group(1) if m and not self.area.startswith(("全國", "平地", "山地")) else ""

    @property
    def place(self) -> str:
        """新聞裡拿來分同名的人的地名；其他身分是空字串。
        鄉鎮市長、區長：鄉鎮市區名（「新竹縣竹北市」→「竹北市」）；
        LK-241 代表：鄉鎮市區名（「宜蘭縣宜蘭市第01選舉區」→「宜蘭市」）；村里長：村里名（「臺北市松山區莊敬里」→「莊敬里」）。"""
        if self.role in (TOWNSHIP, DISTRICT):
            return self.area.removeprefix(self.county)
        if self.role == DELEGATE:
            return _SELECT_RE.sub("", self.area.removeprefix(self.county))
        if self.role == VILLAGE:
            m = _VILLAGE_RE.match(self.area.removeprefix(self.county))
            return m.group(2) if m else ""
        return ""

    @property
    def town(self) -> str:
        """村里長所在的鄉鎮市區（「臺北市松山區莊敬里」→「松山區」）；其他身分同 place 的鄉鎮市區名或空字串。"""
        if self.role == VILLAGE:
            m = _VILLAGE_RE.match(self.area.removeprefix(self.county))
            return m.group(1) if m else ""
        return self.place if self.role in (TOWNSHIP, DISTRICT, DELEGATE) else ""

    @property
    def same_person_key(self) -> tuple[str, str, str]:
        """不同屆的同名、同身分、同縣市當成同一個人（LK-231：前一屆與這一屆的同一位議員）。"""
        return (self.name, self.role, self.county)


def best(people: Iterable[tuple[int, Person]]) -> tuple[int, Person]:
    """同一個人有好幾筆（不同屆）時用哪一筆：現任＞前任＞參選人，同狀態取較新的一屆。"""
    return min(people, key=lambda x: (STANDING_ORDER.get(x[1].standing, 9), -_num(x[1].term)))


def collapse(people: Iterable[tuple[int, Person]]) -> list[tuple[int, Person]]:
    """把同一個人的好幾筆合成一筆（best），順序照第一次出現。"""
    groups: dict[tuple, list] = {}
    for x in people:
        groups.setdefault(x[1].same_person_key, []).append(x)
    return [best(g) for g in groups.values()]


def _num(text: str) -> int:
    m = re.search(r"\d+", text or "")
    return int(m.group()) if m else 0


def clean_name(name: str) -> str:
    # 中選會原住民候選人的名字會帶族語拼音（「高金素梅 Ciwas Ali」），只留中文名比對
    name = unicodedata.normalize("NFKC", name or "").strip()
    m = re.match(r"[一-鿿‧．·]+", name)
    return (m.group(0) if m else name).replace("．", "‧").replace("·", "‧")


# ── 立法院 ────────────────────────────────────────────────────────────


def parse_legislators(data: dict, term: int, standing: str = CURRENT) -> list[Person]:
    """立法院 ID16 的 JSON：現任這一屆離職（leaveFlag＝是）的不收；前一屆（FORMER）整屆都收，任期中離職的也是前立委。"""
    out = []
    for x in data.get("dataList", []):
        if standing == CURRENT and (x.get("leaveFlag") or "").strip() == "是":
            continue
        name = clean_name(x.get("name", ""))
        if name:
            out.append(Person(name, LEGISLATOR, (x.get("areaName") or "").strip(), (x.get("party") or "").strip(),
                              str(term), LY_PAGE, standing))
    return list({(p.name, p.area): p for p in out}.values())


def fetch_legislators(client: PoliteClient, term: int, standing: str = CURRENT) -> list[Person]:
    return parse_legislators(_json(client, LY_URL.format(term=term)), term, standing)


# ── 中選會 ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Theme:
    subject: str  # C1 C2 T1 T2 D1 D2 L0
    legislator_type: str  # 00（首長）；T1 T2 T3（議員區域／平原／山原）；L1～L4（立委）
    theme_id: str
    session: int  # 民國年；立委是屆別
    level: str = "C"  # 開票檔的層級：N 全國一份、C 縣市一份列出全部、A／D 一個縣市一份（列的是選區／鄉鎮市區）


def parse_themes(subject: str, data: list) -> list[Theme]:
    out = []
    for area in data:
        for t in area.get("theme_items", []):
            if t.get("has_data") and t.get("session"):
                out.append(Theme(subject, t.get("legislator_type_id") or "00", t["theme_id"], int(t["session"]),
                                 t.get("data_level") or "C"))
    return out


def latest_session(themes: Iterable[Theme]) -> int | None:
    return max((t.session for t in themes), default=None)


def parse_winners(subject: str, data: dict, session: int) -> list[Person]:
    """一份開票結果 JSON：is_victor 有標記的才收。首長的縣市在 area_name；議員檔是一個縣市一份，area_name 是縣市。"""
    return [p for p, won in parse_results(subject, data, session) if won]


def parse_results(subject: str, data: dict, session: int) -> list[tuple[Person, bool]]:
    """一份開票結果 JSON 的全部候選人與有沒有當選（is_victor 有標記）。沒有 cand_name 的列（政黨票）跳過。"""
    out = []
    role = LEGISLATOR if subject == "L0" else CEC_SUBJECTS[subject]
    for rows in data.values():
        for x in rows:
            name = clean_name(x.get("cand_name", ""))
            if name:
                out.append((Person(name, role, (x.get("area_name") or "").strip(),
                                   (x.get("party_name") or "").strip(), str(session), CEC_PAGE),
                            bool((x.get("is_victor") or "").strip())))
    return out


def _json(client: PoliteClient, url: str):
    import json

    resp = client.get(url)
    resp.raise_for_status()
    return json.loads(resp.content.decode("utf-8-sig"))


def _results(client: PoliteClient, t: Theme) -> list[tuple[Person, bool]]:
    """一場選舉（一個 theme）的全部候選人。區域型（A、D 層）的檔一個縣市一份：
    議員的地區寫縣市；鄉鎮市長、區長寫「縣市＋鄉鎮市區」；區域立委原本就是「臺北市第01選區」。"""
    path = f"ELC/{t.subject}/{t.legislator_type}/{t.theme_id}"
    if t.level in ("N", "C"):
        rows = parse_results(t.subject, _json(client, f"{CEC_BASE}/data/tickets/{path}/{t.level}/00_000_00_000_0000.json"),
                             t.session)
        area = CEC_LEGISLATOR_AREA.get(t.legislator_type)
        return [(replace(p, area=area), won) for p, won in rows] if area else rows
    out = []
    for a in _json(client, f"{CEC_BASE}/data/areas/{path}/C/00_000_00_000_0000.json")["00_000_00_000_0000"]:
        key = f"{a['prv_code']}_{a['city_code']}_00_000_0000"
        county = (a.get("area_name") or "").strip()
        for p, won in parse_results(t.subject, _json(client, f"{CEC_BASE}/data/tickets/{path}/{t.level}/{key}.json"),
                                    t.session):
            if t.subject in ("T1", "T2"):
                p = replace(p, area=county)
            elif t.subject in ("D1", "D2", "R1", "R2") and not p.area.startswith(county):
                p = replace(p, area=county + p.area)
            out.append((p, won))
    return out


def _village_results(client: PoliteClient, t: Theme) -> list[tuple[Person, bool]]:
    """LK-241 村里長：開票檔一個縣市一份，分組鍵是鄉鎮市區（「63_000_00_010_0000」），列的 area_name 只有村里名；
    鄉鎮市區名讀同一場選舉的 D 層區域檔，地區寫成「縣市＋鄉鎮市區＋村里」。"""
    path = f"ELC/{t.subject}/{t.legislator_type}/{t.theme_id}"
    out = []
    for a in _json(client, f"{CEC_BASE}/data/areas/{path}/C/00_000_00_000_0000.json")["00_000_00_000_0000"]:
        key = f"{a['prv_code']}_{a['city_code']}_00_000_0000"
        county = (a.get("area_name") or "").strip()
        towns = {x.get("dept_code"): (x.get("area_name") or "").strip()
                 for x in _json(client, f"{CEC_BASE}/data/areas/{path}/D/{key}.json").get(key, [])}
        data = _json(client, f"{CEC_BASE}/data/tickets/{path}/{t.level}/{key}.json")
        for group, rows in data.items():
            parts = group.split("_")
            town = towns.get(parts[3] if len(parts) > 3 else "", "")
            for p, won in parse_results(t.subject, {group: rows}, t.session):
                if town:  # 對不到鄉鎮市區的不收（地區不完整就分不出同名的人）
                    out.append((replace(p, area=county + town + p.area), won))
    return out


def local_themes(client: PoliteClient) -> list[Theme]:
    return [t for s in CEC_SUBJECTS for t in parse_themes(s, _json(client, f"{CEC_BASE}/list/ELC_{s}.json"))]


def local_sessions(themes: Iterable[Theme]) -> list[int]:
    """首長選舉有資料的年份，新到舊。"""
    return sorted({t.session for t in themes if t.subject in LOCAL_HEADS}, reverse=True)


def fetch_local_winners(client: PoliteClient, session: int | None = None) -> list[Person]:
    """最近一次（或指定民國年）地方選舉的直轄市長、縣市長、議員、鄉鎮市長、原住民區長當選人。"""
    themes = local_themes(client)
    session = session or latest_session(t for t in themes if t.subject in LOCAL_HEADS)
    return [p for t in themes if t.session == session
            for p, won in (_village_results if t.subject == "V0" else _results)(client, t) if won]


def fetch_local(client: PoliteClient, session: int | None = None) -> list[Person]:
    """LK-231：最近一次地方選舉的當選人（現任）與未當選參選人（參選人）＋上一次的當選人（前任）。
    LK-242：上一次沒當選的也收，標參選人（同一人兩次都沒當選時，新聞連到較新那筆，見 best）。"""
    themes = local_themes(client)
    sessions = local_sessions(themes)
    session = session or (sessions[0] if sessions else None)
    previous = max((s for s in sessions if session and s < session), default=None)
    out: list[Person] = []
    for t in themes:
        results = _village_results if t.subject == "V0" else _results
        if t.session == session:
            out += [replace(p, standing=CURRENT if won else CANDIDATE) for p, won in results(client, t)]
        elif t.session == previous:
            out += [replace(p, standing=FORMER if won else CANDIDATE) for p, won in results(client, t)]
    return out


def fetch_legislator_candidates(client: PoliteClient, term: int) -> list[Person]:
    """LK-231：這一屆立委選舉沒當選的區域、原住民參選人（中選會）。不分區只有政黨票，不收。"""
    themes = [t for t in parse_themes("L0", _json(client, f"{CEC_BASE}/list/ELC_L0.json"))
              if t.session == term and t.legislator_type in ("L1", "L2", "L3")]
    return [replace(p, standing=CANDIDATE) for t in themes for p, won in _results(client, t) if not won]


# ── 新聞裡的名字是不是以公職身分出現 ──────────────────────────────────

# 名字前面或後面緊接著這些字，才算新聞以公職或參選人身分寫他（「議員王小明」「王小明議員」「立委王小明」）
ROLE_WORDS = {
    LEGISLATOR: ("立法委員", "立委", "委員"),
    MAYOR: ("市長", "縣長", "準市長", "準縣長"),
    COUNCILOR: ("市議員", "縣議員", "議員"),
    TOWNSHIP: ("鄉長", "鎮長", "市長"),  # 縣轄市長（竹北市長）也叫市長，靠縣市、鄉鎮市名分
    DISTRICT: ("區長",),
    # LK-241；單獨的「代表」太常見（公司代表、學生代表），不算
    VILLAGE: ("里長", "村長"),
    DELEGATE: ("鄉民代表", "鎮民代表", "市民代表", "區民代表", "鄉代表", "鎮代表", "市代表", "區代表",
               "代表會主席", "代表會副主席", "鄉代", "鎮代"),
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
    2. 同一個人的不同屆（同名、同身分、同縣市）合成一筆，連到現任那筆（LK-231）。
    3. 剩兩人以上，看新聞裡有沒有其中恰好一人的縣市（鄉鎮市長、區長、代表也看鄉鎮市區名；村里長看村里名與鄉鎮市區名，LK-241）；還是分不出就不收。
    """
    roles = roles_mentioned(text, name)
    if not roles:
        return None
    specific = roles - {"any"}
    pool = collapse((pk, p) for pk, p in candidates if not specific or p.role in specific)
    if len(pool) > 1:
        folded = _fold(text)
        local = [(pk, p) for pk, p in pool if p.county and _fold(p.county) in folded
                 or p.role != LEGISLATOR and _fold(p.area) in folded
                 or p.place and _fold(p.place) in folded
                 or p.role == VILLAGE and p.town and _fold(p.town) in folded]
        pool = local
    return pool[0][0] if len(pool) == 1 else None


def all_people(client: PoliteClient, legislator_term: int, local_session: int | None = None) -> Iterator[Person]:
    """LK-231 擴大後的整份名冊：現任立委＋前一屆立委＋這一屆立委落選人＋地方選舉（現任、參選人、前任）。"""
    yield from fetch_legislators(client, legislator_term)
    yield from fetch_legislators(client, legislator_term - 1, FORMER)
    yield from fetch_legislator_candidates(client, legislator_term)
    yield from fetch_local(client, local_session)
