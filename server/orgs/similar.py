"""組織頁「同樣做 XX 的組織」（LK-205）：口徑只寫在這裡。

- 比哪個領域（LK-216）：官方勸募用途與管理員指定的分類（TRUSTED）優先，跨大類找，照 taxonomy 順序：
  可信的小類 → 可信的大類；都沒有（或同類沒有別家）才用舊規則：
  主領域（`category_api.org_categories` 的第一個大類，就是頭像底色那個）底下有小類時先用它的第一個小類，
  同小類的其他組織不足 SUB_MIN 家就退回大類。
  「非公益類」（宗教、公會…）只用小類，沒有小類就不出——「同樣做非公益類」不是一句有意義的話。
- 候選：營運中、不是自己。排序：有資料 → 揭露層級高 → 同縣市 → 近 5 年公開募款 → 名稱。取 LIMIT 家，一家都沒有回 None。
  這是「同領域的其他組織」，不是推薦；畫面上沿用「層級不是評價」那一句。
- 快取：以（領域, 縣市）為單位放共用快取 CACHE_SECONDS（約 50 個領域 × 22 縣市，不會擠掉別的快取）；
  多取一家，排除自己後還有 LIMIT 家。層級與有沒有資料每天重算一次，幾小時的落差可接受。
"""

from __future__ import annotations

from django.core.cache import cache
from django.db.models import Case, IntegerField, OuterRef, Subquery, Value, When

from . import category_api, period, scoring, taxonomy
from . import logo as org_logo
from .models import FinancialYear, OrgCategory, Organization

LIMIT = 4
SUB_MIN = 4  # 小類裡（不含自己）至少這麼多家才用小類，不然退回大類
NON_PUBLIC = "other"
TRUSTED = {OrgCategory.Source.OFFICIAL, OrgCategory.Source.ADMIN}  # 「依名稱推測」以外的來源
CACHE_SECONDS = 6 * 3600
CACHE_VERSION = "v1"


def with_list_fields(qs):
    """列表卡（OrganizationListSerializer）要的欄位：最近一年總收入、標誌、裁罰筆數、分類標籤。
    首頁列表（views.OrganizationList）與這裡共用。"""
    latest = FinancialYear.objects.filter(
        period.annual_q(), organization=OuterRef("pk"), total_revenue__isnull=False
    ).order_by("-year")
    qs = qs.annotate(fin_year=Subquery(latest.values("year")[:1]), fin_revenue=Subquery(latest.values("total_revenue")[:1]))
    return org_logo.with_logo(scoring.with_penalty_count(qs)).prefetch_related("categories")


def _candidates(code: str, city: str) -> list[dict]:
    """這個領域裡排最前面的 LIMIT+1 家（已序列化成列表卡）。"""
    key = f"similar:{CACHE_VERSION}:{code}:{city}"
    data = cache.get(key)
    if data is not None:
        return data
    from .serializers import OrganizationListSerializer  # serializers import category_api；放這裡不綁載入順序

    ids = OrgCategory.objects.filter(code=code, excluded=False).values("organization_id")
    qs = Organization.objects.filter(pk__in=ids, status=Organization.Status.ACTIVE)
    same_city = Case(When(city=city, then=1), default=0, output_field=IntegerField()) if city else Value(0)
    pks = list(
        qs.annotate(same_city=same_city)
        .order_by("-has_data", "-disclosure_level", "-same_city", "-public_raised_5y", "name")
        .values_list("pk", flat=True)[: LIMIT + 1]
    )
    orgs = {o.pk: o for o in with_list_fields(Organization.objects.filter(pk__in=pks))}
    data = OrganizationListSerializer([orgs[pk] for pk in pks if pk in orgs], many=True).data
    data = [dict(d) for d in data]
    cache.set(key, data, CACHE_SECONDS)
    return data


def _peers(code: str, org: Organization) -> list[dict]:
    return [d for d in _candidates(code, org.city) if d["ubn"] != org.ubn][:LIMIT]


def _sub_hit(field: dict, sub: dict, org: Organization) -> dict | None:
    peers = _peers(sub["code"], org)
    if len(peers) >= SUB_MIN or (field["code"] == NON_PUBLIC and peers):
        return {"code": sub["code"], "label": sub["label"], "orgs": peers}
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
