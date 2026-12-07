"""LK-248：只在發票捐贈碼清單上的組織補進組織表。"""

import importlib

from django.apps import apps
from django.test import TestCase

from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRun
from npofile_crawler.items import Item
from orgs import donation_code_orgs, name_search
from orgs.donation_code_orgs import SKIP_ATTACHED, SKIP_GOV, SKIP_UNION, skip_reason
from orgs.models import DonationCode, Organization

migration = importlib.import_module("orgs.migrations.0063_lk248_donation_code_orgs")

SOURCE = donation_code_orgs.EINVOICE_NAME

# (統編, 捐贈碼, 名稱, 縣市, 要不要補建)
ROWS = [
    ("30000002", "8001", "社團法人台灣障礙者權益促進會", "臺北市", True),
    ("30000007", "8002", "極樂寺", "台南市", True),
    ("30000013", "8003", "國立臺北大學社會學系系友會", "臺北市", True),
    ("30000018", "8004", "福智學校財團法人福智佛教學院", "雲林縣", True),
    ("30000024", "8005", "財團法人天主教會台中教區附設立達啓能訓練中心", "臺中市", False),
    ("30000029", "8006", "臺北市醫師職業工會", "臺北市", False),
    ("30000034", "8007", "高雄市立凱旋醫院", "高雄市", False),
    ("30000039", "8008", "臺南市政府社會局", "臺南市", False),
    ("10000006", "8009", "統編檢查碼不對的協會", "臺北市", False),
]


def code_item(ubn, code, name, county):
    return Item(
        kind="einvoice", ubn=ubn, external_id=code, source_url="https://data.gov.tw/dataset/31868",
        data={"name": name, "code": code, "short_name": "", "county": county},
    )


class SkipReasonTests(TestCase):
    def test_rules(self):
        cases = {
            "財團法人天主教會台中教區附設立達啓能訓練中心": SKIP_ATTACHED,
            "財團法人臺灣省花蓮縣基督教宣教士差會附屬花蓮畢士大教養院": SKIP_ATTACHED,
            "全國教師工會總聯合會": SKIP_UNION,
            "高雄市立凱旋醫院": SKIP_GOV,
            "國立台灣海洋大學": SKIP_GOV,
            "桃園市立迴龍國民中小學": SKIP_GOV,
            "衛生福利部中央健康保險署": SKIP_GOV,
            "臺南市政府社會局": SKIP_GOV,
            # 補建的
            "國立臺北大學社會工作學系系友會": None,
            "財團法人台灣省新竹市宏宗聖堂道學院": None,
            "社團法人台灣蝙蝠學會": None,
            "西蓮淨苑": None,
            "嘉義市西區福民社區發展協會": None,
            "柳春春劇社劇團": None,
            "嘉義縣私立大林教養院": None,
        }
        for name, want in cases.items():
            self.assertEqual(skip_reason(name), want, name)


class CrawlCreatesOrgsTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="einvoice_codes")
        self.existing = Organization.objects.create(ubn="92000392", name="社團法人台北市喜願協會", city="臺北市")
        self.items = [code_item(u, c, n, county) for u, c, n, county, _ in ROWS]
        self.items.append(code_item("92000392", "2718", "清單上的另一種寫法", "新北市"))

    def test_crawl_creates_only_agreed_kinds(self):
        run = run_source(self.source, items=self.items)
        self.assertEqual(run.status, CrawlRun.Status.SUCCESS)
        want = {u for u, *_, ok in ROWS if ok}
        self.assertEqual(set(Organization.objects.exclude(ubn="92000392").values_list("ubn", flat=True)), want)
        self.assertIn("補建組織 4 個", run.note)
        temple = Organization.objects.get(ubn="30000007")
        self.assertEqual((temple.name, temple.city, temple.status), ("極樂寺", "臺南市", "active"))
        self.assertEqual(temple.source_links, [{"name": SOURCE, "url": donation_code_orgs.EINVOICE_URL}])
        # 既有組織不動
        self.existing.refresh_from_db()
        self.assertEqual((self.existing.name, self.existing.city), ("社團法人台北市喜願協會", "臺北市"))
        # 搜尋找得到、組織頁顯示捐贈碼
        qs = Organization.objects.all()
        for q in ["台灣障礙者權益促進會", "臺灣障礙者權益促進會", "30000002"]:
            self.assertIn("30000002", name_search.search(qs, q).values_list("ubn", flat=True), q)
        data = self.client.get("/api/orgs/30000002").json()
        self.assertEqual([c["code"] for c in data["donation_codes"]], ["8001"])

    def test_rerun_does_not_duplicate(self):
        run_source(self.source, items=self.items)
        count = Organization.objects.count()
        run = run_source(self.source, items=self.items)
        self.assertEqual(Organization.objects.count(), count)
        self.assertIn("補建組織 0 個", run.note)

    def test_failed_run_creates_nothing(self):
        def broken():
            yield self.items[0]
            raise RuntimeError("讀到一半斷線")

        run = run_source(self.source, items=broken())
        self.assertEqual(run.status, CrawlRun.Status.FAILED)
        self.assertEqual(DonationCode.objects.count(), 1)
        self.assertFalse(Organization.objects.filter(ubn="30000002").exists())

    def test_later_fia_record_updates_created_org(self):
        """之後財政部名冊出現同統編：照常由名冊更新名稱等基本欄位。"""
        run_source(self.source, items=self.items)
        fia = CrawlerSource.objects.get(key="fia")
        item = Item(kind="org", ubn="30000002", external_id="30000002", source_url="https://example.test/fia",
                    data={"name": "社團法人台灣障礙者權益促進會（名冊）", "city": "臺北市"})
        run_source(fia, items=[item])
        org = Organization.objects.get(ubn="30000002")
        self.assertEqual(org.name, "社團法人台灣障礙者權益促進會（名冊）")


class MigrationTests(TestCase):
    def test_backfill_same_rule_and_rerun_harmless(self):
        for ubn, code, name, county, _ in ROWS:
            DonationCode.objects.create(source_name=SOURCE, code=code, ubn=ubn, registered_name=name, county=county)
        migration.forward(apps, None)
        migration.forward(apps, None)
        self.assertEqual(
            sorted(Organization.objects.values_list("ubn", flat=True)), sorted(u for u, *_, ok in ROWS if ok)
        )

    def test_no_codes_does_nothing(self):
        migration.forward(apps, None)
        self.assertFalse(Organization.objects.exists())

    def test_stats(self):
        for ubn, code, name, county, _ in ROWS:
            DonationCode.objects.create(source_name=SOURCE, code=code, ubn=ubn, registered_name=name, county=county)
        stats, created = donation_code_orgs.add()
        self.assertEqual(
            (stats["created"], stats[SKIP_ATTACHED], stats[SKIP_UNION], stats[SKIP_GOV], stats["統編檢查碼不對"]),
            (4, 1, 1, 2, 1),
        )
        self.assertEqual(len(created), 4)
