"""清冊網址的站別讀法（LK-124）：用存下來的真實頁面（只留清冊連結那一段，不連網）確認每一家找得到哪幾份、方向對。"""

import json
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from npofile_crawler import annual_donors
from npofile_crawler import donor_list_sites as sites
from npofile_crawler import donor_list_urls as dlu
from npofile_crawler import orgsite

from test_orgsite import FakeClient, FakeResponse

FX = Path(__file__).parent / "fixtures" / "donor_list_sites"
RECEIVE_PDF = (Path(__file__).parent / "fixtures" / "moe_receive_scsb_113.pdf").read_bytes()


def fx(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


class PostClient(FakeClient):
    """台新的公開資訊用 POST 查；回應照（年度, 種類）給。"""

    def __init__(self, pages, posts):
        super().__init__(pages)
        self.posts = posts

    def post(self, url, data=None, **kwargs):
        self.requested.append((url, data))
        key = (data["year"], data["type"])
        if key not in self.posts:
            raise RuntimeError(f"404 {url}")
        return FakeResponse(url, text=json.dumps(self.posts[key]))


class HtmlBytesClient(FakeClient):
    """真的 client 回應的網頁有位元組內容（下載清冊讀的是 content）。"""

    def get(self, url, **kwargs):
        self.requested.append(url)
        return FakeResponse(url, text=self.pages[url], content=self.pages[url].encode("utf-8"))


def found(docs):
    return [(d.year, d.doc_kind[len(orgsite.LIST_PREFIX):], d.url.rsplit("/", 1)[-1]) for d in docs]


@mock.patch.object(sites, "this_roc", lambda: 115)
class ReaderTests(unittest.TestCase):
    maxDiff = None

    def test_taishin_posts_year_and_type(self):
        base = "https://www.taishincharity.org.tw"
        c = PostClient({}, {  # 2026-12 實際查到的回應
            ("2025", "0"): {"files": [{"filename": "114年捐贈人清冊_v.pdf"}]},
            ("2025", "1"): {"files": [{"filename": "114年度團體補助名冊1.pdf"}]},
            ("2024", "0"): {"files": [{"filename": "113年捐贈人清冊F.pdf"}]},
            ("2024", "1"): {"files": [{"filename": "../etc/passwd"}]},  # 不是檔名：不收
        })
        docs = sites.find_taishin(c, f"{base}/about/public_info.html", "25689722")
        self.assertEqual(found(docs), [
            (114, "pay", quote("114年度團體補助名冊1.pdf")), (114, "receive", quote("114年捐贈人清冊_v.pdf")),
            (113, "receive", quote("113年捐贈人清冊F.pdf")),
        ])
        self.assertTrue(all(d.url.startswith(f"{base}/upload/public_info/") for d in docs))
        self.assertEqual(len(c.requested), 2 * sites.YEARS_BACK)  # 近 6 年 × 兩種，查不到的年度略過

    def test_cyff_charity_both_pages_and_page_two(self):
        base = "https://www.cyff-charity.org.tw/zh-tw/"
        c = FakeClient({
            base + "info_expenditure.php": fx("cyff_charity_expenditure.html"),
            base + "info_receipt.php": fx("cyff_charity_receipt.html"),
            base + "info_receipt.php?act=list&page=2": fx("cyff_charity_receipt_p2.html"),
        })
        docs = sites.find_cyff_charity(c, base + "info_expenditure.php", "97991371")
        by_year = {(d.year, d.doc_kind) for d in docs}
        # 「救助支出明細」＝支付、「受贈名冊」（內容是捐贈人名冊）＝接受；檔名的西元年換民國
        self.assertIn((114, "donor_pay"), by_year)
        self.assertIn((114, "donor_receive"), by_year)
        self.assertTrue(all("/data/download/" in d.url and d.url.startswith("https://www.cyff-charity.org.tw/")
                            for d in docs))  # <base href> 補成完整網址
        self.assertIn(base + "info_receipt.php?act=list&page=2", c.requested)
        receipts = [d for d in docs if d.doc_kind == "donor_receive"]
        self.assertGreater(len(receipts), len([d for d in docs if "page2" in d.found_on]))

    def test_cathay_options(self):
        url = "https://fund.cathaybk.org.tw/About/public.aspx"
        docs = sites.find_cathay(FakeClient({url: fx("cathay_public.html")}), url, "04138604")
        got = {(y, k): u for y, k, u in found(docs)}
        self.assertEqual(got[(114, "receive")], "1-8-114DonorRoster.pdf")
        self.assertEqual(got[(114, "pay")], "1-9-114AwardedDonationBookTrustee.pdf")
        self.assertTrue(all(d.url.startswith("https://fund.cathaybk.org.tw/download/about/Reports/") for d in docs))
        self.assertFalse([d for d in docs if "Plan" in d.url or "Report." in d.url])  # 工作計畫、財報不收

    def test_fubon_open_info_json(self):
        url = "https://www.fuboncharity.org.tw/chinese/info"
        docs = sites.find_fubon(FakeClient({url: fx("fubon_info.html")}), url, "01051934")
        kinds = {(d.year, d.doc_kind[len(orgsite.LIST_PREFIX):], d.title) for d in docs}
        self.assertIn((114, "receive", "2025捐款清冊"), kinds)  # 西元年沒寫「年」也換成民國
        self.assertIn((114, "pay", "2025補助清冊"), kinds)
        self.assertFalse([d for d in docs if "工作" in d.title or "財務" in d.title or "決算" in d.title])

    def test_cyff_nuxt_data_fields(self):
        url = "https://www.cyff.org.tw/report"
        docs = sites.find_cyff(FakeClient({url: fx("cyff_report.html")}), url, "00985768")
        y114 = {(d.doc_kind, d.url.rsplit("/", 1)[-1]) for d in docs if d.year == 114}
        self.assertEqual(y114, {  # donate＝接受、receive＝支付、subsidy＝接受補助
            ("donor_receive", "file_1767659965647.pdf"), ("donor_pay", "file_1773728912398.pdf"),
            ("donor_receive", "file_1773728912787.pdf"),
        })
        self.assertEqual([d.year for d in docs if d.year == 115], [115])  # 115 年只有捐贈名單

    def test_kindom_year_pages(self):
        base = "https://www.kindom.org.tw/aboutkindom/"
        page114 = base + quote("114年度基金會捐款徵信") + "/"
        c = FakeClient({page114: fx("kindom_114.html")})
        docs = sites.find_kindom(c, base + quote("113年度基金會捐款徵信") + "/", "38529164")
        self.assertEqual([(d.year, d.doc_kind, d.url) for d in docs], [(114, "donor_unknown", page114)])
        self.assertEqual(len(c.requested), sites.YEARS_BACK)  # 還沒公告、已下架的年度（404）略過

    def test_kindom_two_tables_split_by_header(self):
        """同一頁兩張表：「捐贈人名稱」那張是接受、「受贈人」那張是支付（標題寫「接受支付名單清冊」會誤導）。"""
        page = "https://www.kindom.org.tw/aboutkindom/114/"
        d = orgsite.DocLink(114, "donor_unknown", "114年度基金會捐款徵信", page, page)
        items = dlu.download(HtmlBytesClient({page: fx("kindom_114.html")}), d, "kindom")
        got = {i.data["direction"]: (i.data["url"], i.data["summary"]["total_amount"]) for i in items}
        self.assertEqual(got, {"receive": (page, 3600), "pay": (page + "#pay", 2000000)})
        pay = next(i for i in items if i.data["direction"] == "pay")
        self.assertEqual([r["name"] for r in pay.data["rows"]], ["台灣城鄉永續關懷協會"])

    def test_linfangyue_download_pages(self):
        base = "https://www.linfangyue.org.tw"
        c = FakeClient({base + "/download/4/1": fx("linfangyue_4.html"), base + "/download/5/1": fx("linfangyue_5.html")})
        docs = sites.find_linfangyue(c, base + "/download/5/1", "00598215")
        self.assertEqual(found(docs), [(114, "pay", "31"), (114, "receive", "34")])  # 聲明書不收

    def test_happynet_list_pages(self):
        url = "https://www.happynet.org.tw/List.aspx?tid=114"
        c = FakeClient({url: fx("happynet_p2.html"),
                        "https://www.happynet.org.tw/List.aspx?nowPage=3&tid=114": fx("happynet_p3.html")})
        docs = sites.find_happynet(c, url, "97978975")
        got = set(found(docs))
        self.assertIn((112, "receive", "OnePage.aspx?tid=114&id=243"), got)
        self.assertIn((111, "pay", "OnePage.aspx?tid=114&id=229"), got)
        self.assertTrue(all(d.year <= 112 for d in docs))
        self.assertFalse([d for d in docs if "tid=114&id" not in d.url])  # 比賽簡章、優勝作品那類不收

    def test_uni_president_only_project_grants(self):
        url = "https://foundation.uni-president.com.tw/report/report05.php"
        docs = sites.find_uni_president(FakeClient({url: fx("uni_president_report05.html")}), url, "73677401")
        self.assertEqual([(d.year, d.doc_kind) for d in docs], [(114, "donor_pay"), (113, "donor_pay"), (112, "donor_pay")])
        self.assertTrue(all(d.url.startswith("https://foundation.uni-president.com.tw/upload/report/") for d in docs))

    def test_esun_shared_page_split_by_folder(self):
        url = "https://www.esunfhc.com/zh-tw/Foundation/About-Foundation/Pages/financial-profile"
        c = FakeClient({url: fx("esun_financial_profile.html")})
        edu = sites.find_esun(c, url, "01033134")
        vol = sites.find_esun(c, url, "94997324")
        self.assertTrue(edu and vol)
        self.assertTrue(all("/education/" in d.url for d in edu))
        self.assertTrue(all("/Volunteer/" in d.url for d in vol))
        self.assertIn((114, "receive", "114.pdf"), found(edu))
        self.assertIn((114, "pay", "114donation_book_1.pdf"), found(edu))
        self.assertIn((114, "receive", "114accept.pdf"), found(vol))
        self.assertFalse([d for d in vol if "gold-seed" in d.url or "report" in d.url])  # 金種子、工作報告不收
        self.assertEqual(sites.find_esun(c, url, "00000000"), [])

    def test_cyff_charity_strips_month_glued_to_name(self):
        parsed = annual_donors.Parsed("pdf", [annual_donors.RawRow("2025.12社團法人臺東縣原住民以便以謝全人關懷發展協會", 100000),
                                              annual_donors.RawRow("財團法人範例基金會", 5000)])
        self.assertEqual([r.name for r in sites.fix_leading_month(parsed, b"", None).rows],
                         ["社團法人臺東縣原住民以便以謝全人關懷發展協會", "財團法人範例基金會"])

    def test_esun_drops_none_row(self):
        parsed = annual_donors.Parsed("pdf", [annual_donors.RawRow("無", 0, "receive")])
        self.assertEqual(sites.fix_drop_empty(parsed, b"", None).rows, [])


class WiringTests(unittest.TestCase):
    def test_reader_from_list_urls_and_marked_on_items(self):
        url = "https://fund.cathaybk.org.tw/About/public.aspx"
        pdf = "https://fund.cathaybk.org.tw/download/about/Reports/1-8-114DonorRoster.pdf"
        html = '<select><option value="../download/about/Reports/1-8-114DonorRoster.pdf">114年捐贈人名冊</option></select>'
        c = FakeClient({url: html, pdf: RECEIVE_PDF})
        items = list(dlu.fetch(c, list_urls=[("04138604", url, "cathay")]))
        self.assertTrue(items)
        self.assertEqual({(i.ubn, i.data["direction"], i.data["reader"]) for i in items}, {("04138604", "receive", "cathay")})

    def test_generic_when_no_reader(self):
        """沒指定讀法（兩欄的舊格式、或空白）照通用讀法；通用讀法看不到下拉選單裡的檔。"""
        url = "https://fund.cathaybk.org.tw/About/public.aspx"
        html = '<select><option value="../download/about/Reports/1-8-114DonorRoster.pdf">114年捐贈人名冊</option></select>'
        self.assertEqual(list(dlu.fetch(FakeClient({url: html}), list_urls=[("04138604", url)])), [])
        self.assertEqual(list(dlu.fetch(FakeClient({url: html}), list_urls=[("04138604", url, "")])), [])
        self.assertEqual(list(dlu.fetch(FakeClient({url: html}), list_urls=[("04138604", url, "no-such")])), [])


if __name__ == "__main__":
    unittest.main()
