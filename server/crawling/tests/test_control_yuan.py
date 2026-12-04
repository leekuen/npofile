"""LK-173 監察院案件：一律待審核、挑事件類別才能核准、核准後組織頁 API 才有；不算裁罰、不影響揭露層級；不存人名。"""

import json
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from npofile_crawler import control_yuan
from npofile_crawler.items import Item

from crawling.ingest import ensure_sources, run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs import scoring
from orgs.models import ControlYuanCase, Organization, Penalty

PDF = "https://cybsbox.cy.gov.tw/CYBSBoxSSL/edoc/download/40168"


def cy_item(ubn="02859871", case_no="106內正0020", name="財團法人臺灣省天主教會新竹教區附設苗栗縣私立聖方濟育幼院",
            location="summary"):
    row = control_yuan.CaseRow("correction", case_no, date(2017, 9, 7), "（案由只在記憶體裡）", PDF,
                               "https://www.cy.gov.tw/CyBsBoxContent.aspx?n=134&s=5766")
    hit = control_yuan.CaseHit(ubn, "苗栗縣私立聖方濟育幼院" if ubn else "", name, location, [1, 2])
    return control_yuan.to_item(row, hit, "苗栗縣政府、新竹縣政府")


class ControlYuanIngestTests(TestCase):
    def setUp(self):
        ensure_sources()
        self.source = CrawlerSource.objects.get(key=control_yuan.KEY)
        self.org = Organization.objects.create(ubn="02859871", name="財團法人台灣省天主教會新竹教區")
        self.admin = get_user_model().objects.create_superuser("boss", "boss@example.com", "pw-123456")

    def run_items(self, *items: Item):
        return run_source(self.source, items=list(items), min_interval=0)

    def change_url(self, rec):
        return reverse("admin:crawling_crawlrecord_change", args=[rec.pk])

    def test_source_always_reviews(self):
        self.assertFalse(self.source.auto_approve)
        self.source.auto_approve = True  # 管理員把「自動上架」打勾也照樣待審核
        self.source.save()
        run = self.run_items(cy_item())
        self.assertEqual((run.created, run.applied, run.pending), (1, 0, 1))
        rec = CrawlRecord.objects.get(source=self.source)
        self.assertEqual((rec.kind, rec.status, rec.ubn), ("cy_case", "pending", "02859871"))
        self.assertFalse(ControlYuanCase.objects.exists())

    def test_approve_needs_event_category(self):
        self.run_items(cy_item())
        rec = CrawlRecord.objects.get(source=self.source)
        self.client.force_login(self.admin)
        # 列表的「核准並上架」：沒挑類別 → 失敗、留在待審核
        self.client.post(reverse("admin:crawling_crawlrecord_changelist"),
                         {"action": "approve", "_selected_action": [rec.pk]})
        rec.refresh_from_db()
        self.assertEqual(rec.status, "pending")
        self.assertIn("事件類別", rec.review_note)
        self.assertFalse(ControlYuanCase.objects.exists())

    def test_review_page_pick_category_and_approve(self):
        self.run_items(cy_item())
        rec = CrawlRecord.objects.get(source=self.source)
        self.client.force_login(self.admin)
        page = self.client.get(self.change_url(rec))
        self.assertContains(page, "事件類別")
        self.assertContains(page, "事件發生地")
        before = (self.org.disclosure_level, scoring.with_penalty_count(Organization.objects.filter(pk=self.org.pk)).get().penalty_count_5y)
        resp = self.client.post(self.change_url(rec), {"organization": self.org.pk, "review_note": "",
                                                        "event_category": "abuse", "_approve": "1"})
        self.assertEqual(resp.status_code, 302)
        rec.refresh_from_db()
        self.assertEqual(rec.status, "approved")
        case = ControlYuanCase.objects.get()
        self.assertEqual((case.organization, case.case_no, case.case_type, case.event_category, case.mention),
                         (self.org, "106內正0020", "correction", "abuse", "summary"))
        self.assertEqual(case.respondent, "苗栗縣政府、新竹縣政府")
        self.assertEqual(case.decided_on, date(2017, 9, 7))
        # 不算裁罰、不影響揭露層級與裁罰筆數（W2）
        self.assertFalse(Penalty.objects.exists())
        self.org.refresh_from_db()
        after = (self.org.disclosure_level, scoring.with_penalty_count(Organization.objects.filter(pk=self.org.pk)).get().penalty_count_5y)
        self.assertEqual(before, after)

    def test_admin_can_move_to_parent_org(self):
        """對到的組織不對（例：該歸母法人）：審核頁改「對應組織」，核准就掛到改過的組織。"""
        child = Organization.objects.create(ubn="77539289", name="財團法人中華文化社會福利事業基金會台北兒童福利中心")
        parent = Organization.objects.create(ubn="04140593", name="財團法人中華文化社會福利事業基金會")
        self.run_items(cy_item(ubn=child.ubn, case_no="111社調0002", name=child.name, location="body"))
        rec = CrawlRecord.objects.get(source=self.source)
        self.client.force_login(self.admin)
        self.client.post(self.change_url(rec), {"organization": parent.pk, "review_note": "",
                                                "event_category": "sexual", "_approve": "1"})
        case = ControlYuanCase.objects.get()
        self.assertEqual((case.organization, case.mention), (parent, "body"))

    def test_unmatched_needs_org_then_approves(self):
        self.run_items(cy_item(ubn="", case_no="114社正0010", name="財團法人佛教私立禪光育幼院"))
        rec = CrawlRecord.objects.get(source=self.source)
        self.assertEqual(rec.ubn, "")
        self.client.force_login(self.admin)
        self.client.post(self.change_url(rec), {"organization": "", "review_note": "", "event_category": "abuse",
                                                "_approve": "1"})
        rec.refresh_from_db()
        self.assertEqual(rec.status, "pending")  # 沒指定組織不能上架
        self.client.post(self.change_url(rec), {"organization": self.org.pk, "review_note": "",
                                                "event_category": "abuse", "_approve": "1"})
        rec.refresh_from_db()
        self.assertEqual(rec.status, "approved")
        self.assertEqual(ControlYuanCase.objects.get().organization, self.org)

    def test_reject_keeps_off_site(self):
        self.run_items(cy_item())
        rec = CrawlRecord.objects.get(source=self.source)
        self.client.force_login(self.admin)
        self.client.post(self.change_url(rec), {"organization": self.org.pk, "review_note": "履勘機構",
                                                "event_category": "", "_reject": "1"})
        rec.refresh_from_db()
        self.assertEqual(rec.status, "rejected")
        self.assertFalse(ControlYuanCase.objects.exists())
        self.assertEqual(self.client.get(f"/api/orgs/{self.org.ubn}").json()["control_yuan_cases"], [])

    def test_rerun_no_duplicates(self):
        self.run_items(cy_item())
        run = self.run_items(cy_item())
        self.assertEqual(run.created, 0)
        self.assertEqual(CrawlRecord.objects.filter(source=self.source).count(), 1)

    def test_api_only_published_and_no_names(self):
        ControlYuanCase.objects.create(
            organization=self.org, case_no="106內正0020", case_type="correction", decided_on=date(2017, 9, 7),
            respondent="苗栗縣政府、新竹縣政府", event_category="abuse", facility_name="苗栗縣私立聖方濟育幼院",
            mention="summary", pdf_url=PDF)
        ControlYuanCase.objects.create(organization=self.org, case_no="999內正0001", case_type="investigation",
                                       event_category="other", status="hidden")
        body = self.client.get(f"/api/orgs/{self.org.ubn}").json()
        rows = body["control_yuan_cases"]
        self.assertEqual([r["case_no"] for r in rows], ["106內正0020"])
        self.assertEqual((rows[0]["case_type_label"], rows[0]["event_category_label"]), ("糾正", "不當管教／虐待"))
        self.assertEqual(body["penalties"], [])
        self.assertEqual(body["penalty_count_5y"], 0)

    def test_payload_has_no_case_text(self):
        """不存人名：審核佇列裡的內容只有結構化欄位，沒有案由／案文原文。"""
        self.run_items(cy_item())
        payload = CrawlRecord.objects.get(source=self.source).payload
        self.assertNotIn("summary", payload)
        self.assertNotIn("案由只在記憶體裡", json.dumps(payload, ensure_ascii=False))
