"""共用官網的報告是誰的（LK-283）：名稱識別字、已註銷的兄弟組織、看不出來的進審核佇列。"""

from unittest import mock

from django.test import TestCase
from npofile_crawler import financials, orgsite
from npofile_crawler.items import Item
from npofile_crawler.sources import SOURCES

from crawling import impact_targets, logo_targets, mission_targets, orgsite_targets, partner_targets
from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRecord
from crawling.shared_sites import OTHER, OWN, UNCLEAR, SharedSites, make_judge, name_marks, site_key
from crawling.tests.http_fakes import http_error
from orgs import period
from orgs.models import FinancialYear, OrgDocument, Organization

A, C = Organization.Status.ACTIVE, Organization.Status.CANCELLED
HK = "https://www.huakuangfamily.org.tw/assets/upload/ckfinder_rwd/files/"
WBC = "https://www.wbc.org.tw/uploads/1/1/9/3/119366350/"
ORGS = [
    ("72880953", "天主教靈醫會醫療財團法人", "http://www.camillians.org.tw/", A),
    ("66252879", "財團法人天主教靈醫會", "http://www.camillians.org.tw/", A),
    ("40927478", "財團法人孩子的書屋文教基金會", "http://www.bookhouse.org.tw", A),
    ("10409786", "社團法人臺東縣教育發展協會", "https://www.bookhouse.org.tw/", C),
    ("14301251", "財團法人天主教華光社會福利基金會", "https://www.huakuangfamily.org.tw/", A),
    ("02746130", "財團法人私立天主教華光智能發展中心", "https://www.huakuangfamily.org.tw/", A),
    ("82398696", "社團法人台灣沐風關懷協會", "https://www.wbc.org.tw/", A),
    ("21841802", "社團法人台中市沐風關懷協會", "http://www.wbc.org.tw/index.php/tw/", A),
    ("31894406", "社團法人台灣一起夢想公益協會", "https://510.org.tw/agencies", A),
    ("91164678", "社團法人花蓮縣五州公益協會", "https://510.org.tw/", A),
    ("11111111", "甲協會", "https://reurl.cc/abc", A),
    ("22222222", "乙協會", "https://reurl.cc/xyz", A),
    ("33333333", "丙基金會", "https://solo.example.org/", A),
]


class SharedSitesTests(TestCase):
    def setUp(self):
        self.s = SharedSites(ORGS)

    def test_groups_by_host_not_short_links(self):
        self.assertEqual(len(self.s.groups), 5)  # 短網址整串不同就不算共用；只登記一家的不算
        self.assertEqual(site_key("https://www.wbc.org.tw/index.php/tw/"), "wbc.org.tw")
        self.assertEqual(site_key("https://www.facebook.com/x"), "")

    def test_name_marks(self):
        self.assertIn("台灣沐", name_marks("社團法人台灣沐風關懷協會", ["社團法人台中市沐風關懷協會"]))
        self.assertIn("台中", name_marks("社團法人台中市沐風關懷協會", ["社團法人台灣沐風關懷協會"]))
        self.assertIn("醫療", name_marks("天主教靈醫會醫療財團法人", ["財團法人天主教靈醫會"]))
        self.assertEqual(name_marks("財團法人天主教靈醫會", ["天主教靈醫會醫療財團法人"]), set())

    def test_title_or_file_name_decides(self):
        j = self.s.judge
        self.assertEqual(j("82398696", "台灣沐風-114年度-財務報表", WBC + "a.pdf"), OWN)
        self.assertEqual(j("21841802", "台灣沐風-114年度-財務報表", WBC + "a.pdf"), OTHER)
        self.assertEqual(j("21841802", "台中沐風-111年度-財務報表", WBC + "b.pdf"), OWN)
        # 標題一樣，看解碼後的檔名
        fund, center = HK + "%E5%9F%BA%E9%87%91%E6%9C%83.pdf", HK + "%E4%B8%AD%E5%BF%83_organized.pdf"
        self.assertEqual(j("14301251", "114年決算及工作報告", fund), OWN)
        self.assertEqual(j("02746130", "114年決算及工作報告", fund), OTHER)
        self.assertEqual(j("02746130", "114年決算及工作報告", center), OWN)
        self.assertEqual(j("14301251", "111年決算及工作報告", HK + "111.pdf"), UNCLEAR)
        # 名稱被對方整個包含的一家：認不出自己的，但別家的認得出
        camillian = "https://www.camillians.org.tw/醫療法人111年度財務報告.pdf"
        self.assertEqual(j("66252879", "111年財務報告", camillian), OTHER)
        self.assertEqual(j("72880953", "111年財務報告", camillian), OWN)

    def test_common_words_are_not_marks(self):
        """「台灣」大家都有，標題只寫「台灣…」看不出是誰的，不能因此判給愛幫或丟掉。"""
        s = SharedSites([("72884584", "財團法人夢想之家教育基金會", "https://dreams.org.tw/", A),
                         ("25650156", "社團法人台灣愛幫慈善公益協會", "https://dreams.org.tw/news", A)])
        self.assertNotIn("台灣", name_marks("社團法人台灣愛幫慈善公益協會", ["財團法人夢想之家教育基金會"]))
        self.assertEqual(s.judge("25650156", "台灣青年培力年度報告", "https://dreams.org.tw/a.pdf"), UNCLEAR)
        self.assertEqual(s.judge("72884584", "台灣青年培力年度報告", "https://dreams.org.tw/a.pdf"), UNCLEAR)

    def test_cancelled_sibling_gets_nothing(self):
        self.assertEqual(self.s.judge("10409786", "1-6月", "https://www.bookhouse.org.tw/files/a.pdf"), OTHER)
        self.assertEqual(self.s.judge("40927478", "1-6月", "https://www.bookhouse.org.tw/files/a.pdf"), OWN)

    def test_unclear_and_single_site(self):
        self.assertEqual(self.s.judge("91164678", "114年財務報表暨會計師查核報告", "https://drive.google.com/file/d/x/view"),
                         UNCLEAR)
        self.assertEqual(self.s.describe("91164678"), "社團法人台灣一起夢想公益協會（31894406）")
        self.assertEqual(self.s.judge("33333333", "甲協會 114 年財報", "https://solo.example.org/a.pdf"), OWN)
        self.assertEqual(self.s.judge("11111111", "乙協會財報", "https://reurl.cc/abc"), OWN)


def doc_item(ubn, title, url, shared=""):
    data = {"year": 114, "doc_kind": "financial", "title": title, "url": url, "found_on": "https://510.org.tw/"}
    if shared:
        data["shared_site"] = shared
    return Item("document", ubn, data, source_url="https://510.org.tw/", external_id=url[-20:])


class NightlyCrawlTests(TestCase):
    """LK-323：judge 寫好之後沒列在來源的參數裡，每晚的爬取從來沒用到，而且沒有任何錯誤訊息。"""

    def test_everything_the_server_prepares_reaches_the_crawler(self):
        prepared = {"orgsite": orgsite_targets.options, "orgsite_mission": mission_targets.options,
                    "orgsite_impact": impact_targets.options, "orgsite_logo": logo_targets.options,
                    "orgsite_partners": partner_targets.options, "tpe_foundations": lambda source: orgsite_targets.read_options()}
        server_only = {"logo_count"}  # 跑完之後伺服器自己看的，不傳給爬蟲（LK-300）
        for key, options in prepared.items():
            with self.subTest(key):
                values = options(CrawlerSource.objects.get(key=key))
                self.assertEqual(set(values) - set(SOURCES[key].options) - server_only, set(), "來源的 options 沒列，爬蟲收不到")

    def test_each_organization_gets_its_own_reports(self):
        fund, kaohsiung, site = "31000011", "31000012", "https://shared.example.org/"
        y = period.since_roc_year() + 3  # 三個年度都在近 5 年內，跨年也不會被濾掉
        for ubn, name in ((fund, "財團法人春風文教基金會"), (kaohsiung, "社團法人高雄市春風關懷協會")):
            Organization.objects.create(ubn=ubn, name=name, website=site)
        page = f"""<html><a href="/f/a.pdf">春風基金會 {y}年度財務報告</a><a href="/f/b.pdf">高雄春風 {y - 1}年度財務報告</a>
            <a href="/f/c.pdf">{y - 2}年度財務報告</a></html>"""
        read = []

        def get(url, **kwargs):
            if url.endswith(".pdf"):
                return mock.Mock(url=url, text="", content=b"%PDF-1", headers={"content-type": "application/pdf"})
            if url.rstrip("/") == site.rstrip("/"):
                return mock.Mock(url=url, text=page, content=b"", headers={"content-type": "text/html"})
            raise http_error(url)

        def extractor(pdf, year, title, org):
            read.append((org, year))
            return {"year": year, "total_revenue": 100, "total_expenses": 90, "surplus": 10, "method": "ai"}
        extractor.last_outcome = financials.OK
        source = CrawlerSource.objects.get(key="orgsite")
        with mock.patch.object(orgsite_targets, "extractor", return_value=extractor):
            run_source(source, client=mock.Mock(get=mock.Mock(side_effect=get)))
        self.assertEqual(set(OrgDocument.objects.values_list("organization__ubn", "year")), {(fund, y), (kaohsiung, y - 1)})
        self.assertEqual(set(FinancialYear.objects.values_list("organization__ubn", "year")), {(fund, y), (kaohsiung, y - 1)})
        self.assertEqual(set(read), {("財團法人春風文教基金會", y), ("社團法人高雄市春風關懷協會", y - 1)})
        held = CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING)  # 看不出是誰的：兩家各留一筆給管理員
        self.assertEqual({(r.ubn, r.payload["year"]) for r in held}, {(fund, y - 2), (kaohsiung, y - 2)})
        self.assertIn("看不出這份報告是哪一家的", held[0].review_note)


class SharedSiteIngestTests(TestCase):
    def setUp(self):
        for ubn, name, website, status in ORGS[8:10]:
            Organization.objects.create(ubn=ubn, name=name, website=website, status=status)
        self.source = CrawlerSource.objects.get(key="orgsite")

    def test_unclear_report_waits_for_review(self):
        url = "https://drive.google.com/file/d/x/view"
        run_source(self.source, items=[doc_item("91164678", "114年財務報表", url, "一起夢想（31894406）"),
                                       doc_item("31894406", "114年財務報表", "https://drive.google.com/file/d/y/view")])
        held = CrawlRecord.objects.get(ubn="91164678")
        self.assertEqual(held.status, CrawlRecord.Status.PENDING)
        self.assertIn("看不出這份報告是哪一家的", held.review_note)
        self.assertFalse(OrgDocument.objects.filter(organization__ubn="91164678").exists())
        self.assertTrue(OrgDocument.objects.filter(organization__ubn="31894406").exists())

    def test_judge_keeps_reports_already_attached(self):
        org = Organization.objects.get(ubn="91164678")
        url = "https://drive.google.com/file/d/x/view"
        OrgDocument.objects.create(organization=org, year=114, kind="financial", title="114年財報", url=url)
        judge = make_judge(SharedSites.from_db())
        link = orgsite.DocLink(114, "financial", "114年財報", url, "https://510.org.tw/")
        self.assertEqual(judge("91164678", link), (UNCLEAR, ""))  # 已經有的不再送審，但也不讀數字
        other = orgsite.DocLink(113, "financial", "113年財報", "https://drive.google.com/file/d/z/view", "")
        self.assertEqual(judge("91164678", other), (UNCLEAR, "社團法人台灣一起夢想公益協會（31894406）"))

    def test_backlog_skips_sibling_reports(self):
        wbc = [("82398696", "社團法人台灣沐風關懷協會"), ("21841802", "社團法人台中市沐風關懷協會")]
        for ubn, name in wbc:
            Organization.objects.create(ubn=ubn, name=name, website="https://www.wbc.org.tw/")
        taichung = Organization.objects.get(ubn="21841802")
        y = period.since_roc_year() + 3  # 三個年度都在近 5 年內，跨年也不會被濾掉（LK-326；網址裡的數字只是檔名）
        OrgDocument.objects.create(organization=taichung, year=y, kind="financial",
                                   title=f"台灣沐風-{y}年度-財務報表", url=WBC + "tw114.pdf")
        OrgDocument.objects.create(organization=taichung, year=y - 1, kind="financial",
                                   title=f"台中沐風-{y - 1}年度-財務報表", url=WBC + "tc113.pdf")
        got = orgsite_targets.backlog(set(), set(), shared=SharedSites.from_db())
        self.assertEqual([(u, d.url) for u, d in got], [("21841802", WBC + "tc113.pdf")])
        OrgDocument.objects.create(organization=taichung, year=y - 2, kind="financial", title=f"{y - 2}年度財務報表",
                                   url=WBC + "112.pdf")
        got = orgsite_targets.backlog(set(), set(), shared=SharedSites.from_db())
        self.assertNotIn(WBC + "112.pdf", [d.url for _, d in got])  # 看不出是誰的也不讀
        self.assertEqual(len(orgsite_targets.backlog(set(), set())), 3)  # 不給對照表＝照舊，三份都排
