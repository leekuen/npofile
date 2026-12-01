from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone
from npofile_crawler import gcis
from npofile_crawler.http import PoliteClient

from orgs.models import Donor


def registry_name(name: str) -> str:
    """拿去商工登記查的名稱：有「公司」照原名；沒有的（「富邦人壽」「臻鼎科技」）補「股份有限公司」（LK-144）。
    只接受完全相同的公司，所以補了對不到就是對不到，不會對到別家。"""
    return name if "公司" in name else f"{name}股份有限公司"


class Command(BaseCommand):
    help = (
        "用經濟部商工登記查企業捐款人的統一編號（只接受名稱完全相同的公司；查過的不重查）。"
        "名稱沒有「公司」的企業（清冊寫「富邦人壽」）用「名稱＋股份有限公司」查（LK-144）"
    )

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=200, help="這次最多查幾家")
        parser.add_argument("--recheck", action="store_true", help="查過但沒對到的也重查")

    def handle(self, *args, limit, recheck, **opts):
        qs = Donor.objects.filter(kind=Donor.Kind.COMPANY, ubn="")
        if not recheck:
            qs = qs.filter(registry_checked_at__isnull=True)
        matched = checked = 0
        with PoliteClient(min_interval=settings.CRAWLER_MIN_INTERVAL) as client:
            for donor in qs.order_by("pk")[:limit]:
                hit = gcis.lookup(client, registry_name(donor.name))
                donor.registry_checked_at = timezone.now()
                if hit:
                    for field in ("ubn", "registered_name", "representative", "capital", "address"):
                        setattr(donor, field, hit[field] or getattr(donor, field))
                    matched += 1
                donor.save()
                checked += 1
        self.stdout.write(f"查了 {checked} 家，對到 {matched} 家")
