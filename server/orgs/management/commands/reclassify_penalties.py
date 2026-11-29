from django.core.management.base import BaseCommand

from orgs import penalty_levels
from orgs.models import Penalty


class Command(BaseCommand):
    help = "依 orgs/penalty_levels.py 的規則重算受裁罰紀錄的等級與狀況說明（管理員指定過等級的不動；migration 0023 也跑一次）"

    def handle(self, *args, **opts):
        r = penalty_levels.reclassify(Penalty)
        self.stdout.write(
            f"改了 {r['changed']} 筆；重大 {r['major']}、一般 {r['general']}、輕微 {r['minor']} 筆"
        )
