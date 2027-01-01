"""把審核佇列裡的資料直接上架（LK-61）。

只上架對得到組織的（統編空白的要先在後台指定組織）；程式或 AI 讀的數字照自動檢查，對不上的留著。
一次 500 筆，跑完重算揭露層級。--dry-run 只算筆數不寫入。
"""

from collections import Counter

from django.core.management.base import BaseCommand
from django.db import transaction

from crawling.financial_checks import batch_problems
from crawling.ingest import NO_SCORE_KINDS, ORGLESS_KINDS, apply_records, hold_failed_checks, recompute_ubns
from crawling.models import CrawlRecord

CHUNK = 500


class Command(BaseCommand):
    help = "審核佇列裡對得到組織、通過自動檢查的資料直接上架"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="只印會上架幾筆，不寫入")

    def handle(self, *args, dry_run=False, **opts):
        pending = CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING)
        ready_q = pending.exclude(ubn="") | pending.filter(kind__in=[*NO_SCORE_KINDS, *ORGLESS_KINDS])
        ids = list(ready_q.order_by("id").values_list("id", flat=True))
        if dry_run:
            held = Counter()
            for i in range(0, len(ids), CHUNK):  # 跟正式上架同一套檢查、同樣分批（LK-323）
                records = list(CrawlRecord.objects.filter(id__in=ids[i:i + CHUNK]).only("kind", "payload", "ubn"))
                held.update(r.kind for r, problems in zip(records, batch_problems(records)) if problems)
            self.stdout.write(f"待審核 {pending.count()} 筆，對得到組織 {len(ids)} 筆，自動檢查沒過 {sum(held.values())} 筆 {dict(held)}")
            return
        ok = failed = held = 0
        for i in range(0, len(ids), CHUNK):
            records = list(CrawlRecord.objects.filter(id__in=ids[i:i + CHUNK]).select_related("source"))
            with transaction.atomic():
                ready = hold_failed_checks(records)
                held += len(records) - len(ready)
                a, b = apply_records(ready, CrawlRecord.Status.AUTO)
                recompute_ubns({r.ubn for r in ready if r.ubn and r.kind not in NO_SCORE_KINDS and r.kind not in ORGLESS_KINDS})
            ok, failed = ok + a, failed + b
            self.stdout.write(f"  {min(i + CHUNK, len(ids))}/{len(ids)}：上架 {ok}、失敗 {failed}、自動檢查沒過 {held}")
        left = CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING).count()
        self.stdout.write(self.style.SUCCESS(f"完成：上架 {ok} 筆，失敗 {failed} 筆，自動檢查沒過 {held} 筆；佇列剩 {left} 筆"))
