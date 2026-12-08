"""通知搜尋引擎哪些組織頁更新了（LK-148，IndexNow）。

IndexNow 是 Bing、Yandex、Naver、Seznam 等共用的「網址有更新」通知；ChatGPT 搜尋與 Copilot 用的是 Bing 的索引，
通知後通常幾小時到幾天就會重新抓。Google 不收 IndexNow，靠 sitemap.xml 的 lastmod。

金鑰不是秘密：搜尋引擎會到 `<SITE_URL>/indexnow-key.txt` 讀同一串字確認網站是我們的
（前台 web/app/indexnow-key.txt/route.ts 回這一串，改金鑰兩邊要一起改）。

用法：
  python manage.py indexnow_ping              # 最近 26 小時有更新、有資料的組織頁（每天排程跑）
  python manage.py indexnow_ping --all        # 所有有資料的組織頁＋固定頁面＋捐款企業頁（第一次、或改版後）
  python manage.py indexnow_ping --dry-run    # 只印要送幾個網址，不送
  python manage.py indexnow_ping --path /guides --path /guides/xxx   # 只送指定的網址（新頁面上線後送一次）
"""

import json
import urllib.error
import urllib.request
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from orgs import donor_rules
from orgs.models import Organization
from press.models import PressRelease

ENDPOINT = "https://api.indexnow.org/indexnow"
BATCH = 10_000  # IndexNow 一次最多 1 萬個網址
# LK-251：捐款指南，內容在前台程式碼裡（web/lib/guides.ts），新增或改名文章時這裡一起改
GUIDE_PAGES = [
    "/guides",
    "/guides/check-before-donating",
    "/guides/fundraising-permit",
    "/guides/read-financial-reports",
    "/guides/donation-tax-deduction",
    "/guides/foundation-vs-association",
    "/guides/popular-charities",  # LK-259
    "/guides/donate-by-cause",
]
STATIC_PAGES = ["/", "/about", "/penalty-levels", "/diamond", "/donors", "/for-orgs", "/press", *GUIDE_PAGES]


def collect_paths(full: bool, hours: int) -> list[str]:
    orgs = Organization.objects.filter(has_data=True)
    if not full:
        orgs = orgs.filter(updated_at__gte=timezone.now() - timedelta(hours=hours))
    paths = [f"/orgs/{ubn}" for ubn in orgs.order_by("ubn").values_list("ubn", flat=True)]
    if full:
        paths = STATIC_PAGES + paths
        paths += [f"/donors/{pk}" for pk in donor_rules.public_donors().order_by("pk").values_list("pk", flat=True)]
    # 新聞稿（LK-189）：已發布的；每天排程只送最近改過的，有的話連新聞室列表一起送
    press = PressRelease.objects.published()
    if not full:
        press = press.filter(updated_at__gte=timezone.now() - timedelta(hours=hours))
    press_paths = [f"/press/{slug}" for slug in press.order_by("pk").values_list("slug", flat=True)]
    if press_paths and not full:
        paths.append("/press")
    return paths + press_paths


class Command(BaseCommand):
    help = "用 IndexNow 通知 Bing 等搜尋引擎：哪些組織頁更新了（LK-148）"

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="送全部有資料的頁面，不只最近更新的")
        parser.add_argument("--hours", type=int, default=26, help="最近幾小時內更新的才送（預設 26，跟每天排程重疊一點）")
        parser.add_argument("--dry-run", action="store_true", help="只印網址數，不送")
        parser.add_argument("--path", action="append", default=[], help="只送這些站內路徑（可重複，例 --path /guides）")

    def handle(self, *args, **opts):
        site = settings.SITE_URL.rstrip("/")
        host = urlsplit(site).hostname or ""
        key = settings.INDEXNOW_KEY
        if not key or host in ("localhost", "127.0.0.1") or not site.startswith("https://"):
            self.stdout.write(f"略過：SITE_URL={site} 不是正式網址或沒有金鑰")
            return
        paths = [p if p.startswith("/") else f"/{p}" for p in opts["path"]] or collect_paths(opts["all"], opts["hours"])
        self.stdout.write(f"要通知 {len(paths)} 個網址（{site}）")
        if opts["dry_run"] or not paths:
            return
        sent = 0
        for i in range(0, len(paths), BATCH):
            chunk = paths[i : i + BATCH]
            body = json.dumps(
                {
                    "host": host,
                    "key": key,
                    "keyLocation": f"{site}/indexnow-key.txt",
                    "urlList": [f"{site}{p}" for p in chunk],
                }
            ).encode()
            req = urllib.request.Request(
                ENDPOINT, data=body, method="POST", headers={"Content-Type": "application/json; charset=utf-8"}
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    self.stdout.write(f"  第 {i // BATCH + 1} 批 {len(chunk)} 個：HTTP {resp.status}")
                    sent += len(chunk)
            except urllib.error.HTTPError as e:
                # 403＝金鑰檔讀不到或對不上；422＝網址不屬於這個網域；429＝送太頻繁
                self.stderr.write(f"  第 {i // BATCH + 1} 批失敗：HTTP {e.code} {e.read()[:200]!r}")
                raise SystemExit(1) from e
        self.stdout.write(self.style.SUCCESS(f"已通知 {sent} 個網址"))
