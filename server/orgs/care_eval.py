"""兒少安置機構評鑑重新對組織（LK-174）：組織名冊更新後，之前對不到的機構可能對得到了。
規則跟匯入時同一支（npofile_crawler.care_evaluations.match）；管理員指定過的不動。"""

from __future__ import annotations

from django.db.models import QuerySet
from npofile_crawler.care_evaluations import match
from npofile_crawler.grants import OrgMatcher

from .models import CareEvaluation, Organization


def rematch(queryset: QuerySet | None = None) -> int:
    """回傳組織有變動的筆數。"""
    qs = (queryset if queryset is not None else CareEvaluation.objects.all()).filter(org_manual=False)
    m = OrgMatcher(Organization.objects.values_list("ubn", "name").iterator(chunk_size=5000))
    rows = list(qs.only("id", "name", "organization_id"))
    ubns = {r.id: match(m, r.name) for r in rows}
    ids = dict(Organization.objects.filter(ubn__in={u for u in ubns.values() if u}).values_list("ubn", "id"))
    changed = []
    for r in rows:
        org_id = ids.get(ubns[r.id])
        if org_id != r.organization_id:
            r.organization_id = org_id
            changed.append(r)
    CareEvaluation.objects.bulk_update(changed, ["organization"], batch_size=500)
    return len(changed)
