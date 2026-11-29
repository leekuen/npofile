"""LK-60：夜間 crawl all 的誤判失敗（只抓沒收過的來源）與組織官網的分鐘上限。"""

import importlib
from dataclasses import replace
from io import StringIO
from unittest.mock import patch

from django.apps import apps as global_apps
from django.core.management import CommandError, call_command
from django.test import TestCase
from npofile_crawler.sources import SOURCES

from crawling.ingest import ensure_sources
from crawling.models import CrawlerSource, CrawlRun


def fake_fetch(count):
    def fetch(client, limit=None, listed=None, **kw):
        if listed is not None:
            listed[0] += count
        return iter(())
    return fetch


class HaveSourcesNothingNewTests(TestCase):
    """swft／twnpos 已收過的報告不再抓：沒有新公開的那晚一份都不會產出，改看名單有沒有讀到。"""

    def crawl(self, key, listed):
        ensure_sources()
        with patch.dict(SOURCES, {key: replace(SOURCES[key], fetch=fake_fetch(listed))}):
            call_command("crawl", key, stdout=StringIO(), stderr=(err := StringIO()))
        return err.getvalue()

    def test_list_read_but_nothing_new_is_success(self):
        for key in ("swft", "twnpos"):
            with self.subTest(key=key):
                self.assertEqual(self.crawl(key, listed=3), "")
                self.assertEqual(CrawlRun.objects.filter(source__key=key).get().status, CrawlRun.Status.SUCCESS)

    def test_empty_list_still_fails(self):
        for key in ("swft", "twnpos"):
            with self.subTest(key=key), self.assertRaises(CommandError):
                self.crawl(key, listed=0)

    def test_options_ask_for_listed(self):
        self.assertIn("listed", SOURCES["swft"].options)
        self.assertIn("listed", SOURCES["twnpos"].options)


class OrgsiteMinutesTests(TestCase):
    def test_new_source_defaults_to_120(self):
        ensure_sources()
        self.assertEqual(CrawlerSource.objects.get(key="orgsite").max_minutes, 120)

    def test_migration_sets_unset_only(self):
        migration = importlib.import_module("crawling.migrations.0012_orgsite_minutes")
        ensure_sources()
        CrawlerSource.objects.filter(key="orgsite").update(max_minutes=0)
        migration.orgsite_minutes(global_apps, None)
        self.assertEqual(CrawlerSource.objects.get(key="orgsite").max_minutes, 120)
        CrawlerSource.objects.filter(key="orgsite").update(max_minutes=45)  # 管理員在後台改過的不動
        migration.orgsite_minutes(global_apps, None)
        self.assertEqual(CrawlerSource.objects.get(key="orgsite").max_minutes, 45)
