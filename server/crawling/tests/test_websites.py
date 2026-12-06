"""從公開名冊補官網（LK-121）：只補沒官網（或只有臉書）的，管理員改過的不動，不進 crawl all。"""

from django.test import TestCase
from npofile_crawler.items import Item

from crawling.ingest import run_source, website_needed
from crawling.models import CrawlerSource
from orgs.models import Organization


def item(ubn, site="https://new.example.org/"):
    return Item("website", ubn, {"website": site, "list_name": "Wikidata", "list_url": "https://www.wikidata.org/",
                                 "how": "Wikidata", "evidence": "首頁寫著「甲」"}, external_id=ubn)


class WebsiteIngestTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="org_websites")
        mk = Organization.objects.create
        self.empty = mk(ubn="11111111", name="甲")
        self.fb = mk(ubn="22222222", name="乙", website="https://www.facebook.com/b")
        self.has = mk(ubn="33333333", name="丙", website="https://old.example.org/")
        self.locked = mk(ubn="44444444", name="丁", locked_fields=["website"])
        self.gone = mk(ubn="55555555", name="戊", status=Organization.Status.REVOKED)

    def test_fills_empty_and_social_only(self):
        run = run_source(self.source, items=[item(o.ubn) for o in (self.empty, self.fb, self.has, self.locked)])
        self.assertEqual(run.status, "success")
        got = dict(Organization.objects.values_list("ubn", "website"))
        self.assertEqual(got["11111111"], "https://new.example.org/")
        self.assertEqual(got["22222222"], "https://new.example.org/")
        self.assertEqual(got["33333333"], "https://old.example.org/")
        self.assertEqual(got["44444444"], "")

    def test_needed_set(self):
        self.assertEqual(website_needed(), {"11111111", "22222222"})  # 已撤銷的「戊」不找（LK-219）
        self.assertEqual(website_needed(["11111111", "33333333"]), {"11111111"})

    def test_own_schedule(self):
        from npofile_crawler.sources import SOURCES

        self.assertTrue(SOURCES["org_websites"].own_schedule)
        self.assertEqual(self.source.max_minutes, 60)
