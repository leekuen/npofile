"""LK-166：清掉官網誤收的 0 列清冊（每月的、沒有表格的網頁），其他清冊與捐款不動。"""

import importlib

from django.apps import apps
from django.test import TestCase

from orgs.models import AnnualDonorList, Donation, Donor, Organization

migration = importlib.import_module("orgs.migrations.0045_lk166_drop_empty_lists")


class DropEmptyListsTest(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn="12345678", name="財團法人範例基金會")

    def lst(self, title, fmt="pdf", rows=0, source_name="組織官網", **kw):
        return AnnualDonorList.objects.create(
            organization=self.org, url=f"https://x.example.org/{AnnualDonorList.objects.count()}", year=114,
            direction="receive", title=title, file_format=fmt, total_rows=rows, source_name=source_name, **kw)

    def test_drops_monthly_and_tableless_pages_only(self):
        self.lst("2026年3月受贈/捐贈/政府補助清冊", fmt="html")
        self.lst("2025年12月受贈/捐贈/政府補助清冊", fmt="pdf")
        self.lst("114年接收補助捐贈及支付補助捐助清冊", fmt="html")
        keep_layout = self.lst("114年度支付獎補助清冊")  # 文字 PDF 讀不出列：留著等 LK-135 補強
        keep_scan = self.lst("113年度接受捐贈名單清冊", scanned=True)
        keep_range = self.lst("113年1月至12月接受捐贈名單清冊")
        keep_other_source = self.lst("2026年3月受贈清冊", source_name="清冊網址（管理員登記）")
        full = self.lst("113年度接受捐贈名單清冊", rows=1, total_amount=5000)
        donor = Donor.objects.create(name="範例科技股份有限公司")
        Donation.objects.create(organization=self.org, donor=donor, amount=5000, year=113, annual_list=full)

        migration.drop_empty(apps, None)

        self.assertEqual(set(AnnualDonorList.objects.values_list("id", flat=True)),
                         {keep_layout.id, keep_scan.id, keep_range.id, keep_other_source.id, full.id})
        self.assertEqual(Donation.objects.count(), 1)
