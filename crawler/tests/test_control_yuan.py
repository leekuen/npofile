"""監察院糾正案／調查報告（LK-173）：列表解析、關鍵字篩選、轉碼字正規化、被糾正機關、找機構對組織、不存人名。

fixture：列表頁是監察院網站真實的表格結構（2026-12-02 抓），案由裡的委員姓名與當事人姓氏已換成「○」；
案文是真實 PDF 文字層（含換行、頁碼、轉碼字「帅」），人名與姓氏同樣換成「○」。"""

import json
import unittest
from datetime import date
from pathlib import Path

from npofile_crawler import control_yuan as cy
from npofile_crawler.items import Item

FIXTURES = Path(__file__).parent / "fixtures"
PAGES = json.loads((FIXTURES / "control_yuan_pages.json").read_text(encoding="utf-8"))

# 站上組織名冊的一小段（真實名稱與統編）
ORGS = [
    ("02859871", "財團法人台灣省天主教會新竹教區"),
    ("77539289", "財團法人中華文化社會福利事業基金會台北兒童福利中心"),
    ("04140593", "財團法人中華文化社會福利事業基金會"),
    ("18243394", "財團法人新北市私立榮光育幼院"),
    ("00968677", "財團法人天主教福利會"),
    ("52628812", "財團法人臺灣兒童暨家庭扶助基金會"),
    ("01010786", "財團法人淨化社會文教基金會"),
    ("94812298", "財團法人花蓮縣私立禪光慈善社會福利基金會"),
]


def _list(case_type):
    return (FIXTURES / f"control_yuan_list_{case_type}.html").read_text(encoding="utf-8")


def _finder():
    return cy.FacilityFinder(ORGS)


def _pages(pid):
    return [cy.normalize_text(p) for p in PAGES[pid]]


class FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, **kw):
        self.requested.append(url)
        for key, html in self.pages.items():
            if f"n={key}&" in url and "page=1&" in url:
                return type("R", (), {"text": html})()
        return type("R", (), {"text": "<html><table></table></html>"})()

    def request(self, method, url, **kw):
        raise AssertionError("PDF 應該從快取拿")


class ControlYuanTest(unittest.TestCase):
    def test_parse_correction_list(self):
        rows, last = cy.parse_list(_list("correction"), "correction")
        assert last == 14
        by_no = {r.case_no: r for r in rows}
        r = by_no["114社正0010"]
        assert r.decided_on == date(2025, 9, 17)
        assert r.pdf_url == "https://cybsbox.cy.gov.tw/CYBSBoxSSL/edoc/download/76455"
        assert r.page_url.startswith("https://www.cy.gov.tw/CyBsBoxContent.aspx?n=134&s=")
        assert "禪光育幼院" in r.summary and "詳全文" not in r.summary

    def test_parse_investigation_list_uses_investigation_case_no_column(self):
        rows, last = cy.parse_list(_list("investigation"), "investigation")
        assert last == 31
        assert {r.case_no for r in rows} == {"111社調0002", "108內調0015"}
        assert all(r.case_type == "investigation" and "/edoc/download/" in r.pdf_url for r in rows)

    def test_keyword_filter(self):
        rows, _ = cy.parse_list(_list("correction"), "correction")
        picked = {r.case_no for r in rows if cy.is_candidate(r.summary)}
        assert picked == {"114社正0010", "106內正0020"}  # 教育部職場霸凌案不是候選
        assert cy.is_candidate("某縣政府對轄內少年之家院生遭不當對待未善盡督導")
        assert not cy.is_candidate("法務部所屬少年輔育院收容少年之矯正教育成效不彰")  # 矯正機關不收
        assert not cy.is_candidate("交通部對公路養護未盡督導")

    def test_glyph_normalization(self):
        assert cy.normalize_text("財團法人新北市私立榮光育帅院") == "財團法人新北市私立榮光育幼院"
        assert cy.normalize_text("尌讀") == "就讀"
        assert cy.normalize_text("⽅案（下稱）") == "方案(下稱)"  # 康熙部首、全形括號

    def test_respondents_from_correction_text(self):
        assert cy.respondents(PAGES["76455"][0]) == "花蓮縣政府"
        assert cy.respondents(PAGES["40168"][0]) == "苗栗縣政府、新竹縣政府"
        assert cy.respondents(PAGES["67546"][0]) == ""  # 調查報告沒有「被糾正機關」

    def test_name_split_across_pages_maps_to_parent(self):
        """106內正0020：全名「…新竹教區附設苗栗縣私」「2」「立聖方濟育幼院」跨頁；附設機構歸母法人；案由寫了聖方濟育幼院。"""
        rows, _ = cy.parse_list(_list("correction"), "correction")
        row = next(r for r in rows if r.case_no == "106內正0020")
        hits, skipped = cy.find_hits(_finder(), row.summary, _pages("40168"))
        assert [(h.ubn, h.location) for h in hits] == [("02859871", "summary")]
        assert hits[0].facility == "苗栗縣私立聖方濟育幼院"
        # 履勘子句裡的「家扶希望學園」不是安置機構後綴、本來就不會被當成涉案；履勘的機構也不在涉案名單
        assert "52628812" not in {h.ubn for h in hits}

    def test_unmatched_named_facility_goes_to_review_without_ubn(self):
        """114社正0010：「財團法人佛教私立禪光育幼院」站上沒有這個組織 → 統編空白（進審核清單等管理員指定）；名稱相近的基金會不亂對。"""
        rows, _ = cy.parse_list(_list("correction"), "correction")
        row = next(r for r in rows if r.case_no == "114社正0010")
        hits, _ = cy.find_hits(_finder(), row.summary, _pages("76455"))
        assert [(h.ubn, h.name, h.location) for h in hits] == [("", "財團法人佛教私立禪光育幼院", "summary")]

    def test_body_only_mention(self):
        """111社調0002：案由寫「臺北市某兒福中心」（匿名），全名只在案文 → 只在案文。"""
        rows, _ = cy.parse_list(_list("investigation"), "investigation")
        row = next(r for r in rows if r.case_no == "111社調0002")
        hits, _ = cy.find_hits(_finder(), row.summary, _pages("67546"))
        assert [(h.ubn, h.location) for h in hits] == [("77539289", "body")]

    def test_site_visit_institutions_are_not_involved(self):
        """108內調0015：涉案的是匿名的「某安置中心」；列出的 4 家是履勘、座談的機構，不算涉案。"""
        rows, _ = cy.parse_list(_list("investigation"), "investigation")
        row = next(r for r in rows if r.case_no == "108內調0015")
        hits, skipped = cy.find_hits(_finder(), row.summary, _pages("39801"))
        assert hits == []
        assert {s["ubn"] for s in skipped} == {"18243394", "00968677", "52628812", "01010786"}

    def test_involved_institution_also_visited_still_counts(self):
        """103內正0004：約納家園既是事件發生地、也被履勘；履勘那句不算，但別句寫了全名就算（附設歸母法人）。"""
        hits, _ = cy.find_hits(_finder(), "新北市政府未能及早查明所轄兒少安置教養機構約納家園發生之性侵害案件", _pages("40227"))
        assert [(h.ubn, h.location) for h in hits] == [("00968677", "summary")]

    def test_anonymous_names_are_not_collected(self):
        hits, _ = cy.find_hits(_finder(), "臺東縣A安置機構、某育幼院、○○家園、該少年之家發生事件", [])
        assert hits == []

    def test_item_never_stores_summary_or_names(self):
        """不存人名（LK-171 條件）：案由裡的委員姓名、「X姓生輔員」不會進 payload；payload 只有結構化欄位。"""
        summary = "王大明委員提：苗栗縣聖方濟育幼院發生林姓生輔員對陳童施暴案件，爰依法提案糾正。"
        row = cy.CaseRow("correction", "106內正0020", date(2017, 9, 7), summary,
                         "https://cybsbox.cy.gov.tw/CYBSBoxSSL/edoc/download/40168", "https://www.cy.gov.tw/x")
        hits, _ = cy.find_hits(_finder(), summary, _pages("40168"))
        item = cy.to_item(row, hits[0], "苗栗縣政府、新竹縣政府")
        assert isinstance(item, Item) and item.kind == "cy_case" and item.ubn == "02859871"
        body = json.dumps(item.payload(), ensure_ascii=False)
        for name in ("王大明", "林姓", "陳童", "施暴", "○姓"):
            assert name not in body
        assert set(item.payload()) == {"org_name", "facility", "case_no", "case_type", "decided_on", "respondent", "location",
                                       "pages", "pdf_url", "page_url", "facilities_in_case"}

    def test_fetch_downloads_only_candidates(self):
        empty = "<html><table></table></html>"
        client = FakeClient({134: _list("correction").replace("page=2", "page=1").replace("page=14", "page=1"),
                             133: _list("investigation").replace("page=2", "page=1").replace("page=31", "page=1"), 135: empty})
        stats = cy.Stats()
        # PDF 快取給「讀不到」的假檔：只靠案由也要能跑完，不下載非候選的
        pdf_cache = {url: b"not a pdf" for url in [
            "https://cybsbox.cy.gov.tw/CYBSBoxSSL/edoc/download/76455",
            "https://cybsbox.cy.gov.tw/CYBSBoxSSL/edoc/download/40168",
            "https://cybsbox.cy.gov.tw/CYBSBoxSSL/edoc/download/67546",
            "https://cybsbox.cy.gov.tw/CYBSBoxSSL/edoc/download/39801",
        ]}
        listed = [0]
        items = list(cy.fetch(client, orgs=ORGS, listed=listed, stats=stats, pdf_cache=pdf_cache))
        assert listed[0] == 5
        assert stats.candidates == 4 and stats.downloaded == 4 and stats.unreadable == 4
        assert items == [] or all(i.kind == "cy_case" for i in items)
