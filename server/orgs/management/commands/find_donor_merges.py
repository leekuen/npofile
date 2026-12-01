from django.core.management.base import BaseCommand

from orgs import donor_merge
from orgs.models import Donor, DonorMergeCandidate


class Command(BaseCommand):
    help = "列出同一家公司被拆成兩筆的捐款人（LK-144）：只列進後台「捐款人合併候選」，管理員確認才合，不自動合"

    def handle(self, *args, **opts):
        r = donor_merge.list_candidates(Donor, DonorMergeCandidate)
        pending = DonorMergeCandidate.objects.filter(status=DonorMergeCandidate.Status.PENDING).count()
        self.stdout.write(f"新列出 {r['created']} 組（已列過 {r['existing']} 組）；後台待確認 {pending} 組")
