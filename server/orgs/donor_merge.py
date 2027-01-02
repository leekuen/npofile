"""同一位捐款人的不同寫法合成一筆（規則見 tickets/LK-16；比對規則本身在 npofile_crawler.donors.identity_key）。

資料庫更新（migration 0006）與 `merge_donors` 指令共用這支，所以只用傳進來的 model、只用 update／delete，不依賴 Donor.save()。
"""

from __future__ import annotations

from collections import defaultdict

from django.db import transaction
from django.db.models import Count
from npofile_crawler.donors import identity_key, normalize

REGISTRY_FIELDS = ("ubn", "registered_name", "representative", "capital", "address", "registry_checked_at")


def _move_subsidiaries(corrections, old_ids, new_id) -> None:
    """更正上寫的「記在哪幾家子公司名下」跟著換到保留的那位，不然刪捐款人時連結會消失（LK-357）。"""
    if any(f.name == "subsidiaries" for f in corrections._meta.get_fields()):  # 舊的 migration 跑的時候還沒有這一欄
        for c in corrections.objects.filter(subsidiaries__in=old_ids).distinct():
            c.subsidiaries.add(new_id)


def _keep_order(donor, donation_count: dict[int, int]):
    """保留哪一筆的名稱：管理員指定過類型的 → 有統一編號的 → 捐款筆數多的 → 先建的。"""
    return (not donor.kind_manual, not donor.ubn, -donation_count.get(donor.pk, 0), donor.pk)


@transaction.atomic
def merge_donors(Donor, Donation) -> dict[str, int]:
    donors = list(Donor.objects.all())
    counts = dict(Donation.objects.filter(donor__isnull=False).values_list("donor").annotate(n=Count("id")))
    try:
        aliases = Donor._meta.apps.get_model("orgs", "DonorAlias")
    except LookupError:  # 舊的 migration（0008）跑的時候還沒有這張表
        aliases = None
    try:
        corrections = Donor._meta.apps.get_model("orgs", "DonationCorrection")
    except LookupError:
        corrections = None
    groups: dict[str, list] = defaultdict(list)
    for d in donors:
        groups[identity_key(d.name)[:200]].append(d)

    merged = renamed = 0
    for key, members in groups.items():
        members.sort(key=lambda d: _keep_order(d, counts))
        keep, others = members[0], members[1:]
        changes: dict = {}
        if others:
            other_ids = [d.pk for d in others]
            Donation.objects.filter(donor_id__in=other_ids).update(donor_id=keep.pk)
            if any(d.hidden for d in members) and not keep.hidden:
                changes["hidden"] = True  # 寧可少顯示：任一筆被隱藏，合併後就隱藏
            if not keep.ubn:
                source = next((d for d in others if d.ubn), None)
                if source is not None:
                    changes.update({f: getattr(source, f) for f in REGISTRY_FIELDS})
            if aliases is not None:
                aliases.objects.filter(donor_id__in=other_ids).update(donor_id=keep.pk)  # 不然刪捐款人時別名跟著消失（LK-357）
            if corrections is not None:  # 單筆更正也一樣
                corrections.objects.filter(from_donor_id__in=other_ids).update(from_donor_id=keep.pk)
                corrections.objects.filter(to_donor_id__in=other_ids).update(to_donor_id=keep.pk)
                _move_subsidiaries(corrections, other_ids, keep.pk)
            Donor.objects.filter(pk__in=other_ids).delete()
            merged += len(others)
        name = normalize(keep.name)[:200]
        if name != keep.name:
            changes["name"] = name
            renamed += 1
        if key != keep.name_key:
            changes["name_key"] = key
        if changes:
            Donor.objects.filter(pk=keep.pk).update(**changes)
    return {"merged": merged, "renamed": renamed, "donors": len(groups)}


# ── 同一家公司被拆成兩筆：列合併候選、管理員確認才合（LK-144）──────────────────────────

# 比對前去掉的公司字尾（比對用名稱已把「(股)公司」「(股)」換成「股份有限公司」）
_COMPANY_SUFFIXES = ("保險股份有限公司", "股份有限公司")
# 名稱是開頭也算候選時，去掉字尾後至少要這麼長：太短（「富邦」）會對到一整個集團
MIN_PREFIX_LEN = 4

RULE_SAME = "去掉「股份有限公司」後名稱相同"
RULE_PREFIX = "去掉「股份有限公司」後是對方名稱的開頭"
RULE_UBN = "統一編號相同"


def company_core(name: str) -> str:
    """比對用的公司名稱主體：比對用名稱（台臺、空白、(股) 已統一）去掉公司字尾。"""
    key = identity_key(name)
    for suffix in _COMPANY_SUFFIXES:
        if key.endswith(suffix) and len(key) > len(suffix):
            return key[: -len(suffix)]
    return key


def find_candidates(Donor) -> list[tuple]:
    """回 [(要併掉的, 保留的, 規則)]；只看企業、都沒被隱藏的。

    1. 沒有統編的企業：名稱主體跟有統編的企業相同 → 候選；不同的話，是剛好一家有統編企業的開頭（至少 4 個字）→ 候選。
       對到兩家以上的開頭不列（不知道是哪一家）。
    2. 統編相同的兩筆（補統編之後會出現）：保留管理員指定過類型的、捐款多的那筆。
    """
    companies = list(Donor.objects.filter(kind="company", hidden=False))
    with_ubn = [d for d in companies if d.ubn]
    cores = {d.pk: company_core(d.name) for d in companies}
    by_core: dict[str, list] = defaultdict(list)
    for d in with_ubn:
        by_core[cores[d.pk]].append(d)

    out: list[tuple] = []
    for d in companies:
        if d.ubn:
            continue
        core = cores[d.pk]
        same = by_core.get(core, [])
        if len(same) == 1:
            out.append((d, same[0], RULE_SAME))
            continue
        if same or len(core) < MIN_PREFIX_LEN:
            continue
        prefixed = [t for t in with_ubn if cores[t.pk].startswith(core)]
        if len(prefixed) == 1:
            out.append((d, prefixed[0], RULE_PREFIX))

    by_ubn: dict[str, list] = defaultdict(list)
    for d in with_ubn:
        by_ubn[d.ubn].append(d)
    if any(len(v) > 1 for v in by_ubn.values()):
        from .models import Donation  # 只有統編重複時才需要算筆數

        counts = dict(Donation.objects.filter(donor__isnull=False).values_list("donor").annotate(n=Count("id")))
        for members in by_ubn.values():
            if len(members) < 2:
                continue
            members.sort(key=lambda d: _keep_order(d, counts))
            out.extend((d, members[0], RULE_UBN) for d in members[1:])
    return out


def list_candidates(Donor, DonorMergeCandidate) -> dict[str, int]:
    """把候選寫進後台的「捐款人合併候選」；已列過的（不論待確認、不合併）不重列。"""
    created = existing = 0
    for source, target, rule in find_candidates(Donor):
        _, made = DonorMergeCandidate.objects.get_or_create(
            source_old_id=source.pk, target=target,
            defaults={"source": source, "source_name": source.name, "rule": rule},
        )
        created += made
        existing += not made
    return {"created": created, "existing": existing}


def _rekey_donations(source, target) -> None:
    """企業捐贈的來源編號裡有捐款人編號（ingest 的 `_apply_gift`、`_partner_donation`）：跟著換成保留的那位，
    不然下次重讀同一則公告會認不得、再建一筆，金額就加倍（LK-357）。保留的那位已經有同一個編號的就不換。"""
    from crawling.ingest import PARTNER_DONATION_PREFIX

    from .models import Donation

    for prefix in ("", "p|", PARTNER_DONATION_PREFIX):
        old, new = f"{prefix}{source.pk}|", f"{prefix}{target.pk}|"
        for d in Donation.objects.filter(donor=source, external_id__startswith=old).only("id", "organization_id", "external_id"):
            key = (new + d.external_id[len(old):])[:60]
            if not Donation.objects.filter(organization_id=d.organization_id, external_id=key).exists():
                Donation.objects.filter(pk=d.pk).update(external_id=key)


def _remember_alias(source, target) -> None:
    """記下併掉的名稱；之前併進這一筆的別名也改指向保留的那筆。"""
    from .models import DonorAlias

    DonorAlias.objects.filter(donor=source).update(donor=target)
    DonorAlias.objects.update_or_create(name_key=source.name_key, defaults={"name": source.name, "donor": target})


@transaction.atomic
def merge_candidate(candidate, recompute: bool = True) -> bool:
    """管理員按「確認合併」：把要併掉那筆的捐款、災害捐款、夥伴、新聞捐贈、ESG 都改掛到保留的那筆，再刪掉它。
    不刪任何捐款紀錄。要併掉的已經不在（被別的候選合掉了）就不動、回 False。
    recompute：合併後重算受影響組織的重複；一次合很多組時最後再一起算（`apply_dedupe`）。"""
    from django.utils import timezone

    from news.models import NewsGift

    from .models import CompanyESG, DisasterDonation, Donation, DonationCorrection, Donor, DonorMergeCandidate, OrgPartner

    source, target = candidate.source, candidate.target
    if source is None or candidate.status == DonorMergeCandidate.Status.MERGED:
        return False
    org_ids = set(Donation.objects.filter(donor=source).values_list("organization_id", flat=True))
    decided = decided_reviews(org_ids) if recompute else []
    _rekey_donations(source, target)
    _remember_alias(source, target)
    for model in (Donation, DisasterDonation, OrgPartner, NewsGift, CompanyESG):
        model.objects.filter(donor=source).update(donor=target)
    if source.hidden and not target.hidden:
        Donor.objects.filter(pk=target.pk).update(hidden=True)  # 寧可少顯示，同 merge_donors
    # 之前併進「要併掉這筆」的舊網址，改指向保留的那筆（不然刪掉這筆時會跟著消失）
    DonorMergeCandidate.objects.filter(target=source, status=DonorMergeCandidate.Status.MERGED).update(target=target)
    DonorMergeCandidate.objects.filter(pk=candidate.pk).update(
        status=DonorMergeCandidate.Status.MERGED, decided_at=timezone.now()
    )
    for field in ("from_donor", "to_donor"):  # 單筆更正跟著換，不然刪捐款人時會一起消失
        DonationCorrection.objects.filter(**{field: source}).update(**{field: target})
    _move_subsidiaries(DonationCorrection, [source.pk], target.pk)
    source.delete()
    if recompute:
        from .annual_lists import mark_duplicates

        mark_duplicates(org_ids)
        if carry_decisions(decided):
            mark_duplicates(org_ids)
    return True


def decided_reviews(org_ids) -> list:
    from .models import DuplicateReview

    return list(DuplicateReview.objects.filter(organization_id__in=org_ids, active=True).exclude(verdict=""))


def carry_decisions(decided: list) -> int:
    """合併後公司名稱變了，核對表的識別碼也跟著變：兩邊還是同樣那幾筆捐款的，把人的決定接到新的那一列（LK-357）。
    在合併並重算之後呼叫；有接到的要再重算一次。"""
    from .models import DuplicateReview

    moved = 0
    for old in decided:
        if DuplicateReview.objects.filter(pk=old.pk, active=True).exists():
            continue  # 識別碼沒變
        for new in DuplicateReview.objects.filter(organization_id=old.organization_id, active=True, verdict=""):
            if sorted(new.marked_ids) == sorted(old.marked_ids) and sorted(new.kept_ids) == sorted(old.kept_ids):
                key = new.key
                new.delete()
                DuplicateReview.objects.filter(pk=old.pk).update(key=key, active=True)
                moved += 1
                break
    return moved


def merged_into(old_id: int) -> int | None:
    """舊網址 /donors/<old_id>：管理員合併掉的捐款人 → 保留那筆的編號；不是合併掉的回 None。"""
    from .models import DonorMergeCandidate

    row = (
        DonorMergeCandidate.objects.filter(source_old_id=old_id, status=DonorMergeCandidate.Status.MERGED)
        .values_list("target_id", flat=True).first()
    )
    return row
