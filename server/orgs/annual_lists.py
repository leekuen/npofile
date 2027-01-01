"""財團法人年度捐贈名單清冊的去重（LK-48，口徑見 tickets/LK-48〈數字口徑〉）。

同一筆錢可能出現在好幾份清冊：A 的支付清冊寫「捐給 B 50 萬」，B 的接受清冊也寫「A 捐 50 萬」，
衛福部勸募清冊上也可能有同一筆。同一年、同一對（捐款者、受捐組織）、同金額只算一次，留哪一筆的順序：
衛福部清冊（有日期、有收據）＞組織每月公開徵信（LK-118，有月份）＞接受清冊（受捐組織自己列的）＞支付清冊。沒留下的標 duplicate，period.donation_q 一律不算。

同一份清冊從兩個地方收到（官網一份、教育部平台一份，LK-110；管理員登記的清冊網址，LK-111）：同一種清冊、不同檔，
同一年同一對同金額也只算一次，留先收到的那份（清冊編號小的）。同一份檔裡同一位同金額的兩列仍是兩筆真的捐款。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from django.db import transaction
from django.db.models import Q
from django.db.models.functions import ExtractYear
from django.utils import timezone

from . import corrections, cross_source, period
from .models import AnnualDonorList, DedupeSwitch, Donation, Donor, DuplicateReview, Organization

RANK_MOHW, RANK_MONTHLY, RANK_RECEIVE, RANK_PAY = 0, 1, 2, 3


def _rank(direction: str | None) -> int:
    return RANK_MOHW if direction is None else (RANK_RECEIVE if direction == AnnualDonorList.Direction.RECEIVE else RANK_PAY)


def mark_all_duplicates() -> int:
    """所有有年度清冊或每月徵信的組織都重算一次去重（每天 recompute_scores、合併捐款人後跑）。
    LK-133：正式站曾經整站 0 筆標成重複（重算會標 1 萬多筆），原因沒查到——每天重算一次，錯了隔天就好。"""
    return mark_duplicates(orgs_to_check(DedupeSwitch.is_on()))


def orgs_to_check(cross: bool) -> set[int]:
    """每天要重算哪些受捐組織。cross：跨來源判重（LK-357）打開後，多看有企業捐贈公告的。"""
    org_ids = set(
        Donation.objects.filter(Q(annual_list__isnull=False) | Q(month_only=True))
        .values_list("organization_id", flat=True).distinct()
    )
    if cross:
        org_ids |= set(_cross_donations().filter(donation_sources_q()).values_list("organization_id", flat=True).distinct())
        # 已經標過的也要重算：來源拿掉之後才改得回來
        org_ids |= set(DuplicateReview.objects.filter(active=True).values_list("organization_id", flat=True).distinct())
    return org_ids


def mark_duplicates(org_ids: Iterable[int]) -> int:
    """重算這些受捐組織的捐款有沒有重複；回傳標成重複的筆數。
    開關沒打開（LK-357）：只看年度清冊與每月徵信，衛福部清冊的捐款本身永遠不標。打開後再加上跨來源判重。"""
    org_ids = set(org_ids)
    if not org_ids:
        return 0
    if DedupeSwitch.is_on():
        return _mark_with_cross_source(org_ids)
    flags = _annual_flags(org_ids)
    if flags is None:
        return 0
    _write_flags(flags)
    return Donation.objects.filter(organization_id__in=org_ids, duplicate=True).count()


def _write_flags(flags: dict[int, tuple[bool, bool]]) -> None:
    """flags：捐款編號 → (應該是, 現在是)；只寫有變的。"""
    for value in (True, False):
        ids = [pk for pk, (should, now) in flags.items() if should != now and should is value]
        if ids:
            Donation.objects.filter(id__in=ids).update(duplicate=value)


def _annual_flags(org_ids: set[int], remap: dict[int, tuple] | None = None) -> dict[int, tuple[bool, bool]] | None:
    """年度清冊與每月徵信之間（LK-48、LK-118）：捐款編號 → (應該是, 現在是)；這些組織都沒有這兩種捐款時回 None。
    remap：唯讀試算時假裝已經合併（捐款人編號 → 保留那位的 (編號, 名稱, 類型, 統編)）。"""
    who = {old: new[0] for old, new in (remap or {}).items()}
    annual = list(
        Donation.objects.filter(organization_id__in=org_ids, annual_list__isnull=False, donor__isnull=False)
        .values("id", "organization_id", "donor_id", "year", "amount", "annual_list_id", "annual_list__direction", "duplicate")
    )
    # 每月公開徵信（LK-118）：只有月份，民國年度用日期換；同一份徵信上同金額的兩筆（不同月份）同順位、不互相去重
    monthly = list(
        Donation.objects.filter(organization_id__in=org_ids, month_only=True, annual_list__isnull=True,
                                project__isnull=True, donor__isnull=False, donated_on__isnull=False)
        .annotate(y=ExtractYear("donated_on"))
        .values("id", "organization_id", "donor_id", "y", "amount", "duplicate")
    )
    if not annual and not monthly:
        return None
    groups: dict[tuple, list[tuple[int, int, int, bool]]] = defaultdict(list)  # key → [(順位, 清冊, id, 目前 duplicate)]
    for d in annual:
        key = (d["organization_id"], who.get(d["donor_id"], d["donor_id"]), d["year"], d["amount"])
        groups[key].append((_rank(d["annual_list__direction"]), d["annual_list_id"], d["id"], d["duplicate"]))
    for d in monthly:
        key = (d["organization_id"], who.get(d["donor_id"], d["donor_id"]), d["y"] - 1911, d["amount"])
        groups[key].append((RANK_MONTHLY, 0, d["id"], d["duplicate"]))  # 同一份徵信同順位、不互相去重
    # 衛福部清冊：同一年（捐款日期的西元年換民國）同一對同金額
    mohw = (
        Donation.objects.filter(organization_id__in=org_ids, annual_list__isnull=True, project__isnull=False,
                                donor__isnull=False, donated_on__isnull=False)
        .annotate(y=ExtractYear("donated_on"))
        .values_list("organization_id", "donor_id", "y", "amount")
    )
    for org_id, donor_id, y, amount in mohw:
        key = (org_id, who.get(donor_id, donor_id), y - 1911, amount)
        if key in groups:
            groups[key].append((RANK_MOHW, 0, 0, False))
    flags: dict[int, tuple[bool, bool]] = {}
    for rows in groups.values():
        rows.sort()
        # 同一份清冊上同一位同金額的兩列是兩筆真的捐款，不互相去重：只拿「順位較高的清冊」或「同一種、先收到的另一份」來比
        best = rows[0][:2]
        for rank, list_id, pk, is_dup in rows:
            if pk == 0:
                continue
            flags[pk] = ((rank, list_id) != best, is_dup)
    return flags


# ── 跨來源判重（LK-357）：規則在 cross_source，這裡只負責讀資料、套人的決定、寫回 ──────────────

def donation_sources_q() -> Q:
    """會跟別的來源列到同一筆的來源：重大訊息、保險業、國營事業、銀行官網（都由企業捐贈爬蟲寫，有來源編號）。"""
    return Q(annual_list__isnull=True, project__isnull=True, month_only=False) & ~Q(external_id="")


def _cross_donations():
    """要比的捐款：近 5 年、具名、沒被隱藏的企業與團體。"""
    return Donation.objects.filter(
        period.donation_window_q(), donor__kind__in=Donor.PUBLIC_KINDS, donor__hidden=False, is_anonymous=False, amount__gt=0,
    )


def cross_source_matches(org_ids: Iterable[int], flags: dict[int, tuple[bool, bool]],
                         remap: dict[int, tuple] | None = None,
                         decided: Iterable[DuplicateReview] = ()) -> dict[int, list[cross_source.Match]]:
    """每個受贈組織找到的同一筆；只讀不寫（`apply_dedupe` 的唯讀試算也用這支）。
    decided：人決定過「是同一筆」的。來源後來多列了幾筆，程式重新分組會認不得原本那一對；兩邊的紀錄都還在就照原本的決定。"""
    by_org: dict[int, list[cross_source.Row]] = defaultdict(list)
    confirmed = corrections.moved_ids(org_ids)
    fields = ("id", "organization_id", "donor_id", "donor__name", "donor__ubn", "donor__kind", "amount", "donated_on", "year",
              "source_name", "project_id", "project__period_year", "month_only", "annual_list__direction")
    for (pk, org_id, donor_id, name, ubn, kind, amount, on, year, source, project_id, project_year, month_only,
         direction) in _cross_donations().filter(organization_id__in=org_ids).order_by("id").values_list(*fields):
        if remap and donor_id in remap:
            donor_id, name, kind, ubn = remap[donor_id]
        by_org[org_id].append(cross_source.Row(
            id=pk, donor_id=donor_id, name=name, ubn=ubn, donor_kind=kind, amount=amount, on=on,
            year=year or (on.year - 1911 if on else project_year or 0),
            kind=cross_source.source_kind(source, project_id is not None, month_only, direction),
            duplicate=flags.get(pk, (False, False))[0], confirmed=pk in confirmed,
        ))
    by_org = {k: v for k, v in by_org.items() if len(v) > 1}
    if not by_org:
        return {}
    same = cross_source.Entities(
        Donor.objects.filter(kind__in=Donor.PUBLIC_KINDS, hidden=False).exclude(ubn="").values_list("id", "name", "kind", "ubn")
    )
    for rows in by_org.values():
        same.fill(rows)
    found = {org_id: cross_source.find_matches(rows) for org_id, rows in by_org.items()}
    kept_decisions: dict[int, list[DuplicateReview]] = defaultdict(list)
    for d in decided:
        if d.organization_id in found and d.key not in {m.key for m in found[d.organization_id]}:
            kept_decisions[d.organization_id].append(d)
    for org_id, missing in kept_decisions.items():
        found[org_id] = _with_decisions(by_org[org_id], missing, found[org_id])
    return found


def _with_decisions(rows: list[cross_source.Row], missing: list[DuplicateReview],
                    found: list[cross_source.Match]) -> list[cross_source.Match]:
    """把認不得的人工決定接回來：照核對表上寫的兩邊紀錄找回同樣的捐款，標掉的那邊先拿開，剩下的再重新比一次。"""
    pool: dict[tuple, list[cross_source.Row]] = defaultdict(list)
    for r in rows:
        if not r.duplicate:
            pool[_line_key(_describe([r]))].append(r)
    again: list[cross_source.Match] = []
    for d in missing:
        sides = []
        taken: set[int] = set()
        for text in (d.marked_text, d.kept_text):
            side = []
            for line in text.split("\n"):
                hit = next((r for r in pool.get(_line_key(line), []) if r.id not in taken), None)
                if hit is not None:
                    taken.add(hit.id)
                    side.append(hit)
            sides.append(side if len(side) == len(text.split("\n")) else [])
        if not all(sides):
            continue  # 有一邊的紀錄不在了、或金額改了：不能再當同一筆，回到程式的判斷
        for r in sides[0]:
            pool[_line_key(_describe([r]))].remove(r)
        again.append(cross_source.Match(d.level, d.rule, sides[0], sides[1], key=d.key))
    if not again:
        return found
    gone = {r.id for m in again for r in m.marked}
    return [*cross_source.find_matches([r for r in rows if r.id not in gone]), *again]


def _line_key(line: str) -> tuple:
    """核對表上的一行（來源｜名稱｜日期｜金額）→ 比對用；名稱取公司主體，捐款人改成登記全名也認得。"""
    label, _, rest = line.partition("｜")
    name, on, amount = rest.rsplit("｜", 2) if rest.count("｜") >= 2 else (rest, "", "")
    return label, cross_source.company_core(name), on, amount


@transaction.atomic
def _mark_with_cross_source(org_ids: set[int]) -> int:
    # 鎖住這幾個組織：兩支匯入同時重算時，後面那支等前面寫完再算
    list(Organization.objects.select_for_update(no_key=True).filter(id__in=org_ids).order_by("id").values_list("id", flat=True))
    flags = _annual_flags(org_ids) or {}
    decided = list(DuplicateReview.objects.filter(organization_id__in=org_ids, verdict=DuplicateReview.Verdict.DUPLICATE))
    matches = cross_source_matches(org_ids, flags, decided=decided)
    marked = _sync_reviews(org_ids, matches)
    marked |= corrections.excluded_ids(org_ids)  # 人決定不計入的：不是重複，但一樣不算，重算不能改回來
    now = {pk: (pk in marked, True) for pk in Donation.objects.filter(
        organization_id__in=org_ids, duplicate=True).values_list("id", flat=True)}
    final = {pk: (should or pk in marked, is_dup) for pk, (should, is_dup) in flags.items()}
    final |= {pk: v for pk, v in now.items() if pk not in flags}
    final |= {pk: (True, False) for pk in marked if pk not in final}
    _write_flags(final)
    return sum(should for should, _ in final.values())


def _describe(rows: list[cross_source.Row]) -> str:
    return "\n".join(
        f"{cross_source.LABELS[r.kind]}｜{r.name}｜{r.on.isoformat() if r.on else f'民國 {r.year} 年'}｜{r.amount:,} 元" for r in rows
    )


def _sync_reviews(org_ids: set[int], matches: dict[int, list[cross_source.Match]]) -> set[int]:
    """把這次找到的寫進核對表，人的決定不動；回傳要標成重複的捐款編號。"""
    old = {(r.organization_id, r.key): r for r in DuplicateReview.objects.filter(organization_id__in=org_ids)}
    create, update, marked = [], [], set()
    for org_id, found in matches.items():
        for m in found:
            row = old.pop((org_id, m.key), None)
            verdict = row.verdict if row else DuplicateReview.Verdict.NONE
            applied = verdict == DuplicateReview.Verdict.DUPLICATE or (
                verdict == DuplicateReview.Verdict.NONE and m.level == cross_source.SURE)
            values = {
                "level": m.level, "rule": m.rule[:100], "donor_name": m.marked[0].name[:200], "amount": m.amount,
                "marked_ids": [r.id for r in m.marked], "kept_ids": [r.id for r in m.kept],
                "marked_text": _describe(m.marked), "kept_text": _describe(m.kept), "applied": applied, "active": True,
            }
            if applied:
                marked.update(values["marked_ids"])
            if row is None:
                create.append(DuplicateReview(organization_id=org_id, key=m.key, **values))
            elif any(getattr(row, k) != v for k, v in values.items()):
                for k, v in values.items():
                    setattr(row, k, v)
                row.updated_at = timezone.now()
                update.append(row)
    DuplicateReview.objects.bulk_create(create, batch_size=500)
    DuplicateReview.objects.bulk_update(
        update, ["level", "rule", "donor_name", "amount", "marked_ids", "kept_ids", "marked_text", "kept_text", "applied",
                 "active", "updated_at"], batch_size=500)
    # 這次沒再找到的：留著人的決定，只標成已經沒有這一對
    DuplicateReview.objects.filter(pk__in=[r.pk for r in old.values() if r.active]).update(active=False, applied=False)
    return marked
