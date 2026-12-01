from django.core.management.base import BaseCommand
from django.db import transaction
from npofile_crawler.orgsite import find_year

from orgs import period
from orgs.models import OrgDocument

SOURCE = "組織官網"


def stale_documents(since: int | None = None):
    """官網報告裡，標題判得出年度、跟存的年度不同、而且標題年度早於近 5 年的（LK-107）。

    這些是 LK-98 之前用網址上傳日期判錯年度的舊文件：爬蟲只收近 5 年，重爬碰不到它們，年度一直留著錯的。
    回傳 [(文件, 標題年度)]。標題判不出年度的、標題年度在近 5 年內的都不動。
    """
    since = period.since_roc_year() if since is None else since
    out = []
    for doc in OrgDocument.objects.filter(source_name=SOURCE).only("id", "year", "title", "organization_id"):
        year = find_year(doc.title)
        if year is not None and year != doc.year and year < since:
            out.append((doc, year))
    return out


class Command(BaseCommand):
    help = ("官網舊報告年度回填（LK-107）：標題年度早於近 5 年、存的年度卻不同的，改成標題年度。"
            "預設只列出；加 --apply 才寫入。改完的文件落在近 5 年以外，之後由 prune_old_records 照規則刪掉")

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="真的寫入（不加只列出）")

    def handle(self, *args, apply, **opts):
        rows = stale_documents()
        for doc, year in rows:
            self.stdout.write(f"{doc.organization_id}\t{doc.year} → {year}\t{doc.title[:60]}")
        if not apply:
            self.stdout.write(f"（試算）會改 {len(rows)} 份；加 --apply 才寫入")
            return
        with transaction.atomic():
            for doc, year in rows:
                OrgDocument.objects.filter(pk=doc.pk).update(year=year)
        self.stdout.write(f"已改 {len(rows)} 份官網報告的年度")
