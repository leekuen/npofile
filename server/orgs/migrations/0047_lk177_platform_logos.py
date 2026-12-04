"""LK-177：拿掉抓成架站／募款平台圖示的組織標誌，下一輪標誌爬取優先重找。

三種：(1) 圖片網址是平台自己的圖（照爬蟲 PLATFORM_ASSET_RE）；(2) 頁面在 oen 應援子網域、用的是網站圖示／分享圖；
(3) 同一張圖顯示在不同網站的組織上（平台圖示）。管理員上傳的、下架的、不再抓取的不動。"""

from collections import defaultdict
from urllib.parse import urlparse

from django.db import migrations

ICON_METHODS = ("apple_touch_icon", "og_image", "favicon")


def _host(url):
    return (urlparse(url or "").hostname or "").lower().removeprefix("www.")


def drop_platform_logos(apps, schema_editor):
    from npofile_crawler.logo import PLATFORM_SITE_HOSTS, is_platform_asset

    OrgLogo = apps.get_model("orgs", "OrgLogo")
    OrgLogoCheck = apps.get_model("crawling", "OrgLogoCheck")
    logos = list(OrgLogo.objects.filter(manual=False, status="shown").exclude(sha256="")
                 .select_related("organization").only("pk", "sha256", "method", "image_url", "page_url", "organization__ubn"))
    hosts_by_sha = defaultdict(set)
    for lg in logos:
        hosts_by_sha[lg.sha256].add(_host(lg.page_url))
    bad = []
    for lg in logos:
        host = _host(lg.page_url)
        on_platform = any(host.endswith("." + h) for h in PLATFORM_SITE_HOSTS)
        if (is_platform_asset(lg.image_url) or (on_platform and lg.method in ICON_METHODS)
                or len(hosts_by_sha[lg.sha256]) > 1):
            bad.append(lg)
    OrgLogo.objects.filter(pk__in=[lg.pk for lg in bad]).delete()
    OrgLogoCheck.objects.filter(ubn__in=[lg.organization.ubn for lg in bad]).delete()


class Migration(migrations.Migration):
    dependencies = [("orgs", "0046_lk169_website_cleanup"), ("crawling", "0022_lk146_orgsite_unreadable")]

    operations = [migrations.RunPython(drop_platform_logos, migrations.RunPython.noop)]
