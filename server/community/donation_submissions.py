"""當事方提供的捐贈核准上架（LK-149）。

核准＝建立一筆捐款紀錄：出處「當事方提供」、出處網址＝佐證網址、只有年度（`Donation.year`）。
金額沒公開的存 0、`amount_note`「金額未公開」，跟其他來源一樣不算進加總。同一筆送件只建一次。
"""

import re

from django.db import transaction
from django.utils import timezone
from npofile_crawler.donors import INDIVIDUAL, classify, identity_key

from orgs import donor_rules
from orgs.models import Donation, Donor

from .models import DonationSubmission


class NotReady(Exception):
    """還不能核准（例：沒指定受贈組織）。訊息直接給管理員看。"""


_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.\w")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?886[- ]?|[(]?0)\d(?:[- ()]?\d){7,9}(?!\d)")


def privacy_warnings(sub: DonationSubmission) -> list[str]:
    """核准前提醒管理員哪一欄可能有個人資料（LK-384）。只提醒、不擋（使用者 2027-01-01 決定）。"""
    out = []
    name = sub.donor_name or ""
    # 已經對到站上的企業或團體，名稱用站上那一筆的；統編是送件的人自己填的，不能證明名稱不是人名
    known = sub.donor_id or Donor.objects.filter(
        name_key=identity_key(name)[:200], kind__in=Donor.PUBLIC_KINDS).exists()
    if donor_rules.names_a_person(name) or (not known and classify(name) == INDIVIDUAL):
        out.append("「捐款方名稱」像個人姓名：核准後可能出現在組織頁的捐款明細")
    found = [label for label, rx in (("Email", _EMAIL_RE), ("電話", _PHONE_RE)) if rx.search(sub.note or "")]
    if found:
        out.append(f"「補充說明」有{'、'.join(found)}：核准後會原樣公開在捐款明細的「用途」")
    return out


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
