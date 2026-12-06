from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from npofile_crawler import politicians as pc
from npofile_crawler.http import PoliteClient

from politicians import services


class Command(BaseCommand):
    help = ("同步政治人物名冊：立法院現任與前一屆立委、中選會這一屆立委落選人、最近一次地方選舉的縣市長、議員、"
            "鄉鎮市長、原住民區長當選人與參選人、上一次地方選舉的當選人（LK-227、LK-231；每週排程）")

    def add_arguments(self, parser):
        parser.add_argument("--term", type=int, default=settings.POLITICIANS_LEGISLATOR_TERM, help="立委屆別")
        parser.add_argument("--session", type=int, default=None, help="地方選舉民國年（預設中選會最近一次）")

    def handle(self, *args, term, session, **opts):
        with PoliteClient(min_interval=settings.CRAWLER_MIN_INTERVAL, timeout=60) as client:
            try:
                legislators = pc.fetch_legislators(client, term)
                former = pc.fetch_legislators(client, term - 1, pc.FORMER)
                candidates = pc.fetch_legislator_candidates(client, term)
                former_candidates = pc.fetch_legislator_candidates(client, term - 1)  # LK-244 前一屆落選人
                local = pc.fetch_local(client, session)
            except Exception as exc:  # 任一來源壞掉就整批不寫，免得把一半的人標成不在名冊上
                raise CommandError(f"名冊下載失敗：{exc}") from exc
        parts = {"現任立委": legislators, "前一屆立委": former, "立委參選人": candidates,
                 "前一屆立委參選人": former_candidates, "地方選舉": local}
        empty = [k for k, v in parts.items() if not v]
        if empty:
            raise CommandError(f"名冊有來源是空的（{'、'.join(empty)}），這次不寫入")
        stats = services.store([*legislators, *former, *candidates, *former_candidates, *local])
        self.stdout.write(
            f"立委 {stats['legislator']}、縣市長 {stats['mayor']}、議員 {stats['councilor']}、"
            f"鄉鎮市長 {stats['township']}、原住民區長 {stats['district']}、鄉鎮市民代表 {stats['delegate']}、村里長 {stats['village']}；"
            f"現任 {stats['current']}、前任 {stats['former']}、參選人 {stats['candidate']}；"
            f"新增 {stats['created']}、更新 {stats['updated']}（其中政治獻金申報建檔轉入 {stats['from_funds_merged']}）、"
            f"不在名冊上 {stats['left']}"
        )
