"""LK-63：組織後來才建、或比對規則改了，審核清單裡對不上組織的裁罰也要重新比對；新組織來源跑完自動跑。"""

from datetime import date
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from npofile_crawler import fia_business
from npofile_crawler.items import Item

from crawling import ingest
from crawling.ingest import rematch_pending, run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs.models import Organization, Penalty

from .test_corporate_gifts import mops


def penalty(name, ext="p1"):
    return Item("penalty", "", {
        "category": "labor", "org_name": name, "county": "臺北市", "law_group": "勞動基準法",
        "authority": "臺北市政府勞動局", "decided_on": date(2026, 6, 1), "announced_on": date(2026, 6, 10),
        "document_no": f"北市勞字第{ext}號", "content": "勞動基準法第24條", "fine_text": "罰鍰新臺幣 20,000 元", "reason": "",
    }, source_url="https://announcement.mol.gov.tw/", external_id=ext)


class RematchPendingTests(TestCase):
    def setUp(self):
        self.mol = CrawlerSource.objects.get(key="mol_labor")
        self.mops = CrawlerSource.objects.get(key="mops_donations")
        ingest._org_matchers.clear()

    def status(self, ext):
        return CrawlRecord.objects.get(external_id=ext).status

    def test_penalty_linked_after_org_arrives(self):
        run_source(self.mol, items=[penalty("財團法人中國驗船中心")])
        self.assertEqual(self.status("p1"), CrawlRecord.Status.PENDING)
        self.assertEqual(rematch_pending()["penalty"], (0, 0))
        Organization.objects.create(ubn="12182526", name="財團法人中國驗船中心")
        self.assertEqual(rematch_pending(dry_run=True)["penalty"], (1, 0))
        self.assertEqual(Penalty.objects.count(), 0)
        self.assertEqual(rematch_pending()["penalty"], (1, 1))
        self.assertEqual(Penalty.objects.get().organization.ubn, "12182526")
        rec = CrawlRecord.objects.get(external_id="p1")
        self.assertEqual((rec.status, rec.ubn), (CrawlRecord.Status.AUTO, "12182526"))
        self.assertEqual(rematch_pending()["penalty"], (0, 0))

    def test_hospital_branch_goes_to_parent_but_strict_prefix_kept(self):
        Organization.objects.create(ubn="04122949", name="長庚醫療財團法人")
        Organization.objects.create(ubn="05557110", name="財團法人瑪利亞社會福利基金會")
        run_source(self.mol, items=[penalty("長庚醫療財團法人林口長庚紀念醫院", "p1"),
                                    penalty("瑪利亞社會福利基金會", "p2")])  # 裁罰照舊要完全相同：沒寫財團法人不對
        self.assertEqual(rematch_pending()["penalty"], (1, 1))
        self.assertEqual(Penalty.objects.get().organization.ubn, "04122949")
        self.assertEqual(self.status("p2"), CrawlRecord.Status.PENDING)

    def test_operator_in_parentheses(self):
        run_source(self.mol, items=[penalty("臺北市中正托嬰中心(委託社團法人台北市幼兒園協會辦理)")])
        Organization.objects.create(ubn="61378950", name="社團法人台北市幼兒園協會")
        self.assertEqual(rematch_pending()["penalty"], (1, 1))

    def test_admin_assigned_record_is_left_alone(self):
        run_source(self.mol, items=[penalty("財團法人中國驗船中心")])
        other = Organization.objects.create(ubn="99999999", name="財團法人別的基金會")
        CrawlRecord.objects.filter(external_id="p1").update(organization=other)
        Organization.objects.create(ubn="12182526", name="財團法人中國驗船中心")
        self.assertEqual(rematch_pending()["penalty"], (0, 0))

    def test_command_reports_both_kinds_and_old_name_still_works(self):
        run_source(self.mol, items=[penalty("財團法人中國驗船中心")])
        run_source(self.mops, items=[mops("", recipient="國巨基金會", ext="m1")])
        Organization.objects.create(ubn="12182526", name="財團法人中國驗船中心")
        Organization.objects.create(ubn="17147788", name="財團法人國巨基金會")
        out = StringIO()
        call_command("rematch_gifts", "--dry-run", stdout=out)
        self.assertIn("企業捐贈：會對到 1 筆，上架 0 筆", out.getvalue())
        self.assertIn("裁罰：會對到 1 筆，上架 0 筆", out.getvalue())
        out = StringIO()
        call_command("rematch_pending", stdout=out)
        self.assertIn("裁罰：對到 1 筆，上架 1 筆", out.getvalue())
        self.assertEqual(self.status("m1"), CrawlRecord.Status.AUTO)

    def test_crawl_org_source_rematches_penalties(self):
        run_source(self.mol, items=[penalty("財團法人中國驗船中心")])
        item = Item("org", "12182526", {"name": "財團法人中國驗船中心", "city": "臺北市", "status": "active"},
                    source_url=fia_business.SOURCE_PAGE)
        from unittest import mock

        def fake_run(source, **kw):
            return run_source(source, items=[item])

        out = StringIO()
        with mock.patch("crawling.management.commands.crawl.run_source", side_effect=fake_run):
            call_command("crawl", "fia_business", stdout=out)
        self.assertIn("裁罰重新對組織：對到 1 筆、上架 1 筆", out.getvalue())
        self.assertEqual(self.status("p1"), CrawlRecord.Status.AUTO)
