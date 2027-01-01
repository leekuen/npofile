from dataclasses import replace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from npofile_crawler import drive
from npofile_crawler.items import Item
from npofile_crawler.sources import SOURCES

from crawling import orgsite_targets
from crawling.ingest import apply_records, run_source
from crawling.models import CrawlerSource, CrawlRecord, OrgSiteCheck, ReportReadAttempt
from orgs import period
from orgs.models import FinancialYear, OrgAlias, OrgDocument, Organization

UBN = "00968297"
PDF = "https://npo.example.org/files/113fin.pdf"


def doc(year, kind="financial", url=PDF):
    return Item("document", UBN, {"year": year, "doc_kind": kind, "title": f"{year}年度財務報告", "url": url,
                                  "found_on": "https://npo.example.org/disclosure"},
                source_url="https://npo.example.org/disclosure", external_id=url[-20:])


def fin(year, revenue=36914991, url=PDF):
    return Item("financial", UBN, {
        "year": year, "audited": True, "total_revenue": revenue, "contributions": 15157996, "government_grants": None,
        "program_service_revenue": None, "investment_income": None, "other_revenue": None,
        "total_expenses": 34405607, "program_expenses": 30087354, "admin_expenses": 4289453,
        "fundraising_expenses": None, "surplus": 2509384, "total_assets": 40616848, "total_liabilities": 2268192,
        "net_assets": 38348656, "notes": "", "method": "ai", "document_url": url, "document_title": f"{year}年度財務報告",
    }, source_url=url, external_id=str(year))


class OrgSiteIngestTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite")
        # LK-61 起預設直接上架；這裡測管理員把「自動上架」關掉時的審核流程
        self.source.auto_approve = False
        self.source.save()
        self.org = Organization.objects.create(ubn=UBN, name="財團法人中華民國自閉症基金會", website="https://npo.example.org/")

    def test_records_wait_for_review_then_apply(self):
        run = run_source(self.source, items=[doc(113), fin(113)])
        self.assertEqual((run.created, run.pending, run.applied), (2, 2, 0))
        self.assertFalse(OrgDocument.objects.exists())
        self.assertFalse(FinancialYear.objects.exists())

        ok, failed = apply_records(list(CrawlRecord.objects.filter(source=self.source)), CrawlRecord.Status.APPROVED)
        self.assertEqual((ok, failed), (2, 0))
        d = OrgDocument.objects.get()
        self.assertEqual((d.year, d.kind, d.url), (113, "financial", PDF))
        f = FinancialYear.objects.get()
        self.assertEqual((f.year, f.total_revenue, f.method, f.locked), (113, 36914991, "ai", False))
        self.assertIsNone(f.government_grants)
        self.assertEqual(f.program_expense_ratio, 87)

    def test_locked_year_not_overwritten(self):
        FinancialYear.objects.create(organization=self.org, year=113, total_revenue=1, locked=True)
        run_source(self.source, items=[fin(113, revenue=999)])
        rec = CrawlRecord.objects.get()
        apply_records([rec], CrawlRecord.Status.APPROVED)
        self.assertEqual(FinancialYear.objects.get().total_revenue, 1)
        rec.refresh_from_db()
        self.assertIn("管理員改過", rec.review_note)

    def test_api_shows_only_recent_years(self):
        old = period.since_roc_year() - 1
        new = period.since_roc_year()
        run_source(self.source, items=[doc(old, url=PDF + "?old"), doc(new), fin(old, url=PDF + "?old"), fin(new)])
        apply_records(list(CrawlRecord.objects.all()), CrawlRecord.Status.APPROVED)
        body = self.client.get(f"/api/orgs/{UBN}").json()
        self.assertEqual([f["year"] for f in body["financials"]], [new])
        self.assertEqual([d["year"] for d in body["documents"]], [new])
        self.assertEqual(body["financials"][0]["program_expense_ratio"], 87)
        self.assertEqual(body["documents"][0]["kind_label"], "財務報告")

    def test_existing_tabs_api_unchanged(self):
        body = self.client.get(f"/api/orgs/{UBN}").json()
        for key in ("annual_records", "projects", "penalties", "donations"):
            self.assertIn(key, body)


class DriveNoteTests(TestCase):
    """LK-337：執行紀錄寫雲端硬碟下載了幾份、哪些下次再試；每個來源分開算，沒碰到就不寫。"""

    def run_with(self, use):
        def fetch(client, *_, **__):
            use(drive.usage(client))
            return iter(())
        with mock.patch.dict(SOURCES, {"twnpos": replace(SOURCES["twnpos"], fetch=fetch, options=())}):
            return run_source(CrawlerSource.objects.get(key="twnpos"))

    def test_note(self):
        def use(u):
            u.downloaded, u.reason, u.stopped = 3, "額度用完", True
            u.later.add("a")
        self.assertIn("雲端硬碟：下載 3 份、下次再試 1（額度用完，這次先停）", self.run_with(use).note)
        self.assertNotIn("雲端硬碟", self.run_with(lambda u: None).note)


class TargetsTests(TestCase):
    def test_order_never_checked_first_and_skip_social(self):
        Organization.objects.create(ubn="11111111", name="甲", website="https://a.example.org/")
        Organization.objects.create(ubn="22222222", name="乙", website="https://b.example.org/")
        Organization.objects.create(ubn="33333333", name="丙", website="https://www.facebook.com/c")
        Organization.objects.create(ubn="44444444", name="丁", website="")
        OrgSiteCheck.objects.create(ubn="11111111", website="https://a.example.org/", checked_at="2026-01-01T00:00Z")
        got = [ubn for ubn, _ in orgsite_targets.targets()]
        self.assertEqual(got, ["22222222", "11111111"])
        self.assertEqual(OrgSiteCheck.objects.count(), 2)

    def test_only_listed_ubns(self):
        """crawl --ubn（LK-83）：只爬指定的組織，其他組織的檢查時間不動"""
        Organization.objects.create(ubn="11111111", name="甲", website="https://a.example.org/")
        Organization.objects.create(ubn="22222222", name="乙", website="https://b.example.org/")
        self.assertEqual([u for u, _ in orgsite_targets.targets(only=["22222222"])], ["22222222"])
        self.assertEqual(list(OrgSiteCheck.objects.values_list("ubn", flat=True)), ["22222222"])

    @override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN="")
    def test_no_key_no_extractor(self):
        self.assertIsNone(orgsite_targets.extractor())

    @override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN="tok", FINANCIAL_EXTRACT_CLI="claude",
                       FINANCIAL_EXTRACT_MAX_PER_RUN=7)
    def test_oauth_token_uses_claude_code(self):
        with mock.patch("shutil.which", return_value="/usr/local/bin/claude"):
            ex = orgsite_targets.extractor()
        self.assertEqual(type(ex).__name__, "ClaudeCodeExtractor")
        self.assertEqual((ex.command, ex.max_calls), ("/usr/local/bin/claude", 7))
        with mock.patch("shutil.which", return_value=None):
            self.assertIsNone(orgsite_targets.extractor())  # 有權杖但沒裝 Claude Code：只收報告清單

    @override_settings(ANTHROPIC_API_KEY="test-key", FINANCIAL_EXTRACT_MODEL="claude-opus-5-5")
    def test_key_builds_extractor_without_calling_api(self):
        # 用假的 anthropic 模組：沒裝這個套件的環境也能跑，也確定不會真的打 API
        fake = mock.MagicMock()
        with mock.patch.dict("sys.modules", {"anthropic": fake}):
            ex = orgsite_targets.extractor()
        client = fake.Anthropic
        self.assertEqual(ex.model, "claude-opus-5-5")
        client.assert_called_once_with(api_key="test-key")

    def test_skipped_note(self):
        self.assertEqual(orgsite_targets.skipped_note({"skipped_docs": [0]}), "")
        self.assertIn("跳過 3 份財報", orgsite_targets.skipped_note({"skipped_docs": [3]}))
        self.assertEqual(orgsite_targets.options(CrawlerSource.objects.get(key="orgsite"))["skipped_docs"], [0])

    def test_seen_docs(self):
        source = CrawlerSource.objects.get(key="orgsite")
        Organization.objects.create(ubn=UBN, name="自閉症基金會")
        run_source(source, items=[fin(113)])
        self.assertEqual(orgsite_targets.seen_docs(source), {PDF})


class AdminLockTests(TestCase):
    def test_admin_edit_locks_year(self):
        user = get_user_model().objects.create_superuser("admin", "a@example.org", "pw-for-test-only")
        self.client.force_login(user)
        org = Organization.objects.create(ubn=UBN, name="自閉症基金會")
        f = FinancialYear.objects.create(organization=org, year=113, total_revenue=5, method="ai")
        resp = self.client.post(f"/admin/orgs/financialyear/{f.pk}/change/", {
            "organization": org.pk, "year": 113, "total_revenue": 6, "audited": "unknown", "document_title": "",
            "document_url": "", "notes": "",
        })
        self.assertEqual(resp.status_code, 302, resp.content[:500])
        f.refresh_from_db()
        self.assertEqual((f.total_revenue, f.locked, f.method), (6, True, "manual"))


class PruneTests(TestCase):
    def test_prune_drops_old_financials_and_documents(self):
        from io import StringIO

        from django.core.management import call_command

        org = Organization.objects.create(ubn=UBN, name="自閉症基金會")
        old, new = period.since_roc_year() - 1, period.since_roc_year()
        for y in (old, new):
            FinancialYear.objects.create(organization=org, year=y, total_revenue=1)
            OrgDocument.objects.create(organization=org, year=y, kind="financial", title="t", url=f"{PDF}?{y}")
        out = StringIO()
        call_command("prune_old_records", stdout=out)
        self.assertEqual(list(FinancialYear.objects.values_list("year", flat=True)), [new])
        self.assertEqual(list(OrgDocument.objects.values_list("year", flat=True)), [new])
        self.assertIn("年度財務 1 筆、官網報告 1 筆", out.getvalue())


class ListAndReviewPageTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn=UBN, name="自閉症基金會")
        self.source = CrawlerSource.objects.get(key="orgsite")
        CrawlerSource.objects.filter(key="orgsite").update(auto_approve=False)  # 測審核頁：關掉自動上架（LK-61）
        self.source.refresh_from_db()

    def test_list_shows_latest_revenue_in_window(self):
        new = period.since_roc_year() + 2
        FinancialYear.objects.create(organization=self.org, year=new - 1, total_revenue=100)
        FinancialYear.objects.create(organization=self.org, year=new, total_revenue=None)  # 沒有總收入的年度跳過
        FinancialYear.objects.create(organization=self.org, year=period.since_roc_year() - 1, total_revenue=999)
        Organization.objects.create(ubn="22222222", name="沒有財報")
        rows = {o["ubn"]: o["latest_revenue"] for o in self.client.get("/api/orgs").json()["results"]}
        self.assertEqual(rows[UBN], {"year": new - 1, "total_revenue": 100})
        self.assertIsNone(rows["22222222"])

    def test_review_page_shows_table_and_report_link(self):
        user = get_user_model().objects.create_superuser("admin", "a@example.org", "pw-for-test-only")
        self.client.force_login(user)
        run_source(self.source, items=[fin(113), doc(113)])
        fin_rec = CrawlRecord.objects.get(kind="financial")
        page = self.client.get(f"/admin/crawling/crawlrecord/{fin_rec.pk}/change/").content.decode()
        self.assertIn("36,914,991 元", page)
        self.assertIn("總收入", page)
        self.assertIn("—（報告沒列）", page)
        self.assertIn(PDF, page)
        self.assertIn("自閉症基金會", page)
        doc_rec = CrawlRecord.objects.get(kind="document")
        page = self.client.get(f"/admin/crawling/crawlrecord/{doc_rec.pk}/change/").content.decode()
        self.assertIn("打開原始報告", page)
        listing = self.client.get("/admin/crawling/crawlrecord/").content.decode()
        self.assertIn("113 年 財務報告：113年度財務報告", listing)

        apply_records([fin_rec], CrawlRecord.Status.APPROVED)
        page = self.client.get(f"/admin/crawling/crawlrecord/{fin_rec.pk}/change/").content.decode()
        self.assertIn("到這一年的年度財務修改", page)


class ReviewButtonsTests(TestCase):
    def setUp(self):
        Organization.objects.create(ubn=UBN, name="自閉症基金會")
        user = get_user_model().objects.create_superuser("admin", "a@example.org", "pw-for-test-only")
        self.client.force_login(user)
        CrawlerSource.objects.filter(key="orgsite").update(auto_approve=False)  # 測審核按鈕：關掉自動上架（LK-61）
        run_source(CrawlerSource.objects.get(key="orgsite"), items=[fin(113), doc(113)])

    def post(self, rec, button):
        return self.client.post(f"/admin/crawling/crawlrecord/{rec.pk}/change/", {"review_note": "對過原檔", button: "1"})

    def test_approve_button(self):
        rec = CrawlRecord.objects.get(kind="financial")
        self.assertIn("核准並上架", self.client.get(f"/admin/crawling/crawlrecord/{rec.pk}/change/").content.decode())
        resp = self.post(rec, "_approve")
        self.assertEqual(resp.status_code, 302)
        rec.refresh_from_db()
        self.assertEqual((rec.status, rec.review_note), ("approved", "對過原檔"))
        self.assertEqual(FinancialYear.objects.get().total_revenue, 36914991)

    def test_reject_button(self):
        rec = CrawlRecord.objects.get(kind="document")
        self.post(rec, "_reject")
        rec.refresh_from_db()
        self.assertEqual(rec.status, "rejected")
        self.assertFalse(OrgDocument.objects.exists())



class CombinedReportTests(TestCase):
    """財報與工作報告合訂本（LK-122）：存成財務報告、也算年報／工作報告。"""

    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite")
        self.org = Organization.objects.create(ubn=UBN, name="財團法人中華民國自閉症基金會", website="https://npo.example.org/")
        self.year = period.today().year - 1911 - 1

    def item(self, kind, title, url=PDF):
        return Item("document", UBN, {"year": self.year, "doc_kind": kind, "title": title, "url": url,
                                      "found_on": "https://npo.example.org/disclosure"},
                    source_url="https://npo.example.org/disclosure", external_id=url[-20:])

    def test_title_marks_combined_and_counts_as_report(self):
        from orgs.scoring import levels

        run_source(self.source, items=[self.item("financial", f"{self.year}年工作報告及財務報表")])
        d = OrgDocument.objects.get()
        self.assertEqual((d.kind, d.also_report), ("financial", True))
        checks = {c["key"]: c["met"] for layer in levels(self.org)["layers"] for c in layer["checks"]}
        self.assertTrue(checks["report"])
        self.assertTrue(checks["financial_recent"])
        r = self.client.get(f"/api/orgs/{UBN}")
        self.assertIn("財務報告＋工作報告", r.content.decode())

    def test_plain_financial_not_report(self):
        run_source(self.source, items=[self.item("financial", f"{self.year}年度財務報告")])
        self.assertFalse(OrgDocument.objects.get().also_report)

    def test_same_file_said_to_be_work_becomes_combined(self):
        run_source(self.source, items=[self.item("financial", f"{self.year}年度財務報告")])
        run_source(self.source, items=[self.item("work", f"{self.year}年度工作報告")])  # 組織在工具包說這份也是工作報告
        d = OrgDocument.objects.get()
        self.assertEqual((d.kind, d.also_report), ("financial", True))
        run_source(self.source, items=[self.item("financial", f"{self.year}年度財務報告 v2")])  # 下次爬到同一份財報
        self.assertTrue(OrgDocument.objects.get().also_report)


class DriveSameFileTests(TestCase):
    """LK-206：同一個雲端檔案網址寫法不同（?usp=sharing、人工補的 /view）寫入時只留一筆。"""

    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite")
        self.org = Organization.objects.create(ubn=UBN, name="財團法人開放文化基金會", website="https://ocf.tw/")
        self.year = period.today().year - 1911 - 1

    def item(self, url, kind="financial", title=None):
        return Item("document", UBN, {"year": self.year, "doc_kind": kind, "title": title or f"【{self.year}年度】公開工作報告及財務報表",
                                      "url": url, "found_on": "https://blog.ocf.tw/2025/07/113.html"},
                    source_url="https://blog.ocf.tw/2025/07/113.html", external_id=url[-20:])

    def test_manual_view_url_matches_crawled(self):
        manual = "https://drive.google.com/file/d/1uVf1u6jm6S0dQU6VTfhgS8gArswEgWKy/view"
        OrgDocument.objects.create(organization=self.org, year=self.year, kind="financial", also_report=True,
                                   title=f"【{self.year}年度】公開工作報告及財務報表", url=manual, source_name="人工")
        run_source(self.source, items=[self.item(manual)])
        self.assertEqual(OrgDocument.objects.count(), 1)

    def test_old_usp_url_merged_into_canonical(self):
        old = "https://drive.google.com/file/d/K9/view?usp=sharing"
        run_source(self.source, items=[self.item(old, kind="work", title=f"{self.year}《報導者》影響力報告")])
        run_source(self.source, items=[self.item("https://drive.google.com/file/d/K9/view", kind="work",
                                                 title=f"{self.year}《報導者》影響力報告")])
        d = OrgDocument.objects.get()
        self.assertEqual(d.url, "https://drive.google.com/file/d/K9/view")
        self.assertEqual(d.kind, "work")

    def test_web_report_trailing_slash_same(self):
        OrgDocument.objects.create(organization=self.org, year=self.year, kind="work", title="開放文化基金會 2024 成果報告",
                                   url="https://ocf.tw/p/2024/", source_name="人工")
        run_source(self.source, items=[self.item("https://ocf.tw/p/2024", kind="work", title="2024 年成果報告")])
        self.assertEqual(list(OrgDocument.objects.values_list("url", flat=True)), ["https://ocf.tw/p/2024"])

    def test_other_file_not_merged(self):
        run_source(self.source, items=[self.item("https://drive.google.com/file/d/K9/view")])
        run_source(self.source, items=[self.item("https://drive.google.com/file/d/K99/view")])
        self.assertEqual(OrgDocument.objects.count(), 2)


class SiteUnreadableTests(TestCase):
    """官網無法自動讀取的標記（LK-146）：爬蟲回報就記原因與日期、讀得到就清掉；前台只拿到原因代碼，層級不變。"""

    def setUp(self):
        self.org = Organization.objects.create(ubn="52628812", name="家扶", website="https://www.ccf.org.tw/about/x")
        OrgSiteCheck.objects.create(ubn="52628812", website=self.org.website, checked_at="2026-01-01T00:00Z")

    def test_record_and_clear(self):
        orgsite_targets.record_site_status("52628812", "blocked")
        check = OrgSiteCheck.objects.get(ubn="52628812")
        self.assertEqual(check.unreadable, "blocked")
        self.assertIsNotNone(check.unreadable_at)
        orgsite_targets.record_site_status("52628812", "")
        check.refresh_from_db()
        self.assertEqual((check.unreadable, check.unreadable_at), ("", None))

    def test_options_pass_callback(self):
        source = CrawlerSource.objects.get(key="orgsite")
        self.assertIs(orgsite_targets.options(source)["site_status"], orgsite_targets.record_site_status)

    def test_api_field_and_levels_unchanged(self):
        before = self.client.get("/api/orgs/52628812").json()
        self.assertEqual(before["site_unreadable"], "")
        orgsite_targets.record_site_status("52628812", "blocked")
        after = self.client.get("/api/orgs/52628812").json()
        self.assertEqual(after["site_unreadable"], "blocked")
        self.assertEqual(after["levels"], before["levels"])
        self.assertEqual(after["disclosure_level"], before["disclosure_level"])

    def test_no_website_means_no_flag(self):
        orgsite_targets.record_site_status("52628812", "blocked")
        Organization.objects.filter(ubn="52628812").update(website="")
        self.assertEqual(self.client.get("/api/orgs/52628812").json()["site_unreadable"], "")


class ReadBacklogTests(TestCase):
    """LK-218：積壓的報告（沒數字的組織先、新年度先）、讀過沒讀出數字的不再讀、下載網址記 file_url、執行紀錄統計。"""

    def setUp(self):
        self.y = period.since_roc_year() + 3
        self.a = Organization.objects.create(ubn="11111111", name="甲", website="https://a.example.org/")
        self.b = Organization.objects.create(ubn="22222222", name="乙", website="https://b.example.org/")
        FinancialYear.objects.create(organization=self.a, year=self.y - 2, total_revenue=1)  # 甲已有數字

    def add(self, org, year, n, kind="financial", **kw):
        return OrgDocument.objects.create(organization=org, year=year, kind=kind, title=f"{year}年度財務報告",
                                          url=kw.pop("url", f"https://x.example.org/{n}.pdf"), **kw)

    def test_order_no_numbers_first_then_newest_year(self):
        self.add(self.a, self.y, "a1")
        self.add(self.b, self.y - 1, "b1")
        self.add(self.b, self.y, "b2")
        got = [(ubn, d.year) for ubn, d in orgsite_targets.backlog(set(), set())]
        self.assertEqual(got, [("22222222", self.y), ("22222222", self.y - 1), ("11111111", self.y)])

    def test_skips_web_pages_work_old_years_and_only(self):
        self.add(self.b, self.y, "w", url="https://b.example.org/report/2025")  # 網頁報告，沒有檔
        self.add(self.b, self.y - 1, "dl", url="https://b.example.org/download/9",
                 file_url="https://b.example.org/download/9")  # 確認過是 PDF 的下載網址
        self.add(self.b, self.y - 2, "wk", kind="work")
        self.add(self.b, period.since_roc_year() - 1, "old")
        got = [(d.year, d.read_url) for _, d in orgsite_targets.backlog(set(), set())]
        self.assertEqual(got, [(self.y - 1, "https://b.example.org/download/9")])
        self.add(self.a, self.y, "a1")
        self.assertEqual([u for u, _ in orgsite_targets.backlog(set(), set(), only=["11111111"])], ["11111111"])

    def test_empty_doc_dropped_before_pick_seen_after(self):
        self.add(self.b, self.y, "fin")
        self.add(self.b, self.y, "ann", kind="annual")
        self.add(self.b, self.y - 1, "fin2")
        self.add(self.b, self.y - 1, "ann2", kind="annual")
        fin_url, fin2 = "https://x.example.org/fin.pdf", "https://x.example.org/fin2.pdf"
        got = [d.url for _, d in orgsite_targets.backlog({fin_url, fin2}, {fin_url})]
        # 今年的財報沒讀出數字 → 改讀年報；去年的財報讀出過 → 那年不再讀
        self.assertEqual(got, ["https://x.example.org/ann.pdf"])

    def test_record_read_and_seen(self):
        source = CrawlerSource.objects.get(key="orgsite")
        orgsite_targets.record_read("22222222", "https://x.example.org/e.pdf", "empty")
        orgsite_targets.record_read("22222222", "https://x.example.org/e.pdf", "empty")
        self.assertEqual(orgsite_targets.empty_docs(), {"https://x.example.org/e.pdf"})
        self.assertIn("https://x.example.org/e.pdf", orgsite_targets.seen_docs(source))

    def record(self, ubn, url, year, status="auto", note="", source="orgsite"):
        return CrawlRecord.objects.create(source=CrawlerSource.objects.get(key=source), kind="financial", ubn=ubn, status=status,
                                          review_note=note, content_hash=f"{ubn}{url}{year}{status}",
                                          payload={"year": year, "document_url": url, "total_revenue": 1})

    def test_not_whole_report_only_blocks_that_organization(self):
        """LK-323：範圍或期間不合只對這個組織不採用；共用官網時，同一份檔可能是另一個組織自己的財報。"""
        source, url = CrawlerSource.objects.get(key="orgsite"), "https://x.example.org/shared.pdf"
        orgsite_targets.record_read("11111111", url, "partial", "別的單位的報告：乙")
        self.assertEqual(orgsite_targets.empty_docs(), set())
        self.assertNotIn(url, orgsite_targets.seen_docs(source))
        self.assertEqual(orgsite_targets.read_years(source), {"11111111": {url: set()}})
        self.assertEqual(orgsite_targets.read_options()["empty_docs"], {url})  # 社會局平台一份檔只屬於一家：不再下載
        self.add(self.a, self.y, "shared")
        self.add(self.b, self.y, "shared", url=url)
        got = [u for u, _ in orgsite_targets.backlog(set(), set(), read=orgsite_targets.read_years(source))]
        self.assertEqual(got, ["22222222"])
        orgsite_targets.record_read("22222222", url, "partial", "不滿一年")
        orgsite_targets.record_read("22222222", url, "partial", "單一專案或勸募活動的報告")  # 同組織同網址只留一筆
        self.assertEqual(list(ReportReadAttempt.objects.order_by("ubn").values_list("ubn", "note")),
                         [("11111111", "別的單位的報告：乙"), ("22222222", "單一專案或勸募活動的報告")])

    def test_rejected_report_blocks_only_that_organization(self):
        """管理員退回的：這個組織改讀同一年的別份（以前那一年會一直空著），別的組織照樣可以讀那份檔。"""
        source, bad = CrawlerSource.objects.get(key="orgsite"), "https://x.example.org/bad.pdf"
        self.record("22222222", bad, self.y, status="rejected", note="這是據點的報告")
        self.assertNotIn(bad, orgsite_targets.seen_docs(source))
        self.assertEqual(orgsite_targets.read_years(source)["22222222"], {bad: set()})
        self.add(self.b, self.y, "bad")
        self.add(self.b, self.y, "whole")
        got = [d.url for _, d in orgsite_targets.backlog(orgsite_targets.seen_docs(source), set(), read=orgsite_targets.read_years(source))]
        self.assertEqual(got, ["https://x.example.org/whole.pdf"])
        # 退回過、後來又核准同一份：算讀過
        self.record("22222222", bad, self.y, status="approved")
        self.assertEqual(orgsite_targets.read_years(source)["22222222"], {bad: {self.y}})
        self.assertIn(bad, orgsite_targets.seen_docs(source))

    def test_other_source_reading_nothing_is_not_a_rejection(self):
        """自律聯盟的影像辨識讀不到數字而自動略過：官網這邊還是可以請 Claude 讀同一份。"""
        source, url = CrawlerSource.objects.get(key="orgsite"), "https://x.example.org/scan.pdf"
        self.record("22222222", url, self.y, status="rejected", note="自動略過：報告裡沒有讀到任何數字", source="twnpos")
        self.assertEqual(orgsite_targets.read_years(source), {})
        self.record("22222222", url, self.y, status="rejected", note="自動略過：報告裡沒有讀到任何數字")
        self.assertEqual(orgsite_targets.read_years(source), {"22222222": {url: set()}})

    def test_same_year_already_read_is_not_in_backlog(self):
        source = CrawlerSource.objects.get(key="orgsite")
        self.add(self.b, self.y, "first")
        self.add(self.b, self.y, "read")
        self.record("22222222", "https://x.example.org/read.pdf", self.y)
        seen, read = orgsite_targets.seen_docs(source), orgsite_targets.read_years(source)
        self.assertEqual(orgsite_targets.backlog(seen, set(), read=read), [])
        self.assertTrue(orgsite_targets.backlog(seen, set()))  # 不看讀過哪幾年（以前）：又讀一份、蓋掉

    def test_same_year_reports_all_listed_together(self):
        """LK-329：哪一份能打開要看過規則檔才知道，同一年的都排進去、排在一起；讀過沒數字的、不採用的還是先拿掉。"""
        self.add(self.b, self.y, "ann", kind="annual")
        self.add(self.a, self.y, "a1")
        self.add(self.b, self.y - 1, "old")
        self.add(self.b, self.y, "fin")
        self.add(self.b, self.y, "empty")
        self.add(self.b, self.y, "branch")
        read = {"22222222": {"https://x.example.org/branch.pdf": set()}}
        got = [(u, d.url.rsplit("/", 1)[1]) for u, d in orgsite_targets.backlog(set(), {"https://x.example.org/empty.pdf"}, read=read)]
        self.assertEqual(got, [("22222222", "ann.pdf"), ("22222222", "fin.pdf"), ("22222222", "old.pdf"), ("11111111", "a1.pdf")])

    def test_settled_years_not_in_backlog(self):
        for org in (self.a, self.b):
            for i in range(3):
                self.add(org, self.y - i, f"{org.ubn}-{i}")
        FinancialYear.objects.all().delete()
        fy = FinancialYear.objects.create
        fy(organization=self.a, year=self.y, total_revenue=5, method="official")
        fy(organization=self.a, year=self.y - 1, method="official", document_url="https://x.example.org/link.pdf")  # 只有連結：還是要讀
        fy(organization=self.a, year=self.y - 2, method="ai", total_revenue=5)
        fy(organization=self.b, year=self.y, method="manual", locked=True, total_revenue=5)
        fy(organization=self.b, year=self.y - 1, locked=True)  # 鎖定了但沒有數字：爬蟲不讀，但要看規則檔准不准（LK-329）
        settled = orgsite_targets.settled_years()
        self.assertEqual(settled, {("11111111", self.y), ("22222222", self.y)})
        self.assertEqual(orgsite_targets.blank_locked_years(), {("22222222", self.y - 1)})
        got = {(u, d.year) for u, d in orgsite_targets.backlog(set(), set(), settled=settled)}
        self.assertEqual(got, {("11111111", self.y - 1), ("11111111", self.y - 2), ("22222222", self.y - 1), ("22222222", self.y - 2)})

    def test_org_name_with_aliases(self):
        self.assertEqual(orgsite_targets.org_name("99999999"), "")
        self.assertEqual(orgsite_targets.org_name("11111111"), "甲")
        OrgAlias.objects.create(organization=self.a, name="某募款計畫", source="search_ai")  # AI 從搜尋字判讀的不帶
        for i in range(7):
            OrgAlias.objects.create(organization=self.a, name=f"舊名{i}", source="former_name")
        self.assertEqual(orgsite_targets.org_name("11111111"), "甲（又稱：舊名0、舊名1、舊名2、舊名3、舊名4）")

    @override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN="")
    def test_options_without_extractor_has_empty_backlog(self):
        self.add(self.b, self.y, "b1")
        opts = orgsite_targets.options(CrawlerSource.objects.get(key="orgsite"))
        self.assertEqual(opts["backlog"], [])
        self.assertIs(opts["on_read"], orgsite_targets.record_read)
        self.assertEqual(opts["read_stats"]["read"], 0)

    def test_run_note_with_stats(self):
        note = orgsite_targets.skipped_note({"skipped_docs": [0], "read_stats": {
            "read": 12, "found": 9, "empty": 2, "error": 1, "download_failed": 3}})
        self.assertEqual(note, "讀報告數字 12 份：讀出 9、沒讀出數字 2、讀取失敗 1、下載失敗 3")
        note = orgsite_targets.skipped_note({"read_stats": {"read": 5, "found": 2, "empty": 0, "partial": 3}})
        self.assertEqual(note, "讀報告數字 5 份：讀出 2、沒讀出數字 0、範圍或期間不合 3")
        self.assertEqual(orgsite_targets.skipped_note({"skipped_docs": [0], "read_stats": {"read": 0}}), "")
        self.assertEqual(orgsite_targets.skipped_note({"read_stats": {"read": 0, "later": 4}}), "規則檔讀不到、先不打開 4 份")
        note = orgsite_targets.skipped_note({"read_stats": {"read": 5, "found": 5, "empty": 0, "download_failed": 1, "later": 4}})
        self.assertEqual(note, "讀報告數字 5 份：讀出 5、沒讀出數字 0、下載失敗 1、規則檔讀不到、先不打開 4 份")

    def test_document_file_url_saved_and_kept(self):
        source = CrawlerSource.objects.get(key="orgsite")
        url = "https://b.example.org/UploadURL.aspx?uid=9"
        item = Item("document", "22222222", {"year": self.y, "doc_kind": "financial", "title": "財務報表", "url": url,
                                             "found_on": "https://b.example.org/", "file_url": url},
                    source_url="https://b.example.org/", external_id="dl9")
        run_source(source, items=[item])
        self.assertEqual(OrgDocument.objects.get(url=url).file_url, url)
        again = Item("document", "22222222", {"year": self.y, "doc_kind": "financial", "title": "財務報表 ", "url": url,
                                              "found_on": "https://b.example.org/"},
                     source_url="https://b.example.org/", external_id="dl9")
        run_source(source, items=[again])
        self.assertEqual(OrgDocument.objects.get(url=url).file_url, url)  # 這次沒找到檔不清掉
        body = self.client.get("/api/orgs/22222222").json()
        self.assertNotIn("file_url", body["documents"][0])  # 前台不多出欄位

    def test_crawl_reads_backlog_and_records_empty(self):
        """從頭到尾：積壓的報告讀過沒讀出數字 → 記下來、執行紀錄寫統計；下次不再排進積壓清單。"""
        self.add(self.b, self.y, "e")
        source = CrawlerSource.objects.get(key="orgsite")

        class Client:
            def get(self, url, **kw):
                from types import SimpleNamespace
                return SimpleNamespace(content=b"%PDF-1 x", headers={}, url=url, text="")

            def close(self):
                pass

        def ex(pdf, year, title, org):
            return None
        with mock.patch.object(orgsite_targets, "extractor", return_value=ex), \
                mock.patch.object(orgsite_targets, "targets", return_value=iter(())):
            run = run_source(source, client=Client())
        self.assertIn("沒讀出數字 1", run.note)
        self.assertEqual(orgsite_targets.empty_docs(), {"https://x.example.org/e.pdf"})
        self.assertEqual(orgsite_targets.backlog(orgsite_targets.seen_docs(source), orgsite_targets.empty_docs()), [])
