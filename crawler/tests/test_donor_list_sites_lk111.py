"""LK-111 補做的 6 家站別讀法（董氏、中華景康、金融聯合徵信中心、信義公益、高雄銀行、微風）：不連網。

- 找檔：用存下來的真實頁面（只留清冊連結那一段）。
- 讀檔：PDF 的文字行照 2026-12 原檔抄（個人姓名換成假名、只留幾行），直接餵給讀法，不必把整份 PDF 放進 repo。
"""

import json
import unittest
from pathlib import Path
from unittest import mock

from npofile_crawler import annual_donors
from npofile_crawler import donor_list_sites as sites
from npofile_crawler import donors, orgsite

from test_orgsite import FakeClient, FakeResponse

FX = Path(__file__).parent / "fixtures" / "donor_list_sites"
RECEIVE, PAY = annual_donors.RECEIVE, annual_donors.PAY


class BytesClient(FakeClient):
    """回應帶原始位元組（董氏的頁面是 Big5，只寫在 <meta>）。"""

    def get(self, url, **kwargs):
        self.requested.append(url)
        if url not in self.pages:
            raise RuntimeError(f"404 {url}")
        body = self.pages[url]
        if isinstance(body, str):
            body = body.encode("utf-8")
        return FakeResponse(url, text=body.decode("utf-8", errors="replace"), content=body)


def found(docs):
    return [(d.year, d.doc_kind[len(orgsite.LIST_PREFIX):]) for d in docs]


def doc(year=114, kind="unknown", url="https://example.org/x.pdf"):
    return orgsite.DocLink(year, orgsite.LIST_PREFIX + kind, "t", url, url)


def read(fix, lines, d=None, fmt="pdf"):
    """把文字行當成 PDF 的內容跑站別讀法 → [(方向, 名稱, 金額)…]"""
    with mock.patch.object(sites, "_pdf_line_cells", lambda body: [line.split() for line in lines]):
        parsed = fix(annual_donors.Parsed(fmt, []), b"%PDF", d or doc())
    default = (d or doc()).doc_kind[len(orgsite.LIST_PREFIX):]
    return [(direction, r.name, r.amount) for direction, rows in annual_donors.by_direction(parsed, default) for r in rows]


@mock.patch.object(sites, "this_roc", lambda: 115)
class FindTests(unittest.TestCase):
    maxDiff = None

    def test_jtf_big5_file_names_receive_only_recent(self):
        url = "https://www.jtf.org.tw/JTF12/info.asp"
        c = BytesClient({url: (FX / "jtf_info.html").read_bytes()})
        docs = sites.find_jtf(c, url, "14104483")
        self.assertEqual(found(docs), [(114, "receive"), (113, "receive"), (112, "receive"), (111, "receive"), (110, "receive")])
        # 檔名照 Big5 編網址（UTF-8 編的網址伺服器回 404）
        self.assertEqual(docs[0].url, "https://www.jtf.org.tw/JTF12/114%A6~%AB%D7%AE%BD%B4%DA%B8%EA%B0T.pdf")
        self.assertFalse([d for d in docs if "章程" in d.title])

    def test_ckf_year_links(self):
        url = "https://www.ckf.org.tw/about.php?id=26"
        docs = sites.find_ckf(FakeClient({url: (FX / "ckf_about.html").read_text(encoding="utf-8")}), url, "00965952")
        self.assertEqual(found(docs), [(y, "unknown") for y in (114, 113, 112, 111, 110)])
        self.assertEqual(docs[0].url, "https://www.ckf.org.tw/upload/20260720165056.pdf")  # 聲明書、年度報告頁不收

    def test_jcic_attachments(self):
        url = "https://www.jcic.org.tw/main_ch/List.aspx?uid=1588&pid=1588"
        docs = sites.find_jcic(FakeClient({url: (FX / "jcic_list.html").read_text(encoding="utf-8")}), url, "00999340")
        self.assertEqual(found(docs), [(y, "unknown") for y in (114, 113, 112, 111, 110)])
        self.assertIn("fileRename.aspx?uid=1588&fid=5398", docs[0].url)

    def test_sinyi_public_api(self):
        api = sites.SINYI_API
        data = {"result": 1, "data": {"Total": 2, "Data": [  # 2026-12 實際回應（只留兩筆）
            {"Id": 22, "Year": 2025, "Title": "114年度捐贈受贈明細表",
             "FileUrl": "https://res.sinyicharity.org.tw/9c386a5a-0075-4ffb-8475-0e5d5b251d86.pdf"},
            {"Id": 16, "Year": 2023, "Title": "112年度捐贈受贈明細表", "FileUrl": "javascript:alert(1)"},
        ]}}
        docs = sites.find_sinyi(FakeClient({api: json.dumps(data)}), "https://www.sinyicharity.org.tw/about-us/info/1", "42307349")
        self.assertEqual(found(docs), [(114, "unknown")])  # 不是 https 檔案網址的不收

    def test_bok_announcement_then_download(self):
        url = "https://www.bok.com.tw/web/foundation/-13"
        detail = ("https://www.bok.com.tw/web/foundation/-13?p_p_id=com_khb_announcearea_AnnounceList_INSTANCE_keos"
                  "&p_p_lifecycle=0&p_p_state=normal&p_p_mode=view&_com_khb_announcearea_AnnounceList_INSTANCE_keos_key=1237009")
        pages = {url: (FX / "bok_list.html").read_text(encoding="utf-8"),
                 detail: '<div><a href="https://www.bok.com.tw/documents/d/foundation/2025-">檔案下載</a></div>'}
        c = FakeClient(pages)
        docs = sites.find_bok(c, url, "10211187")
        # 2025＝114 年有下載連結；2024、2023 的公告頁這裡沒存（抓不到就跳過），2019 不在近五年、不去抓
        self.assertEqual(found(docs), [(114, "pay")])
        self.assertEqual(docs[0].url, "https://www.bok.com.tw/documents/d/foundation/2025-")
        self.assertFalse([u for u in c.requested if "394914" in u])

    def test_breeze_one_doc_per_year(self):
        url = "https://www.breeze.org.tw/contributions.htm"
        docs = sites.find_breeze(FakeClient({url: BREEZE_HTML}), url, "26393557")
        self.assertEqual([(d.year, d.url) for d in docs], [(114, url + "#114"), (113, url + "#113")])


class ReadTests(unittest.TestCase):
    maxDiff = None

    def test_jtf_three_name_amount_pairs_per_line(self):
        lines = [  # 董氏 110、114 年原檔的寫法（個人姓名換成假名）
            "姓 名 金 額 姓 名 金 額 姓 名 金 額",
            "財團法人寶佳公益慈",
            "善基金會 5,229,242 王大明 50,000 李小華 10,000",
            "台塑石化(股)公司 1,000,000 陳一 27,000 88886666 6,000",
            "全家便利商店(股)公",
            "司",
            "9,539,267 雲不落創意有限公司 50,000 歇Villa 民宿 5,000",
            "總計 15,916,509",
            "財團法人董氏基金會",
            "第 1 頁，共 17 頁",
        ]
        got = read(sites.fix_name_amount_pairs, lines, doc(kind="receive"))
        self.assertEqual(got, [
            (RECEIVE, "財團法人寶佳公益慈善基金會", 5229242), (RECEIVE, "王大明", 50000), (RECEIVE, "李小華", 10000),
            (RECEIVE, "台塑石化(股)公司", 1000000), (RECEIVE, "陳一", 27000),
            (RECEIVE, "全家便利商店(股)公司", 9539267), (RECEIVE, "雲不落創意有限公司", 50000), (RECEIVE, "歇Villa 民宿", 5000),
        ])
        # 跟檔案最後的「總計」只差純數字代號那一筆（認不出是誰，照通用讀法不收）
        self.assertEqual(sum(a for _, _, a in got), 15916509 - 6000)

    def test_ckf_receive_then_pay_skip_waived_fees_and_foreign_currency(self):
        lines = [  # 景康 114 年原檔（個人姓名換成假名）
            "財團法人中華景康藥學基金會捐助 (支付)芳名錄",
            "日 期 捐(補) 助 人 幣別 金 額 指 定 用 途",
            "114/01/09 財團法人生物技術開發中心 台幣 150,000 學術研究計畫",
            "114/02/11 王大明 台幣 10,000 本會會務",
            "114/05/12 不具名 台幣 165,000 景康青年教師獎",
            "114/06/01 Some Donor 美金 1,000 本會會務",
            "■酬勞婉謝芳名錄",
            "114/05/19 李小華 台幣 2,000 本會會務",
            "■支付捐補助名錄",
            "日 期 支付捐補助 幣別 金 額 指 定 用 途",
            "114/07/16 藥學生聯合會 台幣 10,000 補助「大藥盃活動」車資",
        ]
        self.assertEqual(read(sites.fix_ckf, lines), [
            (RECEIVE, "財團法人生物技術開發中心", 150000), (RECEIVE, "王大明", 10000), (RECEIVE, "不公開", 165000),
            (PAY, "藥學生聯合會", 10000),
        ])

    def test_jcic_pay_lines_wrapped_names_and_program_suffix(self):
        lines = [  # 聯徵 114 年原檔
            "114 年度接受補助、捐贈名單清冊及支付獎助、捐贈名單清冊",
            "一、接受補助、捐贈名單清冊：",
            "臺北市勞動力重建運用處「臺北市補助民營事業單位、團體、私立學校邀請身",
            "心障礙(街頭)藝人展演實施計畫」補助款新台幣 15,000 元。",
            "二、支付獎助、捐贈名單清冊： (單位：元)",
            "財團法人中華民國證券暨期貨市場發展基金會「大專生金融就業公益專班」 3,688,000",
            "財團法人賑災基金會~丹娜絲風災捐款專用 2,000,000",
            "財團法人新北市私立樂山園社會福利慈善事業基金會附設樂山",
            "教養院 100,000",
            "台北市景美女中 3,500,000",
        ]
        self.assertEqual(read(sites.fix_jcic, lines), [
            (PAY, "財團法人中華民國證券暨期貨市場發展基金會", 3688000), (PAY, "財團法人賑災基金會", 2000000),
            (PAY, "財團法人新北市私立樂山園社會福利慈善事業基金會附設樂山教養院", 100000), (PAY, "台北市景美女中", 3500000),
        ])

    def test_sinyi_two_sections_and_masked_names(self):
        lines = [  # 信義 114 年原檔（個人姓名換成假名）
            "財團法人信義公益基金會114年度受捐贈名單清冊",
            "受贈日期 捐贈人 金額",
            "114/1/21 捐款人 600,000",
            "114/1/22 信義房屋台中區 7,858",
            "114/5/16 信義股份有限公司 300,000",
            "財團法人信義公益基金會114年度捐助及獎助名單清冊",
            "捐贈日期 受捐助/獎助人 金額",
            "2025/1/3 受捐助人 20,000",
            "2025/3/28 新港文教基金會 200,000",
            "2025/12/31 王大明 8,000",
        ]
        got = read(sites.fix_sections_dated, lines)
        self.assertEqual(got, [
            (RECEIVE, "不公開", 600000), (RECEIVE, "信義房屋台中區", 7858), (RECEIVE, "信義股份有限公司", 300000),
            (PAY, "不公開", 20000), (PAY, "新港文教基金會", 200000), (PAY, "王大明", 8000),
        ])
        self.assertEqual(donors.classify("不公開"), donors.ANONYMOUS)

    def test_bok_narrative_rows_2025_layout(self):
        lines = [  # 高雄銀行 114 年原檔：序號、敘述折行、金額、備註
            "財團法人高雄銀行社會福利慈善基金會 114 年度捐助金額統計表",
            "一、社會福利支出",
            "序號 活動名稱(或受捐助機構) 金 額 備註",
            "1",
            "捐助財團法人伊甸社會福利基金會舉辦「2025",
            "愛˙圍爐 你好˙呷飽未?」活動(1/14，身心障",
            "礙福利)",
            "30,000 符合「幸福天使-讓愛飛翔」計畫",
            "之用途。",
            "4",
            "捐助台灣兒童暨家庭扶助基金會",
            "(1/1-12/31，兒童福利)",
            "120,000",
            "1.本案係依第六屆董監事會第 5",
            "次會議決議辦理(本基金會 114",
            "2.本會係認養高雄市清寒家庭之",
            "兒童 10 名，每名每月 1,000，",
            "社會福利支出合計：150,000 元",
            "二、公益活動支出",
            "1 漢神巨蛋捐血活動 30,836",
        ]
        self.assertEqual(read(sites.fix_bok, lines, doc(kind="pay")), [
            (PAY, "財團法人伊甸社會福利基金會", 30000), (PAY, "台灣兒童暨家庭扶助基金會", 120000),
        ])

    def test_bok_narrative_rows_2023_layout_wrapped_names(self):
        lines = [  # 高雄銀行 112 年原檔：沒有序號、金額常跟敘述同一行、機構名稱折行
            "活動名稱(或受捐助機構) 金 額 備註",
            "社團法人高雄市慈善團體聯合總會",
            "舉辦之「港都聯合助學方案」111",
            "學年第二學期助學金(1/19，清寒獎",
            "125,000",
            "1.本方案係依第五屆董監事會第 8 次會議決",
            "議辦理(本基金會年度業務計畫)。",
            "名每學期 10,000 元，國中小生 1 名每學期",
            "台灣世界展望會「籃海計畫(南區期",
            "中交流賽)」活動(1/19，青少年福利)",
            "20,011 符合「幸福天使-讓愛飛翔」計畫之用途。",
            "財團法人華山社會福利慈善事業基",
            "金會「第 21 屆愛老人 愛團圓」公",
            "200,000 本案提經本會捐(補)助審查委員會 112 年度",
            "高雄市那瑪夏「社團法人高雄市原",
            "住民婦女永續發展協會」「偏鄉地區",
            "80,000",
        ]
        got = read(sites.fix_bok, lines, doc(kind="pay"))
        self.assertEqual(got, [
            (PAY, "社團法人高雄市慈善團體聯合總會", 125000), (PAY, "台灣世界展望會", 20011),
            (PAY, "財團法人華山社會福利慈善事業基金會", 200000), (PAY, "社團法人高雄市原住民婦女永續發展協會", 80000),
        ])
        # 受捐者名單只留團體：「總會」「展望會」要認得是團體（LK-111 補進分類）
        self.assertEqual({donors.classify(n) for _, n, _ in got}, {donors.GROUP})

    def test_breeze_blocks_by_inner_title_and_skip_ambiguous_half(self):
        d = doc(114, url="https://www.breeze.org.tw/contributions.htm#114")
        parsed = sites.fix_breeze(annual_donors.Parsed("html", []), BREEZE_HTML.encode("utf-8"), d)
        got = [(direction, r.name, r.amount) for direction, rows in annual_donors.by_direction(parsed, "unknown") for r in rows]
        # 114 下半年兩塊內層標題都寫「捐款收入資料」（其中一塊其實是捐助），分不出：兩塊都不收；物資列沒有金額不收
        self.assertEqual(got, [
            (RECEIVE, "阿舍食品企業股份有限公司", 1200000), (PAY, "財團法人中華民國唐氏症基金會", 300000),
        ])


class ClassifyTests(unittest.TestCase):
    def test_federations_and_world_vision_are_groups(self):
        for name in ("社團法人高雄市慈善團體聯合總會", "台灣世界展望會", "藥學生聯合會", "台灣省婦女會總會"):
            self.assertEqual(donors.classify(name), donors.GROUP, name)
        self.assertEqual(donors.classify("王大明"), donors.INDIVIDUAL)


class WiringTests(unittest.TestCase):
    def test_new_readers_registered(self):
        for key in ("jtf", "ckf", "jcic", "sinyi", "bok", "breeze"):
            self.assertIn(key, sites.READERS)
            self.assertIsNotNone(sites.READERS[key].fix, key)


# 微風「捐款&徵信」頁的文字順序（2026-12 原頁，只留 114、113 年各一部分；物資列照原樣留著）
BREEZE_HTML = """<html><body>
<div><h3>114年下半年度捐助明細(7/1-12/31)</h3><div><h4>114年度捐款收入資料</h4>
<div><span>日期</span><span>捐助人</span><span>金額</span></div>
<div><span>114/09</span><span>阿舍食品企業股份有限公司</span><span>$1,000,000</span></div></div></div>
<div><h3>114年下半年度捐款收入明細(7/1-12/31)</h3><div><h4>114年度捐款收入資料</h4>
<div><span>日期</span><span>捐助人</span><span>金額</span></div>
<div><span>114/07-12</span><span>國立台灣大學醫學院附設醫院社會工作室</span><span>$94,000</span></div></div></div>
<div><h3>114年上半年度捐款/收入明細表(1/1-6/30)</h3><div><h4>114年度捐款收入資料</h4>
<div><span>日期</span><span>捐助人</span><span>金額</span></div>
<div><span>114/01</span><span>阿舍食品企業股份有限公司</span><span>$1,200,000</span></div></div></div>
<div><h3>114年度上半年度捐助明細(1/1-6/30)</h3><div><h4>114年度捐助明細表</h4>
<div><span>日期</span><span>捐助人</span><span>金額</span></div>
<div><span>114/03</span><span>財團法人中華民國唐氏症基金會</span><span>$300,000</span></div>
<div><span>114/05</span><span>新北市伯特利全人關懷協會</span><span>聖誕禮物*13</span></div></div></div>
<div><h3>113年下半年度捐款收入明細(7/1-12/31)</h3><div><h4>113年度捐款收入資料</h4>
<div><span>日期</span><span>捐助人</span><span>金額</span></div>
<div><span>113/10</span><span>阿舍食品企業股份有限公司</span><span>$3,000,000</span></div></div></div>
</body></html>"""


if __name__ == "__main__":
    unittest.main()
