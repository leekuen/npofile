import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from npofile_crawler import wikidata as wd
from npofile_crawler.http import PoliteClient

from orgs import wikidata


class Command(BaseCommand):
    help = "從 Wikidata 公開 SPARQL 抓「統編 → 項目」對照，寫進組織的 wikidata_qid（LK-238；每週排程）。只讀 Wikidata，不寫入"

    def add_arguments(self, parser):
        parser.add_argument("--candidates", metavar="CSV",
                            help="另外產生「名稱相同、還沒對照」的人工候選清單到這個 CSV（站長確認後抄進 orgs/data/wikidata_manual.csv）")
        parser.add_argument("--dry-run", action="store_true", help="只印結果，不寫資料庫")

    def handle(self, *args, candidates=None, dry_run=False, **opts):
        manual = wikidata.read_manual()
        try:
            with PoliteClient(min_interval=max(settings.CRAWLER_MIN_INTERVAL, 1.0), timeout=120) as client:
                auto = wd.fetch_gui_numbers(client)
                live_manual = wd.fetch_live_qids(client, sorted({q for _, q in manual}))
                items = wd.fetch_npo_names(client) if candidates else []
        except Exception as exc:  # 斷線、逾時、被擋：既有對照一筆都不動
            raise CommandError(f"Wikidata 查詢失敗，既有對照不動：{exc}") from exc
        if not auto:
            raise CommandError("Wikidata 回了 0 筆 P7729，看起來不正常，既有對照不動")

        # 人工對照的項目被刪或合併轉址：照樣用（不自動刪），但印出來請人改檔
        for ubn, qid in manual:
            if qid not in live_manual:
                self.stdout.write(f"⚠️ 人工對照 {ubn} → {qid}：Wikidata 上已不存在或已轉址，請改 {wikidata.MANUAL_CSV.name}")

        mapping = wikidata.build_mapping(auto, manual)
        self.stdout.write(
            f"Wikidata 帶統編的項目 {len(auto)} 筆、人工對照 {len(manual)} 筆 → 可用對照 {len(mapping.by_ubn)} 個統編"
        )
        if mapping.conflicts:
            self.stdout.write(f"重複對照不加 {len(mapping.conflicts)} 個統編：")
            for ubn, qids in sorted(mapping.conflicts.items()):
                self.stdout.write(f"  {ubn} → {'、'.join(qids)}")
        if not dry_run:
            changed, cleared = wikidata.apply(mapping)
            self.stdout.write(f"寫入：設定或改掉 {changed} 個組織、清掉 {cleared} 個")

        if candidates:
            rows = wikidata.name_candidates(items, mapping)
            path = Path(candidates)
            with path.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=wikidata.CANDIDATE_FIELDS)
                writer.writeheader()
                writer.writerows(rows)
            self.stdout.write(f"名稱相同的候選 {len(rows)} 筆 → {path}（人工確認後抄進 {wikidata.MANUAL_CSV.name}）")
