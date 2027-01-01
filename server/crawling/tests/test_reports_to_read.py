"""規則檔不准程式打開的報告（LK-329）：記下來、列在後台〈要人工看的報告〉，填了數字或標成看過就不再列。不連網。"""

from datetime import date
from types import SimpleNamespace
from unittest import mock

import httpx
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from npofile_crawler import orgsite

from crawling import orgsite_targets
from crawling.ingest import run_source
from crawling.models import CrawlerSource, ReportReadAttempt
from crawling.tests.http_fakes import http_error
from orgs import period
from orgs.models import FinancialYear, OrgDocument, Organization

UBN, SITE = "11111111", "https://npo.example.org/"
THIS_YEAR = period.today().year - 1911
LAST = THIS_YEAR - 1
SHUT = "User-agent: *\n\nDisallow: /files/\n"  # User-agent 後面空一行：以前會誤判成准
Result = ReportReadAttempt.Result


class Base(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn=UBN, name="甲基金會", website=SITE)

    def add(self, name, year=LAST, kind="financial", title="", org=None, noted=True, **kw):
        """一份報告；noted：規則檔不准，爬蟲已經記下來。"""
        org = org or self.org
        doc = OrgDocument.objects.create(organization=org, year=year, kind=kind, title=title or name, url=SITE + name, **kw)
        if noted:
            orgsite_targets.record_read(org.ubn, doc.file_url or doc.url, "robots")
        return doc

    def listed(self):
        return [(r.org_name, r.year, r.title) for r in orgsite_targets.reports_to_read().order_by("org_name", "-year")]


class RecordTests(Base):
    def test_same_value_as_crawler(self):
        self.assertEqual(Result.ROBOTS.value, orgsite.ROBOTS)

    def test_does_not_replace_a_report_that_was_read(self):
        for result in (Result.EMPTY, Result.PARTIAL):
            url = f"{SITE}{result}.pdf"
            orgsite_targets.record_read(UBN, url, result, "原因")
            orgsite_targets.record_read(UBN, url, "robots")
            row = ReportReadAttempt.objects.get(url=url)
            self.assertEqual((row.result, row.note), (result, "原因"))

    def test_reading_it_later_replaces_the_note(self):
        """網站改成准之後程式讀了：照讀的結果改寫。"""
        orgsite_targets.record_read(UBN, SITE + "a.pdf", "robots")
        orgsite_targets.record_read(UBN, SITE + "a.pdf", "empty")
        self.assertEqual(ReportReadAttempt.objects.get().result, Result.EMPTY)

    def test_never_opened_is_not_counted_as_read(self):
        """沒有打開過：規則檔改成准就要去讀，不能當成讀過。"""
        source, url = CrawlerSource.objects.get(key="orgsite"), SITE + "a.pdf"
        orgsite_targets.record_read(UBN, url, "robots")
        self.assertEqual(orgsite_targets.empty_docs(), set())
        self.assertNotIn(url, orgsite_targets.seen_docs(source))
        self.assertEqual(orgsite_targets.read_years(source), {})
        self.assertEqual(orgsite_targets.read_options()["empty_docs"], set())


class ListTests(Base):
    def test_recent_finished_years_without_numbers(self):
        since = period.since_roc_year()
        self.add("fin", LAST)
        self.add("ann", since, kind="annual")
        self.add("too-old", since - 1)
        self.add("not-over", THIS_YEAR)
        self.add("work", LAST - 1, kind="work")
        self.add("readable", LAST - 2, noted=False)  # 准的，程式自己會讀
        self.assertEqual(self.listed(), [("甲基金會", LAST, "fin"), ("甲基金會", LAST - 1, "work"), ("甲基金會", since, "ann")])

    def test_listed_once_the_year_is_over(self):
        self.add("fin", THIS_YEAR)
        self.assertEqual(self.listed(), [])
        with mock.patch.object(period, "today", return_value=date(THIS_YEAR + 1911 + 1, 1, 1)):
            self.assertEqual(self.listed(), [("甲基金會", THIS_YEAR, "fin")])

    def test_year_with_any_number_is_not_listed(self):
        self.add("a", LAST)
        self.add("b", LAST - 1)
        self.add("c", LAST - 2)
        FinancialYear.objects.create(organization=self.org, year=LAST, total_assets=0)
        empty = FinancialYear.objects.create(organization=self.org, year=LAST - 1, document_url=SITE + "b")  # 只有連結
        other = Organization.objects.create(ubn="22222222", name="乙基金會")
        FinancialYear.objects.create(organization=other, year=LAST - 2, total_revenue=5)  # 別家的數字不算
        rows = orgsite_targets.reports_to_read().order_by("-year")
        self.assertEqual([(r.title, r.financial_id) for r in rows], [("b", empty.pk), ("c", None)])

    def test_one_a_year_financial_report_first(self):
        """財報先、年報後；只有資產負債表的在同種類裡最後；多半沒有報表的（監察報告、工作報告）別份都看過了才列。"""
        names = {"wor": "年度成果報告", "audit": "年度決算監察報告書", "ann": "年報", "bs": "年度資產負債表", "ie": "年度收支決算表"}
        for name, title in names.items():
            self.add(name, title=title, kind={"wor": "work", "ann": "annual"}.get(name, "financial"))
        for name in ("ie", "bs", "ann", "audit", "wor"):
            self.assertEqual(self.listed(), [("甲基金會", LAST, names[name])])
            orgsite_targets.record_read(UBN, SITE + name, "empty")
        self.assertEqual(self.listed(), [])

    def test_matches_either_url_of_the_report(self):
        """報告有兩個網址（頁面與裡面的 PDF）時，記下來的是檔案那一個；沒有的就是報告網址，不必是 .pdf 結尾。"""
        self.add("report/1", LAST, file_url=SITE + "files/1.pdf")
        self.add("download?id=2", LAST - 1)
        self.assertEqual([r.url for r in orgsite_targets.reports_to_read().order_by("-year")],
                         [SITE + "files/1.pdf", SITE + "download?id=2"])

    def test_report_removed_from_the_organization(self):
        doc = self.add("a")
        doc.delete()
        self.assertEqual(self.listed(), [])

    def test_shared_website_lists_only_the_noted_organization(self):
        other = Organization.objects.create(ubn="22222222", name="乙基金會", website=SITE)
        self.add("a")
        self.add("a", org=other, noted=False)
        self.assertEqual(self.listed(), [("甲基金會", LAST, "a")])


class Site:
    """假的官網：網址 → 內容；沒列的當作 404。"""

    def __init__(self, pages):
        self.pages, self.requested = pages, []

    def get(self, url, **kw):
        self.requested.append(url)
        if url not in self.pages:
            raise http_error(url)
        body = self.pages[url]
        if isinstance(body, Exception):
            raise body
        text = body if isinstance(body, str) else ""
        return SimpleNamespace(url=url, text=text, content=text.encode() or body, headers={"content-type": "text/html" if text else "application/pdf"})

    def request(self, method, url, **kw):
        return self.get(url, **kw)

    def close(self):
        pass


class CrawlTests(Base):
    """從頭到尾：每晚的官網爬取。"""

    def setUp(self):
        super().setUp()
        self.source = CrawlerSource.objects.get(key="orgsite")
        links = "".join(f'<a href="/{path}">{year}年度{label}</a>' for path, year, label in (
            ("files/last.pdf", LAST, "財務報告"), ("files/before.pdf", LAST - 1, "財務報告"), ("open/before.pdf", LAST - 1, "年報")))
        self.pages = {SITE + "robots.txt": SHUT, SITE: f"<html>{links}</html>",
                      **{SITE + p: b"%PDF-1" for p in ("files/last.pdf", "files/before.pdf", "open/before.pdf")}}

    def night(self, reader=lambda pdf, year, title, org: {"year": year, "total_revenue": 1000}):
        site = Site(self.pages)
        with mock.patch.object(orgsite_targets, "extractor", return_value=reader):
            run = run_source(self.source, client=site)
        self.assertEqual(run.status, "success", run.error)
        return run, [u.removeprefix(SITE) for u in site.requested if u.endswith(".pdf")]

    def test_listed_not_opened_and_noted_in_the_run(self):
        run, opened = self.night()
        self.assertEqual(opened, ["open/before.pdf"])  # 前一年有准的年報就讀它；財報不准、不打開
        self.assertEqual(OrgDocument.objects.count(), 3)  # 三份都列在組織頁
        self.assertEqual(list(FinancialYear.objects.values_list("year", "total_revenue")), [(LAST - 1, 1000)])
        self.assertEqual(self.listed(), [("甲基金會", LAST, f"{LAST}年度財務報告")])
        self.assertIn("規則檔不准、列給人工看 1 份", run.note)

    def test_marked_as_read_does_not_come_back(self):
        self.night()
        orgsite_targets.record_read(UBN, SITE + "files/last.pdf", "empty")
        run, opened = self.night()
        self.assertEqual((opened, self.listed()), ([], []))
        self.assertNotIn("列給人工看", run.note)

    def test_site_later_allows_it(self):
        self.night()
        self.pages[SITE + "robots.txt"] = "User-agent: *\n\nDisallow: /private/\n"
        _, opened = self.night()
        self.assertEqual(sorted(opened), ["files/before.pdf", "files/last.pdf"])  # 前一年只讀過年報，財報比較正式也會讀
        self.assertTrue(FinancialYear.objects.filter(organization=self.org, year=LAST, total_revenue=1000).exists())
        self.assertEqual(self.listed(), [])

    def state(self):
        """站上的報告與數字（不看更新時間）。"""
        return (sorted(OrgDocument.objects.values_list("year", "kind", "title", "url")),
                sorted(FinancialYear.objects.values_list("year", "total_revenue", "document_url", "method")))

    def test_site_down_for_a_night_changes_nothing(self):
        """LK-338：規則檔一晚讀不到：報告、數字都不變，不列給人工看；恢復後新報告照讀。"""
        self.pages[SITE + "robots.txt"] = http_error(SITE + "robots.txt")  # 沒有規則檔：都准
        self.night()
        before = self.state()
        self.assertEqual((len(before[0]), len(before[1])), (3, 2))
        new = f'<a href="/files/new.pdf">{LAST - 2}年度財務報告</a>'
        self.pages[SITE] = self.pages[SITE].replace("</html>", new + "</html>")
        self.pages[SITE + "files/new.pdf"] = b"%PDF-1"
        for error in (http_error(SITE + "robots.txt", 500), httpx.ConnectTimeout("逾時")):
            self.pages[SITE + "robots.txt"] = error
            _, opened = self.night()
            self.assertEqual((opened, self.state(), self.listed()), ([], before, []))
        self.pages[SITE + "robots.txt"] = http_error(SITE + "robots.txt")
        _, opened = self.night()
        self.assertEqual(opened, ["files/new.pdf"])
        self.assertTrue(FinancialYear.objects.filter(year=LAST - 2, total_revenue=1000).exists())

    def test_file_host_down_does_not_read_the_other_report(self):
        """LK-338：放財報的主機規則檔讀不到：那一年不改讀年報，執行紀錄寫先不打開幾份；恢復後讀的是財報。"""
        host = "https://files.example.org/"
        self.pages.update({SITE + "robots.txt": http_error(SITE + "robots.txt"), host + "robots.txt": httpx.ReadTimeout("逾時"),
                           host + "f.pdf": b"%PDF-1", SITE + "open/a.pdf": b"%PDF-1",
                           SITE: f'<html><a href="{host}f.pdf">{LAST}年度財務報告</a><a href="/open/a.pdf">{LAST}年度年報</a></html>'})
        run, opened = self.night()
        self.assertEqual((opened, self.listed(), FinancialYear.objects.count()), ([], [], 0))
        self.assertEqual((OrgDocument.objects.count(), ReportReadAttempt.objects.count()), (2, 0))
        self.assertIn("規則檔讀不到、先不打開 1 份", run.note)
        self.pages[host + "robots.txt"] = "User-agent: *\nDisallow:\n"
        run, opened = self.night()
        self.assertEqual((opened, FinancialYear.objects.get().document_url), ([host + "f.pdf"], host + "f.pdf"))
        self.assertNotIn("先不打開", run.note)

    def test_locked_year_without_numbers_is_still_listed(self):
        """管理員鎖定、但沒有數字的年度：准的程式不讀（讀了也不採用），不准的照樣列給管理員看。"""
        for year in (LAST, LAST - 1):
            FinancialYear.objects.create(organization=self.org, year=year, locked=True)
        _, opened = self.night()
        self.assertEqual((opened, self.listed()), ([], [("甲基金會", LAST, f"{LAST}年度財務報告")]))
        ReportReadAttempt.objects.all().delete()
        self.pages[SITE] = "<html>改版了</html>"  # 這次在官網上找不到：以前收錄的也要列
        _, opened = self.night()
        self.assertEqual((opened, self.listed()), ([], [("甲基金會", LAST, f"{LAST}年度財務報告")]))

    def test_other_sources_do_not_mention_it(self):
        self.add("a")
        run = run_source(CrawlerSource.objects.get(key="tpe_foundations"), items=[])
        self.assertNotIn("列給人工看", run.note)


class AdminTests(Base):
    url = "/admin/crawling/reporttoread/"

    def setUp(self):
        super().setUp()
        self.admin = get_user_model().objects.create_superuser("admin", "a@example.org", "pw-for-test-only")
        self.client.force_login(self.admin)

    def page(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def mark(self, *docs):
        pks = ReportReadAttempt.objects.filter(url__in=[d.file_url or d.url for d in docs]).values_list("pk", flat=True)
        return self.client.post(self.url, {"action": "mark_read", "_selected_action": list(pks)}, follow=True).content.decode()

    def test_only_admins(self):
        users = get_user_model().objects
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"/admin/login/?next={self.url}", fetch_redirect_response=False)
        self.client.force_login(users.create_user("member", "m@example.org", "pw-for-test-only"))
        self.assertRedirects(self.client.get(self.url), f"/admin/login/?next={self.url}", fetch_redirect_response=False)
        staff = users.create_user("staff", "s@example.org", "pw-for-test-only", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        # 只給看的權限：看得到，不能標
        staff.user_permissions.add(Permission.objects.get(codename="view_reporttoread"))
        doc = self.add("a")
        self.assertNotIn("看過，沒有數字", self.page())
        self.mark(doc)
        self.assertEqual(ReportReadAttempt.objects.get().result, Result.ROBOTS)

    def test_row(self):
        self.add("files/a.pdf", title=f"{LAST}年度<b>財務報告")
        html = self.page()
        for text in ("要人工看的報告", "甲基金會", f"（{UBN}）", f"{LAST}年度&lt;b&gt;財務報告", "打開原始報告", "去填數字", "看過，沒有數字",
                     f'<a href="{SITE}files/a.pdf" target="_blank" rel="noopener">',
                     reverse("admin:orgs_organization_change", args=[self.org.pk])):
            self.assertIn(text, html)
        self.assertNotIn("沒有要看的報告", html)

    def test_order_by_organization_then_newest(self):
        other = Organization.objects.create(ubn="22222222", name="乙基金會")
        self.add("a-old", LAST - 1)
        self.add("b", org=other)
        self.add("a-new")
        got = [r.title for r in self.client.get(self.url).context["cl"].result_list]
        self.assertEqual([t for t in got if t != "b"], ["a-new", "a-old"])
        self.assertIn(got.index("b"), (0, 2))  # 同一家的排在一起

    def test_nothing_to_read(self):
        self.assertIn("沒有要看的報告", self.page())

    def test_only_a_list(self):
        """這一頁只能看和標；紀錄本身在〈未採用報告〉。"""
        self.add("a")
        pk = ReportReadAttempt.objects.get().pk
        for path in ("add/", f"{pk}/delete/"):
            self.assertEqual(self.client.get(self.url + path).status_code, 403, path)
        self.assertNotIn("delete_selected", self.page())

    def fill_link(self):
        return self.client.get(self.url).context["cl"].result_list[0], self.client.get(self.url).context["cl"].model_admin

    def test_fill_in_the_numbers(self):
        self.add("files/年報 a&b.pdf", title="財務報告 100%＆附註")
        row, model_admin = self.fill_link()
        href = model_admin.fill_link(row).split('href="')[1].split('"')[0].replace("&amp;", "&")
        form = self.client.get(href)
        self.assertEqual({k: form.context["adminform"].form.initial[k] for k in ("organization", "year", "document_url", "document_title")},
                         {"organization": str(self.org.pk), "year": str(LAST), "document_url": SITE + "files/年報 a&b.pdf",
                          "document_title": "財務報告 100%＆附註"})
        r = self.client.post(href, {"organization": self.org.pk, "year": LAST, "total_revenue": 1200, "audited": "unknown",
                                    "document_url": SITE + "files/a.pdf", "document_title": "財務報告"})
        self.assertEqual(r.status_code, 302)
        fy = FinancialYear.objects.get()
        self.assertEqual((fy.year, fy.total_revenue, fy.locked, fy.method), (LAST, 1200, True, "manual"))
        self.assertIn("沒有要看的報告", self.page())

    def test_fill_in_goes_to_the_year_that_exists(self):
        """那一年已經有一筆、只是沒有數字：一個組織一年只能有一筆，去改那一筆。"""
        self.add("a")
        fy = FinancialYear.objects.create(organization=self.org, year=LAST)
        self.assertIn(reverse("admin:orgs_financialyear_change", args=[fy.pk]), self.page())

    def test_mark_as_read(self):
        doc = self.add("a", file_url=SITE + "files/a.pdf")
        other = self.add("b", LAST - 1)
        html = self.mark(doc, other)
        self.assertIn("2 份已標成看過，沒有數字", html)
        self.assertIn("沒有要看的報告", html)
        self.assertNotIn("同一年還有另一份", html)
        self.assertEqual(set(ReportReadAttempt.objects.values_list("url", "result", "note")),
                         {(SITE + "files/a.pdf", "empty", "人工看過"), (SITE + "b", "empty", "人工看過")})
        orgsite_targets.record_read(UBN, SITE + "files/a.pdf", "robots")  # 隔天爬蟲又碰到
        self.assertEqual(self.listed(), [])
        # 誰標的看得到：掛在〈未採用報告〉那一筆，要反悔也是去那裡刪
        entries = LogEntry.objects.filter(user=self.admin)
        self.assertEqual({(e.content_type.model, e.change_message) for e in entries}, {("reportreadattempt", "看過，沒有數字")})
        not_accepted = self.client.get(reverse("admin:crawling_reportreadattempt_changelist")).content.decode()
        self.assertIn("人工看過", not_accepted)

    def test_another_report_of_the_same_year_takes_its_place(self):
        fin = self.add("fin")
        self.add("ann", kind="annual")
        html = self.mark(fin)
        self.assertIn(f"同一年還有另一份，已換上：甲基金會 {LAST} 年度", html)
        self.assertEqual(self.listed(), [("甲基金會", LAST, "ann")])
