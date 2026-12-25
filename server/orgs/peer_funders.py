"""組織頁「同議題組織的資助者」（LK-120）：口徑只寫在這裡。

- 同議題：跟這個組織同一個第二層領域（小類）的其他組織；有資助紀錄的其他組織不足 5 家就退到第一層（大類），
  還是不足 3 家就整段不出（回 None）。組織有好幾個小類時，挑有資助紀錄的其他組織最多的那個（非公益類排後面）。
- 資助紀錄：近 5 年、沒被標重複（`period.donation_q`，LK-48）的企業／團體捐款，加上政府補助（`period.grant_q`，
  跨來源重複照組織頁的 `distinct_grants` 只留一筆）。個人、匿名、被隱藏、名稱被遮（`donors.is_masked`，LK-322）、
  替顧客或民眾收的捐款（`donors.is_collected`，LK-325）一律不列不計。
- 彙整以領域為單位算一次放共用快取（資料庫快取，LK-56），key 跟著資料變動；組織頁另外打這支，不拖慢組織資料那一支。
- 公開版／完整版（LK-255）：完整名單只給這個組織已核准的管理者與本站管理員（`community.claims.can_manage`）；
  其他人每組只看前 `PUBLIC_SHOWN` 名，第 4 名以後只回家數（`locked`），逐筆展開也只接受前 3 名的 key。
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from statistics import median

from django.core.cache import cache
from django.db.models import Count, Max, Q, Sum
from npofile_crawler.donors import identity_key, is_collected, is_masked

from . import donor_rules, period, taxonomy
from .models import Donation, Donor, Grant, OrgCategory, Organization

MIN_SUB_PEERS = 5  # 小類裡有資助紀錄的其他組織少於這個數就退到大類
MIN_PEERS = 3  # 少於這個數整段不顯示
RECENT_YEARS = 3  # 「近 3 年有沒有」：今年往前 2 個民國年度
CACHE_SECONDS = 24 * 3600
STAMP_SECONDS = 300
# 不列的規則一改就要升版，舊快取不能再拿出來用：夾著個人（LK-281、LK-324）、整串就是姓名（LK-330）、銀行帳號（LK-286）、
# 連續遮字（LK-322）、代收款（LK-325）
CACHE_VERSION = "v8"
PUBLIC_SHOWN = 3  # 公開版每組列幾名（LK-255）

PRIVATE, GOVERNMENT = "private", "government"
GROUP_LABELS = {PRIVATE: "企業與基金會", GOVERNMENT: "政府補助"}
TYPE_LABELS = {
    "company": "企業", "state_owned": "國營事業", "foundation": "基金會", "group": "團體", "government": "政府機關",
}

# 國營事業（經濟部、財政部、交通部所屬，政府持股過半）：名稱完全相同才算；已民營化的（中華電信、中鋼）是一般企業
STATE_OWNED = frozenset(identity_key(n) for n in (
    "台灣電力股份有限公司", "台灣中油股份有限公司", "台灣糖業股份有限公司", "台灣自來水股份有限公司",
    "中華郵政股份有限公司", "臺灣菸酒股份有限公司", "臺灣港務股份有限公司", "桃園國際機場股份有限公司",
    "國營臺灣鐵路股份有限公司", "臺灣金融控股股份有限公司", "臺灣銀行股份有限公司", "臺灣土地銀行股份有限公司",
    "中國輸出入銀行", "中央印製廠", "中央造幣廠",
))

# 同一個機關在不同表上的寫法
AGENCY_ALIASES = {"職安署": "職業安全衛生署"}


def donor_type(kind: str, name: str) -> str:
    if kind == Donor.Kind.COMPANY:
        return "state_owned" if identity_key(name) in STATE_OWNED else "company"
    return "foundation" if "基金會" in name else "group"


def legal_donations():
    """算進來的捐款：近 5 年、不重複、具名、沒被隱藏的企業與團體。個人與匿名在這裡就擋掉。"""
    return donor_rules.ranked_donations(donor_rules.public_donations(Donation.objects.all()))


def _stamp() -> str:
    """彙整結果會跟著變的資料摘要（同 home._data_stamp 的做法）：資料一變 key 就變，不靠「跑完去清快取」。"""
    key = f"peer_funders:stamp:{CACHE_VERSION}"
    stamp = cache.get(key)
    if stamp is None:
        don = Donation.objects.aggregate(
            n=Count("id"), last=Max("id"), total=Sum("amount"), dup=Count("id", filter=Q(duplicate=True)),
            anon=Count("id", filter=Q(is_anonymous=True)),
        )
        donor = Donor.objects.aggregate(
            n=Count("id"), last=Max("id"), hidden=Count("id", filter=Q(hidden=True)),
            public=Count("id", filter=Q(kind__in=Donor.PUBLIC_KINDS)),
        )
        grant = Grant.objects.aggregate(n=Count("id"), last=Max("id"), total=Sum("amount"))
        cat = OrgCategory.objects.aggregate(n=Count("id"), last=Max("id"), excluded=Count("id", filter=Q(excluded=True)))
        raw = ":".join(str(v) for v in (
            period.today(), *don.values(), *donor.values(), *grant.values(), *cat.values(),
        ))
        stamp = hashlib.sha1(raw.encode()).hexdigest()
        cache.set(key, stamp, STAMP_SECONDS)
    return stamp


def _build(code: str) -> dict:
    """一個領域（大類或小類）裡所有組織的法人資助紀錄。
    rows：(資助者 key, 組織 id, 民國年度或 None, 金額, 金額原文, 用途, 來源編號)。"""
    org_ids = OrgCategory.objects.filter(code=code, excluded=False).values("organization_id")
    funders: dict[str, dict] = {}
    sources: list[tuple[str, str]] = []
    source_idx: dict[tuple[str, str], int] = {}
    rows: list[tuple] = []

    def src(name: str, url: str) -> int:
        k = (name or "", url or "")
        if k not in source_idx:
            source_idx[k] = len(sources)
            sources.append(k)
        return source_idx[k]

    donations = (
        legal_donations().filter(organization_id__in=org_ids)
        .annotate(_y=donor_rules.roc_year())
        .values_list(
            "donor_id", "donor__name", "donor__kind", "organization_id", "_y", "project__period_year", "amount",
            "amount_note", "purpose", "source_name", "source_url",
        )
    )
    unlisted: dict[int, bool] = {}  # 同一位常有好多筆，名稱只判一次
    for donor_id, name, kind, org_id, year, project_year, amount, note, purpose, s_name, s_url in donations:
        if donor_id not in unlisted:
            unlisted[donor_id] = is_masked(name) or is_collected(name)
        if unlisted[donor_id]:
            continue
        key = f"d{donor_id}"
        if key not in funders:
            funders[key] = {"name": name, "type": donor_type(kind, name), "donor_id": donor_id, "group": PRIVATE}
        rows.append((key, org_id, year or project_year, amount, note, purpose, src(s_name, s_url)))

    by_org: dict[int, list[Grant]] = defaultdict(list)
    grants = Grant.objects.filter(period.grant_q(), organization_id__in=org_ids).only(
        "organization_id", "year", "agency", "recipient", "purpose", "approved_on", "amount", "source_name", "source_url",
    )
    for g in grants:  # 順序同組織頁（Meta.ordering），distinct_grants 留下的才會是同一筆
        by_org[g.organization_id].append(g)
    from .serializers import distinct_grants  # serializers 不 import 這支；放這裡只是不讓模組載入順序綁在一起

    for org_id, items in by_org.items():
        for g in distinct_grants(items):
            agency = AGENCY_ALIASES.get(g.agency.strip(), g.agency.strip())
            if not agency:
                continue
            key = f"g:{agency}"
            if key not in funders:
                funders[key] = {"name": agency, "type": "government", "donor_id": None, "group": GOVERNMENT}
            rows.append((key, org_id, g.year, g.amount, "", g.purpose, src(g.source_name, g.source_url)))

    orgs = {
        pk: (ubn, name)
        for pk, ubn, name in Organization.objects.filter(pk__in={r[1] for r in rows}).values_list("pk", "ubn", "name")
    }
    return {"funders": funders, "sources": sources, "rows": rows, "orgs": orgs}


def field_data(code: str) -> dict:
    key = f"peer_funders:{CACHE_VERSION}:{code}:{_stamp()}"
    data = cache.get(key)
    if data is None:
        data = _build(code)
        cache.set(key, data, CACHE_SECONDS)
    return data


def all_codes() -> list[str]:
    return [c for f in taxonomy.FIELDS for c in (f.code, *(s.code for s in f.subs))]


def warm() -> int:
    """排程用：把每個領域先算好。回傳重算了幾個。"""
    stamp, built = _stamp(), 0
    for code in all_codes():
        key = f"peer_funders:{CACHE_VERSION}:{code}:{stamp}"
        if cache.get(key) is None:
            cache.set(key, _build(code), CACHE_SECONDS)
            built += 1
    return built


def _peer_count(data: dict, org_id: int) -> int:
    return len(data["orgs"]) - (1 if org_id in data["orgs"] else 0)


def pick_field(org: Organization) -> tuple[str, dict] | None:
    """比哪個領域：小類夠 5 家就用小類，不夠退大類，再不夠 3 家就不比。"""
    codes = set(org.categories.filter(excluded=False).values_list("code", flat=True))
    order = {c: i for i, c in enumerate(all_codes())}

    def best(candidates: list[str], minimum: int) -> tuple[str, dict] | None:
        found = None
        for code in sorted(candidates, key=order.__getitem__):
            data = field_data(code)
            n = _peer_count(data, org.pk)
            # 非公益類（宗教、公會…）排後面：同時是「社會福利」又是「宗教」的，先跟社會福利比
            rank = (not code.startswith("other"), n)
            if n >= minimum and (found is None or rank > found[0]):
                found = (rank, code, data)
        return found and (found[1], found[2])

    subs = [c for c in codes if c in taxonomy.PARENT]
    tops = {c for c in codes if c in order and c not in taxonomy.PARENT} | {taxonomy.PARENT[c] for c in subs}
    return best(subs, MIN_SUB_PEERS) or best(list(tops), MIN_PEERS)


def _recent_since() -> int:
    return period.today().year - 1911 - (RECENT_YEARS - 1)


def _summaries(data: dict, org_id: int) -> list[dict]:
    this_year, recent_since = period.today().year - 1911, _recent_since()
    acc: dict[str, dict] = {}
    for key, oid, year, amount, note, _purpose, _src in data["rows"]:
        a = acc.setdefault(key, {"orgs": set(), "amounts": [], "recent": False, "records": 0, "self": False})
        if oid == org_id:
            a["self"] = True
            continue
        a["orgs"].add(oid)
        a["records"] += 1
        if amount > 0 and not note:
            a["amounts"].append(amount)
        # 年度晚於今年的多半是清冊打錯（LK-38），不拿來當「近 3 年有」
        if year is not None and recent_since <= year <= this_year:
            a["recent"] = True
    out = []
    for key, a in acc.items():
        if not a["orgs"]:
            continue  # 只資助過本組織的不是「同議題其他組織的資助者」
        f = data["funders"][key]
        out.append({
            "key": key, "name": f["name"], "type": f["type"], "type_label": TYPE_LABELS[f["type"]],
            "group": f["group"], "donor_id": f["donor_id"], "org_count": len(a["orgs"]), "record_count": a["records"],
            "recent": a["recent"], "median_amount": int(median(a["amounts"])) if a["amounts"] else None,
            "funded_self": a["self"],
        })
    # 資助家數多的在前；同數看近 3 年有沒有、再看常見金額
    out.sort(key=lambda x: (-x["org_count"], not x["recent"], -(x["median_amount"] or 0), x["name"]))
    return out


def for_org(org: Organization, full: bool = True) -> dict | None:
    """full=False 是公開版：每組只留前 PUBLIC_SHOWN 名，其餘只回家數 locked。full=True 時 locked 是 None。"""
    picked = pick_field(org)
    if picked is None:
        return None
    code, data = picked
    funders = _summaries(data, org.pk)
    parent = taxonomy.PARENT.get(code)
    groups = []
    locked = {PRIVATE: 0, GOVERNMENT: 0}
    for g in (PRIVATE, GOVERNMENT):
        items = [{k: v for k, v in f.items() if k != "group"} for f in funders if f["group"] == g]
        if not full:
            locked[g] = max(len(items) - PUBLIC_SHOWN, 0)
            items = items[:PUBLIC_SHOWN]
        if items:
            groups.append({"key": g, "label": GROUP_LABELS[g], "funders": items})
    return {
        "field": {
            "code": code, "label": taxonomy.LABELS[code], "level": 2 if parent else 1,
            "parent_label": taxonomy.LABELS[parent] if parent else None,
        },
        "peer_org_count": _peer_count(data, org.pk),
        "since_roc_year": period.since_roc_year(),
        "recent_since_roc_year": _recent_since(),
        "groups": groups,
        "locked": None if full else locked,
    }


def public_keys(org: Organization) -> set[str]:
    """公開版看得到的資助者 key（每組前 PUBLIC_SHOWN 名）：逐筆展開只接受這些。"""
    picked = pick_field(org)
    if picked is None:
        return set()
    _code, data = picked
    funders = _summaries(data, org.pk)
    return {f["key"] for g in (PRIVATE, GOVERNMENT) for f in [x for x in funders if x["group"] == g][:PUBLIC_SHOWN]}


def records_for(org: Organization, funder_key: str) -> dict | None:
    """展開一個資助者：資助了同議題的哪幾家、各哪一年、多少、出處。本組織自己的不列（組織頁上面就有）。"""
    picked = pick_field(org)
    if picked is None:
        return None
    _code, data = picked
    if funder_key not in data["funders"]:
        return None
    by_org: dict[int, list[dict]] = defaultdict(list)
    for key, oid, year, amount, note, purpose, src in data["rows"]:
        if key != funder_key or oid == org.pk:
            continue
        s_name, s_url = data["sources"][src]
        by_org[oid].append({
            "year": year, "amount": amount, "amount_note": note, "purpose": purpose,
            "source_name": s_name, "source_url": s_url,
        })
    if not by_org:
        return None
    orgs = []
    for oid, recs in by_org.items():
        recs.sort(key=lambda r: (-(r["year"] or 0), -r["amount"]))
        ubn, name = data["orgs"][oid]
        orgs.append({
            "ubn": ubn, "name": name, "total": sum(r["amount"] for r in recs if not r["amount_note"]), "records": recs,
        })
    orgs.sort(key=lambda o: (-o["total"], o["name"]))
    return {"key": funder_key, "name": data["funders"][funder_key]["name"], "orgs": orgs}
