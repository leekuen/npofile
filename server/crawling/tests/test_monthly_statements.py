import importlib
from datetime import date
from types import SimpleNamespace
from unittest import mock

from django.apps import apps
from django.test import TestCase
from npofile_crawler import monthly_statements as ms
from npofile_crawler import orgsite

from crawling.ingest import ensure_sources, run_source
from crawling.models import CrawlerSource, CrawlRun
from orgs.models import Donation, Organization

UBN = "40934105"
FILE = "https://hvtainan.org.tw/a.pdf"
HOME = 'window.HN_DON = {"donate":{"2025":{"1":"%s"}}};\n' % FILE
# 姓名都是虛構的
LINES = [
    ["每月捐款明細114年1月份"],
    ["114/1/2", "000001", "王範例", "2,000"],
    ["114/1/2", "000002", "範例科技股份有限公司", "3,000"],
    ["114/1/3", "000003", "查不到有限公司", "900"],
]


class FakeClient:
    def __init__(self):
        self.urls = []

    def get(self, url, **kw):
        self.urls.append(url)
        if url.endswith("robots.txt"):
            return SimpleNamespace(text="User-agent: *\nAllow: /", status_code=200, content=b"", headers={}, url=url)
        return SimpleNamespace(text=HOME, content=b"pdf", status_code=200, headers={}, url=url)


def registry(keys):
    return {k: {"33333333"} for k in keys if "範例科技" in k}


class MonthlyStatementSourceTests(TestCase):
    def setUp(self):
        ensure_sources()
        self.source = CrawlerSource.objects.get(key="monthly_statements")
        self.org = Organization.objects.create(ubn=UBN, name="財團法人範例基金會附設範例家園")

    def test_end_to_end_keeps_only_matched_legal_donors(self):
        with mock.patch.object(ms, "_pdf_text", return_value=iter(LINES)), \
             mock.patch.object(ms.worldvision, "registry_from_fia", return_value=registry), \
             mock.patch.object(orgsite._RobotsByHost, "file_allowed", return_value=True):
            run = run_source(self.source, client=FakeClient())
        self.assertEqual(run.status, CrawlRun.Status.SUCCESS, run.error)
        self.assertEqual(
            list(Donation.objects.values_list("donor_name", "amount", "donated_on", "month_only", "source_url")),
            [("範例科技股份有限公司", 3000, date(2025, 1, 31), True, FILE)],
        )

    def test_read_files_not_downloaded_again(self):
        client = FakeClient()
        with mock.patch.object(orgsite._RobotsByHost, "file_allowed", return_value=True):
            items = list(ms.fetch(client, have={f"{UBN}:{orgsite.url_id(FILE)}"}))
        self.assertEqual(items, [])
        self.assertNotIn(FILE, client.urls)


class Lk353MigrationTests(TestCase):
    forwards = staticmethod(importlib.import_module("orgs.migrations.0071_lk353_hongneng_links").forwards)

    def test_replaces_old_site_once_and_locks_it(self):
        org = Organization.objects.create(ubn=UBN, name="範例家園", website="http://www.hvtainan.org.tw/index.php?Page=Files")
        self.forwards(apps, None)
        self.forwards(apps, None)
        org.refresh_from_db()
        self.assertEqual((org.website, org.donate_url, org.locked_fields),
                         ("https://hvtainan.org.tw/", "https://hvtainan.oen.tw/", ["website"]))

    def test_other_values_kept_and_missing_org_ok(self):
        self.forwards(apps, None)
        org = Organization.objects.create(ubn=UBN, name="範例家園", website="https://new.example.org/",
                                          donate_url="https://give.example.org/")
        self.forwards(apps, None)
        org.refresh_from_db()
        self.assertEqual((org.website, org.donate_url, org.locked_fields),
                         ("https://new.example.org/", "https://give.example.org/", []))
