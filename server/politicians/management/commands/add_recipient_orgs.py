from django.core.management.base import BaseCommand

from politicians import recipient_orgs


class Command(BaseCommand):
    help = ("政治人物捐過、站上還沒收錄的受贈方：有統編、不是政府機關或學校、政府名冊上查得到的，新增成組織並接上捐贈與名冊"
            "（LK-240；每天排在 recompute_scores 前面）")

    def handle(self, *args, **opts):
        stats, created = recipient_orgs.add()
        for line in created:
            self.stdout.write(f"新增 {line}")
        self.stdout.write(
            f"新增組織 {stats['created']} 個、接上捐贈 {stats['gifts_linked']} 筆；略過：政府機關或學校 {stats['skip_gov_school']}、"
            f"名冊上查不到 {stats['skip_not_in_registry']}、對到不同團體 {stats['skip_ambiguous']}、名冊統編不同 {stats['skip_ubn_conflict']}"
        )
