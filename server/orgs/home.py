"""首頁的探索區與領域區（口徑見 tickets/LK-18；這些規則只寫在這裡）。

探索區：快截止的公益勸募活動、最新裁罰、清冊上最近的企業捐款。
領域區：選了領域或服務對象時，列沒有重大裁罰（LK-84：一般、輕微不看）、近 5 年有公益勸募紀錄的組織。
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, timedelta

from django.core.cache import cache
from django.db.models import Count, Exists, F, Max, OuterRef, Q, Subquery, Sum
from django.utils import timezone
from npofile_crawler.donors import is_masked

from news import services as news_services
from news.models import NewsArticle

from . import category_api, donor_rules, logo, mission, period, scoring, spending, taxonomy
from .models import (
    AnnualFundraising,
    Donation,
    Donor,
    FinancialYear,
    OrgCategory,
    Organization,
    OrgLogo,
    OrgMission,
    Penalty,
    Project,
    RegistryEntry,
)

ENDING_DAYS = 14
ENDING_LIMIT = 6
PENALTY_LIMIT = 5
GIFT_MIN_AMOUNT = 100_000
GIFT_LIMIT = 6
PICK_LIMIT = 3
PICK_SCAN = 3000  # 依揭露層級排好的候選，最多看這麼多個找「名稱看得出相關」的
GUIDE_CACHE_SECONDS = 6 * 3600
# 回傳的欄位改了（例 LK-78 加 subs、logo_url）就加一：快取 key 跟著換，換版後不會拿到少欄位的舊結果
GUIDE_SHAPE = 4  # 3：領域方塊加 thumbs（LK-131）；4：領域加 topics、targets（LK-141）
# 指定名單的推薦卡（LK-259 捐款指南〈常被推薦的機構〉）：一次最多幾家、快取多久
LIST_CARDS_MAX = 60
LIST_CARDS_CACHE_SECONDS = 3600
TOPIC_LIMIT = 3  # 領域頁「看得出主題的組織裡」列幾個小類、幾個服務對象（LK-141）
# 服務對象至少占這個領域多少組織才寫「常服務…」（LK-141）：prod 12/1 動物保護掛「長者」的只有 2.1%，多是分類誤判
TARGET_MIN_SHARE = 0.03
# 引導模式頂端「我在意的事」（LK-56）：勾了的項目符合越多越前面，只改排序、不篩掉。網址參數 care=spending,mission
CARES = {
    "spending": "有經費去向資料",  # 推薦卡「經費」那一行有每 100 元花在哪（LK-53 spending.card_lines）
    "mission": "有理念介紹",  # 推薦卡「理念」那一行有資料（LK-54 orgs.mission）
}
# 推薦卡「裁罰紀錄」那一行寫的「查過的來源」：受裁罰紀錄的每一種類別各是哪個機關的資料（LK-52）
PENALTY_SOURCES = {
    Penalty.Category.FUNDRAISING: "衛福部",
    Penalty.Category.ENVIRONMENT: "環境部",
    Penalty.Category.LABOR: "勞動部",
    Penalty.Category.PROCUREMENT: "工程會",
}

# 處分理由 → 白話的違規類型（依序比對，第一個中的算；都沒中就不寫，不硬湊）
PENALTY_KINDS = (
    ("超過許可期間仍在募款", r"仍.{0,40}?持續募款|逾.{0,6}期間.{0,10}勸募|逾許可勸募|逾期募款箱"),
    ("未經許可募款", r"未經許可"),
    ("沒有開立收據", r"未開立收據"),
    ("公開的資料不實", r"資料不實|內容不實"),
    ("沒有按時公開收支與成果", r"公開徵信|成果報告|期滿之翌日起"),
)


def penalty_kind(penalty: Penalty) -> str:
    text = f"{penalty.reason}\n{penalty.content}"
    return next((label for label, rx in PENALTY_KINDS if re.search(rx, text)), "")


def _live(prefix: str = "", today: date | None = None) -> Q:
    """進行中的公益勸募活動（已開始、還沒結束、有預募金額）。"""
    today = today or timezone.localdate()
    return Q(**{
        f"{prefix}channel": Project.Channel.PERMIT,
        f"{prefix}end_date__gte": today,
        f"{prefix}target__gt": 0,
    }) & (Q(**{f"{prefix}start_date__lte": today}) | Q(**{f"{prefix}start_date__isnull": True}))


def ending_campaigns(today: date | None = None) -> list[dict]:
    today = today or timezone.localdate()
    qs = (Project.objects.filter(_live(today=today), end_date__lte=today + timedelta(days=ENDING_DAYS))
          .select_related("organization").order_by("end_date", "-target", "id")[:ENDING_LIMIT])
    return [{
        "project_id": p.external_id, "name": p.name, "end_date": p.end_date, "target": p.target,
        "days_left": (p.end_date - today).days,
        "org_ubn": p.organization.ubn, "org_name": p.organization.name, "org_level": p.organization.disclosure_level,
    } for p in qs]


def latest_penalties() -> list[dict]:
    # 輕微的不上首頁（LK-57）：只列組織頁直接顯示的那些
    qs = (Penalty.objects.select_related("organization").filter(scoring.penalty_shown_q()).exclude(decided_on=None)
          .order_by("-decided_on", "-id")[:PENALTY_LIMIT])
    return [{
        "decided_on": p.decided_on, "kind": p.level_note or penalty_kind(p), "fine_text": p.fine_text, "level": p.level,
        "org_ubn": p.organization.ubn, "org_name": p.organization.name,
    } for p in qs]


def recent_company_gifts() -> list[dict]:
    qs = (Donation.objects.filter(donor__kind=Donor.Kind.COMPANY, donor__hidden=False, amount__gte=GIFT_MIN_AMOUNT,
                                  donated_on__isnull=False, project__isnull=False)
          .filter(period.donation_q())
          .exclude(donor_rules.hidden_name_q("donor__name"))
          .exclude(donor_rules.agency_q("donor__name_key"))  # 戶政、地政事務所會被分成企業
          .select_related("donor", "organization").order_by("-donated_on", "-amount", "id"))
    rows, seen = [], set()
    for d in qs.iterator(chunk_size=200):
        # 名稱被遮住的不列：看不出是誰，同一家也可能另外有完整名稱、列出來像重複
        if d.organization_id in seen or is_masked(d.donor.name):
            continue
        seen.add(d.organization_id)
        rows.append({
            "donated_on": d.donated_on, "amount": d.amount, "donor_id": d.donor_id, "donor_name": d.donor.name,
            "org_ubn": d.organization.ubn, "org_name": d.organization.name,
        })
        if len(rows) == GIFT_LIMIT:
            break
    return rows


def discover() -> dict:
    return {"ending": ending_campaigns(), "penalties": latest_penalties(), "gifts": recent_company_gifts()}


def pick_code(params) -> str:
    """領域區看哪一個分類：小類 > 大類 > 服務對象；非公益類不出現。"""
    for key in ("sub", "field", "target"):
        code = (params.get(key) or "").strip()
        if code in taxonomy.LABELS and not code.startswith("other"):
            return code
    return ""


def _related(code: str, org: Organization) -> int | None:
    """這個組織跟這個分類的關係：0＝名稱看得出相關、1＝官方勸募用途、None＝都不是（是活動名稱推測的，不列）。"""
    if code in taxonomy.infer_codes([org.name]):
        return 0
    if code in taxonomy.official_codes(org.purposes):  # 官方勸募用途只有大類；小類與服務對象只能靠名稱
        return 1
    return None


def _campaign(org: Organization, code: str, today: date) -> dict | None:
    """跟這個分類相關的進行中募款（活動的勸募用途或名稱），最快截止的那一筆。"""
    for p in org.projects.filter(_live(today=today)).order_by("end_date", "id"):
        if code in taxonomy.official_codes(p.category) or code in taxonomy.infer_codes([p.name]):
            return {"project_id": p.external_id, "name": p.name, "end_date": p.end_date, "target": p.target}
    return None


def _latest_project(org: Organization) -> dict | None:
    """沒有進行中募款時，「捐款用途」寫最近一次公益勸募活動（LK-52）。"""
    p = org.projects.filter(channel=Project.Channel.PERMIT).order_by(
        F("start_date").desc(nulls_last=True), F("period_year").desc(nulls_last=True), "-id").first()
    if not p:
        return None
    return {"project_id": p.external_id, "name": p.name, "year": p.period_year}


def _any_live(org: Organization, today: date) -> dict | None:
    p = org.projects.filter(_live(today=today)).order_by("end_date", "id").first()
    return {"project_id": p.external_id, "name": p.name, "end_date": p.end_date, "target": p.target} if p else None


def _pick_card(org: Organization, code: str, today: date, missions: dict[int, dict], lines: dict[int, str],
               news: dict[int, dict]) -> dict:
    """推薦卡一張（引導模式與領域區共用，LK-52）：理念、捐款用途、裁罰、經費、揭露層級、近期新聞。"""
    # 跟這個領域相關的進行中募款優先；沒有就任何一筆進行中的（不然同一個活動在別的領域寫「募款中」、這裡寫「最近一次」）
    campaign = _campaign(org, code, today) or _any_live(org, today)
    return {
        "ubn": org.ubn, "name": org.name, "city": org.city, "level": org.disclosure_level,
        # Logo（LK-68）：有顯示中的才有網址；沒有前台用字母章（LK-72）
        "logo_url": logo.list_url(org),
        "raised_5y": org.raised_5y or 0,
        # 經費（LK-53）：最近一年「每 100 元花在哪」一行；沒有就 None，前台退回近 5 年實募
        "spending": lines.get(org.id),
        # 理念（LK-54 orgs.mission 決定用哪一份）：沒有就 None，前台寫「尚無資料」
        "mission": _card_mission(missions.get(org.id)),
        "campaign": campaign,
        "latest_project": None if campaign else _latest_project(org),
        # 近期新聞（LK-55）：最近一則（近 90 天、沒被隱藏）；沒有就 None
        "news": news.get(org.id),
    }


def _card_mission(m: dict | None) -> dict | None:
    return {"summary": m["summary"], "summarized_by_site": m["summarized_by_site"]} if m else None


def parse_cares(params) -> tuple[str, ...]:
    """網址的 care=spending,mission → 認得的、去重、固定順序（快取 key 最多 4 種組合，不會因為參數寫法爆量）。"""
    raw = params.get("care") or ""
    picked = {c.strip() for c in raw.split(",")}
    return tuple(c for c in CARES if c in picked)


def field_picks(params) -> dict | None:
    code = pick_code(params)
    if not code:
        return None
    return _picks_for(code, params)


def _ranked(code: str, params, today: date):
    """候選組織依推薦順序排好（LK-18）：沒有任何重大裁罰（LK-84：不分年份；一般、輕微不影響推薦）、有進行中募款或近 5 年實募；
    揭露層級 → 進行中募款 → 實募 → 名稱。卡片要的 logo_url、raised_5y 一起帶出。"""
    since = period.since_roc_year()
    qs = Organization.objects.all()
    if city := (params.get("city") or "").strip():
        qs = qs.filter(city=city)
    if status := (params.get("status") or "").strip():
        qs = qs.filter(status=status)
    qs = category_api.filter_orgs(qs, params)
    raised = (AnnualFundraising.objects.filter(organization=OuterRef("pk"), year__gte=since)
              .values("organization").annotate(s=Sum("raised")).values("s"))
    penalized = Penalty.objects.filter(organization=OuterRef("pk"), level=Penalty.Level.MAJOR)
    live = Project.objects.filter(_live(today=today), organization=OuterRef("pk"))
    # logo_url（LK-78）：推薦卡頂端的頭像，一次帶出、不逐筆查
    return (logo.with_logo(qs).annotate(pen=Exists(penalized), has_live=Exists(live), raised_5y=Subquery(raised))
            .filter(pen=False).filter(Q(has_live=True) | Q(raised_5y__gt=0))
            .order_by("-disclosure_level", "-has_live", F("raised_5y").desc(nulls_last=True), "name"))


def _ordered(code: str, ranked, cares: tuple[str, ...], limit: int | None) -> list[Organization]:
    """推薦順序：勾了「我在意的事」照 _care_order；沒勾就名稱看得出相關的先、官方勸募用途其次。
    limit＝只要前幾個（引導模式三張就停，不掃完）；None＝整份候選（LK-80 再推薦三個）。"""
    if cares:
        return _care_order([o for o in ranked[:PICK_SCAN] if _related(code, o) is not None], code, cares, limit)
    by_relation: dict[int, list[Organization]] = {0: [], 1: []}
    for org in ranked[:PICK_SCAN]:
        rel = _related(code, org)
        if rel is not None:
            by_relation[rel].append(org)
        if limit is not None and len(by_relation[0]) >= limit:
            break
    orgs = by_relation[0] + by_relation[1]
    return orgs if limit is None else orgs[:limit]


def _cards(code: str, orgs: list[Organization], today: date) -> list[dict]:
    missions = mission.summaries(o.id for o in orgs)
    lines = spending.card_lines(o.id for o in orgs)
    news = news_services.latest_by_org(o.id for o in orgs)
    return [_pick_card(o, code, today, missions, lines, news) for o in orgs]


def _picks_for(code: str, params, cares: tuple[str, ...] = ()) -> dict:
    today = timezone.localdate()
    orgs = _ordered(code, _ranked(code, params, today), cares, PICK_LIMIT)
    return {
        "code": code,
        "label": taxonomy.LABELS[code],
        "penalty_sources": list(PENALTY_SOURCES.values()),
        "orgs": _cards(code, orgs, today),
    }


def parse_round(params) -> int:
    """網址的 round（LK-80）：0 起算；不是數字或負數當 0。超過的由 pool 取餘數。"""
    try:
        return max(int(params.get("round") or 0), 0)
    except (TypeError, ValueError):
        return 0


def pool(params) -> dict | None:
    """「再推薦三個」（LK-80）：同一個領域、同一套候選與順序，第 round 輪的三個（第 1 輪＝引導模式那三張）；
    超過最後一輪就繞回來。候選名單只存 id、快取 key 跟著資料變動（同 guide）。不認得的領域回 None。"""
    code = (params.get("pick") or "").strip()
    if code not in {f.code for f in taxonomy.FIELDS} or code.startswith("other"):
        return None
    cares = parse_cares(params)
    today = timezone.localdate()
    key = f"home:pool:v1:{code}:{','.join(cares)}:" + hashlib.sha1(_data_stamp().encode()).hexdigest()
    ids = cache.get(key)
    if ids is None:
        ids = [o.id for o in _ordered(code, _ranked(code, {"field": code}, today), cares, None)]
        cache.set(key, ids, GUIDE_CACHE_SECONDS)
    rounds = max((len(ids) + PICK_LIMIT - 1) // PICK_LIMIT, 1)
    r = parse_round(params) % rounds
    chunk = ids[r * PICK_LIMIT:(r + 1) * PICK_LIMIT]
    by_id = {o.id: o for o in _ranked(code, {"field": code}, today).filter(id__in=chunk)}
    orgs = [by_id[i] for i in chunk if i in by_id]  # 快取之後才被裁罰的那幾個就少一張，不補
    return {"code": code, "label": taxonomy.LABELS[code], "penalty_sources": list(PENALTY_SOURCES.values()),
            "round": r, "rounds": rounds, "total": len(ids), "orgs": _cards(code, orgs, today)}


def _care_order(candidates: list[Organization], code: str, cares: tuple[str, ...],
                limit: int | None = PICK_LIMIT) -> list[Organization]:
    """勾了「我在意的事」（LK-56）：符合的項目越多越前面；同樣多再照 LK-18 原本的順序
    （名稱看得出相關 → 官方勸募用途，各自依揭露層級、進行中募款、實募）。
    用卡片上同一套判斷，卡片寫「尚無資料」的不會因為勾選被排前面。"""
    if not candidates:
        return []
    ids = [o.id for o in candidates]
    has = {
        "mission": set(mission.summaries(ids)) if "mission" in cares else set(),
        "spending": set(spending.card_lines(ids)) if "spending" in cares else set(),
    }

    def key(item):
        i, org = item
        return (-sum(org.id in has[c] for c in cares), _related(code, org), i)

    return [o for _, o in sorted(enumerate(candidates), key=key)[:limit]]


def parse_ubns(raw: str | None) -> list[str]:
    """網址的 ubn=a,b,c → 8 碼數字、去重、保留順序，最多 LIST_CARDS_MAX 個（LK-259）。"""
    seen: list[str] = []
    for u in (raw or "").split(","):
        u = u.strip()
        if re.fullmatch(r"\d{8}", u) and u not in seen:
            seen.append(u)
    return seen[:LIST_CARDS_MAX]


def list_cards(params) -> dict:
    """指定名單的推薦卡（LK-259）：照給的統編順序回卡片，查不到的跳過。
    名單是文章寫的、不經推薦篩選，所以多帶 major_penalty（有沒有重大裁罰，LK-84 同一個判斷），前台卡片照實寫。
    field＝卡片的領域色與「跟這個領域相關的募款」優先，不認得就不分領域。"""
    ubns = parse_ubns(params.get("ubn"))
    field = (params.get("field") or "").strip()
    if field not in {f.code for f in taxonomy.FIELDS}:
        field = ""
    if not ubns:
        return {"penalty_sources": list(PENALTY_SOURCES.values()), "orgs": []}
    key = (f"home:list:v1:{field}:{','.join(ubns)}:"
           + hashlib.sha1(_data_stamp().encode()).hexdigest())
    data = cache.get(key)
    if data is None:
        today = timezone.localdate()
        since = period.since_roc_year()
        raised = (AnnualFundraising.objects.filter(organization=OuterRef("pk"), year__gte=since)
                  .values("organization").annotate(s=Sum("raised")).values("s"))
        major = Penalty.objects.filter(organization=OuterRef("pk"), level=Penalty.Level.MAJOR)
        by_ubn = {o.ubn: o for o in logo.with_logo(Organization.objects.filter(ubn__in=ubns))
                  .annotate(raised_5y=Subquery(raised), major=Exists(major))}
        orgs = [by_ubn[u] for u in ubns if u in by_ubn]
        cards = _cards(field, orgs, today)
        for card, org in zip(cards, orgs):
            card["major_penalty"] = org.major
        data = {"penalty_sources": list(PENALTY_SOURCES.values()), "orgs": cards}
        cache.set(key, data, LIST_CARDS_CACHE_SECONDS)
    return data


def _data_stamp() -> str:
    """推薦結果會跟著變的資料摘要：日期（進行中募款每天變）＋層級／實募總和（recompute_scores 改了就變）＋裁罰與專案＋理念（LK-54 核准或改過）
    ＋經費（LK-53：財報、勸募活動支出）＋新聞（LK-55：新抓到、隱藏）＋Logo（LK-131）。
    快取放在各 worker 自己的記憶體，排程容器碰不到，所以不靠「跑完去清快取」，而是資料一變 key 就跟著變。"""
    org = Organization.objects.aggregate(level=Sum("disclosure_level"), raised=Sum("public_raised_5y"))
    # shown：管理員改等級（LK-57）不會動到筆數與 id，要另外看「直接顯示」的筆數
    # major：推薦只排除重大（LK-84），管理員把近 5 年的重大改成一般時 shown 不變，要另外看重大筆數
    pen = Penalty.objects.aggregate(n=Count("id"), last=Max("id"), shown=Count("id", filter=scoring.penalty_shown_q()),
                                    major=Count("id", filter=Q(level=Penalty.Level.MAJOR)))
    proj = Project.objects.aggregate(n=Count("id"), last=Max("id"), spent=Sum("expense_total"))
    fin = FinancialYear.objects.aggregate(n=Count("id"), last=Max("updated_at"))
    news = NewsArticle.objects.aggregate(n=Count("id"), last=Max("id"), hidden=Count("id", filter=Q(hidden=True)))
    mis = OrgMission.objects.aggregate(n=Count("id"), last=Max("updated_at"))
    reg = RegistryEntry.objects.aggregate(n=Count("id"), last=Max("id"))
    # Logo（LK-131）：新抓到、下架都要換掉卡片與方塊上的頭像；shown 抓管理員批次下架（不動 updated_at）
    lg = OrgLogo.objects.aggregate(n=Count("id"), last=Max("updated_at"),
                                   shown=Count("id", filter=Q(status=OrgLogo.Status.SHOWN)))
    return ":".join(str(v) for v in (
        lg["n"], lg["last"], lg["shown"],
        timezone.localdate(), org["level"], org["raised"], pen["n"], pen["last"], pen["shown"], pen["major"], proj["n"], proj["last"],
        proj["spent"], mis["n"], mis["last"], reg["n"], reg["last"], fin["n"], fin["last"], news["n"], news["last"],
        news["hidden"]))


def _guide_key(cares: tuple[str, ...], stamp: str) -> str:
    return f"home:guide:v{GUIDE_SHAPE}:{','.join(cares)}:" + hashlib.sha1(stamp.encode()).hexdigest()


def guide(params=None) -> dict:
    """首頁引導模式（LK-51）：每個公益大類各推薦最多三個；挑法跟領域區同一套（LK-18）。
    勾了「我在意的事」（LK-56）就照勾的重新排；快取 key 帶上勾的組合（最多 4 種）。"""
    cares = parse_cares(params or {})
    key = _guide_key(cares, _data_stamp())
    data = cache.get(key)
    if data is None:
        data = _build_guide(cares)
        cache.set(key, data, GUIDE_CACHE_SECONDS)
    return data


def care_combos() -> list[tuple[str, ...]]:
    """「我在意的事」所有勾選組合（含都不勾），順序跟 parse_cares 一樣。"""
    keys = list(CARES)
    return [tuple(c for i, c in enumerate(keys) if mask >> i & 1) for mask in range(1 << len(keys))]


def warm_guide() -> tuple[int, int]:
    """排程每幾分鐘跑一次（LK-56）：資料變了（新聞、夜間爬取、重算分數）就先把每種勾選組合算好放進快取，
    前台第一個點的人不用等。快取還在的組合不重算。回傳（重算幾種, 共幾種）。"""
    stamp = _data_stamp()
    combos = care_combos()
    built = 0
    for cares in combos:
        key = _guide_key(cares, stamp)
        if cache.get(key) is None:
            cache.set(key, _build_guide(cares), GUIDE_CACHE_SECONDS)
            built += 1
    return built, len(combos)


def _thumbs(code: str, cards: list[dict]) -> list[dict]:
    """領域方塊上的小頭像（LK-131）：同一套推薦順序裡有 Logo 的先放，不夠三個再用推薦卡的補（字母章）。
    只換方塊上的圖；點進去的推薦卡照原本推薦順序，不因為有沒有 Logo 改變。"""
    with_logo = _ranked(code, {"field": code}, timezone.localdate()).filter(logo_sha__isnull=False)
    thumbs = [{"ubn": o.ubn, "name": o.name, "logo_url": logo.list_url(o)}
              for o in _ordered(code, with_logo, (), PICK_LIMIT)]
    seen = {t["ubn"] for t in thumbs}
    thumbs += [{"ubn": c["ubn"], "name": c["name"], "logo_url": c["logo_url"]} for c in cards if c["ubn"] not in seen]
    return thumbs[:PICK_LIMIT]


def _field_targets(code: str, total: int) -> list[dict]:
    """領域頁那一行「常服務…」（LK-141）：這個領域的組織掛了哪些服務對象，依組織數多到少（管理員拿掉的不算）；
    占領域組織不到 TARGET_MIN_SHARE 的不列。"""
    in_field = OrgCategory.objects.filter(organization=OuterRef("organization"), code=code, excluded=False)
    rows = (OrgCategory.objects.filter(excluded=False, code__startswith="target.").filter(Exists(in_field))
            .values("code").annotate(n=Count("organization", distinct=True)).order_by("-n", "code")[:TOPIC_LIMIT])
    return [{"label": taxonomy.LABELS.get(r["code"], r["code"]), "count": r["n"]} for r in rows if r["n"] >= total * TARGET_MIN_SHARE]


def _field_topics(f: taxonomy.Category, counts: dict[str, int]) -> list[dict]:
    """領域頁那一行「看得出主題的組織裡，最多是…」（LK-141）：小類依組織數多到少，0 個的不列。"""
    subs = sorted((s for s in f.subs if counts.get(s.code)), key=lambda s: -counts[s.code])
    return [{"label": s.label, "count": counts[s.code]} for s in subs[:TOPIC_LIMIT]]


def _build_guide(cares: tuple[str, ...] = ()) -> dict:
    counts = category_api.code_counts()
    fields, empty = [], []
    for f in taxonomy.FIELDS:
        if f.code.startswith("other"):
            continue
        picks = _picks_for(f.code, {"field": f.code}, cares)
        if picks["orgs"]:
            # subs（LK-78）：領域方塊上那一行「這個領域在做什麼」，取 taxonomy 前 4 個小類
            fields.append({"code": f.code, "label": f.label, "count": counts.get(f.code, 0),
                           "subs": [s.label for s in f.subs[:4]], "orgs": picks["orgs"],
                           "thumbs": _thumbs(f.code, picks["orgs"]),
                           "topics": _field_topics(f, counts), "targets": _field_targets(f.code, counts.get(f.code, 0))})
        else:
            empty.append({"code": f.code, "label": f.label})
    return {"penalty_sources": list(PENALTY_SOURCES.values()), "fields": fields, "empty": empty,
            "cares": [{"key": k, "label": v} for k, v in CARES.items()], "picked": list(cares)}
