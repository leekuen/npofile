"""LK-112：銀行官網捐贈揭露的解析。頁面結構照 2026-12-01 實測的寫法縮小。"""

import json
import unittest
from datetime import date
from types import SimpleNamespace

from npofile_crawler import bank_gifts as b

TODAY = date(2026, 12, 1)
ORGS = [("11111111", "財團法人勵馨社會福利事業基金會"), ("22222222", "財團法人伊甸社會福利基金會"),
        ("33333333", "社團法人中華民國荒野保護協會")]

SC_LIST = """<a href="https://www.sc.com/tw/regulatory-announcement/external-donation-2014/">2014</a>
<a href="https://www.sc.com/tw/regulatory-announcement/external-donation-2017h2-2-2/">2017 下</a>
<a href="https://www.sc.com/tw/regulatory-announcement/external-donation-2024h2/">2024 下</a>
<a href="https://www.sc.com/tw/regulatory-announcement/external-donation-2025h2/">2025 下</a>"""
SC_2024H2 = """<table><tbody><tr><th scope="col">&nbsp;</th><th scope="col">受贈單位</th><th scope="col">金額(台幣)/項目</th></tr>
<tr><th scope="row" rowspan="2">下半年度</th><td><p>中華民國路跑協會</p><p>(台東泰源國中、花蓮救星教養院)</p></td>
<td>渣打臺北公益馬拉松舊賽事物資 (大毛巾/ 小毛巾/ 提袋/ 賽衣/ 背心共計61箱)。</td></tr>
<tr><td>財團法人勵馨社會福利事業基金會(針對花蓮震災捐助急難救濟金&#xff0c;支持勵馨基金會在花蓮地區的長期輔導服務及行動)</td>
<td>1,612,450元</td></tr></tbody></table>"""
SC_2025H2 = """<table><thead><tr><th> </th><th>受贈單位</th><th>金額(台幣)/項目</th></tr></thead>
<tr><th rowspan="2">下半年度</th><td>社團法人台北市視障者家長協會</td><td>61件辦公傢俱&#xff0c;共計新台幣零元整。</td></tr>
<tr><td>財團法人勵馨社會福利事業基金會</td><td>42件辦公傢俱&#xff0c;共計新台幣零元整。</td></tr></table>"""

CATHAY = """<table><tr> <th>計畫名稱</th> <th>受贈單位</th> <th>捐贈日期</th> <th>金額(新台幣)</th> </tr>
<tr data-expand-card> <td> Donation to TOUCH Community Services Limited </td> <td> TOUCH Community Services Limited </td>
<td> 2026/09/23 </td> <td> NT$ 1,610,248.01 </td> </tr>
<tr> <td> 「2026與荒野同行-白海豚守護計畫」捐贈案 </td> <td> 社團法人中華民國荒野保護協會 </td> <td> 2026/08/13 </td> <td> NT$ 5,500 </td> </tr>
<tr> <td> 「國立臺灣大學」捐贈案 </td> <td> 國立臺灣大學 </td> <td> 2026/04/28 </td> <td> NT$ 12,500,000 </td> </tr></table>"""

FEIB = """<p>◆ 2026年對外捐贈明細：</p><table><tr bgcolor="#cccccc"><td>捐贈事項</td><td>金額 (新臺幣)</td></tr>
<tr><td>財團法人伊甸社會福利基金會 (截至2026/10/31之伊甸愛心卡刷卡回饋金)</td><td>979,898元</td></tr>
<tr><td>雲林縣社會福利工作人員協會 (捐贈微型保險)</td><td>100,000元</td></tr></table>
<p>◆ 2025年對外捐贈明細：</p><table><tr><td>捐贈事項</td><td>金額 (新臺幣)</td></tr>
<tr><td>財團法人伊甸社會福利基金會 (截至2025/12/31之伊甸愛心卡刷卡回饋金)</td><td>1,333,374元</td></tr>
<tr><td>財團法人伊甸社會福利基金會 (捐贈偏鄉兒少暑期多元學習課程)</td><td>150,000元</td></tr>
<tr><td>Taiwan Connection (偏鄉孩童音樂人才計劃音樂節活動贊助)</td><td>500,000元</td></tr></table>
<p>◆ 2019年對外捐贈明細：</p><table><tr><td>捐贈事項</td><td>金額 (新臺幣)</td></tr>
<tr><td>伊甸愛心卡刷卡回饋金 (財團法人伊甸社會福利基金會)</td><td>1,684,319元</td></tr>
<tr><td>財團法人伊甸社會福利基金會</td><td>視障專業手杖100支</td></tr></table>"""

TSTAR = """<table><tr><th>捐贈日期</th><th>受捐贈機構之名稱</th><th>捐贈之目的</th><th>捐贈金額(新台幣)</th></tr>
<tr><th>2019.5.29</th><td>臺北市警察之友會</td><td>贊助該會運作經費</td><td>貳拾萬元整</td></tr>
<tr><th>2022.11.8</th><td>111年臺北市市長擬參選人某某某政治獻金專戶</td><td>111年臺北市市長選舉</td><td>伍拾萬元整</td></tr>
<tr><th>2023.3.1</th><td>社團法人中華民國荒野保護協會</td><td>濕地保育</td><td>壹佰貳拾伍萬元</td></tr></table>"""

DBS_TEXT = """星展銀行(台灣) 年度對外捐贈明細
2025 年
類別 捐贈日期 捐贈對象 金額 (新台幣)
政黨 無
利害關係人 無
公益團體
2025/1/20 財團法人伊甸社會福利基金會 222,000
2025/8/4 社團法人中華民國荒野保護協會 360,000
其他
2025/6/27 中華民國資訊安全學會 50,000
2024 年
類別 捐贈日期 捐贈對象 金額 (新台幣)
政黨 無
公益團體
2024/8/31
財團法人文曄教育基金會
社團法人彰化縣鹽光社會福利協會
408,828
其他
2024/1/30 八百金股份有限公司 200,000"""

CTBC_TEXT = """(六)董事及監察人購買責任保險：詳公開資訊觀測站
(七)對政黨、利害關係人及公益團體所為之捐贈情形(自 115 年 1 月 1 日起至 115 年 9 月 30 日止)：
受贈單位名稱 捐贈金額(元)
 中國信託育樂股份有限公司 163,000,000
財團法人中國信託慈善基金會 67,000,000
財團法人國際合作發展基金會國際重大災害勸募專戶 6,075,000
(八)本行公司治理主管之進修情形(自 115 年 1 月 1 日起至 115 年 9 月 30 日止)：
115.08.11 115.08.11 社團法人中華公司治理協會 ESG 最新法令規範 3 小時"""


class ParseTests(unittest.TestCase):
    def test_sc_links_keep_odd_urls(self):
        links = b.sc_links(SC_LIST, "https://www.sc.com/tw/regulatory-announcement/")
        self.assertEqual([(y, h) for _, y, h in links], [(2014, None), (2017, "h2"), (2024, "h2"), (2025, "h2")])
        self.assertTrue(links[1][0].endswith("external-donation-2017h2-2-2/"))

    def test_sc_in_kind_amount_blank_item_kept(self):
        rows = b.parse_sc(SC_2024H2, b.half_period(2024, "h2")) + b.parse_sc(SC_2025H2, b.half_period(2025, "h2"))
        got = [(r.recipient, r.amount, r.amount_text) for r in rows]
        self.assertEqual(got[0], ("中華民國路跑協會", None, "渣打臺北公益馬拉松舊賽事物資 (大毛巾/ 小毛巾/ 提袋/ 賽衣/ 背心共計61箱)"))
        self.assertEqual(got[1], ("財團法人勵馨社會福利事業基金會", 1_612_450, ""))
        self.assertEqual(got[2], ("社團法人台北市視障者家長協會", None, "61件辦公傢俱"))
        self.assertEqual(rows[1].note[:6], "針對花蓮震災")
        self.assertEqual(rows[2].period[1], date(2025, 12, 31))

    def test_cathay_rows_with_dates(self):
        rows = b.parse_cathay(CATHAY)
        self.assertEqual([(r.recipient, r.amount, r.donated_on) for r in rows][1:],
                         [("社團法人中華民國荒野保護協會", 5_500, date(2026, 8, 13)), ("國立臺灣大學", 12_500_000, date(2026, 4, 28))])
        self.assertEqual(rows[0].amount, 1_610_248)

    def test_feib_years_names_and_cap(self):
        rows = b.parse_feib(FEIB, TODAY)
        first = rows[0]
        self.assertEqual((first.recipient, first.amount), ("財團法人伊甸社會福利基金會", 979_898))
        self.assertEqual(first.period[1], date(2026, 10, 31))  # 今年還沒結束：記「截至」那天
        self.assertIn("截至 2026-10-31", first.period[2])
        self.assertEqual(rows[2].period[1], date(2025, 12, 31))
        old = [r for r in rows if r.period[0].year == 2019]
        self.assertEqual(old[0].recipient, "財團法人伊甸社會福利基金會")  # 名稱寫在括號裡的對調
        self.assertEqual((old[1].amount, old[1].amount_text), (None, "視障專業手杖100支"))

    def test_taipeistar_chinese_amount(self):
        rows = b.parse_taipeistar(TSTAR)
        self.assertEqual((rows[2].amount, rows[2].donated_on), (1_250_000, date(2023, 3, 1)))
        self.assertEqual(rows[0].amount, 200_000)

    def test_dbs_only_public_benefit_section_and_joint_gift(self):
        stats = b.Stats()
        rows = b.parse_dbs(DBS_TEXT, stats)
        self.assertEqual([(r.recipient, r.amount) for r in rows][:2],
                         [("財團法人伊甸社會福利基金會", 222_000), ("社團法人中華民國荒野保護協會", 360_000)])
        joint = rows[2:]
        self.assertEqual([r.recipient for r in joint], ["財團法人文曄教育基金會", "社團法人彰化縣鹽光社會福利協會"])
        self.assertEqual((joint[0].amount, joint[0].amount_text),
                         (None, "與社團法人彰化縣鹽光社會福利協會共同受贈，合計 408,828 元"))
        self.assertEqual(stats.dropped_other_section, 2)

    def test_ctbc_section_seven_with_period(self):
        rows = b.parse_ctbc(CTBC_TEXT)
        self.assertEqual(len(rows), 3)
        self.assertEqual((rows[1].recipient, rows[1].amount), ("財團法人中國信託慈善基金會", 67_000_000))
        self.assertEqual(rows[0].period[:2], (date(2026, 1, 1), date(2026, 9, 30)))

    def test_exim_subsidy_csv_big5_and_person_dropped(self):
        csv_text = ("項次,補(捐)助機關,受補(捐)助對象所歸屬之直轄市或縣（市）,受補(捐)助對象,補(捐)助事項或用途,核准日期,補(捐)助金額(含累積金額),備註\n"
                    "1,中國輸出入銀行,台北市,財團法人中小企業信用保證基金,捐助基金,114/6/26,1769264,\n"
                    "2,中國輸出入銀行,新北市,財團法人賑災基金會,丹娜絲風災捐款,114/7/21,100000,\n"
                    "3,中國輸出入銀行,台北市,王小明,獎學金,114/8/1,20000,\n")
        rows, persons = b.parse_subsidy_csv(csv_text.encode("cp950"))
        self.assertEqual([(r.recipient, r.amount, r.donated_on, r.note) for r in rows][1],
                         ("財團法人賑災基金會", 100_000, date(2025, 7, 21), "丹娜絲風災捐款"))
        self.assertEqual((len(rows), persons), (2, 1))

    def test_claude_rows_must_appear_in_source(self):
        raw = [{"category": "公益團體", "recipient": "財團法人伊甸社會福利基金會", "amount_text": "100,000元", "date": "", "period_year": 2025},
               {"category": "公益團體", "recipient": "財團法人不存在基金會", "amount_text": "5,000元", "date": "", "period_year": 2025},
               {"category": "政黨", "recipient": "某某黨", "amount_text": "1元", "date": "", "period_year": 2025}]
        rows, dropped = b.rows_from_claude(raw, "113 年度\n財團法人伊甸社會 福利基金會 100,000 元\n某某黨 1 元", TODAY)
        self.assertEqual([(r.recipient, r.amount, r.period[1]) for r in rows],
                         [("財團法人伊甸社會福利基金會", 100_000, date(2025, 12, 31))])
        self.assertEqual(dropped, 1)

    def test_claude_reader_args_have_no_tools(self):
        calls = []

        def run(args, **kw):
            calls.append((args, kw))
            return SimpleNamespace(returncode=0, stdout=json.dumps({"structured_output": {"rows": []}}), stderr="")

        self.assertEqual(b.ClaudeCodeReader("claude", run=run)("原文"), [])
        args = calls[0][0]
        self.assertEqual(args[args.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", args)


class FakeResp:
    def __init__(self, text="", status=200, ctype="text/html", content=None):
        self.text, self.status_code = text, status
        self.headers = {"content-type": ctype}
        self.content = content if content is not None else text.encode("utf-8")


class FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.urls = []

    def get(self, url):
        self.urls.append(url)
        if url.endswith("/robots.txt"):
            return FakeResp(self.pages.get(url, ""))
        if url not in self.pages:
            raise RuntimeError("404")
        page = self.pages[url]
        return page if isinstance(page, FakeResp) else FakeResp(page)


class FetchTests(unittest.TestCase):
    def fetch(self, pages, bank_pages, **kw):
        stats = b.Stats()
        items = list(b.fetch(FakeClient(pages), since_roc=111, orgs=ORGS, bank_pages=bank_pages, bank_stats=stats,
                             today=TODAY, **kw))
        return items, stats

    def test_sc_end_to_end(self):
        base = "https://www.sc.com/tw/regulatory-announcement/"
        pages = {base: SC_LIST, base + "external-donation-2024h2/": SC_2024H2, base + "external-donation-2025h2/": SC_2025H2}
        items, stats = self.fetch(pages, [{"bank": "渣打國際商業銀行股份有限公司", "ubn": "", "url": base, "parser": "sc"}])
        self.assertEqual(len(items), 4)  # 2014、2017 在近 5 年外，不讀
        lizhen = items[1]
        self.assertEqual(lizhen.ubn, "11111111")
        self.assertEqual(lizhen.data["donated_on"], date(2024, 12, 31))
        self.assertTrue(lizhen.data["purpose"].startswith("期間：2024 下半年（頁面沒有逐筆日期"))
        self.assertEqual(lizhen.data["donation_key"], lizhen.external_id)
        self.assertEqual(items[0].data["amount"], None)
        self.assertTrue(items[0].data["amount_text"].startswith("渣打臺北公益馬拉松"))
        self.assertEqual(stats.fetched_banks, 1)

    def test_political_and_foreign_dropped(self):
        url = "https://www.taipeistarbank.com.tw/About/Donates"
        items, stats = self.fetch({url: TSTAR}, [{"bank": "瑞興", "ubn": "", "url": url, "parser": "taipeistar"}])
        self.assertEqual([i.data["recipient"] for i in items], ["社團法人中華民國荒野保護協會"])  # 2019 在近 5 年外
        self.assertEqual(stats.dropped_political, 1)
        url = "https://www.cathaybk.com.tw/x/"
        items, stats = self.fetch({url: CATHAY}, [{"bank": "國泰", "ubn": "", "url": url, "parser": "cathay"}])
        self.assertEqual(stats.dropped_foreign, 1)
        self.assertNotIn("donation_key", items[0].data)  # 有逐筆日期的照一般規則對重複

    def test_cumulative_period_same_key_when_until_moves(self):
        url = "https://www.feib.com.tw/detail?id=327"
        page = [{"bank": "遠銀", "ubn": "", "url": url, "parser": "feib"}]
        first, _ = self.fetch({url: FEIB}, page)
        later, _ = self.fetch({url: FEIB.replace("2026/10/31", "2026/11/30").replace("979,898", "1,100,000")}, page)
        self.assertEqual(first[0].external_id, later[0].external_id)
        self.assertEqual(later[0].data["amount"], 1_100_000)
        self.assertEqual(later[0].data["donated_on"], date(2026, 11, 30))

    def test_robots_and_challenge_skip_bank(self):
        url = "https://bank.example/donations"
        pages = {"https://bank.example/robots.txt": "User-agent: *\nDisallow: /donations", url: CATHAY}
        items, stats = self.fetch(pages, [{"bank": "某銀行", "ubn": "", "url": url, "parser": "cathay"}])
        self.assertEqual(items, [])
        self.assertIn("robots", stats.skipped[0])
        pages = {url: FakeResp("<html>Just a moment...</html>")}
        items, stats = self.fetch(pages, [{"bank": "某銀行", "ubn": "", "url": url, "parser": "cathay"}])
        self.assertIn("機器人驗證", stats.skipped[0])

    def test_ctbc_tries_latest_quarter_first(self):
        url = b.CTBC_URL.format(ymd="20260930")
        client_pages = {url: FakeResp(ctype="application/pdf", content=b"%PDF")}
        original = b.pdf_text
        b.pdf_text = lambda data: CTBC_TEXT
        try:
            items, _ = self.fetch(client_pages, [{"bank": "中信", "ubn": "", "url": url, "parser": "ctbc"}])
        finally:
            b.pdf_text = original
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0].data["donated_on"], date(2026, 9, 30))

    def test_claude_parser_without_reader_is_skipped(self):
        url = "https://bank.example/x"
        items, stats = self.fetch({url: "<p>捐贈</p>"}, [{"bank": "某銀行", "ubn": "", "url": url, "parser": "claude"}])
        self.assertEqual(items, [])
        self.assertIn("沒有設定 Claude", stats.skipped[0])


if __name__ == "__main__":
    unittest.main()
