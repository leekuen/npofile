"""LK-148：IndexNow 通知——只送有資料、最近更新的組織頁；不是正式網址就略過。"""

import json
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from orgs.models import Organization


class FakeResp:
    status = 202

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class IndexNowTests(TestCase):
    def setUp(self):
        Organization.objects.create(ubn="20000001", name="有資料")
        Organization.objects.create(ubn="20000002", name="沒資料")
        # has_data 平常由 recompute 算；這裡直接標
        Organization.objects.filter(ubn="20000001").update(has_data=True)

    @override_settings(SITE_URL="https://npofile.example", INDEXNOW_KEY="abc123")
    def test_sends_recent_orgs_with_data(self):
        with mock.patch("urllib.request.urlopen", return_value=FakeResp()) as op:
            call_command("indexnow_ping", stdout=StringIO())
        body = json.loads(op.call_args.args[0].data)
        self.assertEqual(body["host"], "npofile.example")
        self.assertEqual(body["key"], "abc123")
        self.assertEqual(body["keyLocation"], "https://npofile.example/indexnow-key.txt")
        self.assertEqual(body["urlList"], ["https://npofile.example/orgs/20000001"])

    @override_settings(SITE_URL="https://npofile.example", INDEXNOW_KEY="abc123")
    def test_all_adds_static_pages(self):
        with mock.patch("urllib.request.urlopen", return_value=FakeResp()) as op:
            call_command("indexnow_ping", "--all", stdout=StringIO())
        urls = json.loads(op.call_args.args[0].data)["urlList"]
        self.assertIn("https://npofile.example/about", urls)
        self.assertIn("https://npofile.example/orgs/20000001", urls)
        self.assertNotIn("https://npofile.example/orgs/20000002", urls)

    @override_settings(SITE_URL="https://npofile.example", INDEXNOW_KEY="abc123")
    def test_path_sends_only_given_paths(self):
        """LK-251：新頁面上線後只送指定的網址；--all 也帶上捐款指南"""
        with mock.patch("urllib.request.urlopen", return_value=FakeResp()) as op:
            call_command("indexnow_ping", "--path", "/guides", "--path", "guides/fundraising-permit", stdout=StringIO())
        urls = json.loads(op.call_args.args[0].data)["urlList"]
        self.assertEqual(urls, ["https://npofile.example/guides", "https://npofile.example/guides/fundraising-permit"])
        with mock.patch("urllib.request.urlopen", return_value=FakeResp()) as op:
            call_command("indexnow_ping", "--all", stdout=StringIO())
        self.assertIn("https://npofile.example/guides/donation-tax-deduction", json.loads(op.call_args.args[0].data)["urlList"])

    @override_settings(SITE_URL="http://localhost:3000")
    def test_skips_non_production(self):
        out = StringIO()
        with mock.patch("urllib.request.urlopen") as op:
            call_command("indexnow_ping", stdout=out)
        op.assert_not_called()
        self.assertIn("略過", out.getvalue())
