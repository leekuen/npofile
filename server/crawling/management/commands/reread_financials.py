from django.core.management.base import BaseCommand, CommandError

from crawling import orgsite_targets, reread


class Command(BaseCommand):
    help = ("重讀財報細項（LK-215）：近 5 年有報告、卻沒有任何支出分類的年度，用 Claude 重讀原始報告。"
            "要有讀報告的金鑰（正式機在 scheduler 容器跑）。")

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50, help="這次最多讀幾份（照用量付費；預設 50）")
        parser.add_argument("--ubn", nargs="*", help="只重讀這幾個組織")
        parser.add_argument("--dry-run", action="store_true", help="只列出要重讀的年度，不讀")

    def handle(self, *args, limit, ubn, dry_run, **opts):
        todo = reread.targets(ubn)
        self.stdout.write(f"要重讀的年度：{len(todo)} 個（{len({fy.organization_id for fy in todo})} 個組織）")
        if dry_run:
            for fy in todo[:limit]:
                self.stdout.write(f"  {fy.organization.ubn} {fy.year} {fy.get_method_display()} {fy.document_title}")
            return
        extractor = orgsite_targets.extractor()
        if extractor is None:
            raise CommandError("沒設讀報告的金鑰（ANTHROPIC_API_KEY／CLAUDE_CODE_OAUTH_TOKEN）：正式機請在 scheduler 容器跑")
        result = reread.reread(extractor, limit=limit, ubns=ubn, out=self.stdout.write)
        applied = sum(r.applied for r in result["runs"])
        pending = sum(r.pending for r in result["runs"])
        self.stdout.write(f"讀了 {result['read']} 份，讀出數字 {result['found']} 份；上架 {applied} 筆，留審核 {pending} 筆")
