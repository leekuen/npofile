from django.core.management.base import BaseCommand

from crawling.out_of_scope import reject_pending


class Command(BaseCommand):
    help = ("審核清單裡對不上組織的裁罰與企業捐贈，對象不在收錄範圍的（社區發展協會、公立學校、政府機關與專戶、"
            "農漁會與合作社、公司行號、參選人）自動退回並寫明類別（LK-64）。新抓進來的會自動套用，這個指令處理既有的。")

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="只算各類幾筆，不寫入")

    def handle(self, *args, **opts):
        counts = reject_pending(dry_run=opts["dry_run"])
        verb = "會退回" if opts["dry_run"] else "退回"
        for label, n in sorted(counts.items(), key=lambda kv: -kv[1]):
            self.stdout.write(f"{label}：{n} 筆")
        self.stdout.write(f"共{verb} {sum(counts.values())} 筆")
