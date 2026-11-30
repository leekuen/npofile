"""衛福部社家署 全國性社福財團法人年度決算（LK-25）。

fixtures 是 2026-11-27 從網站下載的真實「年度決算總表」（114 年度）：
芥菜種會（A0001，金額大、有附屬作業組織另一張收支餘絀表）、鄒梅基金會（A0016，捐贈收入為 0）。
"""

import json
import unittest
from pathlib import Path

from npofile_crawler import swft

FX = Path(__file__).parent / "fixtures"


class ParseSettlementTests(unittest.TestCase):
    def test_reads_statement_and_balance_sheet_for_both_years(self):
        r = swft.parse_settlement((FX / "swft_settlement_A0001_114.pdf").read_bytes())
        self.assertEqual(r[114], {
            "total_revenue": 925_529_528, "contributions": 691_692_839, "program_service_revenue": 19_578_538,
            "total_expenses": 829_500_161, "program_expenses": 612_722_001, "admin_expenses": 145_301_494,
            "surplus": 96_029_367,
            # 資產負債表左右兩半各有 114、113 兩欄
            "total_assets": 1_347_134_412, "total_liabilities": 358_286_313, "net_assets": 988_848_099,
        })
        self.assertEqual(r[113]["contributions"], 466_227_543)
        self.assertEqual(r[113]["net_assets"], 892_453_902)

    def test_zero_is_zero_not_missing_and_deficit_is_negative(self):
        r = swft.parse_settlement((FX / "swft_settlement_A0016_114.pdf").read_bytes())
        self.assertEqual(r[114]["contributions"], 0)
        self.assertEqual(r[114]["total_revenue"], 1_912_111)
        self.assertEqual(r[114]["surplus"], -1_366_429)

    def test_not_a_settlement_pdf(self):
        self.assertEqual(swft.parse_settlement(b"%PDF-1.4\n%%EOF"), {})


class FakeResponse:
    def __init__(self, payload=None, content=b""):
        self._payload, self.content = payload, content

    def json(self):
        return self._payload


class FakeClient:
    """照網站的回應形狀回：兩頁清單、年度清單、年度明細、決算 PDF。"""

    def __init__(self):
        self.calls = []

    def post(self, url, json=None, **kw):
        self.calls.append(("POST", url, json))
        if url.endswith("/searchFront"):
            rows = {
                1: [{"uuid": "U1", "no": "A0001", "name": "財團法人基督教芥菜種會"},
                    {"uuid": "U2", "no": "A0099", "name": "財團法人對不到的基金會"}],
                2: [{"uuid": "U3", "no": "A0016", "name": "財團法人鄒梅基金會"}],
            }[json["page"]]
            return FakeResponse({"pagination": {"total": 3, "page": json["page"], "pageSize": 2}, "resultList": rows})
        if url.endswith("/FF0100"):
            name = {"U1": "A0001", "U3": "A0016"}[json["foundUUID"]]
            return FakeResponse(content=(FX / f"swft_settlement_{name}_114.pdf").read_bytes())
        raise AssertionError(url)

    def get(self, url, **kw):
        self.calls.append(("GET", url, None))
        if "/getYearList/" in url:
            return FakeResponse({"yearList": ["2026", "2025", "2024"], "isSuccess": True})
        if "/getDetail/" in url:
            uuid, ad = url.rsplit("/", 2)[-2:]
            if ad == "2026":  # 今年度只有預算
                return FakeResponse({"fSRSettlementReportList": [], "budgetReportList": [{}]})
            return FakeResponse({"fSRSettlementReportList": [{"uuid": f"S-{uuid}-{ad}", "foundUUID": uuid, "year": ad}]})
        raise AssertionError(url)


class FetchTests(unittest.TestCase):
    ORGS = [("10000001", "財團法人基督教芥菜種會"), ("10000016", "財團法人鄒梅基金會")]

    def run_fetch(self, **kw):
        client = FakeClient()
        return client, list(swft.fetch(client, since_roc=113, orgs=self.ORGS, **kw))

    def test_one_item_per_matched_foundation_and_year(self):
        _, items = self.run_fetch()
        self.assertEqual([(i.ubn, i.external_id) for i in items],
                         [("10000001", "A0001-114"), ("10000001", "A0001-113"),
                          ("10000016", "A0016-114"), ("10000016", "A0016-113")])
        first = items[0]
        self.assertEqual(first.kind, "financial")
        self.assertEqual(first.data["year"], 114)
        self.assertEqual(first.data["contributions"], 691_692_839)
        self.assertEqual(first.data["method"], "official")
        self.assertEqual(first.data["document_title"], "財團法人基督教芥菜種會 114 年度決算總表")
        self.assertEqual(first.data["filer_no"], "A0001")
        json.dumps(first.payload())  # 能存成 JSON

    def test_year_not_in_its_own_pdf_is_left_empty(self):
        # 假的 113 年度也回 114 年度的 PDF：113 年那欄是前一年，只取「自己年度」那欄就對得上
        _, items = self.run_fetch()
        self.assertEqual(items[1].data["contributions"], 466_227_543)

    def test_skips_known_reports_and_unmatched_names(self):
        client, items = self.run_fetch(have={"A0001-114", "A0001-113"})
        self.assertEqual([i.external_id for i in items], ["A0016-114", "A0016-113"])
        self.assertFalse(any("U2" in c[1] or (c[2] or {}).get("foundUUID") == "U2" for c in client.calls))
        self.assertFalse(any(c[2] and c[2].get("foundUUID") == "U1" for c in client.calls))

    def test_listed_counts_foundations_even_when_nothing_new(self):
        # 全部都收過了：一份都不產出，但清單有讀到 3 家，crawl 才不會當成網站改版（LK-60）
        listed = [0]
        _, items = self.run_fetch(have={"A0001-114", "A0001-113", "A0016-114", "A0016-113"}, listed=listed)
        self.assertEqual(items, [])
        self.assertEqual(listed, [3])

    def test_limit_counts_downloaded_reports(self):
        _, items = self.run_fetch(limit=1)
        self.assertEqual(len(items), 1)


class AttachmentClient:
    """getDetail 回已公開附件（settlementReportFile）、沒有決算（只驗附件這一段，不需要 PDF fixture）。"""

    def __init__(self, files):
        self.files, self.calls = files, []

    def post(self, url, json=None, **kw):
        self.calls.append(("POST", url, json))
        if url.endswith("/searchFront"):
            return FakeResponse({"pagination": {"total": 1, "page": 1, "pageSize": 12},
                                 "resultList": [{"uuid": "U1", "no": "A0001", "name": "財團法人基督教芥菜種會"}]})
        raise AssertionError(url)

    def get(self, url, **kw):
        self.calls.append(("GET", url, None))
        if "/getYearList/" in url:
            return FakeResponse({"yearList": ["2025"], "isSuccess": True})
        if "/getDetail/" in url:
            return FakeResponse({"fSRSettlementReportList": [], "settlementReportFile": self.files})
        raise AssertionError(url)


class AttachmentTests(unittest.TestCase):
    ORGS = [("10000001", "財團法人基督教芥菜種會")]
    FILES = [
        {"id": "W1", "officialFileName": "工作報告及財務報表", "isPublished": "Y"},
        {"id": "N1", "officialFileName": "財務報表附註", "isPublished": "Y"},
        {"id": "C1", "officialFileName": "會計師財務查核簽證報告", "isPublished": "Y"},
        {"id": "U1", "officialFileName": "工作報告及財務報表", "isPublished": None},   # 未公開：即使是工作報告也不收
        {"id": "S1", "officialFileName": "監察人報告書", "isPublished": "Y"},          # 已公開但不是報告本體
        {"id": "B1", "officialFileName": "董事會議紀錄（含簽到表）", "isPublished": "Y"},  # 已公開但不收
    ]

    def run_fetch(self, files=None, **kw):
        client = AttachmentClient(self.FILES if files is None else files)
        return client, list(swft.fetch(client, since_roc=113, orgs=self.ORGS, **kw))

    def test_only_published_reports_become_documents(self):
        _, items = self.run_fetch()
        # 工作報告→work、財務報表附註與會計師查核報告→financial；未公開與監察人報告、董事會議紀錄都不產生
        self.assertEqual(
            [(i.kind, i.data["doc_kind"], i.external_id) for i in items],
            [("document", "work", "A0001-114-doc-W1"),
             ("document", "financial", "A0001-114-doc-N1"),
             ("document", "financial", "A0001-114-doc-C1")],
        )

    def test_unpublished_and_non_report_attachments_produce_no_item(self):
        _, items = self.run_fetch()
        ids = {i.external_id for i in items}
        self.assertNotIn("A0001-114-doc-U1", ids)  # 未公開的工作報告
        self.assertNotIn("A0001-114-doc-S1", ids)  # 監察人報告書
        self.assertNotIn("A0001-114-doc-B1", ids)  # 董事會議紀錄
        self.assertEqual(len(items), 3)

    def test_document_fields(self):
        _, items = self.run_fetch()
        work = items[0]
        self.assertEqual(work.data["year"], 114)   # 2025 查詢年回的是 114 年度檔
        self.assertEqual(work.data["title"], "工作報告及財務報表")
        self.assertEqual(work.data["url"], "https://swft.sfaa.gov.tw/api/system/announcement/download/W1")
        self.assertEqual((work.data["found_on"], work.source_url), (swft.SITE_URL, swft.SITE_URL))
        json.dumps(work.payload())  # 能存成 JSON

    def test_already_collected_attachments_are_not_refetched(self):
        # 已收過的附件 id 接到 have 就不再產出；同年其他新公開的照收
        _, items = self.run_fetch(have={"A0001-114-doc-W1"})
        self.assertEqual([i.external_id for i in items],
                         ["A0001-114-doc-N1", "A0001-114-doc-C1"])

    def test_no_published_attachments_produces_nothing(self):
        _, items = self.run_fetch(files=[])
        self.assertEqual(items, [])


if __name__ == "__main__":
    unittest.main()
