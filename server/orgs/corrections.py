"""單筆捐款的更正（LK-357）：人看過來源之後決定的「不計入」與「改到實際捐款人名下」。

重大訊息每天重讀，直接改捐款紀錄會被蓋回去、或再建一筆。決定記在 `DonationCorrection`，用「來源、受贈組織、來源原本對到的捐款人、
日期、金額」認是哪一筆（不用捐款編號），匯入（`crawling.ingest._apply_gift`）與重算重複（`annual_lists`）都會照著套用。

長期同意（Leekuen 2027-01-02：「直接改，改完回報」）：再發現同樣的情形可以直接更正，不用先問。範圍只有兩種：
公告或清冊寫明實際捐款人是誰；同一筆錢有公告或清冊可以對上。要靠推論的、要刪資料的、不能復原的，仍然先問。
改到子公司、或跟子公司重複的，名單一定要填 subsidiaries，不然母公司的企業頁會變成找不到（沒有說明頁）。
做法與紀錄見 tickets/LK-357。
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from .models import Donation, DonationCorrection


class CorrectionError(Exception):
    """現在的資料套不上這筆更正，什麼都沒改。"""


def gift_key(donor_id: int, org_id: int, on, amount: int) -> str:
    """企業捐贈的來源編號，寫法跟 `_apply_gift` 一樣。"""
    return f"{donor_id}|{org_id}|{on.isoformat() if on else ''}|{amount}"[:60]


def find_for_gift(*, org_id: int, donor_id: int, on, amount: int, source_name: str) -> DonationCorrection | None:
    if on is None or not amount:
        return None
    return DonationCorrection.objects.select_related("to_donor").filter(
        active=True, organization_id=org_id, from_donor_id=donor_id, donated_on=on, amount=amount, source_name=source_name,
    ).first()


def excluded_ids(org_ids) -> set[int]:
    """這些組織裡，人決定不計入的捐款編號。"""
    return _ids(org_ids, DonationCorrection.Action.EXCLUDE)


def moved_ids(org_ids) -> set[int]:
    """這些組織裡，人改到實際捐款人名下的捐款編號。"""
    return _ids(org_ids, DonationCorrection.Action.DONOR)


def _ids(org_ids, action: str) -> set[int]:
    out: set[int] = set()
    for c in DonationCorrection.objects.filter(active=True, action=action, organization_id__in=org_ids):
        out |= set(_rows(c, c.to_donor_id or c.from_donor_id).values_list("id", flat=True))
    return out


def for_donation(donation: Donation) -> DonationCorrection | None:
    """後台捐款頁用：這一筆現在套著哪個更正。"""
    if donation.donor_id is None:
        return None
    for c in DonationCorrection.objects.filter(
            active=True, organization_id=donation.organization_id, donated_on=donation.donated_on,
            amount=donation.amount, source_name=donation.source_name):
        if donation.donor_id == (c.to_donor_id or c.from_donor_id):
            return c
    return None


def _rows(c: DonationCorrection, donor_id: int):
    return Donation.objects.filter(
        organization_id=c.organization_id, donor_id=donor_id, donated_on=c.donated_on, amount=c.amount,
        source_name=c.source_name, project__isnull=True, annual_list__isnull=True,
    )


def _move(c: DonationCorrection, old, new) -> None:
    rows = list(_rows(c, old.pk).filter(external_id=gift_key(old.pk, c.organization_id, c.donated_on, c.amount)))
    if len(rows) != 1:
        raise CorrectionError(f"找到 {len(rows)} 筆「{old} → {c.organization} {c.donated_on} {c.amount:,} 元」，應該剛好 1 筆")
    key = gift_key(new.pk, c.organization_id, c.donated_on, c.amount)
    if Donation.objects.filter(organization_id=c.organization_id, external_id=key).exists():
        raise CorrectionError(f"「{new}」已經有同一天、同金額捐給「{c.organization}」的紀錄，改過去會重複")
    Donation.objects.filter(pk=rows[0].pk).update(donor=new, donor_name=new.name[:200], external_id=key)


@transaction.atomic
def apply(c: DonationCorrection) -> None:
    """套用一筆還沒存或已停用的更正。呼叫的人最後要重算受影響的組織（`annual_lists.mark_duplicates`）。"""
    if c.pk and DonationCorrection.objects.filter(pk=c.pk, active=True).exists():
        raise CorrectionError("這筆更正已經套用了")
    if c.action == DonationCorrection.Action.DONOR:
        if c.to_donor is None or c.to_donor_id == c.from_donor_id:
            raise CorrectionError("改捐款人要指定另一位捐款人")
        _move(c, c.from_donor, c.to_donor)
    else:
        if c.to_donor_id:
            raise CorrectionError("不計入的不用指定捐款人")
        rows = list(_rows(c, c.from_donor_id).values_list("id", flat=True))
        if len(rows) != 1:
            raise CorrectionError(f"找到 {len(rows)} 筆「{c}」，應該剛好 1 筆")
        Donation.objects.filter(id__in=rows).update(duplicate=True)
    c.active, c.decided_at = True, timezone.now()
    c.save()


@transaction.atomic
def undo(c: DonationCorrection) -> None:
    """改回來源原本的寫法；紀錄留著、標成停用。呼叫的人最後要重算受影響的組織。"""
    if not c.active:
        raise CorrectionError("這筆更正已經改回了")
    if c.action == DonationCorrection.Action.DONOR:
        _move(c, c.to_donor, c.from_donor)
    else:  # 先改回計入；跟別的來源重複的，重算時會再標
        _rows(c, c.from_donor_id).update(duplicate=False)
    c.active, c.decided_at = False, timezone.now()
    c.save()
