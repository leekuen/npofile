"""營業(稅籍)登記補進的財團法人（LK-62）：建成組織、標出處，之後重新比對把企業捐贈接上。"""

from django.test import TestCase
from npofile_crawler import fia_business
from npofile_crawler.items import Item

from crawling import ingest
from crawling.ingest import rematch_pending_gifts, run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs.models import Donation, Organization

from .test_corporate_gifts import mops


class FiaBusinessIngestTests(TestCase):
    def setUp(self):
        self.src = CrawlerSource.objects.get(key="fia_business")
        self.mops = CrawlerSource.objects.get(key="mops_donations")
        ingest._org_matchers.clear()

    def org_item(self, ubn="17147788", name="財團法人國巨基金會"):
        return Item("org", ubn, {"name": name, "city": "新北市", "status": "active"}, source_url=fia_business.SOURCE_PAGE)

    def test_creates_org_with_source_link(self):
        run = run_source(self.src, items=[self.org_item()])
        self.assertEqual(run.applied, 1)
        org = Organization.objects.get(ubn="17147788")
        self.assertEqual((org.name, org.city), ("財團法人國巨基金會", "新北市"))
        self.assertEqual(org.source_links[0]["name"], fia_business.SOURCE_NAME)

    def test_pending_gift_is_linked_after_org_arrives(self):
        run_source(self.mops, items=[mops("", recipient="國巨基金會", ext="m1")])
        self.assertEqual(rematch_pending_gifts(), (0, 0))
        run_source(self.src, items=[self.org_item()])
        self.assertEqual(rematch_pending_gifts(), (1, 1))
        self.assertEqual(Donation.objects.get().organization.ubn, "17147788")
        self.assertEqual(CrawlRecord.objects.get(external_id="m1").status, CrawlRecord.Status.AUTO)
