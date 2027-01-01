"""一起夢想機構頁（LK-270）：補財報、團體類型、介紹，只補空白、出處正確。"""

from unittest import mock

from django.test import TestCase

from crawling import five_ten_targets
from crawling.ingest import ensure_sources, run_source
from crawling.models import CrawlerSource, CrawlRun
from npofile_crawler import sources
from npofile_crawler.items import Item
from orgs import mission, scoring
from orgs.models import FinancialYear, Organization, OrgDocument, OrgMission, RegistryEntry

UBN = "10965306"
PAGE = f"https://510.org.tw/donations/elders/{UBN}"
PDF = "https://storage.googleapis.com/g-510-dev/agencyLabor/a.pdf"
NAME = "台灣一起夢想公益協會"


def doc(url=PDF, title="餘絀及稅額計算表"):
    return Item("document", UBN, {"year": 114, "doc_kind": "financial", "title": title, "url": url, "found_on": PAGE},
                source_url=PAGE, external_id=url.rsplit("/", 1)[-1])


def intro(summary="陪伴長輩健康老化的社區協會", origin="five_ten"):
    return Item("mission", UBN, {"origin": origin, "source_name": NAME, "page_url": PAGE, "website": "", "text": "協會由在地人士籌組，服務長輩。",
                                 "summary": summary, "intro": [], "summary_method": "claude"}, source_url=PAGE, external_id="mission")


class AgencyPagesTests(TestCase):
    def setUp(self):
        ensure_sources()
        self.source = CrawlerSource.objects.get(key="510_agencies")
        self.org = Organization.objects.create(ubn=UBN, name="社團法人南投縣三塊厝愛鄉協會")

    def run_items(self, *items, key="510_agencies"):
        return run_source(CrawlerSource.objects.get(key=key), items=list(items))

    def check(self, key):
        layers = scoring.levels(Organization.objects.get(pk=self.org.pk))["layers"]
        return next(c for layer in layers for c in layer["checks"] if c["key"] == key)

    def test_reports_count_as_public_with_the_right_source(self):
        self.assertFalse(self.check("financial_recent")["met"])
        run = self.run_items(doc(), doc(PDF + "?b", "資產負債表"))
        self.assertEqual((run.status, run.applied, run.failed), (CrawlRun.Status.SUCCESS, 2, 0))
        self.assertEqual(OrgDocument.objects.filter(organization=self.org, kind="financial", year=114, source_name=NAME).count(), 2)
        got = self.check("financial_recent")
        self.assertTrue(got["met"])
        self.assertEqual(got["source_name"], NAME)

    def test_numbers_read_later_keep_the_510_source(self):
        self.run_items(doc())
        numbers = {"year": 114, "document_title": "餘絀及稅額計算表", "method": "ai", "total_revenue": 100, "total_expenses": 90, "surplus": 10}
        self.run_items(Item("financial", UBN, {**numbers, "document_url": PDF}, source_url=PDF, external_id="114"), key="orgsite")
        self.assertEqual(FinancialYear.objects.get(organization=self.org).source_name, NAME)
        # 官網自己的報告照舊寫組織官網
        self.run_items(Item("financial", UBN, {**numbers, "year": 113, "document_url": "https://a.org.tw/113.pdf"},
                            source_url="https://a.org.tw/113.pdf", external_id="113"), key="orgsite")
        self.assertEqual(FinancialYear.objects.get(organization=self.org, year=113).source_name, "組織官網")

    def test_type_keeps_name_and_other_fields(self):
        self.run_items(Item("org", UBN, {"org_type": "社團法人"}, source_url=PAGE, external_id="org_type"))
        self.org.refresh_from_db()
        self.assertEqual((self.org.org_type, self.org.name), ("社團法人", "社團法人南投縣三塊厝愛鄉協會"))

    def test_only_blank_fields_are_asked_for(self):
        self.assertEqual(five_ten_targets.agency_orgs()[UBN], {"name": self.org.name, "needs_type": True, "needs_mission": True})
        self.org.org_type = "公益性社團法人"
        self.org.save()
        RegistryEntry.objects.create(organization=self.org, registry_name=self.org.name, purpose="服務社區", source_name="名冊", external_id="1")
        got = five_ten_targets.agency_orgs()[UBN]
        self.assertEqual((got["needs_type"], got["needs_mission"]), (False, False))

    def test_intro_fills_blank_only(self):
        self.run_items(intro())
        got = mission.for_org(Organization.objects.get(pk=self.org.pk))
        self.assertEqual((got["summary"], got["origin_label"], got["source_url"]), ("陪伴長輩健康老化的社區協會", "台灣一起夢想公益協會機構頁", PAGE))
        # 官網整理過的蓋過一起夢想的，反過來不行
        self.run_items(intro("官網寫的介紹", "website"), key="orgsite_mission")
        self.run_items(intro("改寫過的介紹"))
        self.assertEqual(OrgMission.objects.get(organization=self.org).summary, "官網寫的介紹")

    def test_intro_replaces_one_that_is_not_shown(self):
        OrgMission.objects.create(organization=self.org, text="協會。", summary="協會。", origin="website", summary_method="first_sentence")
        self.assertTrue(five_ten_targets.agency_orgs()[UBN]["needs_mission"])
        self.run_items(intro())
        self.assertEqual(OrgMission.objects.get(organization=self.org).origin, "five_ten")

    def test_admin_edited_intro_is_never_touched(self):
        OrgMission.objects.create(organization=self.org, text="", summary="管理員寫的", origin="website", summary_method="manual", locked=True)
        self.assertFalse(five_ten_targets.agency_orgs()[UBN]["needs_mission"])
        self.run_items(intro())
        self.assertEqual(OrgMission.objects.get(organization=self.org).summary, "管理員寫的")

    def test_unmatched_agencies_are_listed_in_the_run_note(self):
        def fetch(client, limit, agency_orgs, summarizer, mission_seen, listed, unmatched):
            listed[0] += 32
            unmatched += [f"990000{i:02d}" for i in range(31)]
            yield doc()

        spec = sources.SOURCES["510_agencies"]
        fake = type(spec)(**{**spec.__dict__, "fetch": fetch})
        with mock.patch.dict(sources.SOURCES, {"510_agencies": fake}):
            run = run_source(self.source, client=object())
        self.assertEqual(run.status, CrawlRun.Status.SUCCESS, run.error)
        self.assertTrue(run.note.startswith("站上沒有 31 家：99000000、"))
        self.assertTrue(run.note.endswith("99000030"), run.note)  # 30 多家也放得下
