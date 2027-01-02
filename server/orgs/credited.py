"""「捐款記在子公司名下」的說明頁（LK-357）：母公司公告的捐款全部改記到子公司、或跟子公司重複不計入之後，
母公司名下一筆都不剩，企業頁本來會變成找不到。這裡判斷哪些公司改給說明頁、要連到哪幾家子公司。

- 只認寫明子公司的：〈捐款更正〉的「記在哪幾家子公司名下」，和〈重複捐款核對〉裡控股公司公告、保險子公司也列同額而標成重複的。
  其他原因變成 0 元的（例如公告後來終止捐贈）沒有子公司可寫，照舊找不到。
- 母公司自己要過得了公開規則（`donor_rules.public_kind_donors`）：個人、隱藏、名稱被遮住的照舊找不到，名稱不外露。
- 只列企業頁打得開的子公司；一家都打不開就照舊找不到。
- 不進排行、家數、總額與網站地圖：那些都讀 `donor_rules.public_donors`，這裡不動它。
- 更正的原因是給管理員看的，不對外輸出。
"""

from __future__ import annotations

from collections import defaultdict

from npofile_crawler.donors import identity_key

from . import cross_source, donor_rules, period
from .models import CompanyESG, Donation, DonationCorrection, Donor, DuplicateReview

# 大家習慣打的簡稱：「日月光投控」「永豐金控」不是登記全名的一部分
_SHORT = (("金融控股", "金控"), ("投資控股", "投控"))


def _pairs(donor_id: int | None = None) -> dict[int, set[int]]:
    """母公司 → 近 5 年內改記到哪幾家子公司（都是捐款人編號，還沒過公開規則）。"""
    out: dict[int, set[int]] = defaultdict(set)
    fixes = DonationCorrection.objects.filter(
        active=True, donated_on__gte=period.window_start(), subsidiaries__isnull=False)
    if donor_id is not None:
        fixes = fixes.filter(from_donor_id=donor_id)
    for parent, sub in fixes.values_list("from_donor_id", "subsidiaries"):
        out[parent].add(sub)
    reviews = list(DuplicateReview.objects.filter(
        active=True, applied=True, rule=cross_source.RULE_HOLDING).values_list("marked_ids", "kept_ids"))
    ids = {pk for marked, kept in reviews for pk in (*marked, *kept)}
    donors = {pk: (d, name) for pk, d, name in Donation.objects.filter(period.donation_window_q(), pk__in=ids).values_list(
        "pk", "donor_id", "donor__name") if d}
    for marked, kept in reviews:
        for m in marked:
            parent, name = donors.get(m, (None, ""))
            if parent is None or "控股" not in name or donor_id not in (None, parent):
                continue
            out[parent] |= {donors[k][0] for k in kept if k in donors} - {parent}
    return out


def _resolve(pairs: dict[int, set[int]]) -> list[tuple[Donor, list[Donor]]]:
    """留下真的要給說明頁的：自己公開、沒有企業頁，而且至少一家子公司的頁面打得開。"""
    if not pairs:
        return []
    subs = {s for v in pairs.values() for s in v}
    pages = {d.pk: d for d in donor_rules.public_donors(with_pages=True).filter(pk__in=subs | set(pairs))}
    parents = donor_rules.public_kind_donors().filter(pk__in=set(pairs) - set(pages)).order_by("name")
    out = []
    for p in parents:
        open_subs = sorted((pages[s] for s in pairs[p.pk] if s in pages), key=lambda d: (-d.total, d.name))
        if open_subs:
            out.append((p, open_subs))
    return out


def find(donor_id: int) -> tuple[Donor, list[Donor]] | None:
    """這個編號要不要給說明頁：要就回（母公司, 子公司們），不要回 None。"""
    found = _resolve(_pairs(donor_id))
    return found[0] if found else None


def _names(donor: Donor, shorts: dict[str, list[str]]) -> list[str]:
    names = [donor.name, donor.registered_name, *shorts.get(donor.ubn, [])]
    for name in (donor.name, donor.registered_name):
        for full, short in _SHORT:
            names.append(name.replace(full, short))
    return [identity_key(n) for n in names if n]


def search(q: str, kind: str = "") -> list[tuple[Donor, list[Donor]]]:
    """捐款企業搜尋用：名稱、登記名稱、上市簡稱、「金控」「投控」這類習慣寫法含關鍵字，或統一編號相同的。"""
    key = identity_key(q)
    if not key:
        return []
    rows = [(p, subs) for p, subs in _resolve(_pairs()) if not kind or p.kind == kind]
    shorts: dict[str, list[str]] = defaultdict(list)
    for ubn, short in CompanyESG.objects.filter(ubn__in=[p.ubn for p, _ in rows if p.ubn]).values_list("ubn", "short_name").distinct():
        shorts[ubn].append(short)
    return [(p, subs) for p, subs in rows if p.ubn == q or any(key in n for n in _names(p, shorts))]


def payload(donor: Donor, subs: list[Donor]) -> dict:
    return {
        "id": donor.pk, "name": donor.name, "kind_label": donor.get_kind_display(), "ubn": donor.ubn,
        "subsidiaries": [{"id": s.pk, "name": s.name} for s in subs],
    }
