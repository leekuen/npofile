"""臺北市社會局「基金會公開資料查詢」（LK-236）：名冊每家都收、報告只收對到組織的、不收計畫預算與監察人報告、
收支餘絀表＋資產負債表合成一份讀數字、有會計師稽核報告標查核、已收過的不再下載。"""

import unittest
from datetime import date
from pathlib import Path

import pypdfium2 as pdfium

from npofile_crawler import financials, orgsite
from npofile_crawler import tpe_foundations as tpe

FX = Path(__file__).parent / "fixtures"
RECEIVE_PDF = (FX / "moe_receive_scsb_113.pdf").read_bytes()  # 2 列的接受清冊（企業與基金會）
PAY_PDF = (FX / "moe_pay_lingtung_113.pdf").read_bytes()

LIN = "財團法人林公國長家祠慈善基金會"
OTHER = "財團法人站上沒有的慈善基金會"
ORGS = [("11111111", LIN)]


def report(year, code, title):
    return {"FileName": f"N20006_{year}_{code}_GUID-{code}.pdf", "Report": f"{year}年度_{title}"}


DETAILS = {
    "N20006": {"FoundationID": "N20006", "FoundationName": LIN, "RegisteredNo": "北市社三字第100號",
               "RegisteredDate": "62/02/08", "AdminName": "某董事長", "PhoneNo": "02-1234",
               "RegisteredFoundation": 1000000, "RegisteredAssets": 2500000,
               "FoundationReport": [
                   report(114, "RT01", "工作計畫"), report(114, "RT02", "經費預算"), report(114, "RT08", "監察人報告"),
                   report(114, "RT03", "工作報告"), report(114, "RT04", "資產負債表"), report(114, "RT05", "收支餘絀表"),
                   report(114, "RT06", "淨值變動表"), report(114, "RT09", "會計師稽核報告"),
                   report(114, "RT10", "接受補助捐贈名單清冊"),
                   report(105, "RT03", "工作報告"),  # 近 5 年以前：不收
               ]},
    "N99999": {"FoundationID": "N99999", "FoundationName": OTHER, "RegisteredNo": "", "RegisteredDate": "",
               "FoundationReport": [report(114, "RT03", "工作報告")]},
}


class Resp:
    def __init__(self, json=None, content=b"", ctype="application/json"):
        self._json = json
        self.content = content
        self.headers = {"content-type": ctype}

    def json(self):
        return self._json


class FakePlatform:
    def __init__(self):
        self.downloads = []

    def get(self, url, params=None, max_bytes=None, **_):
        if url == tpe.LIST_API:
            return Resp({"Data": [{"FoundationID": k, "FoundationName": v["FoundationName"]} for k, v in DETAILS.items()]})
        if url == tpe.DETAIL_API:
            return Resp({"Data": DETAILS[params["FoundationID"]]})
        if url.startswith(tpe.DOWNLOAD):
            self.downloads.append(url)
            pdf = RECEIVE_PDF if "RT10" in url else PAY_PDF
            return Resp(content=pdf, ctype="application/octet-stream")
        raise AssertionError(url)


class FakeExtractor:
    def __init__(self, year=114):
        self.calls = []
        self.year = year

    def __call__(self, pdf, year, title, org):
        self.calls.append((len(pdfium.PdfDocument(pdf)), year, title, org))
        return {"year": self.year, "audited": None, "total_revenue": 100, "total_expenses": 80, "total_assets": 500,
                "notes": "", "method": "ai"}


def run(**kwargs):
    client = FakePlatform()
    kwargs.setdefault("orgs", ORGS)
    items = list(tpe.fetch(client, since_roc=110, today=date(2026, 12, 6), **kwargs))
    return client, items


class FetchTests(unittest.TestCase):
    def test_registry_for_every_foundation_without_people(self):
        _, items = run()
        reg = {i.external_id: i for i in items if i.kind == "registry"}
        self.assertEqual(set(reg), {"N20006", "N99999"})
        self.assertEqual(reg["N20006"].ubn, "11111111")
        self.assertEqual(reg["N99999"].ubn, "")  # 對不到：照存，等管理員指定
        d = reg["N20006"].data
        self.assertEqual((d["authority"], d["permit_no"], d["founded_on"], d["permitted_assets"], d["registered_assets"]),
                         ("臺北市政府社會局", "北市社三字第100號", "1973-02-08", 1000000, 2500000))
        self.assertNotIn("某董事長", str(d))
        self.assertNotIn("02-1234", str(d))

    def test_documents_only_work_and_financial_for_matched(self):
        _, items = run()
        docs = [i for i in items if i.kind == "document"]
        self.assertEqual({(i.ubn, i.data["year"], i.data["doc_kind"]) for i in docs},
                         {("11111111", 114, "work"), ("11111111", 114, "financial")})
        fin = next(i for i in docs if i.data["doc_kind"] == "financial")
        self.assertIn("RT05", fin.data["url"])  # 財務報告連到收支餘絀表
        self.assertTrue(fin.data["url"].startswith(tpe.DOWNLOAD + "?FileName="))
        self.assertFalse(any("RT01" in str(i.data) or "RT02" in str(i.data) or "RT08" in str(i.data) for i in items))

    def test_financial_merges_two_statements_and_marks_audited(self):
        ex = FakeExtractor()
        stats = orgsite.new_read_stats()
        _, items = run(extractor=ex, read_stats=stats)
        pages = len(pdfium.PdfDocument(PAY_PDF))
        self.assertEqual(ex.calls, [(pages * 2, 114, f"{LIN} 114 年度收支餘絀表、資產負債表", LIN)])  # 帶基金會名稱（LK-323）
        fin = [i for i in items if i.kind == "financial"]
        self.assertEqual(len(fin), 1)
        self.assertEqual((fin[0].ubn, fin[0].external_id, fin[0].data["year"], fin[0].data["audited"]),
                         ("11111111", "N20006-114-financial", 114, True))
        self.assertIn("RT05", fin[0].data["document_url"])
        self.assertEqual(stats["found"], 1)

    def test_statement_for_previous_year_kept_under_its_own_year(self):
        # 平台標 114、報表其實是 113 年度：記在 113（不超過 MAX_YEAR_LAG 年）
        _, items = run(extractor=FakeExtractor(year=113))
        fin = [i for i in items if i.kind == "financial"]
        self.assertEqual([(i.data["year"], i.external_id) for i in fin], [(113, "N20006-114-financial")])

    def test_year_mismatch_is_recorded_empty(self):
        seen = []
        _, items = run(extractor=FakeExtractor(year=115), on_read=lambda *a: seen.append(a))
        self.assertFalse([i for i in items if i.kind == "financial"])
        self.assertEqual(seen[0][0], "11111111")
        self.assertEqual(seen[0][2], financials.EMPTY)

    def test_not_whole_foundation_recorded_with_reason(self):
        """LK-323：讀到附設機構或期中的報表：不收數字，記下原因之後不再讀；報告文件照收。"""
        def ex(pdf, year, title, org):
            ex.last_outcome, ex.last_note = financials.PARTIAL, "不滿一年（2025-01-01～2025-06-30）"
            return None
        ex.last_outcome = ex.last_note = ""
        seen, stats = [], orgsite.new_read_stats()
        _, items = run(extractor=ex, on_read=lambda *a: seen.append(a), read_stats=stats)
        self.assertFalse([i for i in items if i.kind == "financial"])
        self.assertTrue([i for i in items if i.kind == "document" and i.data["doc_kind"] == "financial"])
        self.assertEqual((seen[0][0], *seen[0][2:]), ("11111111", financials.PARTIAL, "不滿一年（2025-01-01～2025-06-30）"))
        self.assertEqual((stats["read"], stats["partial"], stats["found"]), (1, 1, 0))

    def test_no_extractor_counts_skipped(self):
        skipped = [0]
        _, items = run(skipped_docs=skipped)
        self.assertEqual(skipped, [1])
        self.assertFalse([i for i in items if i.kind == "financial"])

    def test_annual_list(self):
        _, items = run()
        lists = [i for i in items if i.kind == "annual_list"]
        self.assertTrue(lists)
        self.assertEqual(lists[0].external_id, "N20006-114-RT10")
        # 年度看檔案內容（標題「113年度接受獎助、捐贈名單清冊」），不照平台標的 114
        self.assertEqual((lists[0].ubn, lists[0].data["year"], lists[0].data["platform_year"]), ("11111111", 113, 114))
        self.assertTrue(lists[0].data["sha256"])

    def test_same_file_reuploaded_to_another_year_collected_once(self):
        DETAILS["N20006"]["FoundationReport"].append(report(115, "RT10", "接受補助捐贈名單清冊"))
        try:
            client, items = run()
            lists = [i for i in items if i.kind == "annual_list"]
            self.assertEqual([i.external_id for i in lists], ["N20006-114-RT10"])  # 舊年度先收，115 那份是同一個檔
            self.assertEqual(len(client.downloads), 2)
            # 下次：114 那份收過（have），115 那份下載後跟收過的檔一樣，不收
            client, items = run(have={"N20006-114-RT10"}, have_hashes={lists[0].data["sha256"]})
            self.assertFalse([i for i in items if i.kind == "annual_list"])
        finally:
            DETAILS["N20006"]["FoundationReport"].pop()

    def test_have_and_empty_skip_downloads(self):
        doc_url = tpe.file_url("N20006_114_RT05_GUID-RT05.pdf", "114年度_收支餘絀表")
        ex = FakeExtractor()
        client, items = run(extractor=ex, have={"N20006-114-RT10"}, empty_docs={doc_url})
        self.assertEqual(client.downloads, [])
        self.assertEqual(ex.calls, [])
        client, _ = run(extractor=ex, have={"N20006-114-RT10", "N20006-114-financial"})
        self.assertEqual(client.downloads, [])

    def test_listed_counts_foundations(self):
        listed = [0]
        run(listed=listed)
        self.assertEqual(listed, [2])


class SignatureTests(unittest.TestCase):
    def test_same_rows_same_signature(self):
        from npofile_crawler.annual_donors import RawRow
        a = [RawRow("甲會", 40000), RawRow("乙會", 40000)]
        self.assertEqual(tpe.signature("N1", 115, "pay", a), tpe.signature("N1", 115, "pay", list(reversed(a))))
        self.assertNotEqual(tpe.signature("N1", 115, "pay", a), tpe.signature("N1", 114, "pay", a))
        self.assertEqual(tpe.signature("N1", 115, "pay", []), "")


class ContentYearTests(unittest.TestCase):
    def test_dates_win_over_label(self):
        # 林公家祠「116年度」支付清冊：列上是 115.11.10 的捐款
        text = "項目 受捐助單位 日期 統一編號 金額" + chr(10) + "1 某安老會 115.11.10 34034991 40,000" + chr(10) + "2 某協進會 115.11.10 04124088 40,000"
        self.assertEqual(tpe.content_year(text, 116), 115)

    def test_western_dates_and_heading(self):
        self.assertEqual(tpe.content_year("114 年捐款清冊 / 20250203 202501001 14,681 善心人士 / 20250313 1,600", 116), 114)
        self.assertEqual(tpe.content_year("某基金會 113年度接受捐贈名單清冊 / 無", 114), 113)

    def test_falls_back_to_label(self):
        self.assertEqual(tpe.content_year("", 114), 114)  # 掃描檔讀不到字
        self.assertEqual(tpe.content_year("日期 110.01.05", 114), 114)  # 早太多：多半讀錯
        self.assertEqual(tpe.content_year("日期 115.01.05", 114), 114)  # 比平台標的晚：不採用


class ParseTests(unittest.TestCase):
    def test_parse_report(self):
        self.assertEqual(tpe.parse_report({"FileName": "N20001_114_RT09_ABC.pdf", "Report": "114年度_會計師稽核報告"}),
                         (114, "RT09", "會計師稽核報告", tpe.file_url("N20001_114_RT09_ABC.pdf", "114年度_會計師稽核報告")))
        self.assertIsNone(tpe.parse_report({"FileName": "weird.pdf", "Report": "x"}))


if __name__ == "__main__":
    unittest.main()
