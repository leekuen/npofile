"""每週檢查組織官網有沒有換人（LK-317）。排程：docker/crontab、deploy/crontab，每週五 13:00（在週六、週日讀官網的工作之前）。

每個官網只讀首頁；全部讀完才一次寫入。查不到網域的超過 MAX_DNS_SHARE 就整輪不寫、回報失敗：
平常約 6%，突然很多多半是主機自己的網域解析壞了，寫進去會把大量正常官網停掉。
--dry-run：只印結果，不寫資料庫。
--scheduled：排程用。第一輪要管理員看過試跑結果、手動跑過才開始，還沒有任何檢查紀錄就直接結束。
"""

from collections import Counter, defaultdict

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from npofile_crawler import sitewatch
from npofile_crawler.orgsite import is_crawlable_site

from crawling import site_watch
from crawling.models import OrgSiteWatch
from orgs.models import OrgAlias

MAX_DNS_SHARE = 0.15
MIN_FOR_SHARE = 50  # 只檢查幾家（--ubn、--limit）時比例沒有意義


class Command(BaseCommand):
    help = "檢查組織官網有沒有被別人拿去用：疑似的先停止顯示與抓取，列在後台「官網疑似換人」等管理員決定"

    def add_arguments(self, parser):
        parser.add_argument("--ubn", action="append", help="只檢查這個統編（可以給好幾次）")
        parser.add_argument("--limit", type=int, default=None, help="最多檢查幾家（試跑用）")
        parser.add_argument("--scheduled", action="store_true", help="排程用：第一輪還沒手動跑過就直接結束")
        parser.add_argument("--dry-run", action="store_true", help="只印結果，不寫資料庫")

    def handle(self, *args, ubn, limit, dry_run, scheduled, **opts):
        if scheduled and not OrgSiteWatch.objects.exists():
            self.stdout.write("第一輪還沒手動跑過（先 --dry-run 看結果，再不加參數跑一次），這次不檢查")
            return
        qs = site_watch.checkable().order_by("ubn")
        if ubn:
            qs = qs.filter(ubn__in=ubn)
        orgs = [o for o in qs.values_list("id", "ubn", "name", "website") if is_crawlable_site(o[3])][:limit]
        aliases = defaultdict(list)
        for org_id, name in OrgAlias.objects.values_list("organization_id", "name"):
            aliases[org_id].append(name)
        by_site = defaultdict(list)
        for o in orgs:
            by_site[o[3]].append(o)

        results = []
        pages = sitewatch.read_all(by_site, workers=settings.LOGO_WORKERS, min_interval=max(1.0, settings.CRAWLER_MIN_INTERVAL))
        for website, page in pages:  # 讀完一頁就判斷，不把一千多頁都留在記憶體
            for org_id, code, name, _ in by_site[website]:
                results.append((org_id, code, name, website, sitewatch.judge(page, website, name, aliases[org_id])))

        counts = Counter(r[4].kind for r in results)
        labels = dict(OrgSiteWatch.Kind.choices)
        for _, code, name, website, v in sorted(results, key=lambda r: (r[4].kind, r[1])):
            if v.kind in (sitewatch.SUSPECT, sitewatch.REVIEW) or ((ubn or dry_run) and v.kind == sitewatch.DNS) or (
                    ubn and v.kind != sitewatch.OK):
                self.stdout.write(f"  {labels[v.kind]} {code} {name} {website}｜{v.title[:40]}｜{v.reason}")
        summary = "、".join(f"{label} {counts[k]}" for k, label in labels.items())
        if len(results) >= MIN_FOR_SHARE and counts[sitewatch.DNS] > len(results) * MAX_DNS_SHARE:
            raise CommandError(f"檢查了 {len(results)} 家，{counts[sitewatch.DNS]} 家查不到網域，多到不正常，這次不寫入（{summary}）")
        if not dry_run:
            for org_id, _, _, website, v in results:
                site_watch.apply_result(org_id, website, v)
        self.stdout.write(f"檢查了 {len(results)} 家官網：{summary}；目前停止顯示 {site_watch.held().count()} 家"
                          + ("（試跑，沒寫入）" if dry_run else ""))
