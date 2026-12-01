"""LK-118：台灣世界展望會公開徵信。個人在爬蟲端就丟（資料庫、紀錄檔都找不到）、只有月份、去重照 LK-48、不進 crawl all。"""

import io
import json
import logging
import zipfile
from datetime import date
from io import StringIO
from pathlib import Path
from unittest import mock

import httpx
from django.core.management import call_command
from django.test import TestCase
from npofile_crawler import fia_business
from npofile_crawler import worldvision as wv
from npofile_crawler.items import Item
from rest_framework.test import APIClient

from crawling.ingest import ensure_sources, run_source
from crawling.models import CrawlerSource, CrawlRecord, CrawlRun
from orgs import period
from orgs.models import AnnualDonorList, Donation, Donor, Organization, Project

PERSONAL = ("王小明", "林志行", "陳美麗", "無名商行", "不存在的國際股份有限公司")
PAGES = {
    1: [("王小明", "700"), ("範例科技股份有限公司", "50000"), ("林志行", "300"), ("藍天冷凍冷氣行", "700")],
    2: [("範例兒童福利基金會", "10000"), ("陳美麗", "1000"), ("不存在的國際股份有限公司", "2000"), ("無名商行", "600")],
}


def registry_zip() -> bytes:
    """財政部營業人名冊的縮小版：欄位照 fia_business（營業地址,統一編號,總機構統編,名稱,資本額,設立日期,組織別）。"""
    rows = ["營業地址,統一編號,總機構統一編號,營業人名稱,資本額,設立日期,組織別名稱",
            "臺北市,33333333,,範例科技股份有限公司,100,1000101,股份有限公司",
            "新北市,44444444,,藍天冷凍冷氣行,1,1000101,獨資"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("BGMOPEN1.csv", "\n".join(rows).encode("utf-8-sig"))
    return buf.getvalue()


class FakeClient:
    min_interval = 0.0
    retries = 2

    def get(self, url, **kw):
        req = httpx.Request("GET", url)
        if url == fia_business.SOURCE_URL:
            return httpx.Response(200, content=registry_zip(), request=req)
        params = httpx.URL(url).params
        y, m = int(params["filter[year]"]), int(params["filter[month]"])
        latest = wv.months_back(period.today(), 2)
        if (y, m) == next(latest):  # 上個月還沒公布
            raise httpx.HTTPStatusError("422", request=req, response=httpx.Response(422, request=req))
        page = int(params["page"])
        data = [{"donor_name": n, "total_amount": a} for n, a in PAGES[page]]
        return httpx.Response(200, json={"data": data, "meta": {"last_page": 2}}, request=req)

    def close(self):
        pass


def month_item(rows, year=2025, month=9, ext=None):
    return Item("monthly_donations", wv.ORG_UBN, {
        "year": year, "month": month, "donated_on": wv.month_end(year, month), "complete": True, "rows": rows,
    }, source_url=wv.PAGE_URL, external_id=ext or wv.external_id(year, month))


def row(name, amount, kind="company", ubn="", matched="registry"):
    return {"name": name, "amount": amount, "kind": kind, "ubn": ubn, "matched": matched}


class WorldVisionTests(TestCase):
    def setUp(self):
        ensure_sources()
        self.source = CrawlerSource.objects.get(key="worldvision")
        self.wv = Organization.objects.create(ubn=wv.ORG_UBN, name="財團法人台灣世界展望會")
        self.child = Organization.objects.create(ubn="11111111", name="財團法人範例兒童福利基金會")
        self.y = period.today().year - 1  # 西元
        # 既有的捐款（衛福部清冊）：W1 匯入後不變
        project = Project.objects.create(organization=self.wv, name="勸募活動", source_name="衛福部公益勸募",
                                         start_date=date(self.y, 1, 1))
        self.mohw_donor = Donor.objects.create(name="範例電子股份有限公司", kind=Donor.Kind.COMPANY)
        Donation.objects.create(organization=self.wv, donor=self.mohw_donor, project=project, amount=30000,
                                donated_on=date(self.y, 3, 5), source_name="衛福部公益勸募")

    def counted(self):
        return Donation.objects.filter(period.donation_q(), organization=self.wv)

    def test_end_to_end_drops_individuals_everywhere(self):
        """真的跑一次來源（假的對方網站與名冊）：個人與對不到名冊的名字，資料庫每張表、執行紀錄、log 都找不到。"""
        logs = []
        handler = logging.Handler()
        handler.emit = lambda r: logs.append(r.getMessage())
        logging.getLogger().addHandler(handler)
        try:
            run = run_source(self.source, client=FakeClient())
        finally:
            logging.getLogger().removeHandler(handler)
        self.assertEqual(run.status, CrawlRun.Status.SUCCESS, run.error)
        names = sorted(self.counted().filter(month_only=True).values_list("donor_name", flat=True))
        self.assertEqual(names, ["範例兒童福利基金會", "範例科技股份有限公司", "藍天冷凍冷氣行"])
        self.assertEqual(Donor.objects.get(name="範例科技股份有限公司").ubn, "33333333")  # 名冊補統編
        dumped = json.dumps([
            list(CrawlRecord.objects.values_list("payload", "external_id", "review_note", "source_url")),
            list(CrawlRun.objects.values_list("note", "error")),
            list(Donor.objects.values_list("name", "registered_name")),
            list(Donation.objects.values_list("donor_name", "purpose")),
        ], ensure_ascii=False, default=str) + "\n".join(logs)
        for name in PERSONAL:
            self.assertNotIn(name, dumped)
        self.assertEqual(CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING).count(), 0)  # 不進審核清單

    def test_month_only_date_and_existing_rows_unchanged(self):
        before = list(Donation.objects.values_list("id", "amount"))
        run_source(self.source, items=[month_item([row("範例科技股份有限公司", 50000)], year=self.y, month=2)])
        d = Donation.objects.get(month_only=True)
        self.assertEqual((d.donated_on, d.year, d.source_name), (date(self.y, 2, 28), None, wv.SOURCE_NAME))
        self.assertEqual(list(Donation.objects.filter(month_only=False).values_list("id", "amount")), before)
        data = APIClient().get(f"/api/orgs/{wv.ORG_UBN}").json()
        self.assertEqual([(x["donated_on"], x["month_only"]) for x in data["donations"]],
                         [(f"{self.y}-03-05", False), (f"{self.y}-02-28", True)])

    def test_same_month_replaced_other_months_kept(self):
        run_source(self.source, items=[month_item([row("範例科技股份有限公司", 50000)], year=self.y, month=2)])
        run_source(self.source, items=[month_item([row("範例科技股份有限公司", 40000), row("甲乙實業有限公司", 1000)],
                                                  year=self.y, month=2, ext=f"{self.y}-02-b")])
        run_source(self.source, items=[month_item([row("範例科技股份有限公司", 40000)], year=self.y, month=3)])
        self.assertEqual(sorted(self.counted().filter(month_only=True).values_list("amount", flat=True)), [1000, 40000, 40000])

    def test_dedup_mohw_over_monthly_over_annual_list(self):
        """同一年、同一對、同金額：衛福部清冊＞每月徵信＞接受清冊（LK-48 的規則）；不同月份同金額兩筆都算。"""
        run_source(self.source, items=[month_item([row("範例電子股份有限公司", 30000)], year=self.y, month=3)])
        self.assertTrue(Donation.objects.get(month_only=True).duplicate)
        run_source(self.source, items=[
            month_item([row("範例科技股份有限公司", 50000)], year=self.y, month=4),
            month_item([row("範例科技股份有限公司", 50000)], year=self.y, month=5),
        ])
        roc = self.y - 1911
        lst = AnnualDonorList.objects.create(organization=self.wv, url="https://x.example.org/r.pdf", year=roc,
                                             direction=AnnualDonorList.Direction.RECEIVE)
        donor = Donor.objects.get(name="範例科技股份有限公司")
        annual = Donation.objects.create(organization=self.wv, donor=donor, amount=50000, year=roc, annual_list=lst)
        from orgs import annual_lists
        annual_lists.mark_duplicates({self.wv.id})
        annual.refresh_from_db()
        self.assertTrue(annual.duplicate)
        self.assertEqual(self.counted().filter(month_only=True).count(), 2)

    def test_not_in_crawl_all_and_has_monthly_slot(self):
        CrawlerSource.objects.exclude(key="worldvision").update(enabled=False)
        out = StringIO()
        with mock.patch("crawling.management.commands.crawl.run_source") as run:
            call_command("crawl", "all", stdout=out)
        run.assert_not_called()
        self.assertIn("另外排程", out.getvalue())
        root = Path(__file__).resolve().parents[3]
        for path in [root / n for n in ("deploy/crontab", "docker/crontab") if (root / n).exists()]:
            self.assertIn("crawl worldvision", path.read_text(encoding="utf-8"), str(path))

    def test_stop_on_error_keeps_nothing_from_that_month(self):
        class Broken(FakeClient):
            def get(self, url, **kw):
                if "page=2" in url:
                    req = httpx.Request("GET", url)
                    raise httpx.HTTPStatusError("503", request=req, response=httpx.Response(503, request=req))
                return super().get(url, **kw)

        run = run_source(self.source, client=Broken())
        self.assertEqual(run.status, CrawlRun.Status.FAILED)
        self.assertIn("第 2 頁對方回 503", run.error)
        self.assertFalse(Donation.objects.filter(month_only=True).exists())
        self.assertFalse(CrawlRecord.objects.filter(source=self.source).exists())
