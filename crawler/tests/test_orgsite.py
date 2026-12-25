import base64
import json
import os
import subprocess
import unittest
from unittest import mock
from types import SimpleNamespace

from npofile_crawler import financials, orgsite

SITE = "https://npo.example.org/"

HOME = """<html><body>
<nav><a href="/about">關於我們</a><a href="/disclosure">資訊公開</a><a href="/news">最新消息</a>
<a href="https://www.facebook.com/npo">臉書</a></nav>
</body></html>"""

DISCLOSURE = """<html><body>
<h2>財務報告</h2>
<table>
<tr><td>113年度財務報告</td><td><a href="/files/113fin.pdf">PDF</a></td></tr>
<tr><td>112年度財務報告</td><td><a href="/files/112fin.pdf">PDF</a></td></tr>
<tr><td>115年度工作計畫及經費預算</td><td><a href="/files/115plan.pdf">PDF</a></td></tr>
</table>
<a href="/files/113年度工作報告.pdf">113年度工作報告</a>
<a href="/files/2019年報.pdf">2019 年報</a>
<a href="/files/113捐款徵信名單.pdf">113 年徵信</a>
<div><p>財務報表</p><p><span><a href="https://drive.google.com/file/d/abc123/view">2022</a></span></p></div>
<a href="/files/113勸募收支彙總表.pdf">113勸募收支彙總表</a>
</body></html>"""


class FakeResponse:
    def __init__(self, url, text="", content=b"", ctype="text/html"):
        self.url = url
        self.text = text
        self.content = content
        self.headers = {"content-type": ctype}


class FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, **kwargs):
        self.requested.append(url)
        if url not in self.pages:
            raise RuntimeError(f"404 {url}")
        value = self.pages[url]
        if isinstance(value, bytes):
            return FakeResponse(url, content=value, ctype="application/pdf")
        return FakeResponse(url, text=value)


class ClassifyTests(unittest.TestCase):
    def test_year(self):
        self.assertEqual(orgsite.find_year("113年度財務報告"), 113)
        self.assertEqual(orgsite.find_year("2024 Annual Report"), 113)
        self.assertEqual(orgsite.find_year("民國111年報 uploaded 2025"), 111)
        self.assertIsNone(orgsite.find_year("財務報告"))

    def test_year_roc_without_nian_beats_upload_date(self):
        """LK-98：標題的民國年沒寫「年」、網址是 WordPress 上傳日期資料夾（真實案例）"""
        cases = {
            "financial-report-114 /wp-content/uploads/2026/03/financial-report-114.pdf": 114,  # 兒童燒燙傷
            "financial-report-110 /wp-content/uploads/2025/09/financial-report-110.pdf": 110,
            "| Size: 1 MB 2025-05-26 113興岩財務報表 /wp-content/uploads/2025/05/113.pdf": 113,  # 喜樂家族
            "114安安慢飛協會年度報告 /wp-content/uploads/2026/01/report.pdf": 114,
            "113annual-report /wp-content/uploads/2025/06/113annual-report.pdf": 113,  # 慧治
            "111申報組織餘絀及稅額計算表-行無礙 /wp-content/uploads/2025/04/a.pdf": 111,
            "PDF /files/114.pdf": 114,
            "純潔月刊 115-4月 (2025年度服務成果報告)": 114,  # 寫了「年」的西元年優先於期數
            "勵馨2024年度報告_電子檔 /wp-content/uploads/2025/07/x.pdf": 113,
            "收支結算表暨資產負債表 /wp-content/uploads/2026/02/101收支結算表.pdf": 101,
        }
        for text, year in cases.items():
            self.assertEqual(orgsite.find_year(text), year, text)
        # 只有上傳日期、沒有其他年度：看不出來
        self.assertIsNone(orgsite.find_year("財務報表 /wp-content/uploads/2026/03/fin.pdf"))
        # 西元年寫在標題上照舊
        self.assertEqual(orgsite.find_year("2025 年度影響力報告 /2025-annual-report/"), 114)
        self.assertEqual(orgsite.find_year("2023 Annual Report /wp-content/uploads/2024/05/ar.pdf"), 112)

    def test_link_without_text_prefers_filename_year_over_folder(self):
        """LK-107：連結字沒有年度時，檔名的年度優先於資料夾的年度（真實案例）"""
        html = """<a href="/sites/default/files/report/2025/聖道兒童之家2024服務成果報告.pdf">下載</a>
        <a href="/storage/annual-reports/June2024/_2023南迴年報.pdf">PDF</a>
        <a href="/storage/annual-reports/June2024/annual.pdf">PDF</a>"""
        docs, _ = orgsite.parse_links(html, SITE + "report")
        got = {d.url.rsplit("/", 1)[-1]: d.year for d in docs}
        self.assertEqual(got["聖道兒童之家2024服務成果報告.pdf"], 113)
        self.assertEqual(got["_2023南迴年報.pdf"], 112)
        if "annual.pdf" in got:  # 檔名沒有年度：照舊看資料夾
            self.assertEqual(got["annual.pdf"], 113)

    def test_year_ignores_other_three_digit_numbers(self):
        self.assertIsNone(orgsite.find_year("服務 105 位長輩"))
        self.assertIsNone(orgsite.find_year("第112期會訊"))
        self.assertIsNone(orgsite.find_year("report-199.pdf"))  # 超出範圍

    def test_kind(self):
        self.assertEqual(orgsite.classify("113年創世財務報表暨會計師查核報告"), "financial")
        self.assertEqual(orgsite.classify("2023年芒草心年報"), "annual")
        self.assertEqual(orgsite.classify("113年度工作報告"), "work")
        self.assertEqual(orgsite.classify("113勸募收支彙總表"), "work")  # 單一勸募活動，不是整個組織的財報
        for text in ("115年度工作計畫及經費預算", "113年度捐款徵信", "11301-12捐贈人資料"):
            self.assertIsNone(orgsite.classify(text), text)

    def test_social_sites_skipped(self):
        self.assertTrue(orgsite.is_crawlable_site("https://www.genesis.org.tw/"))
        for url in ("https://www.facebook.com/npo", "http://service@twfms.org", "https://forms.gle/x", "",
                    "https://org.twincn.com/item.aspx?no=18253168"):
            self.assertFalse(orgsite.is_crawlable_site(url), url)

    def test_no_automation_sites_skipped(self):
        """LK-213：報導者聲明不准自動化探勘，主網域與子網域都不爬；名字相近的別家照爬。"""
        for url in ("https://www.twreporter.org/", "https://twreporter.org/a/impact-and-annual-report",
                    "https://blog.twreporter.org/"):
            self.assertFalse(orgsite.is_crawlable_site(url), url)
        self.assertTrue(orgsite.is_crawlable_site("https://www.nottwreporter.org/"))

    def test_no_automation_site_not_fetched(self):
        """--ubn 指定報導者也一樣：fetch 一頁都不抓（robots.txt 也不讀）。"""
        client = AnyPageClient({})
        self.assertEqual(list(orgsite.fetch(client, targets=[("42334269", "https://www.twreporter.org/")])), [])
        self.assertEqual(client.requested, [])


class ParseLinksTests(unittest.TestCase):
    def test_documents_and_nav(self):
        docs, nav = orgsite.parse_links(DISCLOSURE, SITE + "disclosure")
        got = {(d.year, d.doc_kind, d.url.rsplit("/", 1)[-1]) for d in docs}
        self.assertIn((113, "financial", "113fin.pdf"), got)  # 連結字只有「PDF」，年度與種類從表格列補
        self.assertIn((112, "financial", "112fin.pdf"), got)
        self.assertIn((113, "work", "113年度工作報告.pdf"), got)
        self.assertIn((108, "annual", "2019年報.pdf"), got)
        self.assertIn((111, "financial", "view"), got)  # 雲端檔：連結字只有西元年，種類看外層標題
        self.assertIn((113, "work", "113勸募收支彙總表.pdf"), got)
        names = {d.url.rsplit("/", 1)[-1] for d in docs}
        self.assertNotIn("115plan.pdf", names)
        self.assertNotIn("113捐款徵信名單.pdf", names)
        drive = next(d for d in docs if "drive" in d.url)
        self.assertEqual(drive.title, "111 年度財務報告")
        self.assertEqual(nav, [])

    def test_column_heading_beats_upload_folder_name(self):
        """LK-293：所有 PDF 都放在 /assets/upload/financial/ 的平台，連結只寫「111 年度」時，
        種類看所在欄位的標題，不看網址資料夾（真實案例：天主教中華聖母基金會社會責信頁）"""
        html = """<div class="row">
        <div class="col"><h3>財務報告</h3><div class="reports_box"><ul>
          <a href="/assets/upload/financial/54/1.pdf"><li><div>111</div><span>年度</span></li></a>
          <a href="/assets/upload/financial/88/1.pdf"><li><div>112</div><span>年度</span></li></a>
        </ul></div></div>
        <div class="col"><h3>年度服務成果報告</h3><div class="reports_box"><ul>
          <a href="/assets/upload/financial/64/1.pdf"><li><div>111</div><span>年度</span></li></a>
          <a href="/assets/upload/financial/85/1.pdf"><li><div>112</div><span>年度</span></li></a>
        </ul></div></div></div>"""
        docs, _ = orgsite.parse_links(html, SITE + "contents/accountability")
        got = {d.url.split("financial/")[1]: (d.year, d.doc_kind, d.title) for d in docs}
        self.assertEqual(got["54/1.pdf"], (111, "financial", "111 年度財務報告"))
        self.assertEqual(got["88/1.pdf"], (112, "financial", "112 年度財務報告"))
        self.assertEqual(got["64/1.pdf"], (111, "work", "111 年度工作／成果報告"))
        self.assertEqual(got["85/1.pdf"], (112, "work", "112 年度工作／成果報告"))

    def test_folder_name_still_used_when_nothing_else_says(self):
        """LK-293：連結字、檔名、外層都看不出種類時，照舊靠網址資料夾"""
        docs, _ = orgsite.parse_links('<a href="/upload/financial/113/1.pdf">113 年度</a>', SITE)
        self.assertEqual([(d.year, d.doc_kind) for d in docs], [(113, "financial")])

    def test_nav_same_site_only(self):
        _, nav = orgsite.parse_links(HOME, SITE)
        self.assertEqual(nav, [SITE + "disclosure", SITE + "about"])  # 資訊公開先讀（LK-206）


class DiscoverAndFetchTests(unittest.TestCase):
    def client(self):
        return FakeClient({
            SITE: HOME, SITE + "about": "<html></html>", SITE + "disclosure": DISCLOSURE,
            SITE + "files/113fin.pdf": b"%PDF-1.4 fake 113", SITE + "files/112fin.pdf": b"%PDF-1.4 fake 112",
        })

    def test_discover_keeps_recent_years_only(self):
        docs = orgsite.discover(self.client(), SITE, since_roc=111)
        self.assertTrue(docs)
        self.assertTrue(all(d.year >= 111 for d in docs))
        self.assertEqual(docs[0].year, 113)

    def test_robots_disallow(self):
        client = self.client()
        client.pages[SITE + "robots.txt"] = "User-agent: *\nDisallow: /disclosure"
        docs = orgsite.discover(client, SITE, since_roc=111)
        self.assertEqual(docs, [])
        self.assertNotIn(SITE + "disclosure", client.requested)

    def test_fetch_without_extractor_yields_documents_only(self):
        items = list(orgsite.fetch(self.client(), targets=[("12345678", SITE)], since_roc=111))
        self.assertTrue(items)
        self.assertEqual({i.kind for i in items}, {"document"})
        self.assertEqual(items[0].ubn, "12345678")

    def test_fetch_without_extractor_counts_skipped_reports(self):
        """沒設金鑰：本來要讀數字的報告（每年一份、沒讀過的）記成跳過（LK-53）。"""
        skipped = [0]
        list(orgsite.fetch(self.client(), targets=[("12345678", SITE)], since_roc=111,
                           seen_docs={SITE + "files/112fin.pdf"}, skipped_docs=skipped))
        self.assertEqual(skipped, [2])

    def test_fetch_with_extractor_reads_one_doc_per_year_and_skips_seen(self):
        calls = []

        def extractor(pdf, year, title, org):
            calls.append((year, pdf))
            return {"year": year, "total_revenue": 1000 * year, "method": "ai"}

        seen = {SITE + "files/112fin.pdf"}
        items = list(orgsite.fetch(self.client(), targets=[("12345678", SITE)], since_roc=111,
                                   extractor=extractor, seen_docs=seen))
        fin = [i for i in items if i.kind == "financial"]
        # 113 讀本機的 PDF；112 已讀過不再讀；111 的雲端檔下載失敗就略過
        self.assertEqual([c[0] for c in calls], [113])
        self.assertEqual(len(fin), 1)
        self.assertEqual(fin[0].data["document_url"], SITE + "files/113fin.pdf")
        self.assertEqual(fin[0].external_id, "113")

    def test_fetch_shared_site_judge(self):
        """共用官網（LK-283）：兄弟組織的報告不收；看不出來的照收、帶 shared_site、不讀數字；自己的照舊讀。"""
        calls = []

        def extractor(pdf, year, title, org):
            calls.append(year)
            return {"year": year, "total_revenue": 1, "method": "ai"}

        def judge(ubn, d):
            if d.url.endswith("113fin.pdf"):
                return orgsite.DOC_OTHER, ""
            if d.url.endswith("112fin.pdf"):
                return orgsite.DOC_UNCLEAR, "乙協會（22222222）"
            return orgsite.DOC_OWN, ""

        items = list(orgsite.fetch(self.client(), targets=[("12345678", SITE)], since_roc=111,
                                   extractor=extractor, judge=judge))
        urls = {i.data.get("url"): i for i in items if i.kind == "document"}
        self.assertNotIn(SITE + "files/113fin.pdf", urls)
        self.assertEqual(urls[SITE + "files/112fin.pdf"].data["shared_site"], "乙協會（22222222）")
        self.assertTrue(all("shared_site" not in i.data for u, i in urls.items() if not u.endswith("112fin.pdf")))
        self.assertNotIn(113, calls)
        self.assertNotIn(112, calls)
        self.assertFalse([i for i in items if i.kind == "financial" and i.data["year"] in (112, 113)])

    def test_fetch_shared_site_skipped_count_excludes_others(self):
        skipped = [0]
        list(orgsite.fetch(self.client(), targets=[("12345678", SITE)], since_roc=111, skipped_docs=skipped,
                           judge=lambda ubn, d: (orgsite.DOC_OTHER if d.year == 113 else orgsite.DOC_OWN, "")))
        self.assertEqual(skipped, [2])  # 112、111（雲端檔）；113 年的都是兄弟組織的

    def test_limit_counts_organizations(self):
        items = list(orgsite.fetch(self.client(), limit=0, targets=[("12345678", SITE)]))
        self.assertEqual(items, [])

    def test_drive_download_url(self):
        self.assertEqual(orgsite.download_url("https://drive.google.com/file/d/abc-1/view?usp=sharing"),
                         "https://drive.google.com/uc?export=download&id=abc-1")


RAW = {
    "has_statement": True, "entity": "", "scope": "organization", "period_start": "2024-01-01", "period_end": "2024-12-31",
    "is_budget": False, "first_year": False, "fiscal_year_roc": 113, "audited": True,
    "total_revenue": 36914991, "contributions": 15157996, "government_grants": 19717610,
    "program_service_revenue": 1496709, "investment_income": 518076, "other_revenue": 24600,
    "total_expenses": 34405607, "program_expenses": 30087354, "admin_expenses": 4289453,
    "fundraising_expenses": None, "surplus": 2509384, "total_assets": 40616848,
    "total_liabilities": 2268192, "net_assets": None, "notes": "第 3、4 頁",
}


FLIP = "https://heyzine.com/flip-book/fc9c833cf7.html"
FLIP_OLD = "https://heyzine.com/flip-book/9af068c361.html"
FLIP_PDF = "https://cdnm.heyzine.com/files/uploaded/v3/fc9c833cf769d5add1ea74dc89558ebb78096602.pdf"
# 官網把電子書寫在頁面資料區（Nuxt 的 JSON），不是 <a>；斜線有時被跳脫
FLIP_HOME = (
    '<html><body><nav><a href="/advocacy#impactreport">成果報告書</a></nav>'
    '<script type="application/json">["2024-2025 年雙年成果報告書","' + FLIP + '",'
    r'"https:\/\/heyzine.com\/flip-book\/9af068c361.html"]</script></body></html>'
)


def flip_page(title, pdf):
    return (f"<html><head><title>{title} | PDF to Flipbook</title></head><body>"
            f"<svg><title>Facebook</title></svg><script>var pdf='{pdf}';</script></body></html>")


class FlipbookTests(unittest.TestCase):
    """LK-83：報告放在 heyzine 電子書（小紅帽 With Red 的官網）"""

    def client(self):
        return FakeClient({
            SITE: FLIP_HOME, SITE + "advocacy": "<html></html>",
            FLIP: flip_page("2024-2025 年小紅帽雙年成果報告書｜嘿，跟你說一個故事喔", FLIP_PDF),
            FLIP_OLD: flip_page("小紅帽 2019-2021 影響力報告書", "https://cdnm.heyzine.com/files/uploaded/v3/old.pdf"),
        })

    def test_find_flipbooks_in_data_and_escaped(self):
        self.assertEqual(orgsite.find_flipbooks(FLIP_HOME), [FLIP, FLIP_OLD])

    def test_discover_reads_flipbook_title_and_pdf(self):
        docs = orgsite.discover(self.client(), SITE, since_roc=111)
        self.assertEqual(len(docs), 1)  # 2019-2021 那本太舊
        d = docs[0]
        self.assertEqual((d.year, d.doc_kind, d.url, d.found_on), (113, "work", FLIP_PDF, SITE))
        self.assertEqual(d.title, "2024-2025 年小紅帽雙年成果報告書｜嘿，跟你說一個故事喔")

    def test_impact_report_counts_as_work(self):
        docs = orgsite.discover(self.client(), SITE, since_roc=None)
        self.assertIn((108, "work"), [(d.year, d.doc_kind) for d in docs])

    def test_flipbook_without_pdf_or_kind_skipped(self):
        client = self.client()
        client.pages[FLIP] = flip_page("2025 年小紅帽活動相簿", FLIP_PDF)  # 看不出種類
        client.pages[FLIP_OLD] = "<html><head><title>2024 年報 | PDF to Flipbook</title></head></html>"  # 沒有 PDF
        self.assertEqual(orgsite.discover(client, SITE, since_roc=None), [])

    def test_flipbook_page_failure_skipped(self):
        client = self.client()
        del client.pages[FLIP]
        self.assertEqual([d.year for d in orgsite.discover(client, SITE, since_roc=None)], [108])

    def test_max_flipbooks(self):
        many = "".join(f'"https://heyzine.com/flip-book/b{i}.html",' for i in range(15))
        client = FakeClient({SITE: f"<html><script>[{many}]</script></html>"})
        orgsite.discover(client, SITE)
        self.assertEqual(sum("/flip-book/" in u for u in client.requested), orgsite.MAX_FLIPBOOKS)


JUNYI = "https://official.junyiacademy.org/"
DRIVE_2025 = "https://drive.google.com/file/d/1PCjZCfi01ZCTmwDKlndQJ4fAbIWNWH4X/view?usp=sharing"
DRIVE_2023 = "https://drive.google.com/file/d/1DR6xfd5WiSHrjzVC0OtvILBobnPCd8uZ/view"
# 均一官網的報告列表（LK-89）：年報是網頁、近兩年財報用自家短網址
JUNYI_REPORT = """<html><body>
<a href="/2025-annual-report/">年度報告</a> <a href="/2024/05/annual-report-launch/">發表會</a> <a href="/news/annual-report/114-1">向陽114年1-2月大事紀</a>
<a href="/reports/">年度報告</a> <a href="/fundraising-activity-report">勸募活動報告</a>
<a href="https://official.junyiacademy.org/2025-annual-report/">2025 年度影響力報告</a>
<a href="https://link.junyiacademy.org/9abbtt">2025 年財務報表暨會計師查核報告</a>
<a href="https://official.junyiacademy.org/2024-annual-report/">2024 年度影響力報告</a>
<a href="https://link.junyiacademy.org/7t8rba">2024 年財務報表暨會計師查核報告</a>
<a href="https://official.junyiacademy.org/reports/2023-annual-report/">2023 年度報告</a>
<a href="https://drive.google.com/file/d/1DR6xfd5WiSHrjzVC0OtvILBobnPCd8uZ/view">2023 年財務報表暨會計師查核報告</a>
<a href="https://link.junyiacademy.org/dup">2023 年財務報告</a>
<a href="/2025-workplan/">2025 年度工作計畫</a>
<a href="/2024-finance/">2024 年財務報告</a>
<a href="/news/2024-results-show/">2024 成果展活動花絮</a>
<a href="https://link.junyiacademy.org/home">2024 年度報告</a>
<a href="https://other-news.com/2024-annual-report">2024 年度報告報導</a>
</body></html>"""


class RedirectClient(FakeClient):
    """短網址：HEAD／GET 都跟著轉址；head_fails 的網址 HEAD 會失敗（要改用 GET）"""

    def __init__(self, pages, redirects, head_fails=()):
        super().__init__(pages)
        self.redirects = redirects
        self.head_fails = set(head_fails)

    def request(self, method, url, **kwargs):
        self.requested.append(f"{method} {url}")
        if method == "HEAD" and url in self.head_fails:
            raise RuntimeError("405")
        if url in self.redirects:
            return FakeResponse(self.redirects[url])
        if url in self.pages:
            return FakeResponse(url)
        raise RuntimeError(f"404 {url}")

    def get(self, url, **kwargs):
        if url in self.redirects:
            self.requested.append(url)
            return FakeResponse(self.redirects[url])
        return super().get(url, **kwargs)


class WebReportTests(unittest.TestCase):
    """LK-89：網頁形式的年報、短網址連到的報告檔（均一平台教育基金會）"""

    def client(self, **kw):
        return RedirectClient(
            {JUNYI: JUNYI_REPORT},
            {"https://link.junyiacademy.org/9abbtt": DRIVE_2025,
             "https://link.junyiacademy.org/7t8rba": "https://drive.google.com/file/d/1vtZ/view?usp=sharing",
             "https://link.junyiacademy.org/dup": DRIVE_2023,
             "https://link.junyiacademy.org/home": JUNYI},
            **kw,
        )

    def docs(self, client):
        # 只看首頁那一頁（報告網頁本身沒放進 pages，讀不到就略過）
        return {(d.year, d.doc_kind, d.url) for d in orgsite.discover(client, JUNYI, since_roc=None)}

    def test_parse_marks_web_reports_and_short_links(self):
        docs, nav = orgsite.parse_links(JUNYI_REPORT, JUNYI)
        by_url = {d.url: d for d in docs}
        web = by_url[JUNYI + "2025-annual-report/"]
        self.assertEqual((web.year, web.doc_kind, web.title, web.resolve, web.is_file),
                         (114, "annual", "2025 年度影響力報告", False, False))
        self.assertEqual(by_url[JUNYI + "reports/2023-annual-report/"].year, 112)
        short = by_url["https://link.junyiacademy.org/9abbtt"]
        self.assertEqual((short.year, short.doc_kind, short.resolve), (114, "financial", True))
        for skipped in ("reports/", "fundraising-activity-report", "2025-workplan/", "2024-finance/",
                        "news/2024-results-show/"):
            self.assertNotIn(JUNYI + skipped, by_url)
        self.assertNotIn("https://other-news.com/2024-annual-report", by_url)
        self.assertNotIn(JUNYI + "2024/05/annual-report-launch/", by_url)  # 年度只在網址上（文章日期）不算
        self.assertNotIn(JUNYI + "news/annual-report/114-1", by_url)  # 「報告」只在網址上不算
        self.assertIn(JUNYI + "2025-annual-report/", nav)  # 報告網頁照樣往下走

    def test_discover_resolves_short_links(self):
        docs = self.docs(self.client())
        self.assertIn((114, "annual", JUNYI + "2025-annual-report/"), docs)
        self.assertIn((113, "annual", JUNYI + "2024-annual-report/"), docs)
        self.assertIn((114, "financial", DRIVE_2025), docs)
        self.assertIn((113, "financial", "https://drive.google.com/file/d/1vtZ/view?usp=sharing"), docs)
        # 短網址轉到已經直接連過的檔案只留一筆；轉到首頁的不收
        self.assertEqual(sum(1 for d in docs if d[2] == DRIVE_2023), 1)
        self.assertNotIn(JUNYI, {d[2] for d in docs})
        self.assertFalse(any("link.junyiacademy.org" in d[2] for d in docs))

    def test_head_fails_falls_back_to_get_and_errors_skipped(self):
        client = self.client(head_fails={"https://link.junyiacademy.org/9abbtt"})
        del client.redirects["https://link.junyiacademy.org/7t8rba"]  # 短網址壞了
        docs = self.docs(client)
        self.assertIn((114, "financial", DRIVE_2025), docs)
        self.assertNotIn(113, {d[0] for d in docs if d[1] == "financial"})

    def test_max_resolve(self):
        many = "".join(f'<a href="https://bit.ly/r{i}">{2010 + i} 年財務報告</a>' for i in range(15))
        client = RedirectClient({JUNYI: f"<html>{many}</html>"}, {})
        orgsite.discover(client, JUNYI)
        self.assertEqual(sum(u.startswith("HEAD https://bit.ly") for u in client.requested), orgsite.MAX_RESOLVE)

    def test_web_reports_not_downloaded_for_numbers(self):
        """讀數字只挑檔案：網頁年報那年沒有財報檔就不讀；有財報檔照舊挑財報。"""
        web = orgsite.DocLink(114, "annual", "2025 年度影響力報告", JUNYI + "2025-annual-report/", JUNYI)
        web_only = orgsite.DocLink(110, "annual", "2021 年度報告", JUNYI + "reports/2021-annual-report/", JUNYI)
        fin = orgsite.DocLink(114, "financial", "2025 財報", DRIVE_2025, JUNYI)
        self.assertEqual(orgsite.pick_for_extraction([web, web_only, fin]), [fin])

    def test_split_statements_pick_income_statement(self):
        """LK-214：一年拆成四個檔（司改會），只有資產負債／淨值變動／現金流量的排最後；完整財報不算拆開的。"""
        def fin(title, n):
            return orgsite.DocLink(114, "financial", title, f"https://drive.google.com/file/d/f{n}/view", JUNYI)
        net, cash, ie, bs = fin("2025 淨值變動決算表", 1), fin("2025 現金流量決算表", 2), \
            fin("2025 收支營運決算表", 3), fin("2025 資產負債表", 4)
        self.assertEqual(orgsite.pick_for_extraction([net, cash, ie, bs]), [ie])
        self.assertEqual(orgsite.pick_for_extraction([bs, net]), [bs])  # 只有拆開的那幾份：照找到的順序
        whole = fin("惠光113年度-工作報告、財務報表、財產目錄", 5)
        self.assertEqual(orgsite.pick_for_extraction([whole, ie]), [whole])

    def test_web_reports_not_counted_as_skipped(self):
        skipped = [0]
        list(orgsite.fetch(self.client(), targets=[("72818419", JUNYI)], skipped_docs=skipped))
        self.assertEqual(skipped, [3])  # 114、113 短網址財報＋112 直接連的財報；網頁年報不算


class CleanTests(unittest.TestCase):
    def test_clean_fills_net_assets_and_keeps_nulls(self):
        d = financials.clean(dict(RAW), 113)
        self.assertEqual(d["year"], 113)
        self.assertEqual(d["net_assets"], 40616848 - 2268192)
        self.assertIsNone(d["fundraising_expenses"])
        self.assertEqual(d["method"], "ai")

    def test_expenses_by_nature(self):
        """LK-215：只按費用性質分類的報表，讀人事／辦公／活動業務，不硬拆業務、行政。"""
        raw = {**RAW, "program_expenses": None, "admin_expenses": None, "personnel_expenses": 18_417_877,
               "office_expenses": 5_666_370, "activity_expenses": -1}
        d = financials.clean(raw, 114)
        self.assertEqual((d["personnel_expenses"], d["office_expenses"]), (18_417_877, 5_666_370))
        self.assertIsNone(d["activity_expenses"])  # 支出不會是負的
        self.assertIn("personnel_expenses", financials.SCHEMA["required"])
        self.assertIn("不要自己把人事費拆給業務或行政", financials.PROMPT)

    def test_no_statement_or_bad_values(self):
        self.assertIsNone(financials.clean({**RAW, "has_statement": False}, 113))
        d = financials.clean({**RAW, "total_revenue": -5, "fiscal_year_roc": 2024}, 112)
        self.assertIsNone(d["total_revenue"])  # 收入不會是負的
        self.assertEqual(d["year"], 112)  # 模型給了西元年：用網站標示的年度


class FakeAnthropic:
    def __init__(self, text, stop_reason="end_turn"):
        self.sent = None
        msg = SimpleNamespace(stop_reason=stop_reason, model="claude-opus-5-5",
                              content=[SimpleNamespace(type="text", text=text)])

        def create(**kwargs):
            self.sent = kwargs
            return msg

        self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))


class ExtractorTests(unittest.TestCase):
    def test_sends_pdf_and_parses_json(self):
        fake = FakeAnthropic(json.dumps(RAW))
        d = financials.ClaudeExtractor(fake)(b"%PDF-1.4 x", 113, "113年度財務報告")
        self.assertEqual(d["total_revenue"], 36914991)
        self.assertEqual(d["model"], "claude-opus-5-5")
        doc = fake.sent["messages"][0]["content"][0]
        self.assertEqual(doc["type"], "document")
        self.assertEqual(base64.b64decode(doc["source"]["data"]), b"%PDF-1.4 x")
        self.assertEqual(fake.sent["output_config"]["format"]["schema"], financials.SCHEMA)

    def test_refusal_and_errors_return_none(self):
        self.assertIsNone(financials.ClaudeExtractor(FakeAnthropic("{}", "refusal"))(b"%PDF", 113, "t"))

        class Boom:
            beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **k: (_ for _ in ()).throw(RuntimeError("x"))))

        self.assertIsNone(financials.ClaudeExtractor(Boom())(b"%PDF", 113, "t"))

    def test_max_calls_stops_before_calling_api(self):
        """LK-160：走 API 照用量付費，一次爬取最多讀 max_calls 份，超過的不送、下次再讀"""
        fake = FakeAnthropic(json.dumps(RAW))
        ex = financials.ClaudeExtractor(fake, max_calls=1)
        self.assertIsNotNone(ex(b"%PDF-1.4 x", 113, "t"))
        fake.sent = None
        self.assertIsNone(ex(b"%PDF-1.4 x", 113, "t"))
        self.assertIsNone(fake.sent)


class FakeRun:
    """假的 subprocess.run：記下指令，確認 PDF 有放進暫存資料夾，回傳 claude -p 的 JSON 輸出。"""

    def __init__(self, out=None, returncode=0, stdout=None):
        self.out, self.returncode, self.stdout = out, returncode, stdout
        self.calls = []

    def __call__(self, args, cwd, input, **kwargs):
        with open(os.path.join(cwd, "report.pdf"), "rb") as f:
            self.calls.append({"args": args, "input": input, "pdf": f.read(), "files": os.listdir(cwd)})
        stdout = self.stdout if self.stdout is not None else json.dumps(self.out)
        return SimpleNamespace(returncode=self.returncode, stdout=stdout, stderr="")


class ClaudeCodeExtractorTests(unittest.TestCase):
    def test_runs_cli_with_only_read_tool_and_parses_structured_output(self):
        run = FakeRun({"type": "result", "is_error": False, "result": "", "structured_output": RAW})
        d = financials.ClaudeCodeExtractor("claude", run=run)(b"%PDF-1.4 x", 113, "113年度財務報告")
        self.assertEqual(d["total_revenue"], 36914991)
        self.assertEqual(d["model"], financials.DEFAULT_MODEL)
        call = run.calls[0]
        self.assertEqual(call["pdf"], b"%PDF-1.4 x")
        self.assertEqual(call["files"], ["report.pdf"])  # 暫存資料夾裡只有這份 PDF
        args = call["args"]
        self.assertEqual(args[args.index("--tools") + 1], "Read")
        self.assertIn("--strict-mcp-config", args)
        self.assertEqual(json.loads(args[args.index("--json-schema") + 1]), financials.SCHEMA)
        self.assertIn("113年度財務報告", call["input"])

    def test_cli_env_and_read_scope(self):
        """LK-155：子行程只帶必要的環境變數（不帶 Django 金鑰、資料庫與寄信密碼），Read 只准讀 report.pdf。"""
        seen = {}

        def run(args, cwd, input, env=None, **kw):
            seen.update(args=args, env=env)
            return SimpleNamespace(returncode=0, stdout=json.dumps({"is_error": False, "structured_output": RAW}), stderr="")

        fake_env = {"PATH": "/usr/bin", "HOME": "/home/app", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
                    "CLAUDE_CODE_OAUTH_TOKEN": "tok", "ANTHROPIC_API_KEY": "key",
                    "DJANGO_SECRET_KEY": "s", "DATABASE_URL": "postgres://u:p@db/x", "EMAIL_HOST_PASSWORD": "pw",
                    "MOENV_API_KEY": "m", "INTERNAL_API_TOKEN": "i", "POSTGRES_PASSWORD": "p"}
        with mock.patch.dict(os.environ, fake_env, clear=True):
            financials.ClaudeCodeExtractor(run=run)(b"%PDF", 113, "t")
        self.assertEqual(set(seen["env"]), {"PATH", "HOME", "LANG", "LC_ALL", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"})
        args = seen["args"]
        self.assertEqual(args[args.index("--allowedTools") + 1], "Read(./report.pdf)")

    def test_falls_back_to_result_text(self):
        run = FakeRun({"is_error": False, "result": json.dumps(RAW)})
        self.assertEqual(financials.ClaudeCodeExtractor(run=run)(b"%PDF", 113, "t")["total_expenses"], 34405607)

    def test_errors_return_none(self):
        self.assertIsNone(financials.ClaudeCodeExtractor(run=FakeRun({"is_error": True, "result": "usage limit"}))(b"%PDF", 113, "t"))
        self.assertIsNone(financials.ClaudeCodeExtractor(run=FakeRun(stdout="not json", returncode=1))(b"%PDF", 113, "t"))

        def boom(*a, **k):
            raise subprocess.TimeoutExpired("claude", 1)

        self.assertIsNone(financials.ClaudeCodeExtractor(run=boom)(b"%PDF", 113, "t"))

    def test_max_calls_per_run(self):
        run = FakeRun({"is_error": False, "structured_output": RAW})
        ex = financials.ClaudeCodeExtractor(run=run, max_calls=2)
        results = [ex(b"%PDF", 113, "t") for _ in range(3)]
        self.assertIsNotNone(results[1])
        self.assertIsNone(results[2])
        self.assertEqual(len(run.calls), 2)



class AlsoReportTests(unittest.TestCase):
    """財報與工作報告合訂本（LK-122）：標題看得出也是年報／工作報告。"""

    def test_combined_titles(self):
        for title in ("114年工作報告及財務報表", "113年決算及工作報告", "114年財報/工作報告", "財務報表暨工作報告",
                      "114年度決算書（含工作報告及財務報表)", "2025 Annual Report & Financial Statements"):
            with self.subTest(title=title):
                self.assertTrue(orgsite.also_report(title))

    def test_plain_financial_titles(self):
        for title in ("114年度財務報告", "113年度收支決算表", "113-114年財務成果報告", "資產負債表"):
            with self.subTest(title=title):
                self.assertFalse(orgsite.also_report(title))


if __name__ == "__main__":
    unittest.main()


CF_PAGE = ("<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>"
           "<script>window._cf_chl_opt={cvId:'3'};</script></body></html>")
DEEP = "https://www.ngo.example.org.tw/about/accountability/raise-advise"
DEEP_HOME = "https://www.ngo.example.org.tw/"


def http_error(url, status, text="", headers=None):
    import httpx

    req = httpx.Request("GET", url)
    resp = httpx.Response(status, headers={"content-type": "text/html", **(headers or {})}, text=text, request=req)
    return httpx.HTTPStatusError(f"{status}", request=req, response=resp)


class ErrorClient(FakeClient):
    """pages 的值是例外就丟出來（模擬 PoliteClient 對 4xx／5xx／連不上丟的錯）。"""

    def get(self, url, **kwargs):
        value = self.pages.get(url)
        if isinstance(value, Exception):
            self.requested.append(url)
            raise value
        return super().get(url, **kwargs)


class UnreadableSiteTests(unittest.TestCase):
    """官網擋自動讀取的標記與深層網址也從首頁找（LK-146）。不繞過驗證：遇到就停、記原因。"""

    def status(self, client, website):
        status = {}
        docs = orgsite.discover(client, website, since_roc=111, status=status)
        return docs, status.get("unreadable")

    def test_cloudflare_403_challenge_is_blocked(self):
        client = ErrorClient({DEEP: http_error(DEEP, 403, CF_PAGE, {"cf-mitigated": "challenge"}),
                              DEEP_HOME: http_error(DEEP_HOME, 403, CF_PAGE)})
        docs, reason = self.status(client, DEEP)
        self.assertEqual((docs, reason), ([], orgsite.BLOCKED))
        # 不繞過：只試了兩個起點，沒有換身分或重試別的路徑
        self.assertEqual([u for u in client.requested if not u.endswith("robots.txt")], [DEEP, DEEP_HOME])

    def test_challenge_page_with_200_is_blocked_and_not_parsed(self):
        page = CF_PAGE.replace("</body>", '<a href="/files/113fin.pdf">113年度財務報告</a></body>')
        docs, reason = self.status(FakeClient({SITE: page}), SITE)
        self.assertEqual((docs, reason), ([], orgsite.BLOCKED))

    def test_connection_failure_is_unreachable(self):
        import httpx

        client = ErrorClient({SITE: httpx.ConnectError("timed out")})
        self.assertEqual(self.status(client, SITE), ([], orgsite.UNREACHABLE))

    def test_server_error_is_unreachable_but_404_is_not_marked(self):
        self.assertEqual(self.status(ErrorClient({SITE: http_error(SITE, 503)}), SITE)[1], orgsite.UNREACHABLE)
        self.assertEqual(self.status(ErrorClient({SITE: http_error(SITE, 404)}), SITE)[1], "")

    def test_robots_disallow_all_is_blocked(self):
        client = FakeClient({SITE + "robots.txt": "User-agent: *\nDisallow: /", SITE: HOME})
        self.assertEqual(self.status(client, SITE), ([], orgsite.BLOCKED))
        self.assertNotIn(SITE, client.requested)

    def test_readable_site_is_not_marked(self):
        client = DiscoverAndFetchTests().client()
        docs, reason = self.status(client, SITE)
        self.assertTrue(docs)
        self.assertEqual(reason, "")

    def test_normal_page_with_cloudflare_scripts_or_recaptcha_is_readable(self):
        page = HOME.replace("</body>", '<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>'
                                       '<div class="g-recaptcha"></div><p>captcha</p></body>')
        client = FakeClient({SITE: page})
        self.assertEqual(self.status(client, SITE)[1], "")

    def test_deep_url_also_walks_home_page(self):
        home = '<html><body><a href="/report">資訊公開</a></body></html>'
        report = '<html><body><a href="/files/113annual.pdf">113年度年報</a></body></html>'
        deep = '<html><body><a href="/files/113fin.pdf">113年度財務報告</a></body></html>'
        client = FakeClient({DEEP: deep, DEEP_HOME: home, DEEP_HOME + "report": report})
        docs, reason = self.status(client, DEEP)
        urls = {d.url for d in docs}
        # 深層頁原本找得到的還在，首頁找到的也收
        self.assertEqual(urls, {DEEP_HOME + "files/113fin.pdf", DEEP_HOME + "files/113annual.pdf"})
        self.assertEqual(reason, "")
        self.assertEqual(client.requested[:2], [DEEP_HOME + "robots.txt", DEEP])  # 先照舊走深層頁

    def test_deep_url_blocked_but_home_readable_is_not_marked(self):
        client = ErrorClient({DEEP: http_error(DEEP, 403), DEEP_HOME: HOME})
        self.assertEqual(self.status(client, DEEP)[1], "")

    def test_home_page_helper(self):
        self.assertIsNone(orgsite.home_page("https://npo.example.org"))
        self.assertIsNone(orgsite.home_page("https://npo.example.org/"))
        self.assertEqual(orgsite.home_page(DEEP), DEEP_HOME)
        self.assertEqual(orgsite.home_page("https://a.org/?page=1"), "https://a.org/")

    def test_fetch_reports_status_per_org(self):
        calls = []
        client = ErrorClient({SITE: HOME, DEEP: http_error(DEEP, 403, CF_PAGE), DEEP_HOME: http_error(DEEP_HOME, 403, CF_PAGE)})
        list(orgsite.fetch(client, targets=[("11111111", SITE), ("52628812", DEEP)], since_roc=111,
                           site_status=lambda ubn, r: calls.append((ubn, r))))
        self.assertEqual(calls, [("11111111", ""), ("52628812", orgsite.BLOCKED)])


class CampaignPostTests(unittest.TestCase):
    """LK-170：勸募活動結案文章（WordPress 日期網址＋「勸募」）裡的收支表只算那一檔活動；「影響力」頁要往下走。"""

    POST = "https://taiwanreyhanlicentre.com/2025/11/13/%E3%80%8C%E7%84%A1%E7%9B%A1%E4%B9%8B%E6%84%9B%E5%8B%B8%E5%8B%9F%E8%A8%88%E7%95%AB%E3%80%8D/"

    def test_statement_in_campaign_post_is_a_work_report(self):
        html = ('<div><p>113年12月10日至114年4月30日 <a href="https://drive.google.com/file/d/AAA/view">收支表</a></p></div>'
                '<div><p>113年12月10日至114年4月30日 <a href="https://drive.google.com/file/d/BBB/view">成果報告</a></p></div>')
        docs, _ = orgsite.parse_links(html, self.POST)
        kinds = {d.url.split("/")[5]: d.doc_kind for d in docs}
        self.assertEqual(kinds, {"AAA": "work", "BBB": "work"})

    def test_statement_elsewhere_is_still_financial(self):
        html = '<div><p>113年 <a href="https://drive.google.com/file/d/AAA/view">收支表</a></p></div>'
        docs, _ = orgsite.parse_links(html, "https://npo.example.org/2025/11/13/news/")
        self.assertEqual([d.doc_kind for d in docs], ["financial"])

    def test_impact_page_is_followed(self):
        _, nav = orgsite.parse_links('<a href="/影響力/">影響力</a>', SITE)
        self.assertEqual(len(nav), 1)


REAL = os.path.join(os.path.dirname(__file__), "fixtures", "orgsite_real")


def real(name):
    with open(os.path.join(REAL, name), encoding="utf-8") as f:
        return f.read()


class AnyPageClient(FakeClient):
    """沒列到的同站網頁一律回一個空頁（會占掉頁數額度，跟真的網站一樣）；robots.txt 沒列到就當沒有。"""

    def get(self, url, **kwargs):
        if url not in self.pages and not url.endswith("robots.txt"):
            self.requested.append(url)
            return FakeResponse(url, text="<html><body></body></html>")
        return super().get(url, **kwargs)


def drive(file_id):
    return f"https://drive.google.com/file/d/{file_id}/view"


class DriveUrlTests(unittest.TestCase):
    """LK-206：雲端檔案網址統一寫法，人工補的跟爬到的才對得上。"""

    def test_canonical(self):
        for url in ("https://drive.google.com/file/d/abc-1_X/view?usp=sharing",
                    "https://drive.google.com/file/d/abc-1_X/preview",
                    "https://drive.google.com/file/d/abc-1_X/view",
                    "https://drive.google.com/open?id=abc-1_X",
                    "https://drive.google.com/uc?export=download&id=abc-1_X"):
            self.assertEqual(orgsite.canonical_url(url), drive("abc-1_X"), url)
            self.assertEqual(orgsite.drive_id(url), "abc-1_X", url)
        self.assertEqual(orgsite.canonical_url(SITE + "files/a.pdf?x=1"), SITE + "files/a.pdf?x=1")
        self.assertIsNone(orgsite.drive_id(SITE + "files/a.pdf"))

    def test_iframe_drive_embed(self):
        html = """<article><h1>【113年度】公開工作報告及財務報表</h1>
        <div><iframe src="https://drive.google.com/file/d/XYZ/preview" width="640"></iframe></div></article>"""
        docs, _ = orgsite.parse_links(html, "https://blog.npo.example.org/2025/07/113.html")
        self.assertEqual([(d.year, d.doc_kind, d.url) for d in docs], [(113, "financial", drive("XYZ"))])
        self.assertTrue(orgsite.also_report(docs[0].title))

    def test_iframe_title_falls_back_to_page_title(self):
        html = """<html><head><meta property="og:title" content="2024 年度財務報告"></head>
        <body><p>請見下方檔案</p><iframe src="https://drive.google.com/file/d/Q1/preview"></iframe></body></html>"""
        docs, _ = orgsite.parse_links(html, SITE + "fin")
        self.assertEqual([(d.year, d.doc_kind, d.title) for d in docs], [(113, "financial", "2024 年度財務報告")])

    def test_iframe_not_drive_or_not_report_skipped(self):
        html = """<h1>活動花絮 2024 年</h1><iframe src="https://www.youtube.com/embed/x"></iframe>
        <iframe src="https://drive.google.com/file/d/Q2/preview"></iframe>"""
        docs, _ = orgsite.parse_links(html, SITE + "news")
        self.assertEqual(docs, [])

    def test_multi_part_title(self):
        """「工作報告及財務報表、接受補助清冊」：拆開看，有財報就是財報（清冊那段不讓整份被排除）。"""
        self.assertEqual(orgsite.classify_parts("【114年度】公開工作報告及財務報表、接受補助清冊"), "financial")
        self.assertEqual(orgsite.classify_parts("【111年度】公開工作計畫及財務報表"), "financial")
        self.assertIsNone(orgsite.classify_parts("115年度工作計畫及經費預算"))
        self.assertEqual(orgsite.classify_parts("2024 影響力報告"), "work")

    def test_a_link_drive_url_canonical(self):
        docs, _ = orgsite.parse_links(
            '<a href="https://drive.google.com/file/d/K9/view?usp=sharing">2024 年度財務報告</a>', SITE)
        self.assertEqual(docs[0].url, drive("K9"))


class NavTests(unittest.TestCase):
    def test_host_name_not_nav_keyword(self):
        """LK-206：網域叫 twreporter（含 report）不能讓每個同站連結都變導覽頁。"""
        site = "https://www.twreporter.org/"
        _, nav = orgsite.parse_links('<a href="/a/some-story">某篇報導</a><a href="/about-us">關於我們</a>', site)
        self.assertEqual(nav, [site + "about-us"])

    def test_report_links_first(self):
        html = '<a href="/about">關於我們</a><a href="/info">財務報告與年報</a>'
        _, nav = orgsite.parse_links(html, SITE)
        self.assertEqual(nav, [SITE + "info", SITE + "about"])

    def test_blog_subdomain_is_walked(self):
        _, nav = orgsite.parse_links('<a href="http://blog.example.org/" target="_blank"><img src="x.png"></a>'
                                     '<a href="https://shop.example.org/">商店</a>', "https://example.org/")
        self.assertEqual(nav, ["http://blog.example.org/"])


class RealSiteTests(unittest.TestCase):
    """LK-206：用兩家實際網頁（2026-12-04 存下）驗證抓得到；網址要跟正式站人工補的一樣（重爬不重複）。"""

    def test_twreporter_deep_impact_page(self):
        site = "https://www.twreporter.org/"
        client = AnyPageClient({site: real("twreporter_home.html"),
                                site + "a/impact-and-annual-report": real("twreporter_impact.html")})
        docs = orgsite.discover(client, site, since_roc=111)
        got = {(d.year, d.doc_kind, d.url) for d in docs}
        self.assertEqual(got, {
            (114, "work", drive("1fjJO2kNhZwed7aMqXQ2fFy87E0PPEVzk")),
            (113, "work", drive("1pGJXNNBnXc8CENDOVTtrBYU4wmH6qYEm")),
            (112, "work", drive("1vexsf91G7v-xzBEIodn9xyQpwP92hNGQ")),
            (111, "work", drive("1iicw_ozC_rP-fcsw6rJOh9b-wCa10Szw")),
        })
        self.assertTrue(all(d.found_on == site + "a/impact-and-annual-report" for d in docs))

    def test_ocf_blogger_iframes(self):
        site, blog = "https://ocf.tw/", "http://blog.ocf.tw/"
        pages = {site: real("ocf_home.html"), blog: real("ocf_blog_home.html"),
                 "http://blog.ocf.tw/robots.txt": "User-agent: *\nDisallow: /search\nDisallow: /share-widget\nAllow: /\n"}
        for q, name in (("財務報表", "ocf_feed_fin.json"), ("工作報告", "ocf_feed_work.json"), ("年報", "ocf_feed_annual.json")):
            pages[orgsite.blogger_feed_url(blog, q)] = real(name)
        client = AnyPageClient(pages)
        docs = orgsite.discover(client, site, since_roc=112)
        fin = {(d.year, d.url): d for d in docs if d.url.startswith("https://drive.google.com/")}
        self.assertEqual(set(fin), {
            (114, drive("1tmEBlPuLbYcbdiZcTZVctwbArrmDKvfm")),
            (113, drive("1uVf1u6jm6S0dQU6VTfhgS8gArswEgWKy")),
            (112, drive("1MVUMWsiaP-hIpClDb9wccypqHQtYu9aH")),
        })
        for (year, _), d in fin.items():
            self.assertEqual(d.doc_kind, "financial")
            self.assertTrue(orgsite.also_report(d.title), d.title)
        self.assertEqual(fin[(113, drive("1uVf1u6jm6S0dQU6VTfhgS8gArswEgWKy"))].found_on,
                         "https://blog.ocf.tw/2025/07/113.html")
        # robots.txt 不讓讀的 /search 不碰
        self.assertFalse(any("/search" in u for u in client.requested))


# ---- LK-218：不是 .pdf 結尾的下載網址、網頁報告往下跟一層、讀報告的結果與積壓的報告 ----

DL_SITE = "https://www.downfamily.example.org.tw/"
DL_PAGE = """<html><body>
<a href="/download/downloadfile/23/1">114年度工作報告</a>
<a href="/UploadURL.aspx?uid=977&ApName=ContentDescFile">113年度財務報表</a>
<a href="/File/download?fileUUID=cad7e3f5">112 年報</a>
<a href="/download/downloadfile/9/1">114年度年報</a>
<a href="/download/plan/115.docx">115年度報告.docx</a>
<a href="https://other.example.com/download/1">114年度財務報表</a>
<a href="/news/2025-annual-report/">2025 年度報告</a>
</body></html>"""


class ProbeClient(FakeClient):
    """HEAD 回對應的內容類型；heads 沒列的 HEAD 失敗（要改用 GET）"""

    def __init__(self, pages, heads=None):
        super().__init__(pages)
        self.heads = heads or {}

    def request(self, method, url, **kwargs):
        self.requested.append(f"{method} {url}")
        if url not in self.heads:
            raise RuntimeError("405")
        resp = FakeResponse(url)
        resp.headers = {"content-type": self.heads[url]}
        return resp


class DownloadUrlTests(unittest.TestCase):
    def test_parse_marks_download_links_for_probe(self):
        docs, _ = orgsite.parse_links(DL_PAGE, DL_SITE)
        by_url = {d.url: d for d in docs}
        work = by_url[DL_SITE + "download/downloadfile/23/1"]
        self.assertEqual((work.year, work.doc_kind, work.probe, work.is_file), (114, "work", True, False))
        fin = by_url[DL_SITE + "UploadURL.aspx?uid=977&ApName=ContentDescFile"]
        self.assertEqual((fin.year, fin.doc_kind, fin.probe), (113, "financial", True))
        self.assertTrue(by_url[DL_SITE + "File/download?fileUUID=cad7e3f5"].probe)
        self.assertNotIn(DL_SITE + "download/plan/115.docx", by_url)  # 有其他副檔名的不算
        self.assertNotIn("https://other.example.com/download/1", by_url)  # 別的網域不算
        self.assertFalse(by_url[DL_SITE + "news/2025-annual-report/"].probe)  # 一般網頁報告照舊

    def test_discover_probes_and_keeps_pdf_as_file(self):
        client = ProbeClient(
            {DL_SITE: DL_PAGE,
             DL_SITE + "File/download?fileUUID=cad7e3f5": b"%PDF-1.5 annual",  # HEAD 失敗 → GET 看開頭
             DL_SITE + "download/downloadfile/9/1": "<html>年報網頁</html>"},
            heads={DL_SITE + "download/downloadfile/23/1": "application/pdf; charset=utf-8",
                   DL_SITE + "UploadURL.aspx?uid=977&ApName=ContentDescFile": "application/pdf",
                   DL_SITE + "download/downloadfile/9/1": "text/html"})
        docs = {d.url: d for d in orgsite.discover(client, DL_SITE)}
        fin = docs[DL_SITE + "UploadURL.aspx?uid=977&ApName=ContentDescFile"]
        self.assertTrue(fin.is_file)
        self.assertEqual(fin.file_url, fin.url)
        self.assertEqual(fin.item("1").data["file_url"], fin.url)
        self.assertTrue(docs[DL_SITE + "File/download?fileUUID=cad7e3f5"].is_file)
        self.assertTrue(docs[DL_SITE + "download/downloadfile/23/1"].is_file)
        # 不是 PDF、連結字明講是年報 → 照舊是網頁形式的報告（不讀數字）
        web = docs[DL_SITE + "download/downloadfile/9/1"]
        self.assertEqual((web.is_file, web.probe, web.file_url), (False, False, ""))
        self.assertIn(fin.url, [d.url for d in orgsite.pick_for_extraction(docs.values())])

    def test_probe_not_pdf_financial_is_dropped(self):
        page = '<html><a href="/download/7">113年度財務報表</a></html>'
        client = ProbeClient({DL_SITE: page, DL_SITE + "download/7": "<html>登入</html>"},
                             heads={DL_SITE + "download/7": "text/html"})
        self.assertEqual(orgsite.discover(client, DL_SITE), [])

    def test_max_probe(self):
        many = "".join(f'<a href="/download/{i}">{100 + i}年度財務報表</a>' for i in range(15))
        client = ProbeClient({DL_SITE: f"<html>{many}</html>"})
        orgsite.discover(client, DL_SITE)
        self.assertEqual(sum(u.startswith("HEAD ") for u in client.requested), orgsite.MAX_PROBE)


# ---- LK-294：E-SHOW 架站系統的 dfile-<數字>.html 其實是 PDF 附件（樂扶 40765190 歷年報告頁的寫法） ----

ESHOW = "https://www.ilove.example.org.tw/"
ESHOW_PAGE = "".join(
    [f'<li><a href="{ESHOW}cht/module/dfile-{900 + y}.html">{y}年度 樂扶業務執行報告書</a></li>' for y in range(106, 115)]
    + [f'<li><a href="{ESHOW}cht/module/dfile-{800 + y}.html">{y}及{y - 1}年度樂扶基金會財務報表暨會計師查核報告</a></li>'
       for y in range(106, 115)]
    + ['<li><a href="/cht/module/pageinfo-8-i1.html">我們的故事</a></li>'])


class EshowDfileTests(unittest.TestCase):
    def test_parse_dfile_links_year_and_kind(self):
        docs, _ = orgsite.parse_links(f"<html><ul>{ESHOW_PAGE}</ul></html>", ESHOW + "cht/document_/")
        by_url = {d.url: d for d in docs}
        self.assertEqual(len(by_url), 18)
        self.assertTrue(all(d.probe for d in docs))
        work = by_url[ESHOW + "cht/module/dfile-1014.html"]
        self.assertEqual((work.year, work.doc_kind), (114, "work"))  # 「業務執行報告書」是工作報告
        fin = by_url[ESHOW + "cht/module/dfile-914.html"]
        self.assertEqual((fin.year, fin.doc_kind), (114, "financial"))  # 「114及113年度」比較式財報歸後一年

    def test_same_url_shape_probed_once(self):
        """同一種網址樣式確認過是 PDF，其他的不再逐一連過去，也不受 MAX_PROBE 限制（一頁 18 個）。"""
        client = ProbeClient({ESHOW: f"<html><ul>{ESHOW_PAGE}</ul></html>"},
                             heads={ESHOW + f"cht/module/dfile-{900 + 106}.html": "application/pdf"})  # 頁面第一個
        docs = orgsite.discover(client, ESHOW)
        self.assertEqual(len(docs), 18)
        self.assertTrue(all(d.is_file and d.file_url == d.url for d in docs))
        self.assertEqual(sum(u.startswith("HEAD ") for u in client.requested), 1)

    def test_shape_not_trusted_when_first_is_not_pdf(self):
        page = ('<a href="/cht/module/dfile-1.html">113年度財務報表</a>'
                '<a href="/cht/module/dfile-2.html">112年度財務報表</a>')
        client = ProbeClient({ESHOW: f"<html>{page}</html>"},
                             heads={ESHOW + "cht/module/dfile-1.html": "text/html",
                                    ESHOW + "cht/module/dfile-2.html": "text/html"})
        self.assertEqual(orgsite.discover(client, ESHOW), [])

    def test_generic_download_shape_still_probed_each(self):
        """一般下載網址不套用「確認一個就算全部」：downloadfile/23/1 是 PDF，downloadfile/9/1 可能是網頁。"""
        self.assertIsNone(orgsite._url_shape(DL_SITE + "download/downloadfile/23/1"))
        self.assertIsNone(orgsite._url_shape(ESHOW + "cht/module/dfile-1.html?x=1"))
        self.assertEqual(orgsite._url_shape(ESHOW + "cht/module/dfile-541637.html"),
                         orgsite._url_shape(ESHOW + "cht/module/dfile-12.html"))

    def test_year_pairs(self):
        self.assertEqual(orgsite.find_year("114及113年度財務報表暨會計師查核報告"), 114)
        self.assertEqual(orgsite.find_year("112、113年度財務報表"), 113)
        self.assertEqual(orgsite.find_year("民國113年度及112年度財務報表"), 113)
        self.assertEqual(orgsite.find_year("114年度工作報告"), 114)  # 單一年度照舊


TPCF ="https://www.tpcf.example.org.tw/"
TPCF_LIST = """<html><body>
<a href="/tpcf/annual-reports/231">2025 年度報告</a>
<a href="/tpcf/annual-reports/208">2024 年度報告</a>
</body></html>"""
TPCF_2025 = """<html><body><h1>2025 年度報告</h1>
<a href="https://files.tpcf.example.org.tw/2026/03/R4Zh.pdf">下載完整年報</a>
<a href="/uploads/2025年報_FIN_compressed.pdf">財務報表</a>
<a href="/uploads/2023年報.pdf">2023 年報</a>
<a href="https://cdn.elsewhere.example.com/f/2025.pdf">鏡像</a>
</body></html>"""
TPCF_2024 = """<html><body><a href="https://cdn.elsewhere.example.com/f/2024.pdf">下載</a></body></html>"""


class FollowWebReportTests(unittest.TestCase):
    def web(self, n, year):
        return orgsite.DocLink(year, "annual", f"{year + 1911} 年度報告", f"{TPCF}tpcf/annual-reports/{n}", TPCF)

    def client(self):
        return FakeClient({TPCF + "tpcf/annual-reports/231": TPCF_2025, TPCF + "tpcf/annual-reports/208": TPCF_2024})

    def test_web_report_gets_file_from_own_domain_financial_first(self):
        robots = orgsite._RobotsByHost(self.client())
        out = orgsite.follow_web_reports(self.client(), robots, [self.web(231, 114), self.web(208, 113)])
        d2025, d2024 = out
        self.assertEqual(d2025.url, TPCF + "tpcf/annual-reports/231")  # 清單照舊列網頁那一筆
        self.assertEqual(d2025.file_url, TPCF + "uploads/2025年報_FIN_compressed.pdf")  # 財報先
        self.assertTrue(d2025.is_file)
        self.assertEqual(d2025.read_url, d2025.file_url)
        self.assertEqual(d2024.file_url, "")  # 只有別的網域的檔：不收

    def test_walked_report_page_gets_file_without_second_request(self):
        """走官網時就打開了報告頁：當下就找 PDF，不再開第二次；往下找到的檔不另外列一筆（頁裡的連結字看不出年度）。"""
        page = """<html><a href="/tpcf/annual-reports/231">2025 年度報告</a></html>"""
        inner = """<html><h1>2025 年度報告</h1><a href="/uploads/full.pdf">下載</a></html>"""
        client = FakeClient({TPCF: page, TPCF + "tpcf/annual-reports/231": inner})
        docs = orgsite.discover(client, TPCF)
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0].file_url, TPCF + "uploads/full.pdf")
        self.assertEqual(client.requested.count(TPCF + "tpcf/annual-reports/231"), 1)

    def test_report_files_skip_other_years_and_domains(self):
        files = orgsite._report_files(TPCF_2025, TPCF + "tpcf/annual-reports/231", 114)
        urls = [f.url for f in files]
        self.assertNotIn(TPCF + "uploads/2023年報.pdf", urls)
        self.assertNotIn("https://cdn.elsewhere.example.com/f/2025.pdf", urls)
        self.assertIn("https://files.tpcf.example.org.tw/2026/03/R4Zh.pdf", urls)  # 子網域算組織自己的

    def test_max_follow_robots_and_walked(self):
        client = FakeClient({})
        docs = [self.web(i, 100 + i) for i in range(8)]
        orgsite.follow_web_reports(client, orgsite._RobotsByHost(client), docs)
        self.assertEqual(sum("/annual-reports/" in u for u in client.requested), orgsite.MAX_FOLLOW)
        client = self.client()
        client.pages[TPCF + "robots.txt"] = "User-agent: *\nDisallow: /tpcf/annual-reports/"
        out = orgsite.follow_web_reports(client, orgsite._RobotsByHost(client), [self.web(231, 114)])
        self.assertEqual(out[0].file_url, "")
        client = self.client()
        out = orgsite.follow_web_reports(client, orgsite._RobotsByHost(client), [self.web(231, 114)],
                                         walked={TPCF + "tpcf/annual-reports/231"})
        self.assertEqual((out[0].file_url, client.requested.count(TPCF + "tpcf/annual-reports/231")), ("", 0))


class ReadOutcomeTests(unittest.TestCase):
    """LK-218：讀過沒讀出數字的檔記下來；出錯、下載失敗、名額用完不記；先讀積壓的報告。"""

    def doc(self, year, n, kind="financial", title=None):
        return orgsite.DocLink(year, kind, title or f"{year}年度財務報告", f"{SITE}files/{n}.pdf", SITE)

    def run_fetch(self, pages, backlog=(), targets=(), extractor=None, **kw):
        stats, recorded = orgsite.new_read_stats(), []
        items = list(orgsite.fetch(FakeClient(pages), targets=targets, since_roc=111, extractor=extractor,
                                   backlog=backlog, on_read=lambda *a: recorded.append(a), read_stats=stats, **kw))
        return items, stats, recorded

    def test_backlog_read_in_order_until_quota(self):
        ex = financials.ClaudeExtractor(FakeAnthropic(json.dumps(RAW)), max_calls=2)
        pages = {f"{SITE}files/{n}.pdf": b"%PDF-1 x" for n in ("a", "b", "c")}
        backlog = [("11111111", self.doc(114, "a")), ("22222222", self.doc(113, "b")), ("33333333", self.doc(112, "c"))]
        client = FakeClient(pages)
        items = list(orgsite.fetch(client, since_roc=None, extractor=ex, backlog=backlog))
        self.assertEqual([i.ubn for i in items], ["11111111", "22222222"])
        self.assertNotIn(f"{SITE}files/c.pdf", client.requested)  # 名額用完：不再下載

    def test_empty_recorded_error_and_download_failure_not(self):
        outcomes = {"a": None, "b": "boom"}

        def ex(pdf, year, title, org):
            if b"boom" in pdf:
                ex.last_outcome = financials.ERROR
                return None
            ex.last_outcome = financials.EMPTY
            return None
        ex.last_outcome = ""
        pages = {f"{SITE}files/a.pdf": b"%PDF-1 a", f"{SITE}files/b.pdf": b"%PDF-1 boom"}
        backlog = [("1", self.doc(114, "a")), ("2", self.doc(114, "b")), ("3", self.doc(114, "missing"))]
        items, stats, recorded = self.run_fetch(pages, backlog=backlog, extractor=ex)
        self.assertEqual(items, [])
        self.assertEqual(recorded, [("1", f"{SITE}files/a.pdf", "empty")])
        self.assertEqual(stats, {"read": 2, "found": 0, "empty": 1, "partial": 0, "error": 1, "download_failed": 1})
        self.assertTrue(outcomes)

    def test_old_year_counts_as_empty(self):
        def ex(pdf, year, title, org):
            return {"year": 105, "total_revenue": 1}
        items, stats, recorded = self.run_fetch({f"{SITE}files/a.pdf": b"%PDF-1"}, backlog=[("1", self.doc(114, "a"))],
                                                extractor=ex)
        self.assertEqual((items, stats["empty"], len(recorded)), ([], 1, 1))

    def test_found_item_uses_read_url(self):
        web = orgsite.DocLink(114, "annual", "2025 年度報告", SITE + "report/2025", SITE, file_url=SITE + "files/x.pdf")

        def ex(pdf, year, title, org):
            return {"year": year, "total_revenue": 5}
        items, stats, _ = self.run_fetch({SITE + "files/x.pdf": b"%PDF-1"}, backlog=[("1", web)], extractor=ex)
        self.assertEqual(items[0].data["document_url"], SITE + "files/x.pdf")
        self.assertEqual(stats["found"], 1)

    def test_crawl_skips_empty_docs_before_pick_and_seen_after(self):
        """同一年：財報讀過沒讀出數字 → 改讀年報；已經讀出數字的那年不再讀別份。"""
        page = """<html>
        <a href="/files/f114.pdf">114年度財務報告</a><a href="/files/a114.pdf">114年度年報</a>
        <a href="/files/f113.pdf">113年度財務報告</a><a href="/files/a113.pdf">113年度年報</a></html>"""
        pages = {SITE: page, **{f"{SITE}files/{n}.pdf": b"%PDF-1" for n in ("f114", "a114", "f113", "a113")}}
        read = []

        def ex(pdf, year, title, org):
            read.append(title)
            return {"year": year, "total_revenue": 1}
        self.run_fetch(pages, targets=[("1", SITE)], extractor=ex,
                       empty_docs={SITE + "files/f114.pdf"},
                       seen_docs={SITE + "files/f114.pdf", SITE + "files/f113.pdf"})
        self.assertEqual(read, ["114年度年報"])

    def test_backlog_doc_not_read_again_when_crawled(self):
        page = '<html><a href="/files/f114.pdf">114年度財務報告</a></html>'
        read = []

        def ex(pdf, year, title, org):
            read.append(year)
            return {"year": year, "total_revenue": 1}
        self.run_fetch({SITE: page, SITE + "files/f114.pdf": b"%PDF-1"}, backlog=[("1", self.doc(114, "f114"))],
                       targets=[("1", SITE)], extractor=ex)
        self.assertEqual(read, [114])

    def test_backlog_stops_after_many_download_failures(self):
        calls = []

        def ex(pdf, year, title, org):
            calls.append(year)
            return None
        backlog = [(str(i), self.doc(114, f"gone{i}")) for i in range(orgsite.MAX_BACKLOG_DOWNLOAD_FAILS + 5)]
        backlog.append(("9", self.doc(114, "ok")))
        _, stats, _ = self.run_fetch({SITE + "files/ok.pdf": b"%PDF-1"}, backlog=backlog, extractor=ex)
        self.assertEqual(stats["download_failed"], orgsite.MAX_BACKLOG_DOWNLOAD_FAILS)
        self.assertEqual(calls, [])


class ReadScopeTests(unittest.TestCase):
    """LK-323：不是整個組織整年的財報記原因、不再讀；讀報告時帶組織名稱；同一年讀過的不重複讀。"""

    doc, run_fetch = ReadOutcomeTests.doc, ReadOutcomeTests.run_fetch
    PAGE = """<html><a href="/files/a-unit.pdf">114年度日照中心財務報表</a>
        <a href="/files/b-whole.pdf">114年度基金會財務報表</a></html>"""

    def crawl(self, **kw):
        """爬一頁有兩份 114 年財報的官網（照網址排序，據點那份在前），回傳這次讀了哪幾份的標題。"""
        read = []

        def ex(pdf, year, title, org):
            read.append(title)
            return {"year": year, "total_revenue": 1}
        pages = {SITE: self.PAGE, SITE + "files/a-unit.pdf": b"%PDF-1", SITE + "files/b-whole.pdf": b"%PDF-1"}
        self.run_fetch(pages, targets=[("1", SITE)], extractor=ex, **kw)
        return read

    def test_partial_recorded_with_reason(self):
        def ex(pdf, year, title, org):
            ex.last_outcome, ex.last_note = financials.PARTIAL, "附設機構或據點的報告：某日照中心"
            return None
        ex.last_outcome = ex.last_note = ""
        items, stats, recorded = self.run_fetch({f"{SITE}files/a.pdf": b"%PDF-1"}, backlog=[("1", self.doc(114, "a"))],
                                                extractor=ex)
        self.assertEqual(items, [])
        self.assertEqual(recorded, [("1", f"{SITE}files/a.pdf", "partial", "附設機構或據點的報告：某日照中心")])
        self.assertEqual((stats["read"], stats["partial"], stats["empty"], stats["found"]), (1, 1, 0, 0))

    def test_org_name_passed_from_backlog_and_crawl(self):
        got = []

        def ex(pdf, year, title, org):
            got.append((title, org))
            return {"year": year, "total_revenue": 1}
        page = '<html><a href="/files/f114.pdf">114年度財務報告</a></html>'
        pages = {SITE: page, SITE + "files/f114.pdf": b"%PDF-1", SITE + "files/b.pdf": b"%PDF-1"}
        self.run_fetch(pages, backlog=[("2", self.doc(113, "b"))], targets=[("1", SITE)], extractor=ex,
                       org_name=lambda ubn: f"組織{ubn}")
        self.assertEqual(got, [("113年度財務報告", "組織2"), ("114年度財務報告", "組織1")])

    def test_first_found_is_read_without_history(self):
        self.assertEqual(self.crawl(), ["114年度日照中心財務報表"])

    def test_same_year_not_read_twice(self):
        """第二份已經讀出 114 年：不再讀第一份（以前會讀，讀出來的直接蓋掉對的）。"""
        whole = SITE + "files/b-whole.pdf"
        self.assertEqual(self.crawl(seen_docs={whole}, read_years={"1": {whole: {114}}}), [])
        # 別的組織讀過同一份檔，不影響這個組織挑哪一份
        self.assertEqual(self.crawl(seen_docs={whole}, read_years={"2": {whole: {114}}}), ["114年度日照中心財務報表"])

    def test_year_read_from_backlog_counts_in_the_same_run(self):
        """同一晚：積壓的那份先讀出 114 年，接著爬到這一家，不再讀同一年的另一份。"""
        whole = orgsite.DocLink(114, "financial", "114年度基金會財務報表", SITE + "files/b-whole.pdf", SITE)
        self.assertEqual(self.crawl(backlog=[("1", whole)]), ["114年度基金會財務報表"])
        self.assertEqual(self.crawl(backlog=[("2", whole)]), ["114年度基金會財務報表", "114年度日照中心財務報表"])

    def test_not_accepted_file_makes_way_for_another(self):
        unit = SITE + "files/a-unit.pdf"
        self.assertEqual(self.crawl(read_years={"1": {unit: set()}}), ["114年度基金會財務報表"])

    def test_settled_year_is_not_read(self):
        self.assertEqual(self.crawl(settled={("1", 114)}), [])
        self.assertEqual(self.crawl(settled={("1", 113), ("2", 114)}), ["114年度日照中心財務報表"])
        skipped = [0]
        list(orgsite.fetch(FakeClient({SITE: self.PAGE}), targets=[("1", SITE)], skipped_docs=skipped, settled={("1", 114)}))
        self.assertEqual(skipped, [0])  # 沒設金鑰時，本來就不用讀的也不算「跳過未讀」


class PickWithHistoryTests(unittest.TestCase):
    """LK-323：pick_for_extraction 的 read_years。"""

    def doc(self, n, year=114, kind="financial", title=None):
        return orgsite.DocLink(year, kind, title or f"{year}年度財務報告", n if n.startswith("http") else f"{SITE}{n}.pdf", SITE)

    def pick(self, docs, **read):
        years = {(k if k.startswith("http") else f"{SITE}{k}.pdf"): v for k, v in read.pop("urls", read).items()}
        return [d.url.removeprefix(SITE).removesuffix(".pdf") for d in orgsite.pick_for_extraction(docs, years)]

    def test_already_read_wins_only_when_otherwise_equal(self):
        a, b = self.doc("a"), self.doc("b")
        self.assertEqual(self.pick([a, b]), ["a"])
        self.assertEqual(self.pick([a, b], b={114}), ["b"])
        annual = self.doc("y", kind="annual", title="114年度年報")
        self.assertEqual(self.pick([annual, a], y={114}), ["a"])  # 較正式的財報照樣勝出

    def test_income_statement_still_beats_a_read_balance_sheet(self):
        """只讀過資產負債表的年度，後來出現收支表：照樣讀收支表（LK-214）。"""
        balance = self.doc("bs", title="114年度資產負債表")
        income = self.doc("ie", title="114年度收支決算表")
        self.assertEqual(self.pick([balance, income], bs={114}), ["ie"])

    def test_file_with_another_years_numbers_makes_way(self):
        """網站標 114、讀出來是 113 年的檔：對 114 年沒用，改讀 114 年的別份；對 113 年還是算讀過。"""
        wrong, right = self.doc("old"), self.doc("new")
        self.assertEqual(self.pick([wrong, right], old={113}), ["new"])
        self.assertEqual(self.pick([wrong], old={113}), [])
        self.assertEqual(self.pick([self.doc("old", year=113), self.doc("z", year=113)][::-1], old={113}), ["old"])

    def test_not_accepted_file_is_dropped(self):
        self.assertEqual(self.pick([self.doc("a"), self.doc("b")], a=set()), ["b"])
        self.assertEqual(self.pick([self.doc("a")], a=set()), [])

    def test_drive_links_compared_in_one_form(self):
        share = "https://drive.google.com/open?id=1AbCdEfGhIjKlMnOpQrStUvWxYz012345"
        view = orgsite.canonical_url(share)
        self.assertNotEqual(share, view)
        self.assertEqual(self.pick([self.doc("a"), self.doc(share)], urls={view: {114}}), [share])


class ExtractorOutcomeTests(unittest.TestCase):
    def test_api_outcomes(self):
        ex = financials.ClaudeExtractor(FakeAnthropic(json.dumps(RAW)), max_calls=1)
        self.assertFalse(ex.exhausted)
        ex(b"%PDF", 113, "t")
        self.assertEqual(ex.last_outcome, financials.OK)
        self.assertTrue(ex.exhausted)
        ex(b"%PDF", 113, "t")
        self.assertEqual(ex.last_outcome, financials.QUOTA)
        ex = financials.ClaudeExtractor(FakeAnthropic(json.dumps({"fiscal_year_roc": 113})))
        ex(b"%PDF", 113, "t")
        self.assertEqual(ex.last_outcome, financials.EMPTY)
        ex = financials.ClaudeExtractor(FakeAnthropic("{}", "refusal"))
        ex(b"%PDF", 113, "t")
        self.assertEqual(ex.last_outcome, financials.ERROR)
        ex = financials.ClaudeExtractor(FakeAnthropic("not json"))
        ex(b"%PDF", 113, "t")
        self.assertEqual(ex.last_outcome, financials.ERROR)

    def test_outcome_for_plain_functions(self):
        f = lambda *a: None  # noqa: E731
        self.assertEqual(financials.outcome(f, None), financials.EMPTY)
        self.assertEqual(financials.outcome(f, {"x": 1}), financials.OK)
        self.assertFalse(financials.exhausted(f))


class ReportTitleTests(unittest.TestCase):
    """報告標題不帶檔案格式徽章與下載按鈕的字（LK-273）；年度、種類照舊看連結字、title、aria-label 接起來的整串。"""

    TDTB = """<html><body>
<a href="https://tdtb.org/File/download?fileUUID=621814bd-1" title="點選下載 中華民國114年_年度收支決算 PDF檔案" download="">
  <label class="badge bg-danger">PDF</label>
  中華民國114年_年度收支決算
</a></body></html>"""

    def _one(self, html, page="https://npo.example.org/disclosure"):
        docs, _ = orgsite.parse_links(html, page)
        self.assertEqual(len(docs), 1, docs)
        return docs[0]

    def test_badge_and_download_words_left_out(self):
        d = self._one(self.TDTB, "https://tdtb.org/about")
        self.assertEqual(d.title, "中華民國114年年度收支決算")
        self.assertEqual((d.year, d.doc_kind), (114, "financial"))

    def test_generic_link_text_falls_back_to_title_attribute(self):
        d = self._one('<a href="/files/a.pdf" title="點選下載 2023年度財務報告 PDF檔案">PDF</a>')
        self.assertEqual(d.title, "2023年度財務報告")
        d = self._one('<a href="/files/a.pdf" title="點選下載 2023年度財務報告 PDF檔案">下載</a>')
        self.assertEqual(d.title, "2023年度財務報告")

    def test_title_attribute_with_year_wins_over_bare_link_text(self):
        d = self._one('<a href="/files/a.pdf" title="2023年度財務報告">財務報告</a>')
        self.assertEqual((d.title, d.year), ("2023年度財務報告", 112))

    def test_all_generic_keeps_filename_or_year_label(self):
        d = self._one('<div><p>2023 財務報告</p><a href="/files/fin_2023.pdf" title="下載">PDF</a></div>')
        self.assertEqual(d.title, "fin_2023")
        d = self._one('<div><p>2023 財務報告</p><a href="/files/2023.pdf" title="PDF">下載</a></div>')
        self.assertEqual(d.title, "112 年度財務報告")

    def test_clean_title(self):
        cases = {
            "PDF 中華民國114年_年度報告": "中華民國114年年度報告",
            "點選下載 2023年度財務報告 PDF檔案": "2023年度財務報告",
            "2023 年報 (PDF 檔)": "2023 年報",
            "2023 年報 PDF 檔": "2023 年報",
            "2023年報.pdf": "2023年報",
            "PDF 版年報": "PDF 版年報",  # 名稱本身的「PDF 版」不清
            "下載": "",
            "PDF": "",
            "2023_2024 年報": "2023_2024 年報",  # 數字之間的底線不動
            "111財務報表_大龍峒": "111財務報表 大龍峒",  # 中文旁的底線換空白，只有「年_」直接拿掉
            "惠光114年_決算備查公文(pdf檔) (另開新視窗)": "惠光114年決算備查公文",
            "點此下載 > 113年度工作報告": "113年度工作報告",
            "[下載]114年仁愛基金會財務報表.pdf": "114年仁愛基金會財務報表",
            "2022年芒草心年報PDF請點此下載": "2022年芒草心年報",
            "114年度補助申請": "114年度補助申請",  # 結尾的「請」要接下載才清
            "〖 2023年芒草心年報PDF請點此下載 〗": "2023年芒草心年報",
            "[ 📥 下載：114年度完整工作報告書 (PDF) ]": "114年度完整工作報告書",
            "點此下載＞ 113人安財務報表暨會計師查核報告": "113人安財務報表暨會計師查核報告",
            "| Size: 2 MB 2023-06-12 111財務報表_大龍峒": "111財務報表 大龍峒",
            "113弱勢家庭節慶關懷成果報告<中市社團字第1120151050號>": "113弱勢家庭節慶關懷成果報告<中市社團字第1120151050號>",
            "pdf 開啟新視窗到 2022年年報.pdf": "2022年年報",
            "開啟新視窗，連結至：Climate Transition Finance Handbook - June 2023": "Climate Transition Finance Handbook - June 2023",
            "➤2023 Peace Winds Annual Report (PDF)": "2023 Peace Winds Annual Report",
        }
        for raw, want in cases.items():
            self.assertEqual(orgsite.clean_title(raw), want, raw)

    def test_clean_stored_title(self):
        stored = "PDF 中華民國114年_年度報告 點選下載 中華民國114年_年度報告 PDF檔案"
        self.assertEqual(orgsite.clean_stored_title(stored), "中華民國114年年度報告")
        self.assertEqual(orgsite.clean_stored_title("2023年報 2023年報"), "2023年報")
        self.assertEqual(orgsite.clean_stored_title("年度報告 點選下載 2023年度報告 PDF檔案"), "2023年度報告")
        self.assertEqual(orgsite.clean_stored_title("下載"), "下載")  # 清完是空的就原樣
        self.assertEqual(orgsite.clean_stored_title("下載成果檔案"), "下載成果檔案")  # 清完太短（「成果」）也原樣
        self.assertEqual(orgsite.clean_stored_title("查看 PDF"), "查看 PDF")
        self.assertEqual(orgsite.clean_stored_title("114年仁愛基金會財務報表 [下載]114年仁愛基金會財務報表.pdf"),
                         "114年仁愛基金會財務報表")
        self.assertEqual(orgsite.clean_stored_title("115年夏令營成果.pdf 下載115年夏令營成果.pdf"), "115年夏令營成果")
        self.assertEqual(orgsite.clean_stored_title("惠光114年_決算備查公文 惠光114年_決算備查公文(pdf檔) (另開新視窗)"),
                         "惠光114年決算備查公文")
        self.assertEqual(orgsite.clean_stored_title("點此下載 > 113年度工作報告 113年度工作報告"), "113年度工作報告")
        self.assertEqual(orgsite.clean_stored_title("111年度財務報表 [另開新視窗]111年度財務報表(pdf檔)"), "111年度財務報表")
        self.assertEqual(orgsite.clean_stored_title("成果統計 仁啟年度服務成果統計，下載檔案(sjc-annual2022.pdf)"),
                         "成果統計 仁啟年度服務成果統計")
        self.assertEqual(orgsite.clean_stored_title("〖 2023年芒草心年報PDF請點此下載 〗"), "2023年芒草心年報")
        self.assertEqual(orgsite.clean_stored_title("下載 另開新視窗下載 112年度 年報 (112annualreport.pdf)"), "112年度 年報")
        self.assertEqual(orgsite.clean_stored_title("檔案下載 下載李美蓉基金會112年度四大財務報表.pdf(新視窗開啟)"),
                         "李美蓉基金會112年度四大財務報表")
        self.assertEqual(orgsite.clean_stored_title("115年勸募成果報告書.pdf 115年勸募成果報告書.pdf(另開新視窗)"), "115年勸募成果報告書")
        self.assertEqual(orgsite.clean_stored_title("國合會2025年報_20260630.pdf 將另開新視窗下載國合會2025年報_20260630.pdf"),
                         "國合會2025年報 20260630")
        self.assertEqual(orgsite.clean_stored_title("111年度服務成果統計 另開新視窗前往 111年度服務成果統計.pdf"), "111年度服務成果統計")
        self.assertEqual(orgsite.clean_stored_title("[ 📥 下載：114年度完整工作報告書 (PDF) ]"), "114年度完整工作報告書")
        self.assertEqual(orgsite.clean_stored_title("111年仁啟財務報表 [下載]111年仁啟財務報表(111sjcworkreport.pdf)"),
                         "111年仁啟財務報表")
        self.assertEqual(orgsite.clean_stored_title(
            "112年度會計師查核報告.pdf 112年度會計師查核報告.pdf(112年度會計師查核報告)(另開新視窗)"), "112年度會計師查核報告")
        for t in (stored, "2023年度財務報告", "PDF 版年報"):
            once = orgsite.clean_stored_title(t)
            self.assertEqual(orgsite.clean_stored_title(once), once, t)


class GoogleSitesTest(unittest.TestCase):
    """LK-297：組織自己架的 Google Sites 可以爬，但大家共用 sites.google.com，只認同一個網站路徑。"""

    HCAT = "https://sites.google.com/view/hcatnr/%E6%8D%90%E6%AC%BE"

    def test_org_google_site_is_crawlable(self):
        for url in (self.HCAT, "http://sites.google.com/site/tnspeas/",
                    "https://sites.google.com/twpa.org.tw/home1/",
                    "https://sites.google.com/mail.pcsh.ntpc.edu.tw/c-e-foundation/首頁"):
            self.assertTrue(orgsite.is_crawlable_site(url), url)

    def test_google_sites_home_and_other_google_still_skipped(self):
        for url in ("https://sites.google.com/", "https://sites.google.com/view/",
                    "https://docs.google.com/forms/d/x", "https://www.google.com/maps"):
            self.assertFalse(orgsite.is_crawlable_site(url), url)

    def test_same_site_by_path(self):
        self.assertTrue(orgsite.same_site("https://sites.google.com/view/hcatnr/財務公開", self.HCAT))
        self.assertTrue(orgsite.same_site("https://sites.google.com/view/HCATNR/x", self.HCAT))
        self.assertFalse(orgsite.same_site("https://sites.google.com/view/other/財務公開", self.HCAT))
        self.assertFalse(orgsite.same_site("https://sites.google.com/", self.HCAT))
        self.assertTrue(orgsite.same_site("https://abc.org.tw/a", "https://www.abc.org.tw/b"))
        self.assertFalse(orgsite.same_site("https://abc.org.tw/a", "https://xyz.org.tw/b"))

    def test_other_google_site_links_not_followed(self):
        html = ('<a href="/view/hcatnr/財務公開">財務公開</a>'
                '<a href="https://sites.google.com/view/other/財務公開">財務公開</a>')
        _, nav = orgsite.parse_links(html, self.HCAT)
        self.assertEqual(nav, ["https://sites.google.com/view/hcatnr/財務公開"])

    def test_home_page_is_site_root_not_google(self):
        self.assertEqual(orgsite.home_page(self.HCAT), "https://sites.google.com/view/hcatnr/")
        self.assertIsNone(orgsite.home_page("https://sites.google.com/view/hcatnr/"))
        self.assertEqual(orgsite.home_page("https://sites.google.com/twpa.org.tw/home1/關於"),
                         "https://sites.google.com/twpa.org.tw/home1/")
