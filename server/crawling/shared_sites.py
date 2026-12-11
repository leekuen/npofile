"""兩個以上組織登記同一個官網時，官網上的一份報告是誰的（LK-283）。

例：孩子的書屋文教基金會與臺東縣教育發展協會都登記 bookhouse.org.tw，爬蟲原本把網站上每一份報告、
讀出來的財務數字同時掛給兩家。這裡依兩家名稱的「識別字」（名稱裡對方沒有的字）比對報告標題與檔名：

- OWN：這份是爬的這一家的（只比對到自己的識別字；只登記一家的官網一律是 OWN）
- OTHER：是兄弟組織的（只比對到別家的識別字；或自己已註銷、兄弟組織有營運中的）——不掛
- UNCLEAR：看不出來（兩邊都比對到或都沒比對到）——照收但留在審核佇列給管理員挑，不讀數字
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from npofile_crawler import orgsite

from orgs.models import Organization

OWN, OTHER, UNCLEAR = orgsite.DOC_OWN, orgsite.DOC_OTHER, orgsite.DOC_UNCLEAR

# 網域相同、網址不同就不是同一頁的網站：短網址、個人連結頁（票的邊界：不處理這類共用網域）
LINK_HOSTS = (*orgsite.SHORTENER_HOSTS, "portaly.cc")
MIN_COMMON = 2  # 兩家名稱共同的片段至少幾個字才拿掉（單一個字太常見，例：「會」）
GRAM_SIZES = (2, 3, 4)
# 太常見、單獨出現時不能代表哪一家的詞（例：愛幫、一起夢想、台灣沐風名稱都有「台灣」；沐風靠「台灣沐」一樣認得出）
COMMON_WORDS = {"台灣", "中華", "全國", "國際"}


def _norm(text: str) -> str:
    return text.replace("臺", "台").lower()


def site_key(url: str) -> str:
    """認「同一個官網」的鍵：網址主機（去掉 www.）；短網址、個人連結頁要整串網址相同。"""
    if not orgsite.is_crawlable_site(url):
        return ""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    if any(host == h or host.endswith("." + h) for h in LINK_HOSTS):
        return host + parts.path.rstrip("/")
    return host


def _covered(name: str, other: str) -> list[bool]:
    """name 的每個字是不是落在兩家共同的片段（至少 MIN_COMMON 個字）裡。"""
    covered = [False] * len(name)
    for i in range(len(name)):
        for j in range(len(name), i + MIN_COMMON - 1, -1):
            if name[i:j] in other:
                for k in range(i, j):
                    covered[k] = True
                break
    return covered


def name_marks(name: str, siblings: Iterable[str]) -> set[str]:
    """名稱的識別字：含有「兄弟組織名稱沒有的字」的 2～4 字片段，而且片段本身不在任何兄弟組織的名稱裡。
    例：台灣沐風關懷協會 vs 台中市沐風關懷協會 → 「台灣」對「台中」；財團法人天主教靈醫會被對方整個包含 → 沒有。"""
    name = _norm(name)
    others = [_norm(s) for s in siblings]
    covered = [all(c) for c in zip(*(_covered(name, o) for o in others))] if others else [False] * len(name)
    marks = set()
    for size in GRAM_SIZES:
        for i in range(len(name) - size + 1):
            gram = name[i:i + size]
            if all(covered[i:i + size]) or gram in COMMON_WORDS or any(gram in o for o in others):
                continue
            marks.add(gram)
    return marks


def doc_text(title: str, url: str) -> str:
    """拿來比對的字：報告標題＋解碼後的網址（檔名常寫是哪一家的，例：113年華光智能發展中心決算及工作報告.pdf）。"""
    return _norm(f"{title} {unquote(url)}")


@dataclass(frozen=True)
class _Org:
    ubn: str
    name: str
    active: bool


class SharedSites:
    """共用官網的對照表：{官網鍵: [組織…]}，只留兩家以上的。"""

    def __init__(self, orgs: Iterable[tuple[str, str, str, str]]):
        """orgs：(統編, 名稱, 官網, 營運狀態)。"""
        groups: dict[str, list[_Org]] = {}
        self.key_of: dict[str, str] = {}
        for ubn, name, website, status in orgs:
            key = site_key(website or "")
            if not key:
                continue
            self.key_of[ubn] = key
            groups.setdefault(key, []).append(_Org(ubn, name, status == Organization.Status.ACTIVE))
        self.groups = {k: v for k, v in groups.items() if len(v) > 1}
        self._marks: dict[str, set[str]] = {}
        for members in self.groups.values():
            for m in members:
                self._marks[m.ubn] = name_marks(m.name, [o.name for o in members if o.ubn != m.ubn])

    @classmethod
    def from_db(cls) -> SharedSites:
        return cls(Organization.objects.exclude(website="").values_list("ubn", "name", "website", "status"))

    def siblings(self, ubn: str) -> list[_Org]:
        return [o for o in self.groups.get(self.key_of.get(ubn, ""), []) if o.ubn != ubn]

    def describe(self, ubn: str) -> str:
        """審核佇列看的說明：和哪幾家共用官網。"""
        return "、".join(f"{o.name}（{o.ubn}）" for o in self.siblings(ubn))

    def judge(self, ubn: str, title: str, url: str) -> str:
        siblings = self.siblings(ubn)
        if not siblings:
            return OWN
        me = next(o for o in self.groups[self.key_of[ubn]] if o.ubn == ubn)
        if not me.active and any(o.active for o in siblings):
            return OTHER
        text = doc_text(title, url)
        mine = any(m in text for m in self._marks.get(ubn, ()))
        # 已註銷的兄弟組織不跟營運中的搶（書屋、為台灣而教的協會都已註銷）
        rivals = [o for o in siblings if o.active or not me.active]
        theirs = any(any(m in text for m in self._marks.get(o.ubn, ())) for o in rivals)
        if mine and not theirs:
            return OWN
        if theirs and not mine:
            return OTHER
        if not rivals:
            return OWN
        return UNCLEAR

    def judge_doc(self, ubn: str, doc: orgsite.DocLink) -> str:
        return self.judge(ubn, doc.title, f"{doc.url} {doc.file_url}")

    def ubns(self) -> set[str]:
        return {o.ubn for members in self.groups.values() for o in members}


def make_judge(shared: SharedSites):
    """orgsite.fetch 的 judge：看不出來、但這家身上已經有這份報告的（管理員核准過或之前收的）不再丟進審核佇列
    （說明留空），但一樣不讀數字——清理前的錯掛也是「已經有」，不能因此讀走兄弟組織的數字。"""
    attached: set[tuple[str, str]] = set()
    if shared.groups:
        from orgs.models import OrgDocument

        attached = set(OrgDocument.objects.filter(organization__ubn__in=shared.ubns())
                       .values_list("organization__ubn", "url"))

    def judge(ubn: str, doc: orgsite.DocLink) -> tuple[str, str]:
        verdict = shared.judge_doc(ubn, doc)
        if verdict != UNCLEAR or (ubn, doc.url[:1000]) in attached:
            return verdict, ""
        return verdict, shared.describe(ubn)

    return judge
