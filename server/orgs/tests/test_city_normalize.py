"""LK-137：既有組織的舊縣市名（改制前的縣、桃園舊縣轄市、台）一次改成現行縣市。"""

import importlib
from unittest import mock

from django.apps import apps
from django.test import TestCase
from rest_framework.test import APIClient

from orgs.models import Organization

migration = importlib.import_module("orgs.migrations.0039_lk137_normalize_city")


def org(ubn, city, **kw):
    return Organization.objects.create(ubn=ubn, name=f"組織{ubn}", city=city, **kw)


class NormalizeCityMigrationTest(TestCase):
    def setUp(self):
        org("10000001", "中壢市")
        org("10000002", "桃園縣")
        org("10000003", "楊梅市")
        org("10000004", "桃園市")
        org("10000005", "台北市")
        org("10000006", "臺北縣")
        org("10000007", "")
        org("10000008", "高雄縣", locked_fields=["city", "name"])

    def city(self, ubn):
        return Organization.objects.get(ubn=ubn).city

    def test_old_names_become_current(self):
        migration.normalize_cities(apps, None)
        self.assertEqual([self.city(f"1000000{i}") for i in range(1, 8)],
                         ["桃園市", "桃園市", "桃園市", "桃園市", "臺北市", "新北市", ""])

    def test_locked_city_follows_setting(self):
        migration.normalize_cities(apps, None)
        self.assertEqual(self.city("10000008"), "高雄市" if migration.INCLUDE_LOCKED else "高雄縣")
        # 鎖定欄位本身不動
        self.assertEqual(Organization.objects.get(ubn="10000008").locked_fields, ["city", "name"])

    def test_locked_city_kept_when_switched_off(self):
        with mock.patch.object(migration, "INCLUDE_LOCKED", False):
            migration.normalize_cities(apps, None)
        self.assertEqual(self.city("10000008"), "高雄縣")
        self.assertEqual(self.city("10000001"), "桃園市")

    def test_filters_no_longer_list_old_names(self):
        migration.normalize_cities(apps, None)
        cities = APIClient().get("/api/filters").json()["cities"]
        for old in ("中壢市", "桃園縣", "楊梅市", "台北市", "臺北縣"):
            self.assertNotIn(old, cities)
        r = APIClient().get("/api/orgs", {"city": "桃園市"}).json()
        self.assertEqual(r["count"], 4)

    def test_frozen_mapping_matches_crawler(self):
        from npofile_crawler.city import normalize_city

        for old, new in migration.ALIASES.items():
            self.assertEqual(normalize_city(old), new, old)
