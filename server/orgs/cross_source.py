"""跨來源判重（LK-357）：同一筆企業、團體捐款被兩個以上的來源各收一次，只算一次。口徑見 tickets/LK-357〈需求細節〉。

年度清冊與每月徵信之間的去重（LK-48、LK-118）在 `annual_lists`；這支接在它後面，多比對重大訊息、保險業捐贈表、國營事業、
銀行官網與勸募清冊。**預設關閉**（`DedupeSwitch`）：沒打開之前 `annual_lists` 完全照舊，這支不會被呼叫。

- 先認是不是同一家公司：捐款人編號、統一編號，或去掉公司字尾與分行、部門後的名稱相同。集團裡不同的公司不是同一家。
- 同組織、同金額、不同來源：兩邊都有日期的相差 31 天內算同一筆，32～186 天給人看；只有年度的看同一年，跨年底給人看；
  每月徵信看同一個月。
- 一邊一筆、另一邊分成幾筆，加總一元不差：同一筆。重大訊息對分期撥款給人看。
- 同一年兩邊都有、金額對不齊：給人看。
- 一對一配：一邊兩筆、另一邊一筆，只消掉一筆。
- 名稱被遮住的捐款人認不出是誰，只認捐款人編號，不靠名稱認成別人。

`find_matches` 只吃一個受贈組織的資料、不碰資料庫，方便測試與唯讀試算。
"""

from __future__ import annotations

import hashlib
import itertools
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from npofile_crawler.corporate_gifts import INS_SOURCE_NAME, MOPS_SOURCE_NAME
from npofile_crawler.donors import is_masked

MOHW, INS, SOE, BANK, MONTHLY, RECEIVE, PAY, MOPS, PARTNER, OTHER = (
    "mohw", "ins", "soe", "bank", "monthly", "receive", "pay", "mops", "partner", "other",
)
# 留哪一筆的順序。重大訊息排後面：那是董事會決議，可能是上限，不一定等於實際撥款
PRIORITY = (MOHW, INS, SOE, BANK, MONTHLY, RECEIVE, PAY, MOPS, PARTNER, OTHER)
LABELS = {
    MOHW: "衛福部勸募清冊", INS: "保險業捐贈表", SOE: "國營事業明細", BANK: "銀行官網", MONTHLY: "每月徵信",
    RECEIVE: "年度清冊（接受）", PAY: "年度清冊（支付）", MOPS: "重大訊息", PARTNER: "組織官網與年報", OTHER: "其他",
}
DATED = frozenset((MOHW, INS, MOPS))  # 有實際日期；國營事業多半只到月、銀行有些只有期間
SURE, REVIEW = "sure", "review"
SAME_DAYS, REVIEW_DAYS = 31, 186
MIN_CROSS_DONOR_AMOUNT = 100_000  # 不同捐款人之間（金控與子公司）只看這個金額以上的
MIN_SIMILAR_AMOUNT = 10_000


@dataclass(eq=False)
class Row:
    id: int
    donor_id: int
    name: str
    ubn: str
    donor_kind: str
    amount: int
    on: date | None
    year: int  # 民國年；不知道是 0
    kind: str
    duplicate: bool = False  # 年度清冊、每月徵信那一層已經判成重複
    confirmed: bool = False  # 人看過公告、確認是哪一家捐的（DonationCorrection）：不再跟集團裡別家、名稱相近的配
    core: str = ""
    entity: str = ""


@dataclass(eq=False)
class Match:
    level: str
    rule: str
    marked: list[Row]
    kept: list[Row]
    key: str = field(default="")

    @property
    def amount(self) -> int:
        return sum(r.amount for r in self.marked)


def source_kind(source_name: str, has_project: bool, month_only: bool, direction: str | None) -> str:
    if source_name == MOPS_SOURCE_NAME:
        return MOPS
    if source_name == INS_SOURCE_NAME:
        return INS
    if has_project:
        return MOHW
    if direction:
        return RECEIVE if direction == "receive" else PAY
    if source_name.startswith("國營"):
        return SOE
    if source_name.startswith("銀行官網"):
        return BANK
    if month_only:
        return MONTHLY
    return PARTNER if "官網與年報" in source_name else OTHER


_NOT_ITSELF = re.compile(r"基金|信託專戶|公益信託|工會|福利|同仁|員工|代收|社團|聯誼")


def company_core(name: str) -> str:
    """比對用的公司名稱主體：去掉法人字樣、公司字尾，以及掛在後面的分行、部門。信託、基金、工會、員工、代收是別的單位，不去。"""
    n = re.sub(r"\s", "", name).replace("臺", "台")
    n = re.sub(r"\(股\)公司|（股）公司", "股份有限公司", n)
    n = re.sub(r"[(（][^()（）]*[)）]$", "", n) or n
    n = n.replace("(股)有限公司", "股份有限公司")
    n = re.sub(r"^(財團法人|社團法人)", "", n)
    n = re.sub(r"(?<!有限)公司$", "", n)
    n = re.sub(r"產險$", "產物保險", n)
    n = re.sub(r"人壽$", "人壽保險", n)
    if not _NOT_ITSELF.search(n):
        n = re.sub(r"((?:股份)?有限公司).+$", r"\1", n)
        n = re.sub(r"(銀行|人壽保險|產物保險)(?!股份|有限).*(處|部|分行|中心|暨|營業部|科|組)$", r"\1", n)
    n = re.sub(r"(國際)?商業銀行", "銀行", n)
    return re.sub(r"(股份有限公司|有限公司)(台灣分公司)?$", "", n)


class Entities:
    """哪些捐款人是同一家。known：全站有統編的捐款人 [(編號, 名稱, 類型, 統編)]，讓同一個統編的兩種名稱也連得起來。"""

    def __init__(self, known: Iterable[tuple[int, str, str, str]] = ()):
        self._parent: dict[str, str] = {}
        self._core: dict[str, str] = {}
        for donor_id, name, kind, ubn in known:
            self.add(donor_id, name, kind, ubn)

    def _find(self, x: str) -> str:
        self._parent.setdefault(x, x)
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]
            x = self._parent[x]
        return x

    def core(self, name: str) -> str:
        if name not in self._core:
            self._core[name] = company_core(name)
        return self._core[name]

    def add(self, donor_id: int, name: str, kind: str, ubn: str) -> None:
        me = f"i{donor_id}"
        if ubn:
            self._parent[self._find(me)] = self._find(f"u{ubn}")
        core = self.core(name)
        if len(core) >= 2 and not is_masked(name):
            self._parent[self._find(me)] = self._find(f"c{kind}|{core}")

    def fill(self, rows: list[Row]) -> None:
        for r in rows:
            self.add(r.donor_id, r.name, r.donor_kind, r.ubn)
        for r in rows:
            r.core, r.entity = self.core(r.name), self._find(f"i{r.donor_id}")


def _when(a: Row, b: Row) -> tuple[int, int] | None:
    """兩筆的時間關係：(0, 天數) 是同一筆、(1, 天數) 給人看、None 不可能是同一筆。"""
    if a.kind in DATED and b.kind in DATED and a.on and b.on:
        gap = abs((a.on - b.on).days)
        return (0, gap) if gap <= SAME_DAYS else (1, gap) if gap <= REVIEW_DAYS else None
    if MONTHLY in (a.kind, b.kind):
        same = a.on and b.on and (a.on.year, a.on.month) == (b.on.year, b.on.month)
        return (0, 0) if same else None
    if a.year == b.year:
        return 0, 0
    dated, other = (a, b) if a.kind in DATED else (b, a)
    if dated.kind in DATED and dated.on and abs(a.year - b.year) == 1:
        late = other.year > dated.year and dated.on.month >= 11
        early = other.year < dated.year and dated.on.month <= 2
        if late or early:
            return 1, 400
    return None


def _subset(rows: list[Row], total: int, largest: int = 4) -> list[Row] | None:
    if len(rows) > 40:
        return None
    for n in range(2, min(largest, len(rows)) + 1):
        for c in itertools.combinations(rows, n):
            if sum(r.amount for r in c) == total:
                return list(c)
    return None


def _sums_to(rows: list[Row], total: int) -> list[Row] | None:
    return rows if sum(r.amount for r in rows) == total else _subset(rows, total)


def _month(r: Row) -> tuple[int, int] | None:
    return (r.on.year, r.on.month) if r.on else None


def _match_entity(rows: list[Row], used: dict[int, set[str]]) -> list[Match]:
    """同一家公司捐給同一個組織的各來源互相比。used：留下的那筆已經配掉哪些來源。"""
    out: list[Match] = []
    kinds = sorted({r.kind for r in rows}, key=PRIORITY.index)
    kept = [r for r in rows if r.kind == kinds[0]]
    for kind in kinds[1:]:
        new = [r for r in rows if r.kind == kind]
        pairs = []
        for i, r in enumerate(new):
            for j, k in enumerate(kept):
                if r.amount == k.amount and not (r.duplicate and k.duplicate) and (w := _when(r, k)):
                    # 已經判成重複的先配掉，不然另一筆會被多刪
                    pairs.append((not r.duplicate, *w, i, j))
        done_new, done_kept = set(), set()
        for _, level, gap, i, j in sorted(pairs):
            if i in done_new or j in done_kept:
                continue
            done_new.add(i)
            done_kept.add(j)
            r, k = new[i], kept[j]
            used[k.id].add(kind)
            if r.duplicate or k.duplicate:
                continue
            both_dated = r.kind in DATED and k.kind in DATED
            note = f"日期差 {gap} 天" if both_dated else "同一年" if level == 0 else "跨年底"
            out.append(Match(REVIEW if level else SURE, f"同額，{note}", [r], [k]))
        left = [r for i, r in enumerate(new) if i not in done_new and not r.duplicate]
        free = [k for j, k in enumerate(kept) if j not in done_kept and not k.duplicate]
        # 這個來源的一筆＝既有的幾筆
        for r in list(left):
            if kind == MOPS:
                near = [k for k in free if (k.on and r.on and -SAME_DAYS <= (k.on - r.on).days <= 366)
                        or (not k.on and k.year in (r.year, r.year + 1))]
            else:
                near = [k for k in free if (w := _when(r, k)) and w[0] == 0]
            if len(near) < 2 or not (hit := _sums_to(near, r.amount)):
                continue
            sure = kind != MOPS and (len(hit) == len(near) or len(hit) <= 3)
            out.append(Match(SURE if sure else REVIEW, f"{len(hit)} 筆加總剛好相等", [r], hit))
            left.remove(r)
            free = [k for k in free if k not in hit]
        # 反過來：既有的一筆＝這個來源的幾筆
        for k in list(free):
            near = [r for r in left if (w := _when(r, k)) and w[0] == 0]
            if len(near) < 2 or not (hit := _sums_to(near, k.amount)):
                continue
            sure = len(hit) == len(near) or len(hit) <= 3
            out += [Match(SURE if sure else REVIEW, f"{len(hit)} 筆加總剛好等於另一來源的一筆", [r], [k]) for r in hit]
            left = [r for r in left if r not in hit]
            free.remove(k)
        # 同一年兩邊都有、金額對不齊：可能一邊包含另一邊
        # 每月徵信一個月一個月比：整年放一起的話，下個月的名單一進來，已經決定過的那個月就認不得了
        def span(r: Row, kind=kind):
            return _month(r) or () if kind == MONTHLY else r.year

        for when in sorted({span(r) for r in left}):
            mine = [r for r in left if span(r) == when]
            theirs = [k for k in free if span(k) == when and (kind != MONTHLY or k.on)]
            if not theirs or (kind in DATED and all(k.kind in DATED for k in theirs)):
                continue  # 兩邊都有日期又對不上：不同筆
            if kind != MOPS and sum(r.amount for r in mine) > sum(k.amount for k in theirs):
                mine, theirs = theirs, mine  # 留合計大的那邊；公告對清冊一律標公告
            out.append(Match(REVIEW, "同一年兩邊都有、金額不同，可能一邊包含另一邊", mine, theirs))
        kept += [r for i, r in enumerate(new) if i not in done_new]
    return out


RULE_HOLDING = "金控或同集團公告、保險子公司也列同額，可能是同一筆"  # 說明頁（orgs.credited）也靠這條認母子公司


def find_matches(rows: list[Row]) -> list[Match]:
    """一個受贈組織的企業、團體捐款 → 哪幾筆跟哪幾筆是同一筆。rows 要先經過 `Entities.fill`。"""
    rows = sorted((r for r in rows if r.amount > 0), key=lambda r: r.id)
    groups: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        groups[r.entity].append(r)
    used: dict[int, set[str]] = defaultdict(set)
    out: list[Match] = []
    for members in groups.values():
        out += _match_entity(members, used)
    for members in groups.values():  # 重大訊息自己短期內兩則同額：可能是更正重發
        mops = sorted((r for r in members if r.kind == MOPS and not r.duplicate and r.on), key=lambda r: (r.amount, r.on))
        for a, b in itertools.pairwise(mops):
            if a.amount == b.amount and (gap := (b.on - a.on).days) <= SAME_DAYS:
                out.append(Match(REVIEW, f"重大訊息自己 {gap} 天內兩則，可能是更正重發", [b], [a]))

    done = {r.id for m in out for r in m.marked}
    done |= {r.id for m in out if m.level == SURE or "包含" in m.rule for r in m.kept}
    # 金控公告、保險子公司也列同額，而子公司自己沒有公告：可能是同一筆
    same_amount: dict[int, list[Row]] = defaultdict(list)
    for r in rows:
        if r.amount >= MIN_CROSS_DONOR_AMOUNT and not r.duplicate and not r.confirmed and r.kind in (INS, MOPS) and r.on:
            same_amount[r.amount].append(r)
    for members in same_amount.values():
        for a, b in itertools.combinations(sorted(members, key=lambda r: PRIORITY.index(r.kind)), 2):
            if (a.entity != b.entity and a.kind == INS and b.kind == MOPS and a.core[:2] == b.core[:2]
                    and abs((a.on - b.on).days) <= SAME_DAYS and MOPS not in used[a.id] and b.id not in done):
                out.append(Match(REVIEW, RULE_HOLDING, [b], [a]))
                done.add(b.id)
    same_amount.clear()
    for r in rows:
        if r.amount >= MIN_SIMILAR_AMOUNT and not r.duplicate and not r.confirmed and r.id not in done:
            same_amount[r.amount].append(r)
    for members in same_amount.values():
        for a, b in itertools.combinations(sorted(members, key=lambda r: PRIORITY.index(r.kind)), 2):
            if (a.entity == b.entity or a.kind == b.kind or a.id in done or b.id in done
                    or a.core[:4] != b.core[:4] or {a.kind, b.kind} == {INS, MOPS} or b.kind in used[a.id]):
                continue
            if (w := _when(a, b)) and w[0] == 0:
                out.append(Match(REVIEW, "名稱相近的兩個單位、同額，可能是同一筆", [b], [a]))
                done |= {a.id, b.id}
    _set_keys(out)
    return out


def _signature(r: Row) -> str:
    return f"{r.kind}:{r.core}:{r.on or r.year}:{r.amount}"


def _set_keys(matches: list[Match]) -> None:
    """每一對的識別碼：只用來源、公司、日期、金額，不用資料庫編號。清冊每次重讀都會刪掉重建、編號會變，
    人工決定要靠這個認得是同一對。完全一樣的兩對加序號。"""
    seen: Counter[str] = Counter()
    for m in matches:
        raw = "|".join(sorted(map(_signature, m.marked))) + "=>" + "|".join(sorted(map(_signature, m.kept)))
        seen[raw] += 1
        m.key = hashlib.sha1(f"{raw}#{seen[raw]}".encode()).hexdigest()
