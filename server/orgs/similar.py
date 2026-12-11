"""組織頁「同樣做 XX 的組織」（LK-205）：口徑只寫在這裡。

- 比哪個領域（LK-216）：官方勸募用途與管理員指定的分類（TRUSTED）優先，跨大類找，照 taxonomy 順序：
  可信的小類 → 可信的大類；都沒有（或同類沒有別家）才用舊規則：
  主領域（`category_api.org_categories` 的第一個大類，就是頭像底色那個）底下有小類時先用它的第一個小類，
  同小類的其他組織不足 SUB_MIN 家就退回大類。
  「非公益類」（宗教、公會…）只用小類，沒有小類就不出——「同樣做非公益類」不是一句有意義的話。
- 候選（LK-279）：營運中、不是自己、揭露層級金級以上、沒有重大裁罰（同 LK-84 推薦的口徑）。
  挑兩家鑽石一家金級（不夠就互補，最多 LIMIT 家），一家都沒有回 None。
  不再照公開募款排大的在前：用「正在看的組織統編＋今天日期」當種子打亂，每個組織頁看到的不同、同一天重新整理不跳；
  同層級裡有標誌的排前面（畫面上放標誌）。小類要有 SUB_MIN 家合格的才用，不然退回大類。
- 快取：以領域為單位放合格名單（只有統編、層級、有沒有標誌，金級以上全站約三百家）CACHE_SECONDS；
  卡片以「被推薦的那家」為單位另放一份（誰來看都一樣，最多約三百筆；不照「正在看的組織」存，免得幾萬頁擠掉別的快取）。層級每天重算一次，幾小時的落差可接受。
"""

from __future__ import annotations

import random
from datetime import date

from django.core.cache import cache
from django.utils import timezone
from django.db.models import OuterRef, Subquery

from . import category_api, period, scoring, taxonomy
from . import logo as org_logo
from .models import FinancialYear, OrgCategory, Organization, Penalty

LIMIT = 3
DIAMOND, GOLD = 4, 3
MIX = {DIAMOND: 2, GOLD: 1}  # 兩鑽一金（LK-279）
SUB_MIN = 3  # 小類裡（不含自己）至少這麼多家合格的才用小類，不然退回大類
NON_PUBLIC = "other"
TRUSTED = {OrgCategory.Source.OFFICIAL, OrgCategory.Source.ADMIN}  # 「依名稱推測」以外的來源
CACHE_SECONDS = 6 * 3600
CACHE_VERSION = "v2"


def with_list_fields(qs):
    """列表卡（OrganizationListSerializer）要的欄位：最近一年總收入、標誌、裁罰筆數、分類標籤。
    首頁列表（views.OrganizationList）與這裡共用。"""
    latest = FinancialYear.objects.filter(
        period.annual_q(), organization=OuterRef("pk"), total_revenue__isnull=False
    ).order_by("-year")
    qs = qs.annotate(fin_year=Subquery(latest.values("year")[:1]), fin_revenue=Subquery(latest.values("total_revenue")[:1]))
    return org_logo.with_logo(scoring.with_penalty_count(qs)).prefetch_related("categories")


def _pool(code: str) -> list[tuple[str, int, bool]]:
    """這個領域合格的組織：[(統編, 層級, 有沒有標誌)]，照統編排（打亂前的順序要固定）。"""
    key = f"similar:{CACHE_VERSION}:pool:{code}"
    data = cache.get(key)
    if data is not None:
        return data
    ids = OrgCategory.objects.filter(code=code, excluded=False).values("organization_id")
    qs = (
        Organization.objects.filter(pk__in=ids, status=Organization.Status.ACTIVE, disclosure_level__gte=GOLD)
        .exclude(penalties__level=Penalty.Level.MAJOR)
        .order_by("ubn")
    )
    data = [(o.ubn, o.disclosure_level, o.logo_sha is not None) for o in org_logo.with_logo(qs).only("ubn", "disclosure_level")]
    cache.set(key, data, CACHE_SECONDS)
    return data


def _pick(pool: list[tuple[str, int, bool]], org: Organization, today: date) -> list[str]:
    """兩鑽一金：同一組織同一天固定；同層級有標誌的先挑。回統編，鑽石在前。"""
    rng = random.Random(f"{org.ubn}:{today.isoformat()}")
    by_level: dict[int, list[tuple[str, int, bool]]] = {DIAMOND: [], GOLD: []}
    for row in pool:
        if row[0] != org.ubn:
            by_level[DIAMOND if row[1] >= DIAMOND else GOLD].append(row)
    for rows in by_level.values():
        rng.shuffle(rows)
        rows.sort(key=lambda r: not r[2])  # sort 是穩定的：有標誌的在前，各自保持打亂後的順序
    picked = {lv: rows[: MIX[lv]] for lv, rows in by_level.items()}
    # 不夠就拿另一層級補（鑽石不夠多拿金級，沒有金級多拿鑽石）
    for lv, other in ((DIAMOND, GOLD), (GOLD, DIAMOND)):
        short = MIX[lv] - len(picked[lv])
        if short > 0:
            picked[other] = by_level[other][: len(picked[other]) + short]
    return [r[0] for r in picked[DIAMOND] + picked[GOLD]][:LIMIT]


def _cards(ubns: list[str]) -> list[dict]:
    """列表卡（已序列化）；以被推薦的那家為單位快取。"""
    keys = {u: f"similar:{CACHE_VERSION}:card:{u}" for u in ubns}
    hit = cache.get_many(list(keys.values()))
    missing = [u for u in ubns if keys[u] not in hit]
    if missing:
        from .serializers import OrganizationListSerializer  # serializers import category_api；放這裡不綁載入順序

        orgs = with_list_fields(Organization.objects.filter(ubn__in=missing))
        fresh = {keys[o.ubn]: dict(OrganizationListSerializer(o).data) for o in orgs}
        cache.set_many(fresh, CACHE_SECONDS)
        hit.update(fresh)
    return [hit[keys[u]] for u in ubns if keys[u] in hit]


def _peers(code: str, org: Organization) -> list[dict]:
    return _cards(_pick(_pool(code), org, timezone.localdate()))


def _count(code: str, org: Organization) -> int:
    return sum(1 for u, _, _ in _pool(code) if u != org.ubn)


def _sub_hit(field: dict, sub: dict, org: Organization) -> dict | None:
    n = _count(sub["code"], org)
    if n >= SUB_MIN or (field["code"] == NON_PUBLIC and n):
        return {"code": sub["code"], "label": sub["label"], "orgs": _peers(sub["code"], org)}
    return None


def _field_hit(field: dict, org: Organization) -> dict | None:
    if field["code"] == NON_PUBLIC:
        return None
    peers = _peers(field["code"], org)
    return {"code": field["code"], "label": taxonomy.LABELS[field["code"]], "orgs": peers} if peers else None


def for_org(org: Organization) -> dict | None:
    """{"code", "label", "orgs": [列表卡…]}；組織沒分類或同領域沒有別家回 None。org 要 prefetch categories。"""
    fields = category_api.org_categories(org)["fields"]
    if not fields:
        return None
    trusted = {c.code for c in org.categories.all() if not c.excluded and c.source in TRUSTED}
    if trusted:
        for field in fields:
            for sub in field["subs"]:
                if sub["code"] in trusted and (hit := _sub_hit(field, sub, org)):
                    return hit
        for field in fields:
            if field["code"] in trusted and (hit := _field_hit(field, org)):
                return hit
    main = fields[0]
    for sub in main["subs"][:1]:
        if hit := _sub_hit(main, sub, org):
            return hit
    return _field_hit(main, org)
