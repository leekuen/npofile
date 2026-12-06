"""LK-224：申請收錄核准建立的新組織——排入單一組織抓取、只對這個組織重新對待審核紀錄、財政部同步同統編時以政府為準。"""

from io import StringIO
from types import SimpleNamespace
from unittest import mock

from django.core.management import call_command
from django.db import transaction
from django.test import TestCase
from npofile_crawler import fia_business
from npofile_crawler.items import Item

from community.models import OrgApplication
from community.signals import org_application_approved
from crawling import ingest
from crawling.ingest import ensure_sources, rematch_pending, run_source
from crawling.models import CrawlerSource, CrawlRecord, CrawlRequest
from orgs.models import Organization, OrgAlias, Penalty

from .test_rematch_pending import penalty

RUNNER = "crawling.management.commands.run_crawl_requests.call_command"
APPLIED = {"name": OrgApplication.SOURCE_NAME, "url": "", "checked_on": "2026-12-06"}
ORGSITE = {"orgsite", "orgsite_mission", "orgsite_impact", "orgsite_logo"}


def approve(org, created=True):
    """LK-222 核准時送出的訊號（申請本身這裡用不到，只拿 decided_by）。"""
    org_application_approved.send(sender=OrgApplication, application=SimpleNamespace(decided_by=None),
                                  organization=org, created=created)


def applied_org(ubn="12345675", name="財團法人申請測試基金會", website=""):
    return Organization.objects.create(ubn=ubn, name=name, website=website, city="臺北市",
                                       registered_address="臺北市中正區測試路1號", source_links=[dict(APPLIED)])


def gov_org_item(ubn, name, city="新北市"):
    return Item("org", ubn, {"name": name, "city": city, "registered_address": "新北市板橋區政府路1號",
                             "status": "active"}, source_url=fia_business.SOURCE_PAGE)


class QueueOnApprovalTests(TestCase):
    def setUp(self):
        ensure_sources()

    def test_new_org_with_website_queues_four_orgsite_sources(self):
        org = applied_org(website="https://example.org.tw/")
        approve(org)
        req = CrawlRequest.objects.get()
        self.assertEqual((req.ubn, req.status), (org.ubn, CrawlRequest.Status.QUEUED))
        self.assertEqual(set(req.sources.values_list("key", flat=True)), ORGSITE)

    def test_without_website_only_rematch(self):
        approve(applied_org())
        self.assertFalse(CrawlRequest.objects.get().sources.exists())

    def test_disabled_orgsite_source_left_out(self):
        CrawlerSource.objects.filter(key="orgsite_logo").update(enabled=False)
        approve(applied_org(website="https://example.org.tw/"))
        self.assertEqual(set(CrawlRequest.objects.get().sources.values_list("key", flat=True)), ORGSITE - {"orgsite_logo"})

    def test_linked_to_existing_org_queues_nothing(self):
        approve(applied_org(), created=False)
        self.assertFalse(CrawlRequest.objects.exists())

    def test_receiver_error_does_not_break_approval_transaction(self):
        org = applied_org()
        with mock.patch("crawling.signals.queue_single_org", side_effect=RuntimeError("boom")), \
                self.assertLogs("crawling.signals", "ERROR"):
            with transaction.atomic():
                approve(org)
                org.name = "核准後還能寫入"
                org.save()  # 外層交易沒被弄壞
        self.assertEqual(Organization.objects.get(pk=org.pk).name, "核准後還能寫入")

    def test_receiver_db_error_rolls_back_only_itself(self):
        org = applied_org()

        def broken(o, requested_by=None):
            CrawlRequest.objects.create(ubn=o.ubn)
            raise RuntimeError("寫到一半壞掉")

        with mock.patch("crawling.signals.queue_single_org", side_effect=broken), self.assertLogs("crawling.signals", "ERROR"):
            with transaction.atomic():
                approve(org)
        self.assertFalse(CrawlRequest.objects.exists())


class SingleOrgRequestRunTests(TestCase):
    def setUp(self):
        ensure_sources()

    def test_single_org_runs_only_this_ubn_and_skips_site_wide_steps(self):
        approve(applied_org(website="https://example.org.tw/"))
        with mock.patch(RUNNER) as cc:
            call_command("run_crawl_requests", stdout=StringIO())
        names = [c.args[0] for c in cc.call_args_list]
        self.assertEqual(names, ["crawl", "rematch_pending"])  # 不跑全站的 prune_old_records、recompute_scores
        crawl_args = cc.call_args_list[0].args[1:]
        self.assertEqual(set(crawl_args[:-2]), ORGSITE)
        self.assertEqual(crawl_args[-2:], ("--ubn", "12345675"))
        self.assertEqual(cc.call_args_list[1].args[1:], ("--ubn", "12345675"))
        self.assertEqual(CrawlRequest.objects.get().status, CrawlRequest.Status.DONE)

    def test_without_website_runs_rematch_only(self):
        approve(applied_org())
        with mock.patch(RUNNER) as cc:
            call_command("run_crawl_requests", stdout=StringIO())
        self.assertEqual([c.args[0] for c in cc.call_args_list], ["rematch_pending"])

    def test_admin_full_crawl_not_blocked_by_single_org_request(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        approve(applied_org())
        admin = get_user_model().objects.create_superuser("admin", "a@example.com", "pw")
        self.client.force_login(admin)
        fia = CrawlerSource.objects.get(key="fia")
        self.client.post(reverse("admin:crawling_crawlersource_changelist"),
                         {"action": "queue_full_crawl", "_selected_action": [fia.pk]})
        self.assertEqual(CrawlRequest.objects.filter(ubn="").count(), 1)


class ScopedRematchTests(TestCase):
    def setUp(self):
        ensure_sources()
        self.mol = CrawlerSource.objects.get(key="mol_labor")
        ingest._org_matchers.clear()

    def test_only_records_matching_this_org_are_linked(self):
        run_source(self.mol, items=[penalty("財團法人申請測試基金會", "p1"), penalty("財團法人別的基金會", "p2")])
        Organization.objects.create(ubn="22099131", name="財團法人別的基金會")  # 也對得到，但不是這次的組織
        org = applied_org()
        result = rematch_pending(only_ubn=org.ubn)
        self.assertEqual(result["penalty"], (1, 1))
        self.assertEqual(Penalty.objects.get().organization, org)
        self.assertEqual(CrawlRecord.objects.get(external_id="p2").ubn, "")  # 擱著，留給全站批次
        self.assertEqual(rematch_pending()["penalty"], (1, 1))  # 全站批次照舊

    def test_alias_matches_but_not_when_other_org_has_that_name(self):
        org = applied_org()
        OrgAlias.objects.create(organization=org, name="財團法人申請測試舊名基金會")
        OrgAlias.objects.create(organization=org, name="財團法人撞名基金會")
        Organization.objects.create(ubn="22099131", name="財團法人撞名基金會")
        run_source(self.mol, items=[penalty("財團法人申請測試舊名基金會", "p1"), penalty("財團法人撞名基金會", "p2")])
        self.assertEqual(rematch_pending(only_ubn=org.ubn)["penalty"], (1, 1))
        self.assertEqual(CrawlRecord.objects.get(external_id="p1").ubn, org.ubn)
        self.assertEqual(CrawlRecord.objects.get(external_id="p2").ubn, "")  # 別名跟別人的名稱一樣：不唯一、不認

    def test_command_with_ubn(self):
        run_source(self.mol, items=[penalty("財團法人申請測試基金會", "p1")])
        org = applied_org()
        out = StringIO()
        call_command("rematch_pending", "--ubn", org.ubn, stdout=out)
        self.assertIn("裁罰：對到 1 筆，上架 1 筆", out.getvalue())


class GovernmentListMergeTests(TestCase):
    def setUp(self):
        self.fia_business = CrawlerSource.objects.get(key="fia_business")

    def test_gov_sync_takes_over_applied_org(self):
        org = applied_org(name="申請測試基金會")
        run_source(self.fia_business, items=[gov_org_item(org.ubn, "財團法人申請測試基金會")])
        self.assertEqual(Organization.objects.filter(ubn=org.ubn).count(), 1)
        org.refresh_from_db()
        self.assertEqual((org.name, org.city, org.registered_address),
                         ("財團法人申請測試基金會", "新北市", "新北市板橋區政府路1號"))
        self.assertEqual([l["name"] for l in org.source_links],
                         [ingest.record_source_name(self.fia_business), OrgApplication.SOURCE_NAME])  # 政府排前面
        self.assertEqual(org.source_links[1], APPLIED)  # 申請那一筆原樣保留
        self.assertEqual(list(org.aliases.values_list("name", "source")),
                         [("申請測試基金會", OrgAlias.Source.FORMER_NAME)])

    def test_resync_does_not_duplicate(self):
        org = applied_org(name="申請測試基金會")
        for _ in range(2):
            run_source(self.fia_business, items=[gov_org_item(org.ubn, "財團法人申請測試基金會")])
        org.refresh_from_db()
        self.assertEqual(len(org.source_links), 2)
        self.assertEqual(org.aliases.count(), 1)

    def test_same_name_adds_no_alias(self):
        org = applied_org()
        run_source(self.fia_business, items=[gov_org_item(org.ubn, org.name)])
        self.assertFalse(org.aliases.exists())

    def test_ordinary_org_rename_unchanged(self):
        """W1：不是申請建立的組織，被名冊改名照舊不加別名、來源順序不變。"""
        org = Organization.objects.create(ubn="12345675", name="舊名", source_links=[{"name": "衛生福利部", "url": "https://x"}])
        run_source(self.fia_business, items=[gov_org_item(org.ubn, "財團法人新名基金會")])
        org.refresh_from_db()
        self.assertEqual(org.name, "財團法人新名基金會")
        self.assertFalse(org.aliases.exists())
        self.assertEqual([l["name"] for l in org.source_links],
                         ["衛生福利部", ingest.record_source_name(self.fia_business)])


class EndToEndTests(TestCase):
    """申請核准 → 排程跑單一組織請求 → 待審核裁罰自動對上 → 之後財政部名冊收進同統編。"""

    def setUp(self):
        ensure_sources()
        ingest._org_matchers.clear()

    def test_flow(self):
        run_source(CrawlerSource.objects.get(key="mol_labor"), items=[penalty("財團法人申請測試基金會", "p1")])
        org = applied_org()
        approve(org)
        call_command("run_crawl_requests", stdout=StringIO())
        req = CrawlRequest.objects.get()
        self.assertEqual(req.status, CrawlRequest.Status.DONE, req.output)
        self.assertEqual(Penalty.objects.get().organization, org)

        run_source(CrawlerSource.objects.get(key="fia_business"), items=[gov_org_item(org.ubn, "財團法人申請測試新名基金會")])
        self.assertEqual(Organization.objects.filter(ubn=org.ubn).count(), 1)
        org.refresh_from_db()
        self.assertEqual(org.name, "財團法人申請測試新名基金會")
        self.assertEqual(len(org.source_links), 2)
        self.assertTrue(org.aliases.filter(name="財團法人申請測試基金會").exists())
        self.assertEqual(Penalty.objects.get().organization, org)  # 已對上的裁罰跟著同一個組織
