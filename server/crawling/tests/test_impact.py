"""做了什麼（LK-59）：官網服務計畫與成果數字要審核、核准後才出現在 API、管理員改過或隱藏的不覆蓋、只每週跑。"""

from io import StringIO
from unittest import mock

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from npofile_crawler.items import Item

from crawling import impact_targets
from crawling.ingest import apply_records, run_source
from crawling.models import CrawlerSource, CrawlRecord, OrgImpactCheck
from orgs.admin import OrgMetricAdmin
from orgs.models import Organization, OrgMetric, OrgProgram, Project

UBN = "72818419"
SITE = "https://npo.example.org/"


def metric(label="註冊使用者", value=5_570_000, text="5,570,000+", as_of="2025-12", unit="人"):
    return {"label": label, "value": value, "value_text": text, "unit": unit, "as_of": as_of,
            "quote": f"{text} 位{label}", "page_url": SITE}


def program(name="學習影片與習題", description="免費學習影片與習題"):
    return {"name": name, "description": description, "audience": "國中小學生", "region": "全國", "page_url": SITE + "services"}


def item(metrics=None, programs=None, text_hash="h1"):
    return Item("impact", UBN, {"metrics": metrics if metrics is not None else [metric()],
                                "programs": programs if programs is not None else [program()],
                                "pages": [SITE], "text_hash": text_hash, "model": "claude-opus-5-5"},
                source_url=SITE, external_id="impact")


class ImpactIngestTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite_impact")
        # LK-61 起預設直接上架；這裡測管理員把「自動上架」關掉時的審核流程
        self.source.auto_approve = False
        self.source.save()
        self.org = Organization.objects.create(ubn=UBN, name="財團法人均一平台教育基金會", website=SITE, has_data=True)

    def approve_all(self):
        return apply_records(list(CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING)), CrawlRecord.Status.APPROVED)

    def api(self):
        return self.client.get(f"/api/orgs/{UBN}").json()["impact"]

    def test_waits_for_review_then_shown(self):
        self.assertFalse(self.source.auto_approve)
        run = run_source(self.source, items=[item()])
        self.assertEqual((run.created, run.pending, run.applied), (1, 1, 0))
        self.assertIsNone(self.api())

        self.assertEqual(self.approve_all(), (1, 0))
        got = self.api()
        self.assertEqual(got["metrics"][0]["value_text"], "5,570,000+")
        self.assertEqual(got["metrics"][0]["as_of"], "2025-12")
        self.assertEqual(got["metrics"][0]["series"], [])
        self.assertEqual(got["programs"][0]["name"], "學習影片與習題")
        self.assertEqual(got["programs"][0]["source_url"], SITE + "services")
        self.assertIsNotNone(got["fetched_on"])

    def test_metric_history_kept_for_trend(self):
        run_source(self.source, items=[item(metrics=[metric(value=5_000_000, text="5,000,000+", as_of="2024")])])
        self.approve_all()
        run_source(self.source, items=[item(text_hash="h2")])
        self.approve_all()
        m = self.api()["metrics"]
        self.assertEqual(len(m), 1)
        self.assertEqual(m[0]["value_text"], "5,570,000+")  # 最新的當大字
        self.assertEqual([s["as_of"] for s in m[0]["series"]], ["2024", "2025-12"])

    def test_programs_replaced_but_admin_edits_and_hidden_kept(self):
        run_source(self.source, items=[item(programs=[program("甲"), program("乙"), program("丙")])])
        self.approve_all()
        OrgProgram.objects.filter(name="甲").update(locked=True, description="管理員改的")
        OrgProgram.objects.filter(name="乙").update(hidden=True)
        run_source(self.source, items=[item(programs=[program("甲", "官網新的"), program("乙"), program("丁")], text_hash="h2")])
        self.approve_all()
        names = [p["name"] for p in self.api()["programs"]]
        self.assertEqual(sorted(names), ["丁", "甲"])  # 丙 沒了、乙 隱藏
        self.assertEqual(OrgProgram.objects.get(name="甲").description, "管理員改的")
        self.assertEqual(OrgProgram.objects.filter(name="乙").count(), 1)
        self.assertIn("沒有覆蓋", CrawlRecord.objects.order_by("-id").first().review_note)

    def test_locked_metric_not_overwritten_and_hidden_not_shown(self):
        run_source(self.source, items=[item(metrics=[metric(), metric("習題", 120_000, "120,000+", "2025-12", "題")])])
        self.approve_all()
        OrgMetric.objects.filter(label="註冊使用者").update(locked=True, value_text="557 萬+")
        OrgMetric.objects.filter(label="習題").update(hidden=True)
        run_source(self.source, items=[item(metrics=[metric(value=6_000_000, text="6,000,000+")], text_hash="h2")])
        self.approve_all()
        m = self.api()["metrics"]
        self.assertEqual([(x["label"], x["value_text"]) for x in m], [("註冊使用者", "557 萬+")])

    def test_rejected_not_shown(self):
        run_source(self.source, items=[item()])
        rec = CrawlRecord.objects.get(kind="impact")
        rec.status = CrawlRecord.Status.REJECTED
        rec.save()
        self.assertIsNone(self.api())
        self.assertEqual(OrgMetric.objects.count(), 0)

    def test_at_most_eight_metrics(self):
        run_source(self.source, items=[item(metrics=[metric(f"指標{i}", i + 1, str(i + 1), "2025") for i in range(12)])])
        self.approve_all()
        self.assertEqual(len(self.api()["metrics"]), 8)

    def test_admin_edit_locks(self):
        run_source(self.source, items=[item()])
        self.approve_all()
        obj = OrgMetric.objects.get()
        admin = OrgMetricAdmin(OrgMetric, AdminSite())
        request = RequestFactory().post("/")
        request.user = get_user_model().objects.create_superuser("a", "a@example.org", "x")
        form = mock.Mock(changed_data=["value_text"])
        obj.value_text = "五百多萬"
        admin.save_model(request, obj, form, True)
        obj.refresh_from_db()
        self.assertTrue(obj.locked)

    def test_admin_review_page_shows_quote(self):
        run_source(self.source, items=[item()])
        rec = CrawlRecord.objects.get(kind="impact")
        user = get_user_model().objects.create_superuser("b", "b@example.org", "x")
        self.client.force_login(user)
        page = self.client.get(f"/admin/crawling/crawlrecord/{rec.pk}/change/").content.decode()
        self.assertIn("5,570,000+ 位註冊使用者", page)
        self.assertIn("學習影片與習題", page)


class ImpactTargetTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite_impact")

    def test_only_orgs_with_data_and_website(self):
        Organization.objects.create(ubn="00000001", name="有資料有官網", website=SITE, has_data=True)
        Organization.objects.create(ubn="00000002", name="沒資料", website=SITE, has_data=False)
        Organization.objects.create(ubn="00000003", name="沒官網", website="", has_data=True)
        Organization.objects.create(ubn="00000004", name="臉書", website="https://www.facebook.com/x", has_data=True)
        Organization.objects.exclude(ubn="00000002").update(has_data=True)  # 存檔時會依資料重算，測試直接設
        self.assertEqual([t[0] for t in impact_targets.targets()], ["00000001"])
        self.assertTrue(OrgImpactCheck.objects.filter(ubn="00000001").exists())

    def test_least_recently_checked_first(self):
        for ubn in ("00000001", "00000002"):
            Organization.objects.create(ubn=ubn, name=ubn, website=SITE, has_data=True)
        Organization.objects.update(has_data=True)
        list(impact_targets.targets())
        OrgImpactCheck.objects.filter(ubn="00000001").delete()
        self.assertEqual([t[0] for t in impact_targets.targets()], ["00000001", "00000002"])

    @override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN="")
    def test_no_key_no_extractor_and_note(self):
        self.assertIsNone(impact_targets.extractor())
        note = impact_targets.run_note({"impact_counts": {"skipped": 3, "dropped": 2, "probe": "衛福部成果報告樣本下載仍不能用（回傳 4 位元組）"}})
        self.assertIn("跳過 3 家", note)
        self.assertIn("丟掉 2 個", note)
        self.assertIn("仍不能用", note)

    def test_seen_hashes(self):
        Organization.objects.create(ubn=UBN, name="均一", website=SITE, has_data=True)
        run_source(self.source, items=[item(text_hash="old")])
        run_source(self.source, items=[item(text_hash="new", metrics=[metric(value=1, text="1")])])
        self.assertEqual(impact_targets.seen(self.source), {UBN: "new"})

    def test_probe_url_uses_closed_project(self):
        org = Organization.objects.create(ubn=UBN, name="均一", website=SITE, has_data=True)
        self.assertIsNone(impact_targets.probe_url())
        Project.objects.create(organization=org, source_name="衛福部", external_id="2366207", name="2024 計畫", closed_done=True,
                               source_url="https://sasw.mohw.gov.tw/app39/fundactivity/fundactivityDetails/2366207")
        self.assertTrue(impact_targets.probe_url().endswith("exportResultReport?P_ID=2366207"))


class ImpactScheduleTests(TestCase):
    def test_crawl_all_skips_weekly_source(self):
        CrawlerSource.objects.exclude(key="orgsite_impact").update(enabled=False)
        out = StringIO()
        with mock.patch("crawling.management.commands.crawl.run_source") as run:
            call_command("crawl", "all", stdout=out)
        run.assert_not_called()
        self.assertIn("另外排程", out.getvalue())

    def test_default_ninety_minutes(self):
        self.assertEqual(CrawlerSource.objects.get(key="orgsite_impact").max_minutes, 90)
