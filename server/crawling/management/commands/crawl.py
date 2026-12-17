from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from npofile_crawler import mohw
from npofile_crawler.http import PoliteClient
from npofile_crawler.sources import SOURCES

from crawling.ingest import ensure_sources, rematch_pending, run_source
from crawling.models import CrawlerSource, CrawlRun
from orgs import period


# 「crawl all」排最後的慢來源（依序）：一次要跑一兩個小時以上。其他來源都是幾分鐘內跑完的整份名單，
# 先跑完它們，晚上被中斷時少掉的只會是這幾個慢的，不會讓後面一整串整晚沒跑到（LK-44）。
# mops_donations 第一次回補近 5 年要兩個多小時，之後每晚約十分鐘（LK-49）
# 會建新組織的名冊（LK-62）：跑完有新資料就把待審的企業捐贈重新對一次組織
ORG_SOURCES = ("fia", "fia_business")
# 官網類來源：可以用 --ubn 只爬指定組織（LK-83）
UBN_SOURCES = ("orgsite", "orgsite_mission", "orgsite_impact", "orgsite_logo", "orgsite_partners")
SLOW_LAST = ("mops_donations", "judicial", "mohw_activities", "tpe_permits", "swft", "twnpos", "orgsite")


def crawl_order(sources):
    """快的照代號排，慢的照 SLOW_LAST 排在最後。"""
    return sorted(sources, key=lambda s: (SLOW_LAST.index(s.key) + 1 if s.key in SLOW_LAST else 0, s.key))


def recent_success_days(source: CrawlerSource) -> int | None:
    """設了 every_days 的來源（每月檢查的名冊，LK-32）：上次成功距今還不到 every_days 天就回傳隔了幾天，否則 None。"""
    src = SOURCES.get(source.key)
    if not (src and src.every_days):
        return None
    last = source.runs.filter(status=CrawlRun.Status.SUCCESS).order_by("-started_at").first()
    if last is None:
        return None
    days = (timezone.now() - last.started_at).days
    return days if days < src.every_days else None


class Command(BaseCommand):
    help = "執行爬蟲：crawl fia｜crawl mohw --limit 20｜crawl all"

    def add_arguments(self, parser):
        parser.add_argument("sources", nargs="+", help="來源代號（fia、mohw）或 all")
        parser.add_argument("--limit", type=int, default=None, help="最多抓幾筆（覆蓋後台設定）")
        parser.add_argument("--force", action="store_true", help="停用的來源、每月檢查還沒到期的也照跑")
        parser.add_argument(
            "--group", action="append", default=[],
            help="只抓指定的公益勸募團體編號（網址 fundgroupDetails/ 後面的數字，可重複；限 mohw_activities）",
        )
        parser.add_argument(
            "--ubn", action="append", default=[],
            help="只爬指定組織的官網（統一編號，可重複；限 " + "、".join(UBN_SOURCES) + "）",
        )

    def handle(self, *args, sources, limit, force, group, ubn, **opts):
        ensure_sources()
        if ubn and (sources == ["all"] or set(sources) - set(UBN_SOURCES)):
            raise CommandError("--ubn 只能搭配 " + "、".join(UBN_SOURCES))
        qs = CrawlerSource.objects.all() if sources == ["all"] else CrawlerSource.objects.filter(key__in=sources)
        missing = set(sources) - {"all"} - set(qs.values_list("key", flat=True))
        if missing:
            raise CommandError(f"不認得的來源：{', '.join(sorted(missing))}")
        failed = False
        for source in crawl_order(qs):
            if sources == ["all"] and source.key not in SOURCES:  # 不是爬蟲的來源（組織提供 LK-106）：不在這裡跑
                continue
            if not source.enabled and not force:
                self.stdout.write(f"略過（已停用）：{source.name}")
                continue
            if sources == ["all"] and source.key in SOURCES and SOURCES[source.key].own_schedule:
                self.stdout.write(f"略過（另外排程，要跑請指名：crawl {source.key}）：{source.name}")
                continue
            if sources == ["all"] and not force and (days := recent_success_days(source)) is not None:
                self.stdout.write(f"略過（{days} 天內檢查過，每 {SOURCES[source.key].every_days} 天檢查一次）：{source.name}")
                continue
            needs = SOURCES[source.key].requires_setting if source.key in SOURCES else ""
            if sources == ["all"] and needs and not getattr(settings, needs, ""):
                self.stdout.write(f"略過（沒有設定 {needs}）：{source.name}")
                continue
            self.stdout.write(f"開始：{source.name}")
            items, client = None, None
            if group:
                if source.key != "mohw_activities":
                    raise CommandError("--group 只能搭配 mohw_activities")
                client = PoliteClient(min_interval=settings.CRAWLER_MIN_INTERVAL)
                items = mohw.fetch_activities_for(
                    client, group, settings.DONOR_INDIVIDUAL_THRESHOLD, period.since_roc_year()
                )
            try:
                run = run_source(source, limit=limit, items=items, min_interval=settings.CRAWLER_MIN_INTERVAL,
                                 only_ubns=ubn or None)
            finally:
                if client is not None:
                    client.close()
            self.stdout.write(
                f"{run.get_status_display()}：抓到 {run.fetched}、新資料 {run.created}、上架 {run.applied}、"
                f"待審核 {run.pending}、失敗 {run.failed}" + (f"\n錯誤：{run.error}" if run.error else "")
                + (f"\n{run.note}" if run.note else "")
            )
            failed |= run.status != run.Status.SUCCESS
            if source.key in ORG_SOURCES and run.status == run.Status.SUCCESS and run.applied:
                # 新組織進來了：審核清單裡對不到組織的企業捐贈公告（LK-62）與裁罰（LK-63）重新對一次
                result = rematch_pending()
                for label, kind in (("企業捐贈", "gift"), ("裁罰", "penalty"), ("地方勸募活動", "project")):
                    found, ok = result[kind]
                    self.stdout.write(f"{label}重新對組織：對到 {found} 筆、上架 {ok} 筆")
            # 每次都是整批重抓、比對後才決定哪些是新的，所以「成功卻一筆都沒抓到」幾乎都是來源網站改版、
            # 解析不到東西。不當成成功，排程才會發通知（LK-12）。
            # 例外：勸募活動只抓新的與有變的（LK-13），補齊後某晚一筆都不用抓是正常的，改看活動列表有沒有讀到卡片。
            # 例外二：標誌（LK-300）同一家一週只找一次，今天候選 0 家（nothing_due）就是沒事做，抓到 0 筆不算改版。
            listed = getattr(run, "listed_cards", None)
            nothing = listed == 0 if listed is not None else run.fetched == 0
            nothing = nothing and not getattr(run, "nothing_due", False)
            if run.status == run.Status.SUCCESS and nothing and limit != 0:
                self.stderr.write(f"警告：{source.name} 一筆都沒抓到，來源網站可能改版或暫時沒有回應")
                failed = True
        if failed:
            raise CommandError("有來源執行失敗，看上面的錯誤或後台的執行紀錄")
