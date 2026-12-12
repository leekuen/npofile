import unittest
from datetime import date
from pathlib import Path

from npofile_crawler import local_permits as lp

FX = Path(__file__).parent / "fixtures"


class ParseHelperTests(unittest.TestCase):
    def test_period_formats(self):
        self.assertEqual(lp.period("自111年1月26日起至111年12\n月31日止", None), (date(2022, 1, 26), date(2022, 12, 31)))
        self.assertEqual(lp.period("自許可日至113年12月31日止", date(2024, 1, 2)), (date(2024, 1, 2), date(2024, 12, 31)))
        self.assertEqual(lp.period("自核准日起至111年7月31日止", date(2021, 8, 16)), (date(2021, 8, 16), date(2022, 7, 31)))
        self.assertEqual(lp.period("111年8月26日至9月30日", None), (date(2022, 8, 26), date(2022, 9, 30)))
        self.assertEqual(lp.period("自許可日(114年2月7\n日)起至114年12月31\n日止", date(2025, 2, 7)),
                         (date(2025, 2, 7), date(2025, 12, 31)))

    def test_permit_number_formats(self):
        self.assertEqual(lp.permit_no("113年1月2日北市社團字第\n1123205368號"), ("北市社團字第1123205368號", "1123205368"))
        self.assertEqual(lp.permit_no("112.08.21北市社團/1123110141".replace("/", "\n")), ("北市社團字第1123110141號", "1123110141"))
        self.assertEqual(lp.permit_no("無"), ("", ""))

    def test_zero_or_blank_amount_is_unknown(self):
        self.assertEqual(lp.amount("NT$2,787,389"), 2787389)
        self.assertIsNone(lp.amount(""))
        self.assertIsNone(lp.amount("NT$0"))
        self.assertIsNone(lp.amount("新臺幣   元整"))

    def test_filing_needs_a_document_number(self):
        self.assertEqual(lp.filing("114年3月20日北市社團字第\n1143030913號"), (True, date(2025, 3, 20)))
        self.assertEqual(lp.filing("114年北市社團字第1143006227號"), (True, None))
        self.assertEqual(lp.filing("無"), (None, None))
        self.assertEqual(lp.filing("000年00月00日北市社團字第000號"), (None, None))

    def test_filing_marked_unfiled_by_bureau(self):
        # LK-296：社會局表列沒報送
        for text in ("未報", "未報送", "期限屆滿未報送", "未備查"):
            self.assertEqual(lp.filing(text), (False, None), text)

    def test_zero_amount_counts_only_when_result_filed(self):
        # LK-296：成果已備查、實籌款明寫 0 ＝募到 0 元；沒備查或 #### 仍是未提供
        base = {"org": "丁協會", "permit": "北市社團字第1143002745號", "name": "x", "period": ""}
        filed = "114年12月2日北市社團字第\n1143182016號"
        self.assertEqual(lp.record_data({**base, "raised": "NT$0", "result": filed}, 114)["raised"], 0)
        self.assertIsNone(lp.record_data({**base, "raised": "NT$0", "result": ""}, 114)["raised"])
        self.assertIsNone(lp.record_data({**base, "raised": "#########", "result": filed}, 114)["raised"])
        unfiled = lp.record_data({**base, "raised": "", "result": "未報送"}, 114)
        self.assertIs(unfiled["result_done"], False)
        self.assertNotIn("result_done", lp.record_data({**base, "raised": "", "result": ""}, 114))

    def test_org_name_cleanup(self):
        self.assertEqual(lp.clean_org("公益性社團法人中華\n救助總會"), "社團法人中華救助總會")
        self.assertEqual(lp.clean_org("財團法人財團法人臺北市林黃月英醫療基金會"), "財團法人臺北市林黃月英醫療基金會")
        self.assertEqual(lp.clean_name("公益⾧流計劃"), "公益長流計劃")

    def test_overflowing_org_name_and_merged_rows(self):
        rec = {"org": "財團法人台灣醫療改", "permit": "113年2月27日北市社團字\n革基金會\n第1133034219號",
               "name": "醫改正義哩來守護", "period": "自113年3月1日起至113年12月31日止"}
        d = lp.record_data(rec, 113)
        self.assertEqual(d["org_name"], "財團法人台灣醫療改革基金會")
        self.assertEqual(d["permit_no"], "北市社團字第1133034219號")
        merged = {"org": "甲協會\n乙基金會", "permit": "北市社團字第1103163742號\n北市社團字第1103105656號", "name": "x", "period": ""}
        self.assertIsNone(lp.record_data(merged, 110))
        denied = {"org": "丙協會", "permit": "北市社團字第1103105657號函不予許可", "name": "x", "period": ""}
        self.assertIsNone(lp.record_data(denied, 110))


class YearTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = list(lp.pdf_rows((FX / "tpe_permits_111.pdf").read_bytes()))
        cls.records = [d for r in lp.table_records(rows) if (d := lp.record_data(r, 111))]

    def test_reads_every_case_with_dates(self):
        self.assertGreaterEqual(len(self.records), 45)
        self.assertTrue(all(r["start_date"] and r["end_date"] for r in self.records))

    def test_first_row(self):
        r = self.records[0]
        self.assertEqual(r["org_name"], "台北市自閉症家長協會")
        self.assertEqual(r["permit_no"], "北市社團字第1113004618號")
        self.assertEqual((r["start_date"], r["end_date"]), (date(2022, 1, 26), date(2022, 12, 31)))
        self.assertEqual(r["raised"], 92797)
        self.assertTrue(r["result_done"])
        self.assertEqual(r["result_filed_on"], date(2023, 1, 18))
        self.assertEqual(r["authority"], "臺北市政府社會局")

    def test_case_without_amount_is_unknown(self):
        r = next(r for r in self.records if r["permit_no"] == "北市社團字第1113147642號")
        self.assertEqual(r["org_name"], "國際人道建築與教育協會")
        self.assertEqual(r["name"], "愛無國界：土耳其台灣中心勸募計畫")
        self.assertIsNone(r["raised"])

    def test_case_marked_unfiled(self):
        # LK-296：111 年度表中華人權協會成果欄寫「未報送」
        r = next(r for r in self.records if r["permit_no"] == "北市社團字第1113055482號")
        self.assertIs(r["result_done"], False)
        self.assertNotIn("result_filed_on", r)


class PagesTests(unittest.TestCase):
    def test_year_pages_and_pdf_link(self):
        years = dict(lp.year_pages((FX / "tpe_permits_past_list.html").read_text(encoding="utf-8")))
        self.assertIn(114, years)
        self.assertIn(100, years)
        link = lp.pdf_link((FX / "tpe_permits_year_page.html").read_text(encoding="utf-8"))
        self.assertIn("Download.ashx", link)

    def test_current_year_detail(self):
        links = lp.detail_links((FX / "tpe_permits_current_list.html").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(links), 10)
        d = lp.detail_data((FX / "tpe_permits_detail.html").read_text(encoding="utf-8"))
        self.assertEqual(d["org_name"], "社團法人台灣身心障礙兒童權利促進會")
        self.assertEqual(d["permit_no"], "北市社團字第1153171678號")
        self.assertEqual((d["start_date"], d["end_date"]), (date(2026, 12, 1), date(2027, 11, 30)))
        self.assertEqual(d["target"], 1890000)
        self.assertIsNone(d["raised"])
        self.assertEqual(d["region"], "無實體活動")


class _Resp:
    def __init__(self, text="", content=b""):
        self.text, self.content = text, content


class FakeClient:
    def __init__(self):
        self.past = (FX / "tpe_permits_past_list.html").read_text(encoding="utf-8")
        self.year = (FX / "tpe_permits_year_page.html").read_text(encoding="utf-8")
        self.current = (FX / "tpe_permits_current_list.html").read_text(encoding="utf-8")
        self.detail = (FX / "tpe_permits_detail.html").read_text(encoding="utf-8")
        self.pdf = (FX / "tpe_permits_111.pdf").read_bytes()

    def get(self, url, **kwargs):
        if url == lp.TPE_PAST_LIST:
            return _Resp(self.past)
        if "Download.ashx" in url:
            return _Resp(content=self.pdf)
        if "n=DF3502C26D77EE17" in url:
            return _Resp(self.year)
        if url.startswith(lp.TPE_CURRENT_LIST):
            return _Resp(self.current if url.endswith("page=1") else "")
        return _Resp(self.detail)


class FetchTests(unittest.TestCase):
    def test_matches_names_without_legal_prefix_and_keeps_unmatched(self):
        orgs = [("88198702", "社團法人國際人道建築與教育協會")]
        items = list(lp.fetch_taipei(FakeClient(), since_roc=115, orgs=orgs))  # 只讀 114 年起的表：假的年度頁都回 111 年的表
        by_id = {i.external_id: i for i in items}
        self.assertEqual(by_id["tpe-1113147642"].ubn, "88198702")
        self.assertEqual(by_id["tpe-1113004618"].ubn, "")
        self.assertEqual(by_id["tpe-1113004618"].data["org_name"], "台北市自閉症家長協會")
        self.assertIn("tpe-1153171678", by_id)  # 本年度頁的案子
        self.assertEqual(len(by_id), len(items))
        self.assertTrue(all(i.kind == "project" for i in items))

    def test_limit(self):
        self.assertEqual(len(list(lp.fetch_taipei(FakeClient(), limit=3, since_roc=115))), 3)


if __name__ == "__main__":
    unittest.main()
