from django.core.management.base import BaseCommand
from django.utils import timezone

from orgs import funder_export, peer_funders


class Command(BaseCommand):
    help = "先把每個領域「同議題組織的資助者」彙整算好放進共用快取（LK-120）；快取還在的不重算"

    def handle(self, *args, **options):
        built = peer_funders.warm()
        funder_export.overview()  # 付費名單介紹頁的家數（LK-354）
        if built:  # 排程常跑，快取都還在就不寫，紀錄檔才不會一直長
            self.stdout.write(f"{timezone.localtime():%Y-%m-%d %H:%M} 同議題資助者快取：重算 {built} 個領域")
