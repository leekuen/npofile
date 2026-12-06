"""政治獻金賸餘捐贈公益團體（LK-226）：用小的假目錄 CSV 與 zip，不連網。"""

import csv
import io
import unittest
import zipfile
from datetime import date

from npofile_crawler import political_funds as pf

HEADER = ["序號", "擬參選人／政黨", "選舉名稱", "申報序號／年度", "交易日期", "收支科目", "捐贈者／支出對象",
          "身分證／統一編號", "收入金額", "支出金額", "捐贈方式", "存入專戶日期", "返還/繳庫", "支出用途", "金錢類",
          "地址", "聯絡電話"]
OTHER = "支付當選後與其公務有關之費用"
URL_TPE = (pf.DOWNLOAD_PREFIX + "ElectionName=113%E5%B9%B4%E7%AB%8B%E6%B3%95%E5%A7%94%E5%93%A1%E9%81%B8%E8%88%89"
           "&ElectionArea=%E8%87%BA%E5%8C%97%E5%B8%82&AccountNumber=&YearOrSerial=3&Version=&SearchType=2&DownloadType=3")
URL_KM = URL_TPE.replace("%E8%87%BA%E5%8C%97%E5%B8%82", "%E9%87%91%E9%96%80%E7%B8%A3")


def row(name="王小明", subject=pf.GIFT_SUBJECT, recipient="財團法人賑災基金會", ident="14545566", amount="100000.00",
        day="1140801", purpose="捐贈", address="臺北市某路1號", phone="02-12345678"):
    return [str(1), name, "113年立法委員選舉", "第2次賸餘", day, subject, recipient, ident, "0.00", amount, "", "", "",
            purpose, "金錢", address, phone]


def expenditures(rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(HEADER)
    w.writerows(rows)
    return "﻿" + buf.getvalue()


def make_zip(rows) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("expenditures.csv", expenditures(rows).encode("utf-8"))
        z.writestr("manifest.csv", "name,schema,description\n")
    return buf.getvalue()


DS = pf.Dataset("178264", "113年立法委員選舉第2次賸餘政治獻金會計報告書", (URL_TPE, URL_KM), "2026-08-07 16:37:29")


def catalog(rows) -> str:
    header = ["資料集識別碼", "資料集名稱", "資料提供屬性", "服務分類", "品質檢測", "檔案格式", "資料下載網址", "編碼格式",
              "資資料集上架方式", "資料集描述", "主要欄位說明", "提供機關", "更新頻率", "授權方式", "相關網址", "計費方式",
              "提供機關聯絡人姓名", "提供機關聯絡人電話", "上架日期", "詮釋資料更新時間", "備註", "資料量"]
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL)
    w.writerow(header)
    for ds_id, name, urls, org, updated in rows:
        w.writerow([ds_id, name, "", "", "", "ZIP", urls, "UTF-8", "", "", "", org, "", "", "", "", "", "", "", updated, "", ""])
    return "﻿" + buf.getvalue()


class CatalogTest(unittest.TestCase):
    def test_only_control_yuan_surplus_reports_on_ardata(self):
        text = catalog([
            ("178264", DS.name, f"{URL_TPE};{URL_KM}", "監察院", "2026-08-07 16:37:29"),
            ("1", "113年立法委員選舉收支結算表", URL_TPE, "監察院", ""),  # 名稱不對
            ("2", "某某賸餘政治獻金會計報告書", URL_TPE, "某縣政府", ""),  # 機關不對
            ("3", "111年縣(市)長選舉第1次賸餘政治獻金會計報告書", f"{URL_TPE};https://evil.example/x.zip", "監察院", ""),
        ])
        datasets, stats = pf.parse_catalog(text)
        self.assertEqual([d.id for d in datasets], ["178264"])
        self.assertEqual(datasets[0].urls, (URL_TPE, URL_KM))
        self.assertEqual(datasets[0].updated, "2026-08-07 16:37:29")
        self.assertEqual(datasets[0].page_url, "https://data.gov.tw/dataset/178264")
        self.assertEqual((stats["other_provider"], stats["foreign_url"]), (1, 1))


class ParseTest(unittest.TestCase):
    def test_only_gift_subject_and_no_personal_fields(self):
        gifts, _ = pf.parse_expenditures(expenditures([
            row(),
            row(subject=OTHER, recipient="財團法人某某基金會"),  # 公務費用裡的代轉捐贈也不收
            row(subject="捐贈政治團體或其所屬政黨支出", recipient="某某黨"),
        ]), DS, "臺北市")
        self.assertEqual(len(gifts), 1)
        g = gifts[0]
        self.assertEqual((g.declarant, g.election, g.report, g.gift_date, g.recipient, g.ubn, g.amount, g.area),
                         ("王小明", "113年立法委員選舉", "第2次賸餘", date(2025, 8, 1), "財團法人賑災基金會", "14545566",
                          100000, "臺北市"))
        # Gift 根本沒有地址、電話、身分證的欄位
        self.assertFalse({"address", "phone", "id_number", "identity"} & set(g.__dict__))
        self.assertNotIn("臺北市某路1號", repr(g))
        self.assertNotIn("02-12345678", repr(g))

    def test_personal_id_never_returned(self):
        gifts, _ = pf.parse_expenditures(expenditures([
            row(recipient="臺北市某某社區發展協會", ident="A123456789"),
        ]), DS)
        self.assertEqual(len(gifts), 1)
        self.assertEqual(gifts[0].ubn, "")
        self.assertNotIn("A123456789", repr(gifts))

    def test_person_recipient_dropped(self):
        gifts, stats = pf.parse_expenditures(expenditures([
            row(recipient="陳大華", ident=""),  # 2～4 個中文字、沒有團體字樣
            row(recipient="林某某", ident="B223456789"),
            row(recipient="Someone", ident="C123456789"),  # 身分欄是身分證字號
            row(recipient="王小明慈善會", ident=""),  # 有團體字樣：收
            row(recipient="慈濟", ident="12345678"),  # 有統編：收
        ]), DS)
        self.assertEqual([g.recipient for g in gifts], ["王小明慈善會", "慈濟"])
        self.assertEqual(stats[pf.DROP_PERSON], 3)

    def test_bank_fee_dropped(self):
        # 實際資料：匯款手續費記在捐贈科目，受贈方寫成銀行分行
        gifts, stats = pf.parse_expenditures(expenditures([
            row(recipient="臺灣銀行群賢分行", ident="", amount="30.00"),
            row(recipient="中華郵政股份有限公司", ident="20828393", amount="15.00"),
            row(),
        ]), DS)
        self.assertEqual([g.recipient for g in gifts], ["財團法人賑災基金會"])
        self.assertEqual(stats[pf.DROP_BANK], 2)

    def test_dates_and_amounts(self):
        self.assertEqual(pf.roc_date("1140302"), date(2025, 3, 2))
        self.assertEqual(pf.roc_date("990101"), date(2010, 1, 1))
        self.assertIsNone(pf.roc_date("1141332"))
        self.assertIsNone(pf.roc_date(""))
        self.assertEqual(pf.amount("30,000.00"), 30000)
        self.assertIsNone(pf.amount("0.00"))
        gifts, stats = pf.parse_expenditures(expenditures([row(day="abc"), row(amount="0")]), DS)
        self.assertEqual(gifts, [])
        self.assertEqual((stats[pf.DROP_BAD_DATE], stats[pf.DROP_BAD_AMOUNT]), (1, 1))

    def test_ubn_only_eight_digits(self):
        self.assertEqual(pf.ubn_of("14545566"), "14545566")
        self.assertEqual(pf.ubn_of("１４５４５５６６"), "14545566")
        for bad in ("A123456789", "1454556", "145455661", ""):
            self.assertEqual(pf.ubn_of(bad), "")

    def test_roles(self):
        self.assertEqual(pf.role_of("113年立法委員選舉"), pf.LEGISLATOR)
        self.assertEqual(pf.role_of("第10屆臺北市立法委員補選"), pf.LEGISLATOR)
        self.assertEqual(pf.role_of("111年直轄市市長選舉"), pf.MAYOR)
        self.assertEqual(pf.role_of("111年縣(市)長選舉"), pf.MAYOR)
        self.assertEqual(pf.role_of("111年直轄市議員選舉"), pf.COUNCILOR)
        self.assertEqual(pf.role_of("111年縣(市)議員選舉"), pf.COUNCILOR)
        for other in ("113年總統、副總統選舉", "111年村(里)長選舉", "111年鄉(鎮、市)民代表選舉",
                      "111年直轄市山地原住民區民代表選舉", "111年高雄市茂林區區民代表選舉"):
            self.assertEqual(pf.role_of(other), pf.OTHER, other)
        # LK-231：鄉鎮市長（含縣轄市長補選）、直轄市區長也在名冊上
        for township in ("111年鄉(鎮、市)長選舉", "第17屆花蓮縣花蓮市市長補選", "111年苗栗縣後龍鎮鎮長選舉",
                         "111年雲林縣古坑鄉鄉長選舉"):
            self.assertEqual(pf.role_of(township), pf.TOWNSHIP, township)
        self.assertEqual(pf.role_of("111年直轄市區長選舉"), pf.DISTRICT)
        self.assertEqual(pf.office_label("111年直轄市議員選舉", "臺中市"), "臺中市議員參選人")
        self.assertEqual(pf.office_label("113年總統、副總統選舉", ""), "總統參選人")
        self.assertEqual(pf.office_label("111年鄉(鎮、市)長選舉", "苗栗縣"), "鄉鎮市長參選人")


class FakeResponse:
    def __init__(self, content):
        self.content = content


class FakeClient:
    def __init__(self, contents):
        self.contents = contents
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        return FakeResponse(self.contents[url])


class DownloadTest(unittest.TestCase):
    def test_downloads_only_catalog_urls_and_numbers_duplicates(self):
        client = FakeClient({URL_TPE: make_zip([row(), row()]), URL_KM: make_zip([row(name="李四")])})
        gifts, stats = pf.download_gifts(client, DS)
        self.assertEqual(client.urls, [URL_TPE, URL_KM])
        self.assertEqual(stats["zips"], 2)
        self.assertEqual([(g.declarant, g.area, g.occurrence) for g in gifts],
                         [("王小明", "臺北市", 1), ("王小明", "臺北市", 2), ("李四", "金門縣", 1)])

    def test_refuses_url_not_in_catalog(self):
        client = FakeClient({})
        made_up = pf.DOWNLOAD_PREFIX + "ElectionName=x&ElectionArea=y"
        for url in (made_up, "https://ardata.cy.gov.tw/Search", "https://evil.example/a.zip"):
            with self.assertRaises(ValueError):
                pf.download_gifts(client, DS, urls=[url])
        self.assertEqual(client.urls, [])


class JsonClient:
    """CandidateLookup 用：網址 → JSON；沒列到的網址當成 404。"""

    def __init__(self, pages):
        self.pages, self.urls = pages, []

    def get(self, url, **kwargs):
        import json

        self.urls.append(url)
        if url not in self.pages:
            raise OSError("404")
        return SimpleResponse(json.dumps(self.pages[url]).encode("utf-8"))


class SimpleResponse:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass


B = pf.CandidateLookup.BASE
T1_PAGES = {
    f"{B}/list/ELC_T1.json": [{"theme_items": [
        {"session": 107, "theme_id": "t107", "legislator_type_id": "00", "data_level": "A", "has_data": True},
        {"session": 111, "theme_id": "t111", "legislator_type_id": "00", "data_level": "A", "has_data": True}]}],
    f"{B}/data/areas/ELC/T1/00/t107/C/00_000_00_000_0000.json": {"00_000_00_000_0000": [
        {"prv_code": "64", "city_code": "000", "area_name": "高雄市"}, {"prv_code": "63", "city_code": "000", "area_name": "台北市"},
        {"prv_code": "66", "city_code": "000", "area_name": "臺中市"}]},
    f"{B}/data/tickets/ELC/T1/00/t107/A/64_000_00_000_0000.json": {"64_000_00_000_0000": [
        {"cand_name": "王小明", "area_name": "第01選舉區", "party_name": "甲黨", "is_victor": "*"},
        {"cand_name": "陳落選", "area_name": "第01選舉區", "party_name": "無黨籍", "is_victor": " "},
        {"area_name": "第01選舉區"}]},  # 沒有名字的列略過
    f"{B}/data/tickets/ELC/T1/00/t107/A/63_000_00_000_0000.json": {"63_000_00_000_0000": [
        {"cand_name": "陳落選", "area_name": "第02選舉區", "party_name": "乙黨", "is_victor": ""}]},
    # 66（臺中市）的檔抓不到：少那一縣市，其他照用
}


class CandidateTest(unittest.TestCase):
    def test_cec_target(self):
        cases = {"107年直轄市議員選舉": ("T1", 107), "111年臺中市議員選舉": ("T1", 111), "107年縣(市)議員選舉": ("T2", 107),
                 "111年彰化縣縣長選舉": ("C2", 111), "107年直轄市市長選舉": ("C1", 107), "113年立法委員選舉": ("L0", 11),
                 "109年總統、副總統選舉": ("P0", 15), "111年雲林縣古坑鄉鄉長選舉": ("D2", 111),
                 "111年高雄市茂林區區民代表選舉": ("R1", 111), "107年村(里)長選舉": ("V0", 107)}
        for election, want in cases.items():
            self.assertEqual(pf.cec_target(election), want, election)
        self.assertIsNone(pf.cec_target("110年立法委員補選"))

    def test_label_won_or_ran(self):
        self.assertEqual(pf.candidate_label("111年彰化縣縣長選舉", "彰化縣", True), "111年彰化縣長當選人")
        self.assertEqual(pf.candidate_label("107年直轄市議員選舉", "高雄市", False), "107年高雄市議員參選人")
        self.assertEqual(pf.candidate_label("111年雲林縣古坑鄉鄉長選舉", "雲林縣", True), "111年雲林縣古坑鄉長當選人")
        self.assertEqual(pf.candidate_label("113年立法委員選舉", "臺北市", False), "113年立委參選人")

    def test_lookup_unique_by_county_and_cached(self):
        client = JsonClient(T1_PAGES)
        lookup = pf.CandidateLookup(client)
        self.assertEqual(lookup.find("王小明", "107年直轄市議員選舉", "高雄市"), pf.Candidate("王小明", "高雄市第01選舉區", "甲黨", True))
        calls = len(client.urls)
        # 同名兩位：有縣市就分得開，沒縣市就不認
        self.assertEqual(lookup.find("陳落選", "107年直轄市議員選舉", "台北市").party, "乙黨")
        self.assertIsNone(lookup.find("陳落選", "107年直轄市議員選舉", ""))
        self.assertIsNone(lookup.find("沒這人", "107年直轄市議員選舉", "高雄市"))
        self.assertEqual(len(client.urls), calls)  # 同一場只抓一次

    def test_lookup_failures_mean_no_list(self):
        lookup = pf.CandidateLookup(JsonClient({}))
        self.assertIsNone(lookup.find("王小明", "107年直轄市議員選舉", "高雄市"))
        self.assertIsNone(lookup.find("王小明", "110年立法委員補選", "高雄市"))


if __name__ == "__main__":
    unittest.main()
