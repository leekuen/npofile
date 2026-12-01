"""當事方提供的捐贈核准上架（LK-149）。

核准＝建立一筆捐款紀錄：出處「當事方提供」、出處網址＝佐證網址、只有年度（`Donation.year`）。
金額沒公開的存 0、`amount_note`「金額未公開」，跟其他來源一樣不算進加總。同一筆送件只建一次。
"""

from django.db import transaction
from django.utils import timezone

from orgs.models import Donation

from .models import DonationSubmission


class NotReady(Exception):
    """還不能核准（例：沒指定受贈組織）。訊息直接給管理員看。"""


def _donor_for(sub: DonationSubmission):
    if sub.donor_id:
        return sub.donor
    from crawling.ingest import _gift_donor  # 名稱與統編找同一位、找不到建企業捐款人（同 LK-49 企業捐贈公告）

    return _gift_donor({"donor_name": sub.donor_name, "donor_ubn": sub.donor_ubn})


@transaction.atomic
def approve(sub: DonationSubmission) -> Donation:
    if sub.organization_id is None:
        raise NotReady(f"#{sub.pk} 還沒指定受贈組織（站上）：進單筆頁用「受贈組織（站上）」選好再核准")
    if sub.donation_id:
        return sub.donation
    donor = _donor_for(sub)
    purpose = sub.get_form_display() + (f"：{sub.note}" if sub.note else "")
    donation = Donation.objects.create(
        organization=sub.organization, donor=donor, donor_name=donor.name[:200],
        amount=sub.amount or 0, amount_note="" if sub.amount else "金額未公開",
        year=sub.year, purpose=purpose[:200],
        source_name=DonationSubmission.SOURCE_NAME, source_url=sub.evidence_url[:500],
        external_id=f"submission-{sub.pk}",
    )
    sub.donor = donor
    sub.donation = donation
    sub.status = DonationSubmission.Status.APPROVED
    sub.reviewed_at = timezone.now()
    sub.save(update_fields=["donor", "donation", "status", "reviewed_at"])
    return donation
