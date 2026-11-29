from django.core.management.base import BaseCommand
from django.utils import timezone

from orgs import home


class Command(BaseCommand):
    help = "先把首頁引導模式每種「我在意的事」勾選組合算好放進快取（LK-56）；快取還在的不重算"

    def handle(self, *args, **options):
        built, total = home.warm_guide()
        if built:  # 每 5 分鐘跑一次，快取都還在就不寫，紀錄檔才不會一直長
            self.stdout.write(f"{timezone.localtime():%Y-%m-%d %H:%M} 首頁引導模式快取：{total} 種組合，重算 {built} 種")
