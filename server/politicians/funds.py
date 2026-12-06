"""政治獻金賸餘捐贈公益團體（LK-226）：寫入、對組織、對政治人物、前台讀取。

對組織：先用統編對 Organization.ubn，對不到再用名稱（同 news/gifts.py Roster.org 的規則：
去掉法人字樣後完全相同、只有一個組織叫這個名字、名稱不是太常見）。都對不到照樣存，前台不連組織頁。

對政治人物：申報人姓名＋選舉名稱推得出的身分＋下載網址上的縣市，對 LK-227 名冊。
LK-231 起名冊含鄉鎮市長、區長、前一屆當選人與最近一次的落選人：先找同一場選舉（屆別或選舉年）的那一筆，
再連到同一個人（同名、同身分、同縣市）最新的那筆（現任＞前任＞參選人）。
對不到（更早的落選人、選的是總統或民代等）就在名冊表建一筆 in_office=False、from_funds=True 的人，
讓不在名冊上的參選人也有頁面（條件確認第 3 條：照樣具名公開）。
每次同步完都重對一次（relink）：名冊後來有了這個人、或站上後來有了這個組織，舊紀錄也會接上。
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable

from django.db import transaction
from django.utils import timezone
from npofile_crawler import news as feeds
from npofile_crawler import political_funds as pf
from npofile_crawler import politicians as pc

from orgs.models import Organization

from .models import FundDataset, FundGift, Politician

MAX_ON_ORG = 20


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").replace("台", "臺").strip()


# ── 對組織 ────────────────────────────────────────────────────────────


class OrgIndex:
    """統編 → 組織 id；名稱比對字串 → 組織 id（名稱唯一、不太常見，同 news.gifts.Roster）。"""

    def __init__(self):
        count: Counter = Counter()
        names: dict[str, int] = {}
        self.ubns: dict[str, int] = {}
        for pk, ubn, name in Organization.objects.values_list("pk", "ubn", "name").iterator():
            self.ubns[ubn] = pk
            k = feeds.search_key(name)
            count[k] += 1
            names[k] = pk
        self.names = {k: pk for k, pk in names.items() if count[k] == 1 and feeds.skip_reason(k) is None}

    def match(self, ubn: str, name: str) -> int | None:
        if ubn and ubn in self.ubns:
            return self.ubns[ubn]
        return self.names.get(feeds.search_key(name))


# ── 對政治人物 ────────────────────────────────────────────────────────


def election_term(election: str) -> str:
    """「113年立法委員選舉」→「113」；「第10屆臺北市立法委員補選」→「第10屆」。"""
    e = _fold(election)
    m = re.match(r"(\d{2,3})年", e) or re.match(r"(第\d+屆)", e)
    return m.group(1) if m else ""


def roster_term(election: str) -> str:
    """選舉名稱 → 名冊上的屆別欄：立委是屆別（「113年立法委員選舉」→「11」、「第10屆…補選」→「10」），其他是民國年。"""
    e = _fold(election)
    if pf.role_of(e) == pf.LEGISLATOR:
        m = re.match(r"(\d{2,3})年", e)
        if m:
            term = pf.LEGISLATOR_TERM.get(int(m.group(1)))
            return str(term) if term else ""
        m = re.match(r"第(\d+)屆", e)
        return m.group(1) if m else ""
    m = re.match(r"(\d{2,3})年", e)
    return m.group(1) if m else ""


def _person(p: Politician) -> pc.Person:
    return pc.Person(p.name, p.role, p.area, p.party, p.term, p.source_url, p.standing)


def _county(p: Politician) -> str:
    if not p.from_funds:
        return _fold(_person(p).county)
    return _fold(p.area)


def _stub_label(election: str, county: str) -> str:
    """還沒對上參選名單時的稱呼：一般選舉用「111年苗栗縣後龍鎮長參選人」；補選等組不出來的用申報上的職稱。"""
    return pf.candidate_label(election, county, False) if pf.cec_target(election) else pf.office_label(election, county)


class PoliticianIndex:
    """姓名 → 名冊上的人（含已不在名冊上、與之前建過的 from_funds）。"""

    def __init__(self, lookup: pf.CandidateLookup | None = None):
        self.by_name: dict[str, list[Politician]] = {}
        for p in Politician.objects.all():
            self.by_name.setdefault(p.name, []).append(p)
        self.created = 0
        self.lookup = lookup  # 中選會候選人名單（含落選人）：補上名冊外申報人的黨籍與「當選人／參選人」
        self.checked: set[int] = set()
        self.candidates = 0

    def _enrich(self, p: Politician, election: str, county: str) -> Politician:
        """由申報建檔的人：參選名單裡這場選舉剛好一位同名（縣市對得上）才補，對不到就維持申報上的稱呼。"""
        if not self.lookup or p.pk in self.checked or p.party:
            return p
        self.checked.add(p.pk)
        c = self.lookup.find(p.name, election, county)
        if c is None:
            return p
        p.party = c.party[:50]
        p.label = pf.candidate_label(election, county or c.area, c.won)
        p.area = p.area or c.area[:3]
        p.source_url = pf.CEC_PAGE
        p.save(update_fields=["party", "label", "area", "source_url"])
        self.candidates += 1
        return p

    def _latest(self, p: Politician) -> Politician:
        """同一個人（同名、同身分、同縣市）在名冊上的好幾屆，連到最新的那筆：現任＞前任＞參選人（LK-231）。"""
        rows = [q for q in self.by_name.get(p.name, []) if not q.from_funds and q.in_office
                and _person(q).same_person_key == _person(p).same_person_key]
        if not rows:
            return p
        pk, _ = pc.best((q.pk, _person(q)) for q in rows)
        return next(q for q in rows if q.pk == pk)

    @staticmethod
    def _one(pool: list[Politician], county: str) -> Politician | None:
        """同名同身分有兩位以上時要縣市對得上；同一個人的不同屆算一位。"""
        local = [p for p in pool if county and _county(p) == county]
        people = {_person(p).same_person_key for p in local}
        if len(people) == 1:
            return local[0]
        if not local and len({_person(p).same_person_key for p in pool}) == 1 and not _county(pool[0]):
            return pool[0]  # 不分區、原住民立委名冊上沒有縣市
        return None

    def match(self, name: str, election: str, area: str, source_url: str) -> Politician:
        role, county = pf.role_of(election), _fold(area)
        same = [p for p in self.by_name.get(name, []) if p.role == role]
        roster = [p for p in same if not p.from_funds]
        # LK-231：先找同一場選舉（同屆別或選舉年）的那一筆，再來名冊上的現任、最後名冊上任何一屆；
        # 對到後連到同一個人最新的那筆
        term = roster_term(election)
        pools = ([p for p in roster if term and p.term == term],
                 [p for p in roster if p.in_office and p.standing == Politician.Standing.CURRENT],
                 roster)
        for pool in pools:
            if pool and (found := self._one(pool, county)):
                return self._latest(found)
        term = election_term(election) or "?"
        stub_area = county or ("全國" if "總統" in election else "")
        # 之前建的空殼：身分照新的判斷；LK-231 之前鄉鎮市長、區長的空殼身分是 other，也接著用
        stubs = [p for p in self.by_name.get(name, []) if p.from_funds and p.role in (role, Politician.Role.OTHER)]
        for p in stubs:
            if p.term == term and p.area == stub_area:
                return self._enrich(p, election, county)
        p = Politician.objects.create(
            name=name, role=role, area=stub_area, term=term, party="", source_url=source_url,
            in_office=False, last_seen=timezone.now(), from_funds=True, label=_stub_label(election, county),
        )
        self.by_name.setdefault(name, []).append(p)
        self.created += 1
        return self._enrich(p, election, county)


# ── 寫入 ──────────────────────────────────────────────────────────────


@transaction.atomic
def store(dataset: pf.Dataset, gifts: Iterable[pf.Gift], zip_count: int, orgs: OrgIndex | None = None,
          people: PoliticianIndex | None = None) -> Counter:
    """寫入一個資料集的公益捐贈：新的建立、舊的更新（下架狀態保留）；這個資料集這次沒有的列刪掉（官方更正）。"""
    orgs = orgs or OrgIndex()
    people = people or PoliticianIndex()
    now = timezone.now()
    stats: Counter = Counter()
    keep: set[int] = set()
    for g in gifts:
        org_id = orgs.match(g.ubn, g.recipient)
        politician = people.match(g.declarant, g.election, g.area, dataset.page_url)
        obj, created = FundGift.objects.update_or_create(
            dataset_id=g.dataset_id, area=g.area, declarant=g.declarant[:50], election=g.election[:100],
            report=g.report[:30], gift_date=g.gift_date, recipient_name=g.recipient[:200], amount=g.amount,
            occurrence=g.occurrence,
            defaults={"recipient_ubn": g.ubn, "purpose": g.purpose[:200], "organization_id": org_id,
                      "politician": politician, "fetched_at": now},
        )
        keep.add(obj.pk)
        stats["gifts"] += 1
        stats["created" if created else "updated"] += 1
        stats["org_matched"] += org_id is not None
    stats["removed"] = FundGift.objects.filter(dataset_id=dataset.id).exclude(pk__in=keep).delete()[0]
    FundDataset.objects.update_or_create(
        dataset_id=dataset.id,
        defaults={"name": dataset.name[:200], "updated": dataset.updated, "zip_count": zip_count,
                  "gift_count": stats["gifts"], "processed_at": now},
    )
    return stats


def pending(datasets: Iterable[pf.Dataset]) -> list[pf.Dataset]:
    """新的資料集、或目錄的更新時間變了的才要下載。"""
    done = dict(FundDataset.objects.values_list("dataset_id", "updated"))
    return [d for d in datasets if d.id not in done or done[d.id] != d.updated]


@transaction.atomic
def relink(lookup: pf.CandidateLookup | None = None) -> Counter:
    """重對所有紀錄：站上後來有了的組織、名冊後來有了的人接上。用不到的 from_funds 空殼不刪（沒紀錄就不產生頁面）。"""
    orgs, people = OrgIndex(), PoliticianIndex(lookup)
    stats: Counter = Counter()
    for g in FundGift.objects.select_related("politician"):
        org_id = orgs.match(g.recipient_ubn, g.recipient_name)
        source = g.politician.source_url if g.politician else g.dataset_url
        p = people.match(g.declarant, g.election, g.area, source)
        if org_id != g.organization_id or p.pk != g.politician_id:
            g.organization_id, g.politician = org_id, p
            g.save(update_fields=["organization", "politician"])
            stats["changed"] += 1
    stats["created_politicians"] = people.created
    stats["candidates"] = people.candidates
    return stats


def summary() -> dict:
    qs = FundGift.objects.all()
    return {
        "datasets": FundDataset.objects.count(),
        "gifts": qs.count(),
        "org_matched": qs.filter(organization__isnull=False).count(),
        "declarants": qs.values("declarant").distinct().count(),
        "in_roster": Politician.objects.filter(fund_gifts__isnull=False, from_funds=False, in_office=True).distinct().count(),
        # LK-231：名冊上的再分現任、前任、參選人
        **{f"in_roster_{s}": Politician.objects.filter(fund_gifts__isnull=False, from_funds=False, in_office=True,
                                                     standing=s).distinct().count() for s in Politician.Standing.values},
        "left_roster": Politician.objects.filter(fund_gifts__isnull=False, from_funds=False, in_office=False).distinct().count(),
        "from_funds": Politician.objects.filter(fund_gifts__isnull=False, from_funds=True).distinct().count(),
    }


# ── 前台 ──────────────────────────────────────────────────────────────


def visible():
    return FundGift.objects.filter(hidden=False).exclude(politician__hidden=True)


def _source(g: FundGift) -> dict:
    return {"source": pf.SOURCE_LABEL, "dataset_url": g.dataset_url}


def for_politician(politician: Politician) -> list[dict]:
    """政治人物頁「政治獻金賸餘捐贈」：新到舊。受贈方對到站上組織才給 recipient_org_ubn（連組織頁用）。"""
    if politician.hidden:
        return []
    return [
        {"recipient_name": g.recipient_name, "recipient_ubn": g.recipient_ubn or None,
         "recipient_org_ubn": g.organization.ubn if g.organization else None,
         "amount": g.amount, "gift_date": g.gift_date, "election": g.election, "report": g.report,
         "purpose": g.purpose, **_source(g)}
        for g in visible().filter(politician=politician).select_related("organization")
    ]


def for_org(org: Organization) -> list[dict]:
    """組織頁「政治人物以政治獻金捐贈」：新到舊最多 20 筆。不併進捐款金額與趨勢圖。"""
    rows = visible().filter(organization=org).select_related("politician")[:MAX_ON_ORG]
    out = []
    for g in rows:
        p = g.politician
        out.append({
            "declarant": g.declarant, "politician_id": p.pk if p else None,
            "title": p.title if p else pf.office_label(g.election, g.area),
            "party": p.party if p else "",  # LK-230：組織頁人名旁標政黨顏色
            "election": g.election, "amount": g.amount, "gift_date": g.gift_date, **_source(g),
        })
    return out
