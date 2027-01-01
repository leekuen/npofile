"""LK-49：重大訊息捐贈公告與保險業捐贈情形表的解析。頁面結構照 2026-11-28 實測的寫法縮小。"""

import unittest
from datetime import date
from unittest import mock

from npofile_crawler import corporate_gifts as g

ORGS = [("11111111", "財團法人國巨基金會"), ("22222222", "財團法人台灣世界展望會")]


def mops_form(n, short, code, subject, detail, typek="sii", spoke="20251030"):
    h = f"h{n}"
    vals = [short, code, spoke, "170000", subject, "1", "43", spoke, detail]
    hidden = "".join(f"<input type='hidden' name='{h}{i}' value='{v}'>" for i, v in enumerate(vals))
    return (f"<form action='/mops/web/ajax_t05st02' method='post' name='{typek}_fm{n}'>"
            "<input type='hidden' name='off' value='1'><input type='hidden' name='TYPEK' value=''>"
            f"{hidden}<input type='button' value='詳細資料' onclick='document.{typek}_fm{n}.TYPEK.value=\"{typek}\";'></form>")


GIFT = ("1.事實發生日:114/10/30\n2.捐贈原由:推動公益\n3.捐贈金額:新台幣3,000萬元\n4.受贈對象:財團法人國巨基金會\n"
        "5.與公司關係:實質關係人\n6.表示反對或保留意見之獨立董事姓名及簡歷:無\n7.其他應敘明事項:無")
RANGE = GIFT.replace("新台幣3,000萬元", "新台幣20-30萬元(以實際名冊人數為準)").replace("財團法人國巨基金會", "財團法人遠雄文教公益基金會")
OTHER = "1.董事會決議日期:114/10/30\n2.買回股份目的:轉讓股份予員工\n3.其他應敘明事項:無"


def mops_page(*forms):
    return "<html><body><table>" + "".join(f"<tr><td>{f}</td></tr>" for f in forms) + "</table></body></html>"


class FakeClient:
    min_interval = 0.0

    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def post(self, url, data):
        self.calls.append(data)
        text = self.pages.pop(0) if self.pages else mops_page()
        return type("R", (), {"text": text})()


INSURER = """<table id="ctl00_MainContent_GridView1">
<tr><th>資料日期：中華民國115年11月 捐贈對象類別</th><th>受捐贈團體名稱</th><th>捐贈日期</th><th>捐贈金額 (元)</th><th>備註</th></tr>
<tr><td>公益團體</td><td>財團法人台灣世界展望會</td><td>2026-10-06</td><td>15,488</td><td></td></tr>
<tr><td>公益團體</td><td>財團法人台灣世界展望會</td><td>2026-10-06</td><td>15,488</td><td></td></tr>
<tr><td>公益團體</td><td>財團法人育成社會福利基金會</td><td>2025-06-13</td><td>$0</td><td>設備一批</td></tr>
<tr><td>政黨</td><td>某某黨</td><td>2025-01-02</td><td>100,000</td><td></td></tr>
<tr><td>公益團體</td><td>財團法人台灣世界展望會</td><td>2015-01-02</td><td>100,000</td><td></td></tr>
</table>"""


class FakeInsClient:
    min_interval = 0.0

    def get(self, url):
        text = INSURER if "Info4-21" in url else "<html></html>"
        return type("R", (), {"text": text})()


class CorporateGiftsTest(unittest.TestCase):
    def test_parse_amount(self):
        assert g.parse_amount("新台幣130萬元") == 1_300_000
        assert g.parse_amount("新臺幣 4,870,204 元") == 4_870_204
        assert g.parse_amount("新台幣壹佰萬元") == 1_000_000
        assert g.parse_amount("新臺幣貳仟伍佰萬元整") == 25_000_000
        assert g.parse_amount("新台幣1.5億元") == 150_000_000
        assert g.parse_amount("15,488") == 15_488
        assert g.parse_amount("新台幣20-30萬元(以新北市政府實際名冊人數為準)") is None
        assert g.parse_amount("最高新台幣50萬元") is None
        assert g.parse_amount("$0") is None
        assert g.parse_amount("") is None
        # 數字與中文單位混寫（2026-11-10 台積電的兩則就是這樣寫）
        assert g.parse_amount("新台幣9仟4佰萬元", need_yuan=True) == 94_000_000
        assert g.parse_amount("新台幣2億7仟5佰萬元", need_yuan=True) == 275_000_000
        assert g.parse_amount("新臺幣1000萬元", need_yuan=True) == 10_000_000
        # 外幣不換算；重大訊息的金額欄只寫年度或日期的不算數
        assert g.parse_amount("人民幣200萬元") is None
        assert g.parse_amount("依115年度預算辦理", need_yuan=True) is None
        assert g.parse_amount("109/12/30公告", need_yuan=True) is None
        assert g.parse_amount("新臺幣100萬", need_yuan=True) == 1_000_000
        assert g.parse_amount("新台幣壹佰萬至貳佰萬區間", need_yuan=True) is None

    def test_parse_mops_day_picks_donations_only(self):
        page = mops_page(
            mops_form(1, "國巨*", "2327", "公告本公司董事會決議捐贈", GIFT),
            mops_form(2, "國巨*", "2327", "公告本公司董事會決議買回庫藏股", OTHER),
            mops_form(3, "台新新光金", "2887", "代子公司國際票券金融股份有限公司公告董事會通過捐贈", GIFT, typek="otc"),
        )
        total, gifts = g.parse_mops_day(page)
        assert total == 3
        assert [x["company_code"] for x in gifts] == ["2327", "2887"]
        assert gifts[0]["amount_text"] == "新台幣3,000萬元"
        assert gifts[0]["recipient"] == "財團法人國巨基金會"
        assert gifts[0]["relation"] == "實質關係人"
        assert gifts[1]["subsidiary"] == "國際票券金融股份有限公司"
        assert gifts[1]["market"] == "otc"

    def test_subsidiary_name_reads_who_really_gave(self):
        """LK-357：母公司代子公司公告的各種寫法，都要算在子公司。名稱都是虛構的。"""
        for subject, want in {
            "代子公司範例銀行公告捐贈予範例基金會": "範例銀行",
            "代重要子公司範例電通股份有限公司 公告董事會通過捐贈事宜": "範例電通股份有限公司",
            "代本公司之子公司範例國際商業銀行股份有限公司公告 其董事會通過對財團法人範例基金會之捐 贈案": "範例國際商業銀行股份有限公司",
            "代本公司重要子公司範眾企業股份有限公司 公告董事會決議對關係人之捐贈事宜": "範眾企業股份有限公司",
            "代本公司之子公司範例銀行(股)公司公告其董事會 通過對財團法人範例基金會之捐贈案": "範例銀行(股)公司",
            "代子公司「範例化學製藥股份有限公司」董事會通過對 財團法人範例基金會捐贈案": "範例化學製藥股份有限公司",
            "代重要子公司範洲化學股份有限公司董事會通過對 「財團法人範洲教育基金會」捐贈事宜": "範洲化學股份有限公司",
            "代子公司範例半導體製造(股)公司(以下簡稱範例公司) 公告第十年經董事會決議捐贈新臺幣壹億元": "範例半導體製造(股)公司",
            "代子公司範例保全股份有限公司 捐贈財團法人範例基金會": "範例保全股份有限公司",
            "代子公司範例行銷股份有限公司補公告捐贈": "範例行銷股份有限公司",
            "範例金控代範例銀行公告捐贈財團法人範例銀行公益慈善 基金會": "範例銀行",
            "範例金控代範例保險代理人股份有限公司公告關係人捐贈案": "範例保險代理人股份有限公司",
            "範例金控代子公司範例銀行公告董事會通過捐助款": "範例銀行",
            "本公司代範例百貨(股)公司公告董事會通過捐贈事宜": "範例百貨(股)公司",
        }.items():
            assert g.subsidiary_name(subject) == want, subject

    def test_subsidiary_name_leaves_the_rest_to_the_parent(self):
        for subject in (
            "公告本公司董事會通過對「財團法人新代教育基金會」捐贈事宜",
            "新代科技股份有限公司公告董事會通過捐贈", "時代國際股份有限公司公告捐贈",
            "本公司代理商範例公司公告捐贈", "本公司代表人範例公司公告捐贈", "本公司代收銀行公告捐贈", "公告本公司總代理範例公司董事會捐贈",
            "範例金控公告代收捐款", "公告本公司開發案依決議捐資代金事宜", "代子公司公告設立範例慈善基金會",
            "範例金控董事會通過子公司範例銀行與範例證券捐贈財團 法人範例基金會",
            "範例金控代範例銀行及範例證券公告捐贈", "",
        ):
            assert g.subsidiary_name(subject) == "", subject

    def test_mops_items_match_dedupe_and_range(self):
        page = mops_page(
            mops_form(1, "國巨*", "2327", "公告本公司董事會決議捐贈", GIFT),
            mops_form(2, "國巨*", "2327", "公告本公司董事會決議捐贈（更正）", GIFT),  # 重發：同一筆
            mops_form(3, "遠壽", "5859", "公告董事會決議捐贈", RANGE),
        )
        _, gifts = g.parse_mops_day(page)
        items = list(g.mops_items(gifts, g.OrgMatcher(ORGS), date(2025, 10, 30)))
        assert items[0].ubn == "11111111"
        assert items[0].data["donor_name"] == "國巨"  # 簡稱後的 * 去掉
        assert items[0].data["amount"] == 30_000_000
        assert items[0].data["donated_on"] == date(2025, 10, 30)
        assert items[0].external_id == items[1].external_id
        assert items[2].ubn == ""  # 對不到組織：統編空白，後端放進審核清單
        assert items[2].data["amount"] is None
        assert items[2].data["amount_text"].startswith("新台幣20-30萬元")

    def test_fetch_mops_walks_back_and_retries_when_throttled(self):
        pages = ["<html>查詢過於頻繁，請稍後再查詢</html>", mops_page(mops_form(1, "國巨*", "2327", "公告捐贈", GIFT)), mops_page()]
        client = FakeClient(pages)
        waits = []
        listed = [0]
        items = list(g.fetch_mops(client, 2, orgs=ORGS, listed=listed, today=date(2025, 10, 31), sleep=waits.append))
        assert len(items) == 1
        assert [c["day"] for c in client.calls] == ["31", "31", "30"]
        assert waits[0] == g.THROTTLE_WAIT
        assert listed == [1]

    def test_fetch_mops_stops_at_since_date(self):
        client = FakeClient([])
        list(g.fetch_mops(client, None, orgs=ORGS, since_date=date(2025, 10, 28), since_roc=110,
                          today=date(2025, 10, 31), sleep=lambda s: None))
        assert [c["day"] for c in client.calls] == ["31", "30", "29", "28"]

    def test_parse_insurer_table(self):
        rows = g.parse_insurer_table(INSURER)
        assert len(rows) == 5
        assert rows[0] == {"category": "公益團體", "recipient": "財團法人台灣世界展望會", "donated_on": date(2026, 10, 6),
                           "amount": 15_488, "amount_text": "", "note": ""}
        assert rows[2]["amount"] is None and rows[2]["amount_text"] == "設備一批"

    def test_fetch_insurers(self):
        patcher = mock.patch.object(g, "insurers", lambda client: [("03374707", "國泰人壽保險股份有限公司")])
        patcher.start()
        self.addCleanup(patcher.stop)
        items = list(g.fetch_insurers(FakeInsClient(), None, since_roc=110, orgs=ORGS))
        assert len(items) == 4  # 2015 年那列在近 5 年外
        assert items[0].ubn == "22222222" and items[0].data["donor_ubn"] == "03374707"
        assert items[0].external_id != items[1].external_id  # 同一天同金額列兩次＝兩筆
        assert items[2].ubn == ""  # 對不到組織
        party = items[3]
        assert party.ubn == "" and party.data["party"] is True  # 政黨捐贈只留後台


# ---- LK-109 國營與公股事業 ----

from pathlib import Path  # noqa: E402

import httpx  # noqa: E402

from npofile_crawler import grants  # noqa: E402

FX = Path(__file__).parent / "fixtures"
SOE = {s.dataset.id: s for s in g.SOE_SPECS}
SOE_ORGS = [
    ("10000001", "財團法人罕見疾病基金會"),
    ("10000002", "財團法人雲林縣私立信義育幼院"),
    ("10000003", "社團法人台灣金融服務業聯合總會"),
    ("10000004", "財團法人中小企業信用保證基金"),
    ("10000005", "台灣啤酒籃球協會"),
    ("10000006", "財團法人農業信用保證基金"),
    ("10000007", "苗栗縣傳統文藝推展協會"),
    ("10000008", "財團法人高雄市私立基督教山地育幼院"),
]


class SoeClient:
    def __init__(self, dataset_id, files):
        """files：[(檔名描述, 格式, fixture 或 bytes)]"""
        self.pages = {grants.DATASET_API.format(id=dataset_id): {"result": {"distribution": [
            {"resourceDescription": title, "resourceFormat": fmt, "resourceDownloadUrl": f"https://example.test/{n}"}
            for n, (title, fmt, _) in enumerate(files)]}}}
        for n, (_, _, body) in enumerate(files):
            self.pages[f"https://example.test/{n}"] = body if isinstance(body, bytes) else (FX / body).read_bytes()

    def get(self, url, **kwargs):
        body = self.pages[url]
        req = httpx.Request("GET", url)
        if isinstance(body, bytes):
            return httpx.Response(200, content=body, request=req)
        return httpx.Response(200, json=body, request=req)


def soe_fetch(dataset_id, files, since_roc=111):
    skipped = []
    items = list(g.soe_fetcher(SOE[dataset_id])(SoeClient(dataset_id, files), since_roc=since_roc, orgs=SOE_ORGS,
                                                skipped=skipped))
    return items, skipped


class SoeTests(unittest.TestCase):
    """LK-109：每個資料集一份真實表頭的節錄；捐款者是事業本身（統編），個人不收，對不到的照樣回傳（統編空白）。"""

    def test_cpc_month_only_and_individual_dropped(self):
        items, _ = soe_fetch(30134, [("中油公司捐助支出每月更新之資料表-CSV", "CSV", "soe_cpc.csv")])
        got = [(i.ubn, i.data["recipient"], i.data["donated_on"], i.data["year"]) for i in items]
        self.assertEqual(got, [
            ("", "高雄市楠梓區仁昌社區發展協會", date(2022, 1, 1), 111),
            ("10000001", "財團法人罕見疾病基金會附設新竹縣私立關西身心障礙福利服務中心", date(2025, 1, 1), 114),
            ("", "宜蘭縣冬山鄉公所", date(2024, 1, 1), 113),
        ])  # 「張○明」（個人）不收；108 年在近 5 年外
        d = items[1].data
        self.assertEqual((d["donor_name"], d["donor_ubn"], d["amount"]), ("台灣中油股份有限公司", "03707901", 200000))
        self.assertEqual(items[1].source_url, "https://data.gov.tw/dataset/30134")

    def test_bot_quarter_title_and_robot_page_is_skipped(self):
        items, skipped = soe_fetch(40261, [
            ("(115Q2)臺灣銀行對民間團體補(捐)助執行情形", "CSV", "soe_bot_115q2_big5.csv"),
            ("(114Q4)臺灣銀行對民間團體補(捐)助執行情形", "CSV", b"<!DOCTYPE html><html><body>Please verify you are human</body></html>"),
        ])
        self.assertEqual([(i.ubn, i.data["recipient"], i.data["amount"]) for i in items], [
            ("", "中山大學", 5000000), ("", "政治大學", 5000000), ("10000002", "財團法人雲林縣私立信義育幼院", 300000)])
        self.assertEqual(skipped, ["114 年第 4 季的檔下載到的是網頁不是表格"])

    def test_twfhc_units_and_swapped_columns(self):
        items, _ = soe_fetch(41363, [
            ("本公司對民間團體補(捐)助執行情形_110年度", "CSV", "soe_twfhc_110.csv"),
            ("本公司對民間團體補(捐)助執行情形_112年度", "CSV", "soe_twfhc_112.csv"),
        ], since_roc=110)
        got = sorted((i.data["year"], i.ubn, i.data["amount"], i.data["purpose"]) for i in items)
        self.assertEqual(got, [
            (110, "10000003", 2500000, "金融服務業教育公益基金"),  # 單位「新臺幣元」
            (110, "10000008", 120000, "興建院舍多功能活動空間音控設備設置計畫"),
            (112, "10000003", 2500000, "金融服務業教育公益基金"),  # 單位「新臺幣千元」、兩欄寫反
        ])

    def test_ttl_cumulative_quarter_in_chinese(self):
        items, _ = soe_fetch(45057, [
            ("臺灣菸酒股份有限公司115年度截至第二季止補(捐)助執行情形", "CSV", b"never downloaded"),
            ("臺灣菸酒股份有限公司115年度截至第三季止補(捐)助執行情形", "CSV", "soe_ttl_115q3_big5.csv"),
        ])
        self.assertEqual(len(items), 5)
        basketball = [i for i in items if i.ubn == "10000005"][0]
        self.assertEqual((basketball.data["amount"], basketball.data["donated_on"]), (44000000, date(2026, 3, 20)))

    def test_exim_dot_dates(self):
        items, _ = soe_fetch(42528, [("中國輸出入銀行110年度補(捐)助執行情形", "CSV", "soe_exim_110_big5.csv")], since_roc=110)
        self.assertEqual([(i.ubn, i.data["donated_on"]) for i in items][0], ("10000004", date(2021, 3, 8)))
        self.assertEqual(len(items), 3)  # 賑災專戶、市政府社會局照樣回傳（後端自動退回）

    def test_landbank_and_water(self):
        items, _ = soe_fetch(20033, [("115年第3季捐助季報", "CSV", "soe_landbank_115q3_big5.csv")])
        self.assertNotIn("林○德", [i.data["recipient"] for i in items])
        self.assertEqual({i.ubn for i in items} - {""}, {"10000003", "10000004", "10000006"})
        items, _ = soe_fetch(95120, [("", "CSV", "soe_water.csv")])
        self.assertEqual([i.ubn for i in items if i.ubn], ["10000007"])
        self.assertNotIn("王小明", [i.data["recipient"] for i in items])

    def test_same_row_in_two_years_counts_once(self):
        a = g.soe_items(SOE[42528], grants.GrantFile(110, 4, "CSV", "x"), [
            {"recipient": "財團法人中小企業信用保證基金", "purpose": "捐助基金", "approved_on": date(2021, 3, 8),
             "amount": 1431992, "county": "台北市"}], g.OrgMatcher(SOE_ORGS))
        b = g.soe_items(SOE[42528], grants.GrantFile(111, 4, "CSV", "x"), [
            {"recipient": "財團法人 中小企業信用保證基金", "purpose": "捐助基金", "approved_on": date(2021, 3, 8),
             "amount": 1431992, "county": "台北市"}], g.OrgMatcher(SOE_ORGS))
        self.assertEqual(next(a).external_id, next(b).external_id)

    def test_is_person(self):
        for name in ("王小明", "陳○華", "林O德", "個人", "無"):
            self.assertTrue(g.is_person(name), name)
        for name in ("中山大學", "海安宮", "新厝里", "台灣啤酒籃球協會", "大紐約客家會"):
            self.assertFalse(g.is_person(name), name)


if __name__ == "__main__":
    unittest.main()
