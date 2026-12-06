from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from npofile_crawler import political_funds as pf
from npofile_crawler.http import PoliteClient

from politicians import funds


class Command(BaseCommand):
    help = ("同步政治獻金賸餘捐贈公益團體：掃 data.gov.tw 目錄，新的或更新過的監察院賸餘政治獻金會計報告書資料集"
            "才下載（只打目錄上的網址），寫入並對組織、政治人物（LK-226；每月排程）")

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="只下載、解析、印統計，不寫資料庫")
        parser.add_argument("--limit", type=int, default=None, help="這次最多處理幾個資料集")

    def handle(self, *args, dry_run=False, limit=None, **opts):
        total: Counter = Counter()
        failed = []
        with PoliteClient(min_interval=settings.CRAWLER_MIN_INTERVAL, timeout=120) as client:
            try:
                datasets, cat_stats = pf.fetch_catalog(client)
            except Exception as exc:
                raise CommandError(f"data.gov.tw 目錄下載失敗：{exc}") from exc
            if not datasets:
                raise CommandError("目錄裡找不到賸餘政治獻金會計報告書資料集（目錄格式可能變了），這次不寫入")
            todo = funds.pending(datasets)
            self.stdout.write(f"目錄：{len(datasets)} 個資料集，要處理 {len(todo)} 個"
                              f"（略過：其他機關 {cat_stats.get('other_provider', 0)}、網址不在 ardata 下載 API {cat_stats.get('foreign_url', 0)}）")
            orgs = people = lookup = None
            if not dry_run:
                lookup = pf.CandidateLookup(client)
                orgs, people = funds.OrgIndex(), funds.PoliticianIndex(lookup)
            for ds in todo[:limit] if limit else todo:
                try:
                    gifts, stats = pf.download_gifts(client, ds)
                except Exception as exc:  # 一個資料集壞掉不影響其他的；沒寫 FundDataset，下次再抓
                    failed.append(f"{ds.id}：{exc}")
                    self.stderr.write(f"{ds.id} {ds.name} 下載失敗：{exc}")
                    continue
                total.update(stats)
                total["datasets"] += 1
                if dry_run:
                    total["gifts"] += len(gifts)
                    self.stdout.write(f"{ds.id} {ds.name}：{stats['zips']} 個 zip，公益捐贈 {len(gifts)} 筆")
                    continue
                saved = funds.store(ds, gifts, stats["zips"], orgs, people)
                total.update({k: v for k, v in saved.items()})
                self.stdout.write(f"{ds.id} {ds.name}：{stats['zips']} 個 zip，公益捐贈 {saved['gifts']} 筆"
                                  f"（新增 {saved['created']}、更新 {saved['updated']}、刪除 {saved['removed']}）")
            self.stdout.write(f"本次：資料集 {total['datasets']}、zip {total['zips']}、公益捐贈 {total['gifts']} 筆；"
                              f"個人受贈方不收 {total[pf.DROP_PERSON]}、銀行手續費不收 {total[pf.DROP_BANK]}、日期不對 {total[pf.DROP_BAD_DATE]}、"
                              f"金額不對 {total[pf.DROP_BAD_AMOUNT]}")
            if not dry_run:
                relinked = funds.relink(lookup)
                s = funds.summary()
                self.stdout.write(
                    f"重對 {relinked['changed']} 筆、對上參選名單 {relinked['candidates']} 位。"
                    f"累計：資料集 {s['datasets']}、捐贈 {s['gifts']} 筆、對到組織 {s['org_matched']} 筆；"
                    f"申報人 {s['declarants']} 位：在名冊上 {s['in_roster']}（現任 {s['in_roster_current']}、前任 {s['in_roster_former']}、"
                    f"參選人 {s['in_roster_candidate']}）、已不在名冊上 {s['left_roster']}、"
                    f"由申報建檔 {s['from_funds']}"
                )
        if failed:
            raise CommandError("；".join(failed))
