from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from npofile_crawler import politicians as pc
from npofile_crawler.http import PoliteClient

from politicians import services


class Command(BaseCommand):
    help = "同步政治人物名冊：立法院現任立委＋中選會最近一次地方選舉的縣市長、議員當選人（LK-227；每週排程）"

    def add_arguments(self, parser):
        parser.add_argument("--term", type=int, default=settings.POLITICIANS_LEGISLATOR_TERM, help="立委屆別")
        parser.add_argument("--session", type=int, default=None, help="地方選舉民國年（預設中選會最近一次）")

    def handle(self, *args, term, session, **opts):
        with PoliteClient(min_interval=settings.CRAWLER_MIN_INTERVAL, timeout=60) as client:
            try:
                legislators = pc.fetch_legislators(client, term)
                local = pc.fetch_local_winners(client, session)
            except Exception as exc:  # 任一來源壞掉就整批不寫，免得把一半的人標成不在名冊上
                raise CommandError(f"名冊下載失敗：{exc}") from exc
        if not legislators or not local:
            raise CommandError(f"名冊有一邊是空的（立委 {len(legislators)}、地方 {len(local)}），這次不寫入")
        stats = services.store([*legislators, *local])
        self.stdout.write(
            f"立委 {stats['legislator']}、縣市長 {stats['mayor']}、議員 {stats['councilor']}；"
            f"新增 {stats['created']}、更新 {stats['updated']}、不在名冊上 {stats['left']}"
        )
