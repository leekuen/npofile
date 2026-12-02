"""LK-169：一格多網址只留第一個、第三方名錄頁清空；官網換了，「官網無法自動讀取」標記跟著清掉。"""

import importlib

from django.apps import apps
from django.test import TestCase
from django.utils import timezone

from crawling.ingest import website_needed
from crawling.models import OrgSiteCheck
from orgs.models import Organization

migration = importlib.import_module("orgs.migrations.0046_lk169_website_cleanup")

LANAN = "http://www.lanan.org.tw/donator、https://www.facebook.com/lanan.org、LINE捐款(未來預計新增，目前尚未)"
TWINCN = "https://org.twincn.com/item.aspx?no=18253168"


def make(ubn, website, **kw):
    org = Organization.objects.create(ubn=ubn, name=f"組織{ubn}", website=website, **kw)
    OrgSiteCheck.objects.create(ubn=ubn, website=website[:500], checked_at=timezone.now(),
                                unreadable="unreachable", unreadable_at=timezone.now())
    return org


def state(org):
    org.refresh_from_db()
    check = OrgSiteCheck.objects.get(ubn=org.ubn)
    return org.website, check.unreadable, check.unreadable_at is not None


class MigrationTests(TestCase):
    def test_rewrites_only_multi_url_and_directory_rows(self):
        multi = make("12072154", LANAN)
        directory = make("18253168", TWINCN)
        normal = make("52628812", "https://www.ccf.org.tw/?a=1")
        locked = make("91262066", TWINCN, locked_fields=["website"])
        # 清洗規則會清掉、但不屬於本票兩種情況的舊值，不順手改
        other = make("04151704", "https://null")

        no_scheme = make("00000100", "org.twincn.com/item.aspx?no=1")

        migration.clean_websites(apps, None)

        self.assertEqual(state(multi), ("http://www.lanan.org.tw/donator", "", False))
        self.assertEqual(state(directory), ("", "", False))
        self.assertEqual(state(normal), ("https://www.ccf.org.tw/?a=1", "unreachable", True))
        self.assertEqual(state(locked), (TWINCN, "unreachable", True))
        self.assertEqual(state(other), ("https://null", "unreachable", True))
        self.assertEqual(state(no_scheme), ("", "", False))
        self.assertIn("18253168", website_needed())


class WebsiteChangedTests(TestCase):
    def test_changing_or_clearing_website_drops_the_unreadable_mark(self):
        for i, new in enumerate(("https://new.example.org/", "")):
            org = make(f"0000000{i}", "https://old.example.org/")
            org.website = new
            org.save(update_fields=["website"])
            self.assertEqual(state(org), (new, "", False))

    def test_saving_without_changing_website_keeps_the_mark(self):
        org = make("00000009", "https://old.example.org/")
        org.phone = "02-12345678"
        org.save()
        self.assertEqual(state(org), ("https://old.example.org/", "unreachable", True))
