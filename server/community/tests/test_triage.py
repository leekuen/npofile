"""資料回報與組織提交的 AI 初判（LK-277）。"""

from __future__ import annotations

import json
import tempfile
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from npofile_crawler.orgsite import ROBOTS_UNREAD

from community.models import DataReport, OrgSubmission, SubmissionTriage
from community.triage import apply as triage_apply
from community.triage import claude, fetch, service, validate
from crawling.models import CrawlerSource, CrawlRecord
from crawling.orgsite_targets import ROBOTS_NOTE
from crawling.tests.http_fakes import http_error
from orgs import period
from orgs.models import FinancialYear, OrgDocument, Organization

UBN = "20094899"
YEAR = period.since_roc_year() + 2
FIG_OK = {"total_revenue": 1000, "contributions": 600, "government_grants": 300, "other_revenue": 100,
          "total_expenses": 900, "surplus": 100, "total_assets": 5000, "total_liabilities": 1000, "net_assets": 4000}


def file_entry(no=1, **kw):
    base = {"no": no, "url": f"https://org.example.tw/report{no}.pdf", "found_on": "https://org.example.tw/info",
            "title": f"報告 {no}", "origin": "website", "from_site": True, "chain_ok": True, "path": f"files/{no:02d}.pdf",
            "kind": "PDF", "ident": "match", "other_ubns": [], "error": "", "text": "台灣人權促進會 宗旨：促進人權"}
    base.update(kw)
    return base


def cls(no=1, category="annual_financial", year=YEAR, figures=None, **kw):
    return {"no": no, "category": category, "year_roc": year, "ubn_in_file": "", "name_in_file": "", "figures": figures,
            "quote": "", **kw}


class Base(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn=UBN, name="社團法人台灣人權促進會", website="https://org.example.tw/")

    def ctx(self, files, classes, **kw):
        st = service.state(self.org, kw.pop("sub", None))
        return validate.Context(self.org, files, {c["no"]: c for c in classes}, mission_exists=st["mission"],
                                doc_urls={d["url"] for d in st["docs"].values()}, fin_years=set(st["fins"]),
                                docs=st["docs"], records=st["records"])


class CommandArgsTests(TestCase):
    def test_only_read_listed_files_no_settings_no_mcp(self):
        a = claude.args("claude", "claude-opus-5-5", ["files/01.pdf", "files/02.txt"])
        self.assertEqual(a[a.index("--tools") + 1], "Read")
        self.assertEqual(a[a.index("--allowedTools") + 1], "Read(./files/01.pdf),Read(./files/02.txt)")
        self.assertIn("--strict-mcp-config", a)
        self.assertEqual(a[a.index("--setting-sources") + 1], "")
        self.assertIn("--no-session-persistence", a)
        self.assertNotIn("*", a[a.index("--allowedTools") + 1])
        schema = json.loads(a[a.index("--json-schema") + 1])
        self.assertIn("injection_suspected", schema["required"])

    def test_runs_in_folder_with_filtered_env(self):
        seen = {}

        def runner(args, **kw):
            seen.update(kw)
            return mock.Mock(returncode=0, stdout=json.dumps({"structured_output": {"files": [], "actions": []}}),
                             stderr="")

        with mock.patch.dict("os.environ", {"SECRET_KEY": "x", "DATABASE_URL": "y", "PATH": "/bin"}):
            claude.run("claude", "m", 10, Path("/tmp/x"), ["files/01.pdf"], "p", runner=runner)
        self.assertEqual(seen["cwd"], str(Path("/tmp/x")))
        self.assertNotIn("SECRET_KEY", seen["env"])
        self.assertNotIn("DATABASE_URL", seen["env"])

    def test_bad_output_is_error(self):
        runner = lambda *a, **k: mock.Mock(returncode=0, stdout="not json", stderr="")  # noqa: E731
        with self.assertRaises(claude.TriageError):
            claude.run("claude", "m", 10, Path("."), [], "p", runner=runner)


class FetchTests(Base):
    @override_settings(SITE_URL="https://npofile.tw")
    def test_report_urls_skip_own_site_max_three(self):
        msg = "見 https://npofile.tw/orgs/1 與 https://a.tw/1.pdf、https://b.tw/x https://c.tw/y https://d.tw/z"
        self.assertEqual(fetch.report_urls(msg), ["https://a.tw/1.pdf", "https://b.tw/x", "https://c.tw/y"])

    def test_internal_urls_are_never_requested(self):
        client = mock.Mock()
        with tempfile.TemporaryDirectory() as tmp:
            col = fetch.Collector(Path(tmp), self.org, client, 8, set())
            for url in ("http://127.0.0.1/a.pdf", "http://10.0.0.5/x", "http://169.254.169.254/latest/meta-data/"):
                col.add_url(url, "report")
        client.get.assert_not_called()
        client.request.assert_not_called()
        self.assertTrue(all(f["error"].startswith("讀不到") for f in col.files))

    def test_drive_fallback_only_without_a_key(self):
        """LK-337：有雲端硬碟金鑰時，下載不到也不改用舊的下載網址；沒設金鑰照舊。"""
        url = "https://drive.google.com/file/d/1PCjZCfi01ZCTmwDKlndQJ4fAbIWNWH4X/view"
        for key, tried in (("test-key", False), ("", True)):
            client = mock.Mock()
            client.get.return_value = SimpleNamespace(content=b"%PDF-1.4")
            with mock.patch.dict("os.environ", {"GOOGLE_DRIVE_API_KEY": key}), \
                    mock.patch.object(fetch.orgsite, "download_pdf", return_value=None):
                body = fetch.download_pdf(client, url)
            self.assertEqual((client.get.called, body), (tried, b"%PDF-1.4" if tried else None))

    def gather(self, pages, rules="/files/", moved=None, **kw):
        """假連線：網址 → 內容，沒列的當作 404；moved：轉到哪裡。回傳（檔案清單 {網址: 說明}, 連過哪些檔）。"""
        opened = []
        pages = {"https://org.example.tw/robots.txt": f"User-agent: *\n\nDisallow: {rules}\n", **pages}

        def get(url, **_):
            opened.append(url)
            url = (moved or {}).get(url, url)
            if url not in pages:
                raise http_error(url)
            body = pages[url]
            if isinstance(body, Exception):
                raise body
            text = body if isinstance(body, str) else ""
            return SimpleNamespace(url=url, text=text, content=text.encode() or body, headers={"content-type": "text/html"})

        client = SimpleNamespace(get=get, request=lambda method, url, **k: get(url, **k))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fetch, "check_public"), \
                mock.patch.object(fetch, "pdf_text", return_value=""):
            col = fetch.gather(Path(tmp), self.org, client, **kw)
        return {f["url"]: f["error"] for f in col.files}, [u for u in opened if "/files/" in u]

    def test_url_in_report_follows_the_rules(self):
        """LK-329：訪客回報貼的檔，網站規則檔不准程式打開的不開，寫明請人工看；准的照開。"""
        url = "https://org.example.tw/files/a.pdf"
        for rules, error, opened in (("/files/", ROBOTS_NOTE, []), ("/private/", "", [url])):
            got = self.gather({url: b"%PDF-1"}, rules, report_message=f"見 {url}")
            self.assertEqual(got, ({url: error}, opened), rules)

    def test_unread_rules_file_is_not_called_off_limits(self):
        """LK-338：這次讀不到規則檔：訪客回報貼的檔、頁上找到的檔都不開，說明寫讀不到；組織送的那一個照開。"""
        url, page = "https://org.example.tw/files/a.pdf", "https://org.example.tw/files/list"
        down = {"https://org.example.tw/robots.txt": http_error("https://org.example.tw/robots.txt", 503)}
        self.assertEqual(self.gather({**down, url: b"%PDF-1"}, report_message=f"見 {url}"), ({url: ROBOTS_UNREAD}, []))
        files, opened = self.gather({**down, url: b"%PDF-1", page: f'<html><a href="{url}">{YEAR}年度財務報告</a></html>'},
                                    submission_url=page)
        self.assertEqual((files, set(opened)), ({page: "", url: ROBOTS_UNREAD}, {page}))

    def test_submitted_url_opens_but_files_found_from_it_follow_the_rules(self):
        """LK-329：組織送的那一個網址照開；從那頁、從登記官網找到的檔照規則檔走。"""
        page, on_page, on_site = (f"https://org.example.tw/files/{n}" for n in ("list", "p.pdf", "s.pdf"))
        links = {page: f'<html><a href="{on_page}">{YEAR}年度財務報告</a></html>',
                 "https://org.example.tw/": f'<html><a href="{on_site}">{YEAR - 1}年度財務報告</a></html>'}
        files, opened = self.gather({**links, on_page: b"%PDF-1", on_site: b"%PDF-1"}, submission_url=page)
        self.assertEqual(files, {page: "", on_page: ROBOTS_NOTE, on_site: ROBOTS_NOTE})
        self.assertEqual(set(opened), {page})
        pdf = "https://org.example.tw/files/direct.pdf"
        files, opened = self.gather({pdf: b"%PDF-1"}, submission_url=pdf)
        self.assertEqual((files, opened), ({pdf: ""}, [pdf]))
        short = "https://org.example.tw/r/1"  # 送來的網址轉到不准的那一頁：那一頁照開，頁上的檔照規則檔走
        files, opened = self.gather(links, moved={short: page}, submission_url=short)
        self.assertEqual(files, {short: "", on_page: ROBOTS_NOTE, on_site: ROBOTS_NOTE})
        self.assertEqual(set(opened), {page})

    def test_identify(self):
        self.assertEqual(fetch.identify("x" * 120 + "統一編號：20094899", self.org)[0], "match")
        self.assertEqual(fetch.identify("x" * 120 + "社團法人臺灣人權促進會", self.org)[0], "match")
        self.assertEqual(fetch.identify("x" * 120 + "統一編號：12345678", self.org), ("other_ubn", ["12345678"]))
        self.assertEqual(fetch.identify("x" * 120, self.org)[0], "no_match")
        self.assertEqual(fetch.identify("", self.org)[0], "no_text")


class ValidateTests(Base):
    def check(self, action, files=None, classes=None, **kw):
        return validate.check(action, self.ctx(files or [file_entry()], classes or [cls(figures=FIG_OK)], **kw))

    def test_sum_checks(self):
        self.assertEqual([c["ok"] for c in validate.sum_checks(FIG_OK)], [True, True, True])
        self.assertFalse(validate.figures_ok({**FIG_OK, "surplus": 50})[0])
        self.assertFalse(validate.figures_ok({"total_revenue": 1})[0])  # 收支那條驗不了

    def test_add_financial_ok(self):
        ok, why = self.check({"type": "add_financial", "file_no": 1})
        self.assertEqual(why, "")
        self.assertEqual(ok["year"], YEAR)
        self.assertEqual(ok["figures"]["total_revenue"], 1000)

    def test_add_financial_rules(self):
        held = lambda **kw: self.check({"type": "add_financial", "file_no": 1}, **kw)[1]  # noqa: E731
        self.assertIn("不滿一年", held(classes=[cls(category="partial_year", figures=FIG_OK)]))
        self.assertIn("勸募專案", held(classes=[cls(category="project_fund", figures=FIG_OK)]))
        self.assertIn("加總對不上", held(classes=[cls(figures={**FIG_OK, "net_assets": 1})]))
        self.assertIn("別的統編", held(files=[file_entry(ident="other_ubn", other_ubns=["12345678"])]))
        FinancialYear.objects.create(organization=self.org, year=YEAR, method=FinancialYear.Method.OFFICIAL)
        self.assertIn("不覆蓋", held())

    def test_add_document(self):
        ok, _ = self.check({"type": "add_document", "file_no": 1}, classes=[cls(category="combined")])
        self.assertEqual((ok["doc_kind"], ok["also_report"]), ("financial", True))
        ok, _ = self.check({"type": "add_document", "file_no": 1}, classes=[cls(category="project_fund")])
        self.assertEqual(ok["doc_kind"], "work")  # 勸募專案報告歸成果報告
        _, why = self.check({"type": "add_document", "file_no": 1}, classes=[cls(category="donor_list")])
        self.assertIn("名冊", why)
        _, why = self.check({"type": "add_document", "file_no": 1},
                            files=[file_entry(chain_ok=False, from_site=False, origin="report")])
        self.assertIn("連出去", why)
        _, why = self.check({"type": "add_document", "file_no": 9})
        self.assertIn("檔號", why)

    def test_scanned_file_needs_site_and_matching_ubn(self):
        scanned = file_entry(ident="no_text", text="")
        ok, _ = self.check({"type": "add_document", "file_no": 1}, files=[scanned],
                           classes=[cls(ubn_in_file=UBN)])
        self.assertIsNotNone(ok)
        _, why = self.check({"type": "add_document", "file_no": 1}, files=[scanned], classes=[cls()])
        self.assertIn("掃描檔", why)
        _, why = self.check({"type": "add_document", "file_no": 1},
                            files=[file_entry(ident="no_text", text="", from_site=False, origin="submission")],
                            classes=[cls(ubn_in_file=UBN)])
        self.assertIn("登記官網", why)

    def test_set_field(self):
        self.org.phone = ""
        self.org.save()
        f = file_entry(text="電話 02-1234-5678 台灣人權促進會")
        ok, _ = self.check({"type": "set_field", "field": "phone", "value": "02-1234-5678", "file_no": 1}, files=[f])
        self.assertIsNotNone(ok)
        _, why = self.check({"type": "set_field", "field": "phone", "value": "02-9999", "file_no": 1}, files=[f])
        self.assertIn("找不到原文", why)
        self.org.locked_fields = ["phone"]
        self.org.save()
        _, why = self.check({"type": "set_field", "field": "phone", "value": "02-1234-5678", "file_no": 1}, files=[f])
        self.assertIn("鎖定", why)
        self.org.website = ""
        self.org.save()
        _, why = self.check({"type": "set_field", "field": "website", "value": "https://org.example.tw", "file_no": 1},
                            files=[file_entry(text="https://org.example.tw")])
        self.assertIn("只列建議", why)

    def test_fix_document_not_government(self):
        gov = OrgDocument.objects.create(organization=self.org, year=YEAR, kind="financial", title="決算",
                                         url="https://gov.example/1.pdf", source_name="衛生福利部社會及家庭署")
        mine = OrgDocument.objects.create(organization=self.org, year=YEAR, kind="financial", title="年報",
                                          url="https://org.example.tw/a.pdf", source_name="組織官網")
        _, why = self.check({"type": "fix_document", "document_id": gov.pk, "year": YEAR, "doc_kind": "annual"})
        self.assertIn("政府", why)
        ok, _ = self.check({"type": "fix_document", "document_id": mine.pk, "year": YEAR, "doc_kind": "annual"})
        self.assertIsNotNone(ok)

    def test_unknown_action_and_other_org_record(self):
        _, why = self.check({"type": "delete_org"})
        self.assertIn("不在", why)
        _, why = self.check({"type": "reject_record", "record_id": 999})
        self.assertIn("不是這筆提交", why)


class QueueTests(Base):
    def report(self, kind=DataReport.Kind.MISSING, org=True):
        return DataReport.objects.create(organization=self.org if org else None, kind=kind, message="少了 111 年財報")

    @override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN="tok")
    def test_token_only_runs_only_admin_requested(self):
        r = self.report()
        t = SubmissionTriage.objects.get(report=r)  # 送出當下建一筆排隊中的（backend 看不到金鑰）
        self.assertFalse(t.requested)
        self.assertIsNone(service.claim())  # 只有訂閱權杖：沒按過的不跑
        service.enqueue(r)  # 管理員按「請 Claude 初判」
        self.assertEqual(service.claim().pk, t.pk)

    @override_settings(ANTHROPIC_API_KEY="key")
    def test_api_key_runs_auto_created(self):
        r = self.report()
        self.assertIsNotNone(service.claim())
        self.assertEqual(SubmissionTriage.objects.get(report=r).status, SubmissionTriage.Status.RUNNING)

    def test_token_period_rows_not_backfilled_when_key_added(self):
        """只有訂閱權杖時進來的回報，之後設了 API 金鑰也不會被補跑。"""
        r = self.report()
        with override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN="tok"):
            self.assertIsNone(service.run_next())  # 排程這輪把自動建的收掉
        self.assertFalse(SubmissionTriage.objects.filter(report=r).exists())
        with override_settings(ANTHROPIC_API_KEY="key"):
            self.assertIsNone(service.claim())

    @override_settings(ANTHROPIC_API_KEY="key")
    def test_handled_report_not_auto_run(self):
        r = self.report()
        DataReport.objects.filter(pk=r.pk).update(handled=True)
        self.assertIsNone(service.claim())
        service.enqueue(r)  # 管理員按過就照跑
        self.assertIsNotNone(service.claim())

    def test_auto_created_except_remove_image_and_orgless(self):
        self.assertTrue(SubmissionTriage.objects.filter(report=self.report()).exists())
        self.assertFalse(SubmissionTriage.objects.filter(report=self.report(DataReport.Kind.REMOVE)).exists())
        self.assertFalse(SubmissionTriage.objects.filter(report=self.report(DataReport.Kind.IMAGE)).exists())
        self.assertFalse(SubmissionTriage.objects.filter(report=self.report(org=False)).exists())

    def test_existing_reports_never_queued(self):
        """上線前就在的回報沒有初判那一筆，排程也不會去建（〈條件確認〉第 2 列）。"""
        r = self.report()
        SubmissionTriage.objects.filter(report=r).delete()
        with override_settings(ANTHROPIC_API_KEY="key"):
            self.assertIsNone(service.claim())

    @override_settings(TRIAGE_MAX_PER_DAY=2)
    def test_daily_cap(self):
        for _ in range(3):
            service.enqueue(self.report())
        now = timezone.now()
        self.assertIsNotNone(service.claim(now))
        self.assertIsNotNone(service.claim(now))
        self.assertIsNone(service.claim(now))  # 第三筆留到隔天
        self.assertEqual(service.today_count(now), 2)
        self.assertIsNotNone(service.claim(now + timedelta(days=1)))

    def test_rerun_counts_again(self):
        t, _ = service.enqueue(self.report())
        service.claim()
        t.refresh_from_db()
        t.status = SubmissionTriage.Status.DONE
        t.save()
        service.enqueue(t.report)
        service.claim()
        self.assertEqual(service.today_count(), 2)

    def test_submission_waits_until_read(self):
        sub = OrgSubmission.objects.create(organization=self.org, url="https://org.example.tw/r.pdf", kind="financial",
                                           year=YEAR)
        service.enqueue(sub)
        self.assertIsNone(service.claim())
        sub.status = OrgSubmission.Status.READ
        sub.save()
        self.assertIsNotNone(service.claim())

    @override_settings(TRIAGE_TIMEOUT=60)
    def test_stuck_runs_recovered_then_fail_after_two(self):
        t, _ = service.enqueue(self.report())
        service.claim()
        SubmissionTriage.objects.filter(pk=t.pk).update(started_at=timezone.now() - timedelta(hours=1))
        service.recover_stuck()
        t.refresh_from_db()
        self.assertEqual(t.status, SubmissionTriage.Status.QUEUED)
        service.claim()
        SubmissionTriage.objects.filter(pk=t.pk).update(started_at=timezone.now() - timedelta(hours=1))
        service.recover_stuck()
        t.refresh_from_db()
        self.assertEqual(t.status, SubmissionTriage.Status.FAILED)
        self.assertEqual(t.report.handled, False)  # 照舊人工處理


def fake_gather(files):
    def gather(folder, org, client, **kw):
        col = mock.Mock(problems=[])
        col.files = [dict(f) for f in files]
        return col
    return gather


class RunAndApplyTests(Base):
    def setUp(self):
        super().setUp()
        self.report = DataReport.objects.create(organization=self.org, kind=DataReport.Kind.MISSING,
                                                message="官網有 111 年財報")
        self.admin = get_user_model().objects.create_superuser("boss", "b@example.com", "pw-123456-x")

    def run_triage(self, raw, files=None):
        t, _ = service.enqueue(self.report)
        service.claim()
        t.refresh_from_db()
        out = json.dumps({"structured_output": raw})
        runner = lambda *a, **k: mock.Mock(returncode=0, stdout=out, stderr="")  # noqa: E731
        with mock.patch.object(service.fetch, "gather", fake_gather(files or [file_entry()])), \
                mock.patch.object(service.ai, "claude_cli", return_value="claude"):
            service.run_one(t, runner=runner, client_factory=lambda: mock.MagicMock())
        t.refresh_from_db()
        return t

    def raw(self, actions, injection=False, category="annual_financial"):
        return {"files": [cls(category=category, figures=FIG_OK)], "verdict": "fill", "reason": "<script>x</script>",
                "actions": actions, "note_draft": "補了 111 年財報", "injection_suspected": injection,
                "injection_detail": "檔 1 第 3 頁" if injection else ""}

    def test_run_then_apply_once(self):
        t = self.run_triage(self.raw([
            {"type": "add_document", "file_no": 1}, {"type": "add_financial", "file_no": 1},
            {"type": "set_field", "field": "website", "value": "https://evil.example", "file_no": 1},
        ]))
        self.assertEqual(t.status, SubmissionTriage.Status.DONE)
        self.assertEqual(len(t.actions_ok), 2)
        self.assertEqual(len(t.actions_held), 1)
        self.assertNotIn("text", t.files[0])  # 檔案內文不存
        done, skipped = triage_apply.apply(t.pk, {0, 1}, self.admin)
        self.assertEqual((len(done), skipped), (2, []))
        fy = FinancialYear.objects.get(organization=self.org, year=YEAR)
        self.assertEqual((fy.method, fy.locked, fy.total_revenue), ("manual", True, 1000))
        self.assertTrue(OrgDocument.objects.filter(organization=self.org, url=file_entry()["url"]).exists())
        self.report.refresh_from_db()
        self.assertTrue(self.report.handled)
        # 有一項只列建議（填官網）：處理備註照實際做了什麼寫，不用 Claude 的草稿
        self.assertTrue(self.report.handled_note.startswith("AI 初判套用："))
        self.assertIn("沒套用（人工處理）：填官網", self.report.handled_note)
        with self.assertRaises(triage_apply.NotApplicable):  # 雙擊不會寫兩次
            triage_apply.apply(t.pk, {0, 1}, self.admin)
        self.assertEqual(FinancialYear.objects.filter(organization=self.org).count(), 1)

    def test_apply_rechecks_current_state(self):
        t = self.run_triage(self.raw([{"type": "add_financial", "file_no": 1}]))
        FinancialYear.objects.create(organization=self.org, year=YEAR, method=FinancialYear.Method.OFFICIAL,
                                     total_revenue=5)
        done, skipped = triage_apply.apply(t.pk, {0}, self.admin)
        self.assertEqual(done, [])
        self.assertEqual(len(skipped), 1)
        self.assertEqual(FinancialYear.objects.get(organization=self.org, year=YEAR).total_revenue, 5)

    def test_admin_panel_escapes_and_warns(self):
        self.run_triage(self.raw([{"type": "add_document", "file_no": 1}], injection=True))
        self.client.force_login(self.admin)
        html = self.client.get(reverse("admin:community_datareport_change", args=[self.report.pk])).content.decode()
        self.assertIn("疑似藏了要 Claude 做事的指令", html)
        self.assertNotIn("<script>x</script>", html)
        self.assertIn("照建議套用勾選的項目", html)

    def test_non_admin_cannot_apply_or_run(self):
        t = self.run_triage(self.raw([{"type": "add_document", "file_no": 1}]))
        staff = get_user_model().objects.create_user("helper", "h@example.com", "pw-123456-x", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="view_datareport"))
        self.client.force_login(staff)
        url = reverse("admin:community_datareport_triage_apply", args=[self.report.pk])
        self.assertEqual(self.client.post(url, {"triage_action": ["0"]}).status_code, 403)
        self.client.logout()
        r = self.client.post(url, {"triage_action": ["0"]})
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login/", r["Location"])
        t.refresh_from_db()
        self.assertEqual(t.status, SubmissionTriage.Status.DONE)

    def test_apply_via_admin_get_not_allowed(self):
        self.run_triage(self.raw([{"type": "add_document", "file_no": 1}]))
        self.client.force_login(self.admin)
        url = reverse("admin:community_datareport_triage_apply", args=[self.report.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        r = self.client.post(url, {"triage_action": ["0"]})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(OrgDocument.objects.filter(organization=self.org).exists())

    def test_submission_records_marked(self):
        src = CrawlerSource.objects.create(key="org_submit", name="組織提供", auto_approve=False, enabled=False)
        sub = OrgSubmission.objects.create(organization=self.org, url="https://org.example.tw/r.pdf", kind="financial",
                                           year=YEAR, status=OrgSubmission.Status.READ)
        url = file_entry()["url"]
        rec = CrawlRecord.objects.create(source=src, kind="document", ubn=UBN, payload={"url": url, "year": YEAR,
                                         "doc_kind": "financial", "title": "x"}, content_hash="h",
                                         review_note=f"組織提供 #{sub.pk}（財務報告 {YEAR} 年度）")
        other = CrawlRecord.objects.create(source=src, kind="document", ubn=UBN, payload={"url": "https://x/y.pdf"},
                                           content_hash="h2", review_note=f"組織提供 #{sub.pk}（財務報告 {YEAR} 年度）")
        t, _ = service.enqueue(sub)
        service.claim()
        t.refresh_from_db()
        raw = self.raw([{"type": "add_document", "file_no": 1}, {"type": "reject_record", "record_id": other.pk}])
        out = json.dumps({"structured_output": raw})
        with mock.patch.object(service.fetch, "gather", fake_gather([file_entry(origin="submission")])), \
                mock.patch.object(service.ai, "claude_cli", return_value="claude"):
            service.run_one(t, runner=lambda *a, **k: mock.Mock(returncode=0, stdout=out, stderr=""),
                            client_factory=lambda: mock.MagicMock())
        t.refresh_from_db()
        self.assertEqual(len(t.actions_ok), 2)
        triage_apply.apply(t.pk, {0, 1}, self.admin)
        rec.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((rec.status, other.status), ("approved", "rejected"))
        self.assertEqual(OrgDocument.objects.get(organization=self.org, url=url).source_name, "組織提供")


class SafetyTests(Base):
    def test_only_one_claude_at_a_time(self):
        r1 = DataReport.objects.create(organization=self.org, kind=DataReport.Kind.MISSING, message="a")
        r2 = DataReport.objects.create(organization=self.org, kind=DataReport.Kind.MISSING, message="b")
        service.enqueue(r1)
        service.enqueue(r2)
        service.claim()  # 第一筆還在跑
        with mock.patch.object(service, "can_run", return_value=True), \
                mock.patch.object(service, "run_one") as run_one:
            self.assertIsNone(service.run_next())
        run_one.assert_not_called()

    def test_triage_controls_outside_main_form(self):
        """在處理備註按 Enter 不能誤觸「照建議套用」：初判的按鈕與勾選框屬於另一張表單。"""
        from community.triage import admin_panel

        t, _ = service.enqueue(DataReport.objects.create(organization=self.org, kind="missing", message="x"))
        t.status, t.actions_ok = SubmissionTriage.Status.DONE, [{"id": 0, "type": "add_document", "label": "掛"}]
        t.save()
        with mock.patch.object(service, "can_run", return_value=True):
            html = admin_panel.render(t.report, "/run/", "/apply/")
        self.assertEqual(html.count('form="triage-form"'), 3)  # 套用鈕、重新初判鈕、勾選框
        admin = get_user_model().objects.create_superuser("boss2", "b2@example.com", "pw-123456-x")
        self.client.force_login(admin)
        page = self.client.get(reverse("admin:community_datareport_change", args=[t.report.pk])).content.decode()
        main_form_end = page.index("</form>", page.index('id="datareport_form"'))
        self.assertIn('<form id="triage-form"', page[main_form_end:])
