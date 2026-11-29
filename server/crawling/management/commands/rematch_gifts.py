from django.core.management.base import BaseCommand

from crawling.ingest import rematch_pending_gifts


class Command(BaseCommand):
    help = ("企業捐贈公告重新對組織（LK-58）：審核清單裡還沒指定組織的，用目前的比對規則"
            "（受贈名稱沒寫「財團法人」等也能對）再對一次；自動上架的來源對到就上架。")

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="只算會對到幾筆，不寫入")

    def handle(self, *args, **opts):
        found, applied = rematch_pending_gifts(dry_run=opts["dry_run"])
        verb = "會對到" if opts["dry_run"] else "對到"
        self.stdout.write(f"{verb} {found} 筆，上架 {applied} 筆")
