from django.core.management.base import BaseCommand

from crawling.ingest import rematch_pending

LABELS = {"gift": "企業捐贈", "penalty": "裁罰", "project": "地方勸募活動"}


class Command(BaseCommand):
    help = ("審核清單裡對不上組織的企業捐贈與裁罰重新對組織（LK-58、LK-63）：組織後來才建、或比對規則改了之後跑；"
            "自動上架的來源對到就上架。")

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="只算會對到幾筆，不寫入")
        parser.add_argument("--ubn", default="", help="只看名稱跟這個組織名稱或別名相符的紀錄（LK-224：申請收錄核准後）")

    def handle(self, *args, **opts):
        verb = "會對到" if opts["dry_run"] else "對到"
        for kind, (found, applied) in rematch_pending(dry_run=opts["dry_run"], only_ubn=opts["ubn"]).items():
            self.stdout.write(f"{LABELS[kind]}：{verb} {found} 筆，上架 {applied} 筆")
