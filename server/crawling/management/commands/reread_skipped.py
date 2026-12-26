from django.core.management.base import BaseCommand, CommandError

from crawling import orgsite_targets, reread_skipped


class Command(BaseCommand):
    help = ("重讀被「自動略過：報告裡沒有讀到任何數字」的財報（LK-280）：自律聯盟的用影像辨識新規則重讀，"
            "加 --ai 讀不到的交給 Claude；都讀不到就只留報告連結（算有公開財報）。")

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None, help="這次最多處理幾份（預設全部）")
        parser.add_argument("--ubn", nargs="*", help="只處理這幾個組織")
        parser.add_argument("--ai", action="store_true", help="新規則讀不到的交給 Claude 讀（照用量付費；要有讀報告的金鑰）")
        parser.add_argument("--dry-run", action="store_true", help="只列出對象，不下載、不寫入（加 --ai 就列出 --ai 會處理的）")

    def handle(self, *args, limit, ubn, ai, dry_run, **opts):
        if dry_run:
            todo = reread_skipped.targets(ubn, ai=ai)
            self.stdout.write(f"要重讀的財報：{len(todo)} 份（{len({r.ubn for r in todo})} 個組織）")
            for r in todo[:limit]:
                self.stdout.write(f"  {r.source.key} {r.ubn} {r.payload.get('year')} {r.payload.get('document_title', '')}")
            return
        extractor = None
        if ai:
            extractor = orgsite_targets.extractor()
            if extractor is None:
                raise CommandError("沒設讀報告的金鑰（ANTHROPIC_API_KEY／CLAUDE_CODE_OAUTH_TOKEN）：正式機請在 scheduler 容器跑")
        result = reread_skipped.reread(limit=limit, ubns=ubn, extractor=extractor, out=self.stdout.write)
        applied = sum(r.applied for r in result["runs"])
        pending = sum(r.pending for r in result["runs"])
        self.stdout.write(
            f"對象 {result['total']} 份，這次處理 {result['done']} 份：新規則讀到 {result['ocr']}、Claude 讀到 {result['ai']}、"
            f"只留連結 {result['link']}、範圍或期間不合 {result['partial']}、下次再讀 {result['later']}；上架 {applied} 筆，留審核 {pending} 筆")
