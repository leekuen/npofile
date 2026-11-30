"""組織理念（LK-54）：官網成立宗旨要審核、名冊優先、管理員改過不覆蓋、只每週跑。"""

from io import StringIO
from unittest import mock

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from django.test import RequestFactory, TestCase, override_settings
from npofile_crawler.items import Item

from crawling import mission_targets
from crawling.ingest import apply_records, run_source
from crawling.models import CrawlerSource, CrawlRecord, OrgMissionCheck
from orgs import mission as org_mission
from orgs.admin import OrgMissionAdmin
from orgs.models import Organization, OrgMission, RegistryEntry

UBN = "00968297"
TEXT = "本會以協助自閉症者及其家庭為宗旨，提供早期療育與家庭支持。我們相信每個人都有位置。"


def item(text=TEXT, summary="陪伴自閉症者與家庭", method="claude", ubn=UBN):
    return Item("mission", ubn, {"text": text, "summary": summary, "summary_method": method,
                                 "page_url": "https://npo.example.org/about"},
                source_url="https://npo.example.org/about", external_id="mission")


class MissionIngestTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite_mission")
        # LK-61 起預設直接上架；這裡測管理員把「自動上架」關掉時的審核流程
        self.source.auto_approve = False
        self.source.save()
        self.org = Organization.objects.create(ubn=UBN, name="財團法人自閉症基金會", website="https://npo.example.org/")

    def approve_all(self):
        return apply_records(list(CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING)), CrawlRecord.Status.APPROVED)

    def test_waits_for_review_then_shown(self):
        self.assertFalse(self.source.auto_approve)
        run = run_source(self.source, items=[item()])
        self.assertEqual((run.created, run.pending, run.applied), (1, 1, 0))
        self.assertIsNone(self.client.get(f"/api/orgs/{UBN}").json()["mission"])

        self.assertEqual(self.approve_all(), (1, 0))
        m = self.client.get(f"/api/orgs/{UBN}").json()["mission"]
        self.assertEqual(m["summary"], "陪伴自閉症者與家庭")
        self.assertEqual(m["text"], TEXT)
        self.assertEqual((m["origin"], m["origin_label"], m["summary_method"]), ("website", "組織官網", "claude"))
        self.assertTrue(m["summarized_by_site"])
        self.assertEqual(m["source_url"], "https://npo.example.org/about")
        self.assertIsNotNone(m["fetched_on"])

    def test_only_claude_or_admin_missions_shown(self):
        """LK-97：程式只取第一句的不上前台；名冊宗旨還沒交給 Claude 整理也不顯示。"""
        RegistryEntry.objects.create(organization=self.org, source_name="教育部", external_id="1", authority="教育部",
                                     registry_name=self.org.name, purpose="推動特殊教育。辦理研習。")
        self.assertIsNone(self.client.get(f"/api/orgs/{UBN}").json()["mission"])
        run_source(self.source, items=[item(text="成立緣起 本基金會於民國七十一年成立，源起於一項國際研究。",
                                            summary="成立緣起 本基金會於民國七十一年成立", method="first_sentence")])
        self.approve_all()
        self.assertIsNone(self.client.get(f"/api/orgs/{UBN}").json()["mission"])
        self.assertEqual(org_mission.summaries([self.org.id]), {})
        # 下次有 Claude 額度整理過，就出現
        run_source(self.source, items=[item()])
        self.approve_all()
        self.assertEqual(self.client.get(f"/api/orgs/{UBN}").json()["mission"]["summary"], "陪伴自閉症者與家庭")

    def test_admin_edit_locks_and_is_not_overwritten(self):
        run_source(self.source, items=[item()])
        self.approve_all()
        m = OrgMission.objects.get()
        m.summary = "管理員改的一句話"
        admin = OrgMissionAdmin(OrgMission, AdminSite())
        form = mock.Mock(changed_data=["summary"])
        admin.save_model(RequestFactory().post("/"), m, form, True)
        m.refresh_from_db()
        self.assertEqual((m.locked, m.summary_method), (True, OrgMission.Method.MANUAL))

        run_source(self.source, items=[item(text="完全不一樣的新宗旨，照顧獨居長者。", summary="新的")])
        rec = CrawlRecord.objects.get(status=CrawlRecord.Status.PENDING)
        self.approve_all()
        rec.refresh_from_db()
        self.assertIn("管理員改過", rec.review_note)
        self.assertEqual(OrgMission.objects.get().summary, "管理員改的一句話")
        # 管理員改的也蓋過名冊
        RegistryEntry.objects.create(organization=self.org, source_name="教育部", external_id="1", authority="教育部",
                                     registry_name=self.org.name, purpose="推動特殊教育。")
        api = self.client.get(f"/api/orgs/{UBN}").json()["mission"]
        self.assertEqual((api["summary"], api["origin"], api["summarized_by_site"]), ("管理員改的一句話", "manual", False))

    def test_new_text_replaces_old_after_review(self):
        run_source(self.source, items=[item()])
        self.approve_all()
        run_source(self.source, items=[item(text="新宗旨：照顧獨居長者。", summary="照顧獨居長者", method="first_sentence")])
        self.approve_all()
        m = OrgMission.objects.get()
        self.assertEqual((m.summary, m.summary_method), ("照顧獨居長者", "first_sentence"))

    def test_bulk_summaries_for_cards(self):
        other = Organization.objects.create(ubn="12345678", name="某協會")
        none = Organization.objects.create(ubn="87654321", name="沒有理念的協會")
        run_source(self.source, items=[item()])
        self.approve_all()
        OrgMission.objects.create(organization=other, text="推廣閱讀。", summary="推廣閱讀", origin="registry",
                                  summary_method=OrgMission.Method.CLAUDE)
        with self.assertNumQueries(1):
            out = org_mission.summaries([self.org.id, other.id, none.id])
        self.assertEqual(out[self.org.id]["summary"], "陪伴自閉症者與家庭")
        self.assertEqual(out[other.id]["summary"], "推廣閱讀")
        self.assertNotIn(none.id, out)


class MissionTargetTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite_mission")

    def test_only_orgs_without_registry_purpose_or_admin_edit(self):
        plain = Organization.objects.create(ubn="11111111", name="甲", website="https://a.example.org/")
        reg = Organization.objects.create(ubn="22222222", name="乙", website="https://b.example.org/")
        RegistryEntry.objects.create(organization=reg, source_name="教育部", external_id="1", authority="教育部",
                                     registry_name="乙", purpose="推動教育。")
        empty_reg = Organization.objects.create(ubn="33333333", name="丙", website="https://c.example.org/")
        RegistryEntry.objects.create(organization=empty_reg, source_name="教育部", external_id="2", authority="教育部",
                                     registry_name="丙", purpose="")
        locked = Organization.objects.create(ubn="44444444", name="丁", website="https://d.example.org/")
        OrgMission.objects.create(organization=locked, text="x", summary="x", locked=True)
        Organization.objects.create(ubn="55555555", name="戊", website="https://www.facebook.com/x")
        Organization.objects.create(ubn="66666666", name="己")
        got = [t[0] for t in mission_targets.targets()]
        self.assertEqual(sorted(got), ["11111111", "33333333"])
        self.assertEqual(set(OrgMissionCheck.objects.values_list("ubn", flat=True)), {"11111111", "33333333"})
        self.assertEqual(next(mission_targets.targets())[:2], ("11111111", plain.name))

    def test_least_recently_checked_first(self):
        Organization.objects.create(ubn="11111111", name="甲", website="https://a.example.org/")
        Organization.objects.create(ubn="22222222", name="乙", website="https://b.example.org/")
        first = next(mission_targets.targets())[0]
        second = next(mission_targets.targets())[0]
        self.assertNotEqual(first, second)

    @override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN="")
    def test_no_key_no_summarizer(self):
        self.assertIsNone(mission_targets.summarizer())

    def test_seen_hashes_latest_text(self):
        run_source(self.source, items=[item()])
        from npofile_crawler import mission

        self.assertEqual(mission_targets.seen(self.source), {UBN: mission.text_hash(TEXT)})


def sourced(origin, text=TEXT, summary="陪伴自閉症者與家庭", website="", intro=("想讓自閉症者在社區自立", "提供早療與家庭支持")):
    return Item("mission", UBN, {"text": text, "summary": summary, "intro": list(intro), "summary_method": "claude",
                                 "origin": origin, "source_name": f"{origin} 來源", "website": website,
                                 "page_url": "https://src.example.org/"},
                source_url="https://src.example.org/", external_id="mission")


class MissionSourcesTests(TestCase):
    """LK-65：名冊與會員頁的介紹、幾行介紹、官網只補空白、Claude 走訂閱帳號。"""

    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite_mission")
        self.org = Organization.objects.create(ubn=UBN, name="財團法人自閉症基金會")

    def test_twnpos_intro_shown_and_website_filled(self):
        run_source(self.source, items=[sourced("twnpos", website="https://npo.example.org/")])
        self.org.refresh_from_db()
        self.assertEqual(self.org.website, "https://npo.example.org/")
        m = org_mission.for_org(Organization.objects.get(pk=self.org.pk))
        self.assertEqual(m["intro"], ["想讓自閉症者在社區自立", "提供早療與家庭支持"])
        self.assertEqual((m["origin"], m["origin_label"]), ("twnpos", "台灣公益資訊中心會員頁"))

    def test_existing_website_not_overwritten(self):
        self.org.website = "https://old.example.org/"
        self.org.save()
        run_source(self.source, items=[sourced("twnpos", website="https://new.example.org/")])
        self.org.refresh_from_db()
        self.assertEqual(self.org.website, "https://old.example.org/")

    def test_website_does_not_replace_twnpos_or_registry(self):
        run_source(self.source, items=[sourced("registry", summary="推動特教")])
        run_source(self.source, items=[sourced("website", text="官網的另一段話，介紹本會在做什麼。", summary="官網版")])
        self.assertEqual(OrgMission.objects.get().summary, "推動特教")

    def test_registry_summary_beats_raw_registry_first_sentence(self):
        RegistryEntry.objects.create(organization=self.org, external_id="1", authority="教育部", registry_name=self.org.name,
                                     purpose="推動特殊教育。辦理研習。", source_name="教育部名冊")
        run_source(self.source, items=[sourced("registry", text="成立宗旨：推動特殊教育。辦理研習。", summary="推動特殊教育與教師研習")])
        m = org_mission.for_org(Organization.objects.get(pk=self.org.pk))
        self.assertEqual((m["summary"], m["origin"]), ("推動特殊教育與教師研習", "registry"))

    def test_website_only_item_keeps_existing_mission(self):
        run_source(self.source, items=[sourced("twnpos")])
        run_source(self.source, items=[sourced("twnpos", text="", summary="", website="https://npo.example.org/")])
        self.assertEqual(OrgMission.objects.get().summary, "陪伴自閉症者與家庭")

    def test_raw_includes_business_and_targets(self):
        RegistryEntry.objects.create(organization=self.org, external_id="1", authority="教育部", registry_name=self.org.name,
                                     purpose="推動特殊教育", main_business="教師研習", service_targets="身心障礙學生")
        rows = list(mission_targets.raw())
        self.assertEqual(rows[0]["ubn"], UBN)
        self.assertEqual(rows[0]["text"], "成立宗旨：推動特殊教育\n主要業務：教師研習\n服務對象：身心障礙學生")
        self.assertEqual(rows[0]["source_name"], "教育部名冊")

    def test_raw_only_listed_ubns(self):
        """crawl --ubn（LK-83）：名冊宗旨也只整理指定的組織"""
        RegistryEntry.objects.create(organization=self.org, external_id="1", authority="教育部", registry_name=self.org.name,
                                     purpose="推動特殊教育")
        self.assertEqual(len(list(mission_targets.raw(only=[UBN]))), 1)
        self.assertEqual(list(mission_targets.raw(only=["99999999"])), [])

    @override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN="token")
    def test_subscription_token_uses_claude_cli(self):
        from npofile_crawler import mission

        with mock.patch("crawling.mission_targets.shutil.which", return_value="/usr/bin/claude"):
            s = mission_targets.summarizer()
        self.assertIsInstance(s, mission.ClaudeCodeSummarizer)

    def test_first_sentence_orgs_first_when_claude_available(self):
        a = Organization.objects.create(ubn="11111111", name="甲會", website="https://a.example.org/")
        b = Organization.objects.create(ubn="22222222", name="乙會", website="https://b.example.org/")
        OrgMission.objects.create(organization=b, text="x", summary="x", origin="website", summary_method="first_sentence")
        OrgMissionCheck.objects.create(ubn=b.ubn, website=b.website, checked_at=timezone.now())  # 剛找過，平常排最後
        self.assertEqual([t[0] for t in mission_targets.targets()][:2], [a.ubn, b.ubn])
        self.assertEqual([t[0] for t in mission_targets.targets(redo_first=True)][0], b.ubn)

    def test_first_sentence_records_redone_when_claude_available(self):
        run_source(self.source, items=[item(method="first_sentence")])
        self.assertEqual(mission_targets.seen(self.source, with_claude=True), {})
        self.assertEqual(len(mission_targets.seen(self.source)), 1)


class MissionScheduleTests(TestCase):
    def test_crawl_all_skips_weekly_source(self):
        CrawlerSource.objects.exclude(key="orgsite_mission").update(enabled=False)
        out = StringIO()
        with mock.patch("crawling.management.commands.crawl.run_source") as run:
            call_command("crawl", "all", stdout=out)
        run.assert_not_called()
        self.assertIn("另外排程", out.getvalue())

    def test_named_run_works(self):
        with mock.patch("crawling.management.commands.crawl.run_source") as run:
            run.return_value = mock.Mock(status="success", Status=mock.Mock(SUCCESS="success"), fetched=1, note="",
                                         error="", listed_cards=None, get_status_display=lambda: "完成",
                                         created=0, applied=0, pending=0, failed=0)
            call_command("crawl", "orgsite_mission", stdout=StringIO())
        run.assert_called_once()
