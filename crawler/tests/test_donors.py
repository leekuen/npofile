import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from npofile_crawler import annual_donors, corporate_gifts, donors, gcis, mohw, relief, worldvision

FX = Path(__file__).parent / "fixtures"


def read(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


class ClassifyTests(unittest.TestCase):
    def test_kinds(self):
        cases = {
            "台灣積體電路製造股份有限公司": donors.COMPANY,
            "滙豐(台灣)商業銀行股份有限公司": donors.COMPANY,
            "古實室內裝修有限公司": donors.COMPANY,
            "財團法人富邦慈善基金會": donors.GROUP,
            "台北清溪扶輪社": donors.GROUP,
            "中國醫藥大學附設醫院": donors.GROUP,
            "HSBC Holdings plc": donors.COMPANY,
            "BRIGHT FUNDS": donors.GROUP,
            "Great Commission Church International": donors.GROUP,
            "外交部": donors.GROUP,
            "台北真理堂": donors.GROUP,
            "基督教台灣貴格會合一堂": donors.GROUP,
            "財團法人基督教中華聖潔會新屋活水泉教會": donors.GROUP,
            "捐款人聲明捐款資訊不公開": donors.ANONYMOUS,
            "MOMO捐款有心人": donors.ANONYMOUS,
            "鼎鼎聯合行銷股份有限公司 有心人捐款": donors.ANONYMOUS,  # 金流平台彙總，不是企業
            "Line Pay 有心人": donors.ANONYMOUS,
            "MOMO": donors.ANONYMOUS,
            "OK超商門市捐款(助學活動)": donors.ANONYMOUS,
            "新北市私立育才國民小學": donors.GROUP,
            "World Vision Korea": donors.GROUP,
            "": donors.ANONYMOUS,
            "王小明": donors.INDIVIDUAL,
            "林國民": donors.INDIVIDUAL,  # 姓名裡有「國民」不能被當成學校
            "李健行": donors.INDIVIDUAL,  # 「行」結尾的姓名不能被當成商行
            "Stephanie": donors.INDIVIDUAL,
            "SHANG-CHI CHEN": donors.INDIVIDUAL,
            "Lala Chang": donors.INDIVIDUAL,
            "陳亮嘉 余品嫺": donors.INDIVIDUAL,
            "品言國際美學館": donors.INDIVIDUAL,  # 認不出的一律先當個人
            "星巴克": donors.INDIVIDUAL,  # 只有品牌名的認不出來，由管理員改類型
            # LK-133：姓氏開頭的三個字人名剛好帶「禪」「堂」或姓「宮」，不是寺廟
            "翁靜禪": donors.INDIVIDUAL,
            "莊銘堂": donors.INDIVIDUAL,
            "宮全喜": donors.INDIVIDUAL,
            "碧雲堂": donors.GROUP,
            "慈悟寺": donors.GROUP,
            "天傳佛堂": donors.GROUP,
            "台北元貞宮": donors.GROUP,
            # LK-339：名稱寫明是法人的就是團體，不看後面是什麼機構；有公司字樣的照舊算企業
            "財團法人範例工業研究中心": donors.GROUP,
            "社團法人範例聯盟": donors.GROUP,
            "範例法人顧問股份有限公司": donors.COMPANY,
            "財團法人範例便利商店": donors.ANONYMOUS,  # 平台彙總的判斷在前面，不受影響
            "範例研究中心": donors.INDIVIDUAL,  # 沒寫法人的照舊認不出來
        }
        for name, kind in cases.items():
            with self.subTest(name=name):
                self.assertEqual(donors.classify(name), kind)

    def test_normalize_strips_internal_note(self):
        self.assertEqual(donors.normalize("洪正哲(同001772220)"), "洪正哲")
        self.assertEqual(donors.normalize("李素菁 （同 001179057）"), "李素菁")

    def test_normalize_cleans_display_name(self):
        """LK-16：看不見的字元、全形、附註的統編、結尾標點。"""
        self.assertEqual(donors.normalize("天​​行​能​源股份有限公司"), "天行能源股份有限公司")
        self.assertEqual(donors.normalize("米〇國際股份有限公司 統一編號：16230598"), "米〇國際股份有限公司")
        self.assertEqual(donors.normalize("青域設計有限公司 統編：54362423"), "青域設計有限公司")
        self.assertEqual(donors.normalize("程拾宏大有限公司｡"), "程拾宏大有限公司")
        self.assertEqual(donors.normalize("ＡＢＣ　股份有限公司"), "ABC 股份有限公司")
        self.assertEqual(donors.normalize("台灣證券交易所股份有限公司"), "台灣證券交易所股份有限公司")  # 顯示不改台／臺

    def test_identity_key_same_company(self):
        same = [
            ("臺灣證券交易所股份有限公司", "台灣證券交易所股份有限公司"),
            ("統一數位 翻譯股份 有限公司", "統一數位翻譯股份有限公司"),
            ("翔喻企業(股)公司", "翔喻企業股份有限公司"),
            ("HSBC Holdings plc", "HSBC HOLDINGS PLC"),
            ("天​行能源股份有限公司", "天行能源股份有限公司"),
        ]
        for a, b in same:
            self.assertEqual(donors.identity_key(a), donors.identity_key(b), (a, b))
        self.assertNotEqual(donors.identity_key("青域設計有限公司"), donors.identity_key("青彧設計有限公司"))
        for name in ("王 小明", "臺灣證券交易所股份有限公司"):
            self.assertEqual(donors.identity_key(donors.normalize(name)), donors.identity_key(name))

    def test_individual_spellings_add_up_for_threshold(self):
        rows = [donors.DonorRow("1", None, "王小明", 60_000, ""), donors.DonorRow("2", None, "王 小明", 50_000, "")]
        result = donors.summarize(iter(rows), threshold=100_000)
        self.assertEqual(len(result["rows"]), 2)  # 合起來 11 萬 ≥ 門檻：兩筆都保留
        self.assertEqual(result["summary"]["small_individual_count"], 0)


class MaskedNameTests(unittest.TestCase):
    """名稱被遮住的要認得出來，名稱裡本來就有 O、X、0 的真名稱不能誤擋（LK-322）。例子都是虛構的。"""

    def check(self, groups, expected):
        for label, names in groups.items():
            for name in names:
                with self.subTest(label, name=name):
                    self.assertIs(donors.is_masked(name), expected)

    def test_masked(self):
        self.check({
            "中間夾一個": ("華○工業有限公司", "陳〇明", "甲◯乙商行", "王*明", "王＊明", "甲O乙有限公司", "甲Ｏ乙有限公司"),
            "連續好幾個": ("甲OO乙股份有限公司", "甲ＯＯ乙股份有限公司", "中華民國OOOO測試協會", "甲XX乙商行", "甲＊＊＊乙商行"),
            "開頭": ("OO投資有限公司", "O環保測試有限公司", "Ｏ環保測試有限公司", "測試 O天宮"),
            "* 只有一邊是數字": ("測試5*號商行", "測試*5商行", "測試12**34商行"),
            "結尾": ("測試O", "甲OO", "測試工業股份有限公O 12345678", "測試工業股份有限公O編:12345678"),
            "整串": ("OOO", "ＯＯＯ", "OOOOOOOO", "XXX", "□□□", "******公司", "o o o o有限公司"),
            "只留第一個字，後面剛好跟統編一樣長": ("社OOOOOOOO", "社OOOOOOOOOOOO", "會ＯＯＯＯＯＯＯＯ"),
            "用 □ 遮": ("測□試□局", "財□法□測□協□"),
            "用 0 遮": ("測0人壽保險股份有限公司", "測試廣0有限公司"),
            "小寫、長得一樣的俄文與希臘字母、乘號": ("甲o乙有限公司", "甲\u041e乙有限公司", "甲\u039f乙有限公司", "甲××乙商行"),
            "公司名稱完整，但夾著被遮的個人": ("王O/測試生物科技有限公司", "王OO(測試會計事務所)"),
            # 「一○一」可能是真名稱，也可能是清冊把第二個字換成 ○：分不出來，照舊當成遮名
            "中文數字中間夾 ○": ("一○一測試商行",),
        }, True)

    def test_real_names_are_not_masked(self):
        self.check({
            "英文名": ("OSIM股份有限公司", "TOMO測試股份有限公司", "測試BOXO有限公司", "Foo測試工作室", "測試Studio美學館"),
            "縮寫": ("測試O.K.商店", "A&O音響行", "A.O.熱水器行", "日商O-KEY測試有限公司", "T-O設計有限公司"),
            "英文字母和數字連在一起": ("O2O平台有限公司", "H2O淨水行", "CO2減量測試協會", "測試高中OPEN志工社", "測試公司OB會"),
            "名稱裡有 X": ("XO醬食品行", "OX設計有限公司", "測試X光器材有限公司", "甲商行X乙餐廳", "甲品牌×乙品牌"),
            "中文數字裡的 0": ("三六０度測試有限公司", "一０一測試商行", "二0二五測試展", "五000宮", "一00八號測試行館"),
            "一般數字": ("測試國小201、204班", "2050測試協會"),
            "清冊多打了兩個 0": ("財00團法人測試基金會",),
            "數字中間的 * 是乘號": ("測試4*4車隊協會", "測試４＊４車隊協會", "測試基金會捐款美金$60-手續費2=58*32.005匯率=1856"),
            "公司名稱完整，O 只落在空白或統編上": (
                "測試工業股份有限公司O 12345678", "測試工業股份有限公司 1234O678", "測試工業股份有限公司 O編:12345678",
                "測試工業股份有限公司 統O:12345678",
            ),
            "沒有名稱": ("", None),
        }, False)

    def test_covers_what_the_importers_call_masked(self):
        """匯入用的四套各有自己的規則（LK-322 沒動）：它們當成遮名的寫法，這裡也要認得。"""
        rules = (annual_donors.MASK_RE, relief.MASK_RE, worldvision.MASK_RE, corporate_gifts._MASKED_RE)
        checked = 0
        for mark in "○〇◯●◎□*＊OＯo":
            for n in (1, 2, 4):
                m = mark * n
                names = [f"甲{m}乙有限公司", f"{m}測試有限公司", f"測試{m}", f"測{m}"]
                for name in names + ([m] if n > 1 else []):
                    if any(rule.search(name) for rule in rules):
                        checked += 1
                        with self.subTest(name=name):
                            self.assertTrue(donors.is_masked(name))
        self.assertGreater(checked, 100)  # 避免四套都沒認到、什麼都沒比就過

    def test_differs_from_the_importers_on_purpose(self):
        """跟匯入用的規則故意不同的三種：兩家聯名的 ×、公司名稱完整只有統編旁有 O、O 後面接數字（跟「O8大樓」分不開）。"""
        cases = {
            "甲品牌×乙品牌": annual_donors.MASK_RE,
            "測試工業股份有限公司O 12345678": relief.MASK_RE,
            "測O209測試協會": relief.MASK_RE,
        }
        for name, importer_rule in cases.items():
            with self.subTest(name=name):
                self.assertTrue(importer_rule.search(name))
                self.assertFalse(donors.is_masked(name))


class CollectedNameTests(unittest.TestCase):
    """替別人收捐款的店家要認得出來，名稱裡剛好有這些字的不能誤擋（LK-325）。例子都是虛構的。"""

    def check(self, groups, expected):
        for label, names in groups.items():
            for name in names:
                with self.subTest(label, name=name):
                    self.assertIs(donors.is_collected(name), expected)

    def test_collected(self):
        self.check({
            "箱子、零錢": (
                "測試藥局 募款箱零錢捐", "測試動物醫院募款箱", "測試有限公司-捐款箱", "測試餐廳有限公司-測試店-愛心捐款箱",
                "測試診所樂捐箱", "測試股份有限公司零錢箱", "發票零錢箱-測試診所", "測試教會(募款箱)",
            ),
            "顧客、消費群、客戶": (
                "測試有限公司暨全體消費群", "測試食品股份有限公司及其消費群", "測試診所暨全體消費顧客群", "測試企業社之顧客群",
                "測試藥局及顧客一同", "測試診所及全體顧客", "測試銀行測試分行暨全體客戶群", "測試公司同仁及客戶", "測試藥局 全體消費者",
                "測試商行消費者一同", "測試電腦有限公司(消費者捐贈)", "測試藥局 全體消費", "測試藥局與顧客", "測試工作室客人",
            ),
            "善士、大德、民眾": (
                "測試商行之善士", "測試股份有限公司 全體善士", "測試藥局眾善士", "測試合作社 善士們", "測試宮眾等大德",
                "測試會 十方大德捐助", "測試醫院愛心民眾群",
            ),
            "直接寫代收": ("測試講堂有限公司代收捐款", "測試診所代收全體消費群之捐款收入"),
            "合作社幫客人收的": ("測試高中員生消費合作社零錢箱", "測試信用合作社測試分社暨全體消費群"),
            "全形": ("測試藥局　募款箱零錢捐", "測試教會（募款箱）"),
        }, True)

    def test_own_money_is_not_collected(self):
        self.check({
            "用自己名字捐的": ("測試藥局", "測試診所", "測試會計師事務所", "測試股份有限公司"),
            "員工、師生、信徒自己捐的": ("測試股份有限公司全體員工", "測試公司暨全體同仁", "測試國小全體師生及家長", "測試宮信徒", "測試國小義賣所得"),
            "名稱本來就有這些字": (
                "測試高中員生消費合作社", "測試生活消費合作社", "測試木箱有限公司", "測試保險箱有限公司", "測試大眾捷運股份有限公司",
                "測試大德國小", "測試消費廣告股份有限公司", "測試消費者保護協會", "測試客戶服務部", "善士企業有限公司",
                "測試愛心箱包有限公司", "測試零錢包有限公司", "測試代收服務股份有限公司",
            ),
            "捐實物，不是箱子": ("測試保險股份有限公司柚子65箱", "測試公司柚子X65箱"),
            "匿名的人": ("隱名善士-測試銀行",),
            "看不出是不是代收，先照列": ("測試企業社-測試捐款平台", "測試股份有限公司(發票存摺)"),
            "沒有名稱": ("", None),
        }, False)


class AgencyNameTests(unittest.TestCase):
    """政府機關要認得出來，名稱結尾剛好像機關的店家與民間團體不能誤擋（LK-328）。地名與單位名是虛構的。"""

    def check(self, groups, expected):
        for label, names in groups.items():
            for name in names:
                with self.subTest(label, name=name):
                    self.assertIs(donors.is_agency(name), expected)

    def test_agencies(self):
        self.check({
            "院、部會與所屬": ("總統府", "行政院", "外交部", "中華民國外交部", "行政院環境部", "交通部測試局", "內政部測試署"),
            "分署": ("測試部測試署測試分署", "測試署中部分署"),
            "縣市政府與局處": ("測試縣政府", "測試市政府", "測試市政府水利局", "測試縣政府文化觀光處", "測試市教育局", "測試縣環境保護局"),
            "警察、消防、稅務": (
                "測試縣警察局", "測試市政府警察局測試分局", "測試市政府警察局測試分局測試派出所", "測試市政府消防局第二大隊",
                "財政部測試國稅局", "財政部測試國稅局測試稽徵所", "測試縣稅務局測試分局",
            ),
            "議會、代表會": ("測試縣議會", "測試市議會", "測試縣測試鄉民代表會", "日本國測試縣測試町議會"),
            "公所、村里": ("測試市測試區公所", "測試縣測試鎮公所", "測試市測試區測試里辦公處", "測試縣測試村辦公室", "測試里長辦公室"),
            "戶政、地政": ("測試市測試戶政事務所", "測試縣測試地政事務所"),
            "法院": ("臺灣測試地方法院", "臺灣高等法院測試分院", "測試高等行政法院"),
            "軍方": ("陸軍第零測試指揮部", "國防部後備指揮部", "海軍司令部"),
            "空白、全形、附註的統編": ("測試市政府　水利局", " 測試縣政府 ", "測試縣政府 統一編號：12345678"),
        }, True)

    def test_names_that_only_look_like_agencies(self):
        self.check({
            "局": ("測試書局", "測試郵局", "測試藥局", "測試市測試郵局", "測試縣測試書局", "測試水電設計局"),
            "部": (
                "測試小吃部", "測試俱樂部", "測試供銷部", "測試股份有限公司營業部", "測試商行門市部", "測試百貨食品部", "測試公司教育部門",
                "測試國際演藝經紀部", "測試炸雞司令部", "測試公司營運指揮部",
            ),
            "處": ("測試大學學務處", "測試縣議員服務處", "測試立法委員服務處", "測試股份有限公司管理處", "測試公司秘書處"),
            "事務所": ("測試地政士事務所", "測試會計師事務所", "測試民間公證人事務所", "測試建築師事務所"),
            "名稱裡有機關的民間團體": (
                "測試市政府員工消費合作社", "測試縣警察之友會", "測試縣義勇消防總隊", "測試地方法院榮譽觀護人協進會",
                "測試市政府退休人員協會", "測試縣議會同仁聯誼會", "財團法人測試署立醫院員工福利會",
            ),
            "公立學校、醫院、館所照舊": ("測試市立測試國民小學", "衛生福利部測試醫院", "測試縣立圖書館"),
            "合署辦公的商家": ("測試律師聯合合署",),
            "好幾個單位聯名": ("測試縣政府教育處、測試股份有限公司", "測試股份有限公司、測試縣政府教育處"),
            "沒有名稱": ("", None),
        }, False)

    def test_differs_from_the_annual_list_rule_on_purpose(self):
        """年度清冊匯入用的 `annual_donors.is_government` 比較寬，決定的是收不收；拿來篩名單會誤擋這些真捐款人。"""
        for name in ("測試書局", "測試郵局", "測試藥局", "測試小吃部", "測試俱樂部", "測試供銷部"):
            with self.subTest(name=name):
                self.assertTrue(annual_donors.is_government(name))
                self.assertFalse(donors.is_agency(name))


class OdsTests(unittest.TestCase):
    def setUp(self):
        self.rows = list(donors.parse_ods((FX / "donors_sample.ods").read_bytes()))

    def test_parse_rows(self):
        self.assertEqual(len(self.rows), 13)  # 標題列與最後的空白列略過
        first = self.rows[0]
        self.assertEqual(
            (first.receipt_no, first.donated_on, first.name, first.amount),
            ("A001", "2025-08-06", "範例科技股份有限公司", 1500000),
        )

    def test_summarize_keeps_companies_and_large_individuals_only(self):
        result = donors.summarize(iter(self.rows))
        names = {(r["name"], r["kind"]) for r in result["rows"]}
        self.assertIn(("範例科技股份有限公司", "company"), names)
        self.assertIn(("財團法人範例文教基金會", "group"), names)
        self.assertIn(("甲大明", "individual"), names)  # 60,000 + 50,000（附註編號合併）≥ 10 萬
        kept = {n for n, _ in names}
        for hidden in ("乙小華", "Sample Lee", "範例美學館", "MOMO捐款有心人", "捐款人聲明捐款資訊不公開"):
            self.assertNotIn(hidden, kept)
        s = result["summary"]
        self.assertEqual((s["total_rows"], s["total_amount"]), (13, 3973600))
        self.assertEqual((s["small_individual_count"], s["small_individual_amount"]), (3, 3600))
        self.assertEqual((s["anonymous_rows"], s["anonymous_amount"]), (3, 60000))

    def test_threshold_is_configurable(self):
        result = donors.summarize(iter(self.rows), threshold=500)
        kept = {r["name"] for r in result["rows"]}
        self.assertIn("乙小華", kept)  # 600 ≥ 500
        self.assertNotIn("範例美學館", {r["name"] for r in donors.summarize(iter(self.rows), threshold=2000)["rows"]})


class ActivityTests(unittest.TestCase):
    def test_index(self):
        ids = mohw.parse_activity_index(read("activity_index.html"))
        self.assertEqual(len(ids), 6)
        self.assertIn("2362529", ids)

    def test_activity_with_donor_file(self):
        url = mohw.ACTIVITY_URL.format(aid="6380987")
        item, donors_url = mohw.parse_activity(read("activity_with_donors.html"), url, "00570309")
        self.assertEqual(item.external_id, "6380987")
        self.assertEqual(item.data["start_date"], date(2025, 2, 13))
        self.assertEqual(item.data["end_date"], date(2026, 1, 31))
        self.assertEqual(item.data["permit_no"], "衛部救字第1141360537號")
        self.assertEqual(item.data["region"], "全國")
        self.assertEqual(item.data["category"], "社會福利事業/社會慈善事業")
        self.assertEqual(donors_url, "https://sasw.mohw.gov.tw/app39/fundactivity/downloadDonors?refid=27285123")

    def test_activity_without_donor_file(self):
        item, donors_url = mohw.parse_activity(
            read("activity_no_donors.html"), mohw.ACTIVITY_URL.format(aid="2362529"), "10374724"
        )
        self.assertEqual(item.data["raised"], 343815)
        self.assertIsNone(donors_url)


class GcisTests(unittest.TestCase):
    def test_exact_match(self):
        hit = gcis.pick_exact("台灣積體電路製造股份有限公司", read("gcis_tsmc.json"))
        self.assertEqual(hit["ubn"], "22099131")
        self.assertEqual(hit["representative"], "魏哲家")
        self.assertGreater(hit["capital"], 0)

    def test_partial_name_is_not_linked(self):
        self.assertIsNone(gcis.pick_exact("星巴克", read("gcis_starbucks_partial.json")))

    def test_empty_or_bad_body(self):
        self.assertIsNone(gcis.pick_exact("x", ""))
        self.assertIsNone(gcis.pick_exact("x", "<html>"))

    def test_query_url_uses_percent_20(self):
        url = gcis.query_url("台灣積體電路製造股份有限公司")
        self.assertIn("%20like%20", url)
        self.assertNotIn("+", url)


if __name__ == "__main__":
    unittest.main()


class FetchActivitiesTests(unittest.TestCase):
    """用存下來的頁面模擬整條抓取；清冊下載逾時要跳過那一份、其他照常。"""

    class FakeResp:
        def __init__(self, text="", content=b""):
            self.text, self.content = text, content

    @staticmethod
    def require_referer(url, kw):
        """衛福部的下載網址沒帶活動頁當來源頁就回 404（LK-343）。"""
        import httpx

        if "/fundactivityDetails/" not in (kw.get("headers") or {}).get("Referer", ""):
            req = httpx.Request("GET", url)
            raise httpx.HTTPStatusError("404", request=req, response=httpx.Response(404, request=req))

    def make_client(self, donors_error=None):
        test = self

        class FakeClient:
            def get(self, url, **kw):
                if "fundgroupDetails" in url:
                    return test.FakeResp(read("group_clean.html"))
                if "fundactivityIndex" in url:
                    # 第二頁起沒有卡片＝列表結束；每個活動頁都回同一份存下來的頁面
                    return test.FakeResp(read("activity_index.html") if "offset=0" in url else "")
                if "fundactivityDetails" in url:
                    return test.FakeResp(read("activity_with_donors.html"))
                if "downloadDonors" in url:
                    test.require_referer(url, kw)
                    if donors_error:
                        raise donors_error
                    return test.FakeResp(content=(FX / "donors_sample.ods").read_bytes())
                raise AssertionError(url)

        return FakeClient()

    def test_full_flow(self):
        items = list(mohw.fetch_activities_for(self.make_client(), ["10057"]))
        kinds = [i.kind for i in items]
        self.assertIn("org", kinds)
        self.assertIn("annual", kinds)
        self.assertEqual(kinds.count("donor_list"), 6)  # 列表上 6 個活動，每個都有清冊

    def test_donor_download_waits_past_site_delay(self):
        # 網站固定先等約 120 秒才給檔案（LK-40）；逾時要留足餘裕，並且真的傳給清冊那一個請求
        self.assertGreaterEqual(mohw.DONOR_FILE_TIMEOUT, 180)
        seen = {}
        client = self.make_client()
        original = client.get

        def get(url, **kw):
            if "downloadDonors" in url:
                seen["timeout"] = kw.get("timeout")
            return original(url, **kw)

        client.get = get
        list(mohw.fetch_activities_for(client, ["10057"]))
        self.assertEqual(seen["timeout"], mohw.DONOR_FILE_TIMEOUT)

    def test_timeout_skips_only_that_list(self):
        import httpx

        items = list(mohw.fetch_activities_for(self.make_client(httpx.ReadTimeout("slow")), ["10057"]))
        kinds = [i.kind for i in items]
        self.assertEqual(kinds.count("donor_list"), 0)
        self.assertGreater(kinds.count("project"), 6)  # 團體頁的專案＋6 個活動頁都還在


ORG = "社團法人台灣收容動物關懷協會"  # activity_index.html 六張卡片的申請單位


def search_html(*gids, name=ORG):
    return "".join(f'<a class="card-style card-sg" href="/app39/fundgroup/fundgroupDetails/{g}" title="{name}">x</a>' for g in gids)


class ActivityCardTests(unittest.TestCase):
    def test_cards(self):
        cards = mohw.parse_activity_cards(read("activity_index.html"), 114)
        self.assertEqual(len(cards), 6)
        self.assertEqual({c.org_name for c in cards}, {ORG})
        self.assertEqual(cards[0].raised, 47244)
        self.assertEqual(cards[0].year, 114)
        self.assertTrue(cards[0].name)

    def test_exact_group_ids(self):
        self.assertEqual(mohw.exact_group_ids(search_html("1", "2"), ORG), ["1", "2"])
        self.assertEqual(mohw.exact_group_ids(search_html("1", name="社團法人台灣收容動物關懷協會分會"), ORG), [])


class FetchByYearTests(unittest.TestCase):
    """依年度列活動 → plan 挑 → 活動頁＋清冊；第一次遇到的申請單位查一次團體。"""

    FakeResp = FetchActivitiesTests.FakeResp
    require_referer = staticmethod(FetchActivitiesTests.require_referer)

    def make_client(self, search=None, log=None, donor_bytes=None):
        test = self
        search = search if search is not None else search_html("10057")

        class FakeClient:
            def get(self, url, **kw):
                (log if log is not None else []).append(url)
                if "qdisplayName" in url:
                    return test.FakeResp(search)
                if "fundgroupDetails" in url:
                    return test.FakeResp(read("group_clean.html"))
                if "fundactivityIndex" in url:
                    return test.FakeResp(read("activity_index.html") if "qdt1=114/01/01&qdt2=114/12/31&" in url and "offset=0&" in url else "")
                if "fundactivityDetails" in url:
                    return test.FakeResp(read("activity_with_donors.html"))
                if "downloadDonors" in url:
                    test.require_referer(url, kw)
                    return test.FakeResp(content=donor_bytes if donor_bytes is not None else (FX / "donors_sample.ods").read_bytes())
                raise AssertionError(url)

        return FakeClient()

    def test_null_files_stop_donor_downloads_for_this_run(self):
        # 衛福部回「null」（LK-40）：連續 3 份就不再下載，活動頁照抓、不標成有清冊
        log = []
        with self.assertLogs("npofile_crawler.mohw", "WARNING") as logs:
            items = list(mohw.fetch_activities(self.make_client(log=log, donor_bytes=b"null"), since_roc=114, this_roc=114))
        kinds = [i.kind for i in items]
        self.assertEqual(kinds.count("donor_list"), 0)
        self.assertGreaterEqual(kinds.count("project"), 6)  # 6 個活動頁都還在（團體頁也會帶專案）
        self.assertEqual(sum("downloadDonors" in u for u in log), mohw.MAX_EMPTY_DONOR_FILES)
        self.assertTrue(any("空檔" in m for m in logs.output))

    def test_lists_years_and_fetches_every_card(self):
        log = []
        items = list(mohw.fetch_activities(self.make_client(log=log), since_roc=113, this_roc=115))
        years = sorted({u.split("qdt1=")[1].split("/")[0] for u in log if "qdt1=" in u})
        self.assertEqual(years, ["113", "114", "115", "116"])  # 起始年度到明年
        kinds = [i.kind for i in items]
        self.assertEqual(kinds.count("donor_list"), 6)
        self.assertEqual(kinds.count("org"), 1)
        self.assertEqual(sum("qdisplayName" in u for u in log), 1)  # 同一個申請單位只查一次

    def test_limit_counts_activities(self):
        items = list(mohw.fetch_activities(self.make_client(), limit=2, since_roc=114, this_roc=114))
        self.assertEqual([i.kind for i in items].count("donor_list"), 2)

    def test_unmatched_names_are_reported_and_skipped(self):
        class Plan(mohw.ActivityPlan):
            def __init__(self):
                self.unmatched_reasons = []

            def unmatched(self, card, reason):
                self.unmatched_reasons.append(reason)

        for search, reason in ((search_html(), "團體列表查無此名稱"), (search_html("1", "2"), "同名團體不只一個")):
            plan = Plan()
            items = list(mohw.fetch_activities(self.make_client(search=search), since_roc=114, this_roc=114, plan=plan))
            self.assertEqual(items, [])
            self.assertEqual(plan.unmatched_reasons, [reason] * 6)

    def test_plan_controls_order_ubn_and_downloads(self):
        log = []

        class Plan(mohw.ActivityPlan):
            done_calls = []

            def select(self, cards, listed=True):
                return cards[:2]

            def ubn_for(self, name):
                return "12345678"

            def need_donors(self, card):
                return False

            def done(self, card, ubn, **kw):
                self.done_calls.append((card.aid, ubn, kw["donors_fetched"]))

        plan = Plan()
        items = list(mohw.fetch_activities(self.make_client(log=log), since_roc=114, this_roc=114, plan=plan))
        self.assertEqual([i.kind for i in items], ["project", "project"])
        self.assertFalse(any("qdisplayName" in u or "downloadDonors" in u for u in log))
        self.assertEqual([(ubn, fetched) for _, ubn, fetched in plan.done_calls], [("12345678", False)] * 2)


class ListPacingTests(unittest.TestCase):
    """活動列表翻太快會被回 429（LK-343）：翻列表放慢，被擋就等過再試；其他頁面照原本的速度。"""

    def client(self, blocked, retry_after=None):
        import httpx

        class Client:
            min_interval = 1.0
            calls = 0

            def get(self, url, **kw):
                self.calls += 1
                if self.calls <= blocked:
                    req = httpx.Request("GET", url)
                    headers = {"Retry-After": retry_after} if retry_after else {}
                    raise httpx.HTTPStatusError("429", request=req, response=httpx.Response(429, headers=headers, request=req))
                return FetchActivitiesTests.FakeResp(read("activity_index.html") if "offset=0&" in url else "")

        return Client()

    def run_list(self, client):
        waits = []
        with mock.patch.object(mohw.time, "sleep", waits.append):
            cards = mohw.list_activity_cards(client, 114)
        return cards, waits

    def test_slows_down_list_pages(self):
        """用真的 PoliteClient 配假時鐘，量的是請求真正開始的時間：對方回應快或慢，兩頁都要隔滿 LIST_INTERVAL。"""
        import httpx

        from npofile_crawler import http

        class Clock:
            now = 1000.0

            def monotonic(self):
                return self.now

            def sleep(self, seconds):
                self.now += seconds

        for reply_seconds in (0.4, 2.0):
            clock, starts = Clock(), []

            def reply(request):
                starts.append(clock.now)
                clock.now += reply_seconds
                return httpx.Response(200, text=read("activity_index.html") if "offset=0&" in str(request.url) else "")

            client = http.PoliteClient(min_interval=1.0)
            client._client = httpx.Client(transport=httpx.MockTransport(reply))
            with mock.patch.object(mohw, "time", clock), mock.patch.object(http, "time", clock):
                cards = mohw.list_activity_cards(client, 114)
                client.get(mohw.BASE + "/app39/fundgroup/fundgroupDetails/1")  # 其他頁面照原本的速度
            client.close()
            self.assertEqual(len(cards), 6)
            self.assertAlmostEqual(starts[1] - starts[0], mohw.LIST_INTERVAL)
            self.assertAlmostEqual(starts[2] - starts[1], max(1.0, reply_seconds))
        self.assertGreaterEqual(mohw.LIST_INTERVAL, 4.0)

    def test_waits_and_retries_when_rate_limited(self):
        cards, waits = self.run_list(self.client(1, retry_after="30"))
        self.assertEqual(len(cards), 6)
        self.assertIn(30.0, waits)
        _, waits = self.run_list(self.client(1))
        self.assertIn(mohw.LIST_WAIT_429, waits)  # 沒說要等多久

    def test_still_rate_limited_is_a_failure(self):
        import httpx

        client = self.client(99)
        with self.assertRaises(httpx.HTTPStatusError):  # 一直被擋：整個來源記成失敗，不當成「沒有活動」
            self.run_list(client)
        self.assertEqual(client.calls, mohw.LIST_RETRIES_429 + 1)


class FetchActivitiesSinceTests(unittest.TestCase):
    FakeResp = FetchActivitiesTests.FakeResp
    require_referer = staticmethod(FetchActivitiesTests.require_referer)
    make_client = FetchActivitiesTests.make_client

    def test_old_activities_are_skipped_without_download(self):
        downloads = []
        client = self.make_client()
        original = client.get

        def counting_get(url, **kw):
            if "downloadDonors" in url:
                downloads.append(url)
            return original(url, **kw)

        client.get = counting_get
        # 存下來的活動頁是民國 114 年開始：since=115 → 全部略過、一份清冊都不下載
        items = list(mohw.fetch_activities_for(client, ["10057"], since_roc=115))
        self.assertEqual([i for i in items if i.kind == "donor_list"], [])
        self.assertEqual(downloads, [])


class ActivityFilingTests(unittest.TestCase):
    """活動頁的成果備查、結案備查：期限、是否已備查、是否逾期（LK-43）。"""

    def parse(self, name):
        item, _ = mohw.parse_activity(read(name), mohw.ACTIVITY_URL.format(aid="1"), "12345678")
        return item.data

    def test_filed_on_time(self):
        d = self.parse("activity_with_donors.html")
        self.assertEqual(d["result_due_on"], date(2026, 3, 2))  # 期滿 115/01/31 後 30 日
        self.assertTrue(d["result_done"])
        self.assertFalse(d["result_late"])

    def test_not_due_yet(self):
        d = self.parse("activity_not_due.html")
        self.assertEqual(d["result_due_on"], date(2027, 1, 30))
        self.assertFalse(d["result_done"])
        self.assertFalse(d["result_late"])
        self.assertEqual(d["closed_due_on"], date(2027, 4, 30))
        self.assertFalse(d["closed_done"])

    def test_overdue_not_filed(self):
        d = self.parse("activity_overdue.html")
        self.assertFalse(d["result_done"])
        self.assertTrue(d["result_late"])
        self.assertFalse(d["closed_done"])
        self.assertTrue(d["closed_late"])

    def test_filed_late_counts_as_done(self):
        d = self.parse("activity_closed_late.html")
        self.assertTrue(d["closed_done"])
        self.assertTrue(d["closed_late"])
        self.assertTrue(d["result_done"])

    def test_page_without_filing_sections(self):
        from bs4 import BeautifulSoup

        self.assertEqual(mohw.parse_filings(BeautifulSoup("<h3>專戶備查</h3>", "html.parser")), {})


class SpendingTest(unittest.TestCase):
    """活動頁「財物所得用途」（LK-53）：結案備查後才有數字。"""

    def parse(self, name):
        from bs4 import BeautifulSoup

        return mohw.parse_spending(BeautifulSoup(read(name), "html.parser"))

    def test_service_and_necessary(self):
        d = self.parse("activity_with_donors.html")
        self.assertEqual(d["expense_total"], 66358)
        self.assertEqual(d["expense_service"], 65967)
        self.assertEqual(d["expense_necessary"], 391)
        self.assertEqual(d["expense_lines"], {"社會福利事業/社會慈善事業支出": 65967})

    def test_only_service(self):
        d = self.parse("activity_closed_late.html")
        self.assertEqual((d["expense_total"], d["expense_service"], d["expense_necessary"]), (1038856, 1038856, 0))

    def test_not_closed_yet_all_zero(self):
        self.assertEqual(self.parse("activity_not_due.html"), {})
        self.assertEqual(self.parse("activity_overdue.html"), {})

    def test_activity_item_carries_spending(self):
        item, _ = mohw.parse_activity(
            read("activity_no_donors.html"), mohw.ACTIVITY_URL.format(aid="2362529"), "10374724"
        )
        self.assertEqual(item.data["expense_total"], 343815)
        self.assertEqual(item.data["expense_necessary"], 0)
