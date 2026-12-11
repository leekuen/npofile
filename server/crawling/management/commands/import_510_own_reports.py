"""一起夢想自己的每月款項使用與工作報告：一次匯入成報告文件（LK-287）。

一起夢想（31894406）不另外做年報、每月公開工作報告。這支把 510.org.tw 上兩個專案
（支持全台微型社福、支持一起夢想運作）西元 2022 年（民國 111 年）以後的月報，逐月寫進 OrgDocument（kind=work），
帶「系列」「月份」讓組織頁收合。可重跑：以網址對照，已存在就更新、不重複新增。
之後每個月的新月報併進 LK-271 的月報爬蟲，這支不排程。
"""

from __future__ import annotations

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from npofile_crawler import five_ten
from npofile_crawler.http import PoliteClient
from orgs.models import Organization, OrgDocument

from crawling.ingest import _apply_document, recompute_ubns


class Command(BaseCommand):
    help = "匯入一起夢想自己的每月工作報告（510.org.tw，民國 111 年起）成報告文件，並重算它的揭露層級"

    def add_arguments(self, parser):
        parser.add_argument("--since", type=int, default=2022, help="只收這個西元年以後的月報（預設 2022＝民國 111 年）")
        parser.add_argument("--dry-run", action="store_true", help="只抓、列出份數，不寫資料庫")

    def handle(self, *args, since: int, dry_run: bool, **opts):
        org = Organization.objects.filter(ubn=five_ten.OWN_UBN).first()
        if org is None:
            raise CommandError(f"找不到統編 {five_ten.OWN_UBN} 的組織")

        client = PoliteClient(min_interval=max(1.0, settings.CRAWLER_MIN_INTERVAL))
        try:
            reports = list(five_ten.fetch_own_reports(client, since_year=since))
        finally:
            client.close()
        if not reports:
            raise CommandError("列表上沒有讀到任何月報，網站可能改版了；資料庫沒有動")

        by_year: dict[tuple[int, str], int] = {}
        for r in reports:
            by_year[(r.roc_year, r.series)] = by_year.get((r.roc_year, r.series), 0) + 1
        for (year, series), n in sorted(by_year.items(), reverse=True):
            self.stdout.write(f"  {year} 年　{series}：{n} 份")
        self.stdout.write(f"共 {len(reports)} 份")
        if dry_run:
            return

        existing = set(OrgDocument.objects.filter(organization=org).values_list("url", flat=True))
        with transaction.atomic():
            for r in reports:
                _apply_document(five_ten.to_item(r).data, org, five_ten.SOURCE_NAME)
        added = sum(1 for r in reports if r.url not in existing)
        recompute_ubns({org.ubn})
        self.stdout.write(self.style.SUCCESS(f"新增 {added} 份、更新 {len(reports) - added} 份；已重算 {org.name} 的揭露層級"))
