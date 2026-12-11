"""每 5 分鐘：資料回報與組織提交的 AI 初判（LK-277），一輪最多跑一筆；沒有排隊的就馬上結束。"""

from django.core.management.base import BaseCommand

from community.triage import service


class Command(BaseCommand):
    help = "請 Claude 初判排隊中的資料回報與組織提交（只產生建議，管理員在後台按「照建議套用」才寫入）"

    def handle(self, *args, **opts):
        t = service.run_next()
        if t is not None:
            t.refresh_from_db()
            self.stdout.write(f"{t}：{t.get_verdict_display() if t.verdict else ''} {t.error}".strip())
