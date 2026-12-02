from django.core.management.base import BaseCommand, CommandError

from orgs import open_data


class Command(BaseCommand):
    help = "產生開放資料下載檔（CSV＋JSON＋README＋datapackage＋zip，LK-175）；全部成功才換上，失敗時舊檔照舊"

    def add_arguments(self, parser):
        parser.add_argument("--if-missing", action="store_true", help="已經有一份就不重產（排程容器啟動時用）")

    def handle(self, *args, **options):
        if options["if_missing"] and open_data.current_dir() is not None:
            return
        try:
            manifest = open_data.build()
        except Exception as e:  # 讓排程外殼看到非 0 結束碼、寄通知；舊檔沒動
            raise CommandError(f"開放資料匯出失敗，舊檔保留：{e}") from e
        rows = "、".join(f"{d['name']} {d['rows']}" for d in manifest["datasets"])
        self.stdout.write(f"開放資料已更新（資料日期 {manifest['data_date']}）：{rows}")
