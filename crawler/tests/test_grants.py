import json
import unittest
from datetime import date
from pathlib import Path

import httpx

from npofile_crawler import grants

FX = Path(__file__).parent / "fixtures"

ORGS = [
    ("05557110", "財團法人瑪利亞社會福利基金會"),
    ("01234567", "財團法人勵馨社會福利事業基金會"),
    ("11111111", "社團法人同名協會"),
    ("22222222", "社團法人同名協會"),
]


def table(name: str):
    data = (FX / name).read_bytes()
    return grants.csv_table(data) if name.endswith(".csv") else grants.ods_table(data)


class PickFilesTests(unittest.TestCase):
    def setUp(self):
        self.dist = json.loads((FX / "grants_dataset_distributions.json").read_text(encoding="utf-8"))

    def test_latest_quarter_per_year_within_window(self):
        files = grants.pick_files(self.dist, since_roc=111)
        self.assertEqual([(f.year, f.quarter, f.fmt) for f in files],
                         [(115, 1, "CSV"), (114, 4, "CSV"), (113, 4, "CSV"), (112, 3, "ODS"), (111, 4, "ODS")])
        # 只拿彙總表（逐筆受補助對象），不拿「補(捐)助情形季報表」或「補助地方政府情形表」
        self.assertTrue(all(grants.TITLE_RE.search(d["resourceDescription"])
                            for d in self.dist if d["resourceDownloadUrl"] in {f.url for f in files}))


class ParseTests(unittest.TestCase):
    def test_csv_rows_skip_totals_and_notes(self):
        rows = list(grants.rows_from_table(table("grants_sample.csv")))
        self.assertEqual(len(rows), 8)
        first = rows[0]
        self.assertEqual(first["agency"], "社會及家庭署")
        self.assertEqual(first["county"], "臺中市")
        self.assertEqual(first["amount"], 1200000)
        self.assertEqual(first["approved_on"], date(2025, 3, 10))
        # 一格裡有兩個核准日：記最早的，全部留在 approved_dates
        self.assertEqual(rows[1]["approved_on"], date(2025, 3, 10))
        self.assertEqual(rows[1]["approved_dates"], ["2025-03-10", "2025-09-25"])

    def test_ods_same_result_as_csv(self):
        a = list(grants.rows_from_table(table("grants_sample.csv")))
        b = list(grants.rows_from_table(table("grants_sample.ods")))
        self.assertEqual(a, b)


class MatcherTests(unittest.TestCase):
    def setUp(self):
        self.m = grants.OrgMatcher(ORGS)

    def test_exact_and_whitespace(self):
        self.assertEqual(self.m.match("財團法人瑪利亞社會福利基金會"), ("05557110", ""))
        self.assertEqual(self.m.match("財團法人  瑪利亞社會福利基金會"), ("05557110", ""))
        self.assertEqual(self.m.match("財團法人瑪利亞社會福利基金會".replace("台", "臺")), ("05557110", ""))

    def test_branch_office_and_attached_unit_go_to_parent(self):
        self.assertEqual(self.m.match("財團法人勵馨社會福利事業基金會(台中分事務所)"), ("01234567", ""))
        self.assertEqual(self.m.match("財團法人勵馨社會福利事業基金會附設台北市私立少女中途之家"),
                         ("01234567", "台北市私立少女中途之家"))

    def test_attached_unit_keeps_original_spelling(self):
        self.assertEqual(self.m.match("財團法人瑪利亞社會福利基金會附設臺中市私立瑪利亞（日照）中心"),
                         ("05557110", "臺中市私立瑪利亞（日照）中心"))

    def test_ambiguous_individual_and_unknown_are_dropped(self):
        self.assertIsNone(self.m.match("社團法人同名協會"))
        self.assertIsNone(self.m.match("個人"))
        self.assertIsNone(self.m.match("七賢脊椎外科醫院"))

    def test_strict_matcher_needs_legal_prefix(self):
        # 補助、裁罰照舊：名稱要完全相同
        self.assertIsNone(self.m.match("瑪利亞社會福利基金會"))

    def test_quotes_and_variant_shi_are_ignored(self):
        self.assertEqual(self.m.match("「財團法人瑪利亞社會福利基金會」"), ("05557110", ""))


class ParentOrgMatcherTests(unittest.TestCase):
    """LK-63：院區、學校、教區附設機構歸上層組織；相容字元與全形英數字。"""

    def setUp(self):
        self.m = grants.OrgMatcher([
            ("04122949", "長庚醫療財團法人"),
            ("46802307", "光宇學校財團法人"),
            ("47588332", "大千醫療社團法人"),
            ("52911599", "財團法人天主教會台中教區"),
            ("67771809", "財團法人北部台灣基督長老教會東部中會"),
            ("38635340", "社團法人美力台灣3D協會"),
            ("38491300", "財團法人台北市陳高關懷社會福利基金會"),
            ("11111111", "同名醫療財團法人"),
            ("22222222", "同名醫療財團法人"),
            ("33333333", "國泰醫療財團法人國泰綜合醫院"),
            ("44444444", "國泰醫療財團法人"),
        ])

    def test_hospital_and_school_go_to_parent_legal_person(self):
        self.assertEqual(self.m.match("長庚醫療財團法人林口長庚紀念醫院"), ("04122949", "林口長庚紀念醫院"))
        self.assertEqual(self.m.match("光宇學校財團法人元培醫事科技大學"), ("46802307", "元培醫事科技大學"))
        self.assertEqual(self.m.match("大千醫療社團法人南勢醫院"), ("47588332", "南勢醫院"))

    def test_full_name_on_site_wins_over_parent(self):
        self.assertEqual(self.m.match("國泰醫療財團法人國泰綜合醫院"), ("33333333", ""))
        self.assertEqual(self.m.match("國泰醫療財團法人汐止國泰綜合醫院"), ("44444444", "汐止國泰綜合醫院"))

    def test_parent_must_be_unique_and_named(self):
        self.assertIsNone(self.m.match("同名醫療財團法人某某醫院"))
        self.assertIsNone(self.m.match("醫療財團法人辜公亮基金會和信治癌中心醫院"))  # 開頭就是法人類別，沒有Ｘ
        self.assertIsNone(self.m.match("財團法人長庚醫療財團法人林口長庚紀念醫院"))

    def test_diocese_and_presbytery_attached_units(self):
        self.assertEqual(self.m.match("財團法人天主教會臺中教區附設臺灣省私立慈愛教養院"),
                         ("52911599", "臺灣省私立慈愛教養院"))
        self.assertEqual(self.m.match("財團法人北部臺灣基督長老教會東部中會附設台東縣長青老人養護中心"),
                         ("67771809", "台東縣長青老人養護中心"))

    def test_compatibility_and_fullwidth_characters(self):
        self.assertEqual(self.m.match("社團法人美力台灣３Ｄ協會"), ("38635340", ""))
        self.assertEqual(self.m.match("財團法⼈台北市陳高關懷社會福利基金會"), ("38491300", ""))


class LoosePrefixMatcherTests(unittest.TestCase):
    """LK-58：企業捐贈的受贈名稱常省略「財團法人」。"""

    def setUp(self):
        self.m = grants.OrgMatcher(ORGS + [("00000099", "財團法人台北市現代保險教育事務基金會")], loose_prefix=True)

    def test_missing_prefix_matches_unique_org(self):
        self.assertEqual(self.m.match("瑪利亞社會福利基金會"), ("05557110", ""))
        self.assertEqual(self.m.match("勵馨社會福利事業基金會(台中分事務所)"), ("01234567", ""))
        self.assertEqual(self.m.match("勵馨社會福利事業基金會附設臺北市私立少女中途之家"),
                         ("01234567", "臺北市私立少女中途之家"))
        self.assertEqual(self.m.match("財團法人台北巿現代保險教育事務基金會"), ("00000099", ""))

    def test_prefix_written_must_match_exactly_and_ambiguous_is_dropped(self):
        self.assertIsNone(self.m.match("社團法人瑪利亞社會福利基金會"))
        self.assertIsNone(self.m.match("同名協會"))


class ItemTests(unittest.TestCase):
    def test_items_only_for_matched_orgs_with_stable_ids(self):
        f = grants.GrantFile(114, 4, "CSV", "https://example.test/g.csv")
        items = list(grants.to_items(f, grants.rows_from_table(table("grants_sample.csv")), grants.OrgMatcher(ORGS)))
        self.assertEqual([i.ubn for i in items], ["05557110", "05557110", "01234567", "01234567", "05557110"])
        self.assertEqual(len({i.external_id for i in items}), 5)
        self.assertEqual(items[3].data["facility"], "台北市私立少女中途之家")
        self.assertEqual(items[0].data["year"], 114)
        self.assertEqual(items[0].kind, "grant")
        # 下一季累計金額變了，同一案件編號不變
        later = dict(next(grants.rows_from_table(table("grants_sample.csv"))), amount=9_999_999)
        self.assertEqual(grants.grant_id(114, later), items[0].external_id)

    def test_same_case_twice_in_one_file_gets_sequence(self):
        f = grants.GrantFile(114, 4, "CSV", "x")
        row = next(grants.rows_from_table(table("grants_sample.csv")))
        items = list(grants.to_items(f, [row, dict(row)], grants.OrgMatcher(ORGS)))
        self.assertEqual(items[1].external_id, items[0].external_id + "-2")


class OtherAgencyFormatTests(unittest.TestCase):
    """LK-24：勞動部的表（全形括號、文字日期、Big5、沒有項次欄）。"""

    def test_esf_big5_fullwidth_and_text_dates(self):
        rows = list(grants.rows_from_table(table("grants_esf_big5.csv")))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["agency"], "勞動部")
        self.assertEqual(rows[0]["recipient"], "財團法人瑪利亞社會福利基金會")
        self.assertEqual(rows[0]["approved_on"], date(2025, 1, 15))
        self.assertEqual(rows[0]["amount"], 3650000)

    def test_table_without_seq_or_agency_columns(self):
        rows = list(grants.rows_from_table(table("grants_no_seq.csv")))
        self.assertEqual([r["recipient"] for r in rows], ["就業安定基金", "財團法人瑪利亞社會福利基金會"])
        self.assertEqual(rows[1]["agency"], "")
        f = grants.GrantFile(114, 4, "CSV", "x", 143623)
        items = list(grants.to_items(f, rows, grants.OrgMatcher(ORGS), agency="勞動部勞動力發展署"))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].data["agency"], "勞動部勞動力發展署")
        self.assertEqual(items[0].source_url, "https://data.gov.tw/dataset/143623")

    def test_esf_titles_have_no_title_filter_and_short_year(self):
        dist = [
            {"resourceDescription": f"114第{q}季就業安定基金對民間團體及個人之補(捐)助情形季報表",
             "resourceFormat": "CSV", "resourceDownloadUrl": f"https://example.test/esf114q{q}.csv"} for q in (1, 2, 3, 4)
        ] + [
            {"resourceDescription": "115第3季就業安定基金對民間團體及個人之補(捐)助情形季報表",
             "resourceFormat": "CSV", "resourceDownloadUrl": "https://example.test/esf115q3.csv"},
            {"resourceDescription": "115第3季就業安定基金對民間團體及個人之補(捐)助情形季報表",
             "resourceFormat": "JSON", "resourceDownloadUrl": "https://example.test/esf115q3.json"},
        ]
        files = grants.pick_files(dist, since_roc=111, spec=grants.ESF)
        self.assertEqual([(f.year, f.quarter, f.url) for f in files],
                         [(115, 3, "https://example.test/esf115q3.csv"), (114, 4, "https://example.test/esf114q4.csv")])
        self.assertTrue(all(f.dataset == grants.ESF.id for f in files))


class FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        body = self.pages[url]
        req = httpx.Request("GET", url)
        if isinstance(body, bytes):
            return httpx.Response(200, content=body, request=req)
        return httpx.Response(200, json=body, request=req)


class FetchTests(unittest.TestCase):
    def test_fetch_downloads_each_year_once(self):
        dist = [
            {"resourceDescription": "衛生福利部主管114年度截至第4季止「公務預算對民間團體及個人補(捐)助經費彙總表」.csv",
             "resourceFormat": "CSV", "resourceDownloadUrl": "https://example.test/114q4.csv"},
            {"resourceDescription": "衛生福利部主管114年度截至第2季止「公務預算對民間團體及個人補(捐)助經費彙總表」.csv",
             "resourceFormat": "CSV", "resourceDownloadUrl": "https://example.test/114q2.csv"},
            {"resourceDescription": "衛生福利部主管111年度截至第4季止「公務預算對民間團體及個人補(捐)助經費彙總表」",
             "resourceFormat": "ODS", "resourceDownloadUrl": "https://example.test/111q4.ods"},
            {"resourceDescription": "衛生福利部主管109年度截至第4季止「公務預算對民間團體及個人補(捐)助經費彙總表」",
             "resourceFormat": "ODS", "resourceDownloadUrl": "https://example.test/109q4.ods"},
        ]
        client = FakeClient({
            grants.DATASET_API.format(id=grants.DATASET_ID): {"result": {"distribution": dist}},
            "https://example.test/114q4.csv": (FX / "grants_sample.csv").read_bytes(),
            "https://example.test/111q4.ods": (FX / "grants_sample.ods").read_bytes(),
        })
        items = list(grants.fetch(client, since_roc=111, orgs=ORGS))
        self.assertEqual(sorted({i.data["year"] for i in items}), [111, 114])
        self.assertEqual(len(items), 10)
        self.assertNotIn("https://example.test/114q2.csv", client.urls)
        self.assertNotIn("https://example.test/109q4.ods", client.urls)

        limited = list(grants.fetch(FakeClient(client.pages), limit=3, since_roc=111, orgs=ORGS))
        self.assertEqual(len(limited), 3)


LK30_ORGS = [
    ("10000001", "社團法人台中市親子閱讀協會"),
    ("10000002", "社團法人中華民國全國中小企業總會"),
    ("05557110", "財團法人瑪利亞社會福利基金會"),
    ("10000003", "雲林縣紫色姊妹協會"),
    ("10000004", "社團法人臺南市整體造型交流協會"),
    ("10000005", "財團法人原住民族文化事業基金會"),
]


class MoreAgenciesParseTests(unittest.TestCase):
    """LK-30：每個新資料集用一季真實樣本（節錄）。"""

    def items(self, name, spec, year, quarter=3):
        f = grants.GrantFile(year, quarter, "CSV" if name.endswith(".csv") else "ODS", "u", spec.id)
        return list(grants.to_items(f, grants.rows_from_table(table(name)), grants.OrgMatcher(LK30_ORGS),
                                    spec.agency, spec.prefix_re))

    def test_k12ea(self):
        rows = list(grants.rows_from_table(table("grants_k12ea_115q3.csv")))
        self.assertEqual(len(rows), 5)  # 空白列跳過；遮名的個人照讀，對組織時對不到
        self.assertEqual(rows[0]["agency"], "教育部國民及學前教育署")
        self.assertEqual(rows[0]["approved_on"], date(2026, 1, 1))
        self.assertEqual(rows[0]["amount"], 66442)
        items = self.items("grants_k12ea_115q3.csv", grants.K12EA, 115)
        self.assertEqual([(i.ubn, i.data["amount"]) for i in items], [("10000001", 60000), ("10000001", 130000)])
        self.assertTrue(all(i.source_url == "https://data.gov.tw/dataset/48670" for i in items))

    def test_wda_skips_individuals_and_strips_branch_prefix(self):
        rows = list(grants.rows_from_table(table("grants_wda_115q3.csv")))
        self.assertEqual(len(rows), 4)  # 「對個人之補(捐)助」兩列不收
        self.assertFalse(any("○" in r["recipient"] or "學員" in r["recipient"] for r in rows))
        items = self.items("grants_wda_115q3.csv", grants.WDA, 115)
        by_ubn = {i.ubn: i.data for i in items}
        self.assertEqual(set(by_ubn), {"10000002", "05557110"})
        self.assertEqual(by_ubn["10000002"]["recipient"], "社團法人中華民國全國中小企業總會")
        self.assertEqual(by_ubn["10000002"]["agency"], "北基宜花金馬分署")
        self.assertEqual(by_ubn["10000002"]["approved_on"], date(2026, 5, 27))
        self.assertEqual(by_ubn["05557110"]["agency"], "勞動部勞動力發展署")

    def test_nidf_big5_dot_dates_and_relay_suffix(self):
        rows = list(grants.rows_from_table(table("grants_nidf_115q2_big5.csv")))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["approved_on"], date(2025, 9, 16))
        self.assertEqual(rows[0]["amount"], 1230523)
        items = self.items("grants_nidf_115q2_big5.csv", grants.NIDF, 115, 2)
        # 「（雲林縣政府層轉）」這種結尾括號拿掉再對
        self.assertEqual(sorted(i.ubn for i in items), ["10000003", "10000004"])
        self.assertTrue(all(i.data["agency"] == "新住民發展基金" for i in items))

    def test_oac_ods_skips_subtotal_rows(self):
        rows = list(grants.rows_from_table(table("grants_oac_115q3.ods")))
        self.assertEqual([r["recipient"] for r in rows],
                         ["財團法人吳三連台灣史料基金會", "財團法人原住民族文化事業基金會", "退休人員"])
        self.assertEqual(rows[1]["approved_on"], date(2026, 6, 3))
        items = self.items("grants_oac_115q3.ods", grants.OAC, 115)
        self.assertEqual([(i.ubn, i.data["amount"]) for i in items], [("10000005", 1000000)])


class MoreAgenciesPickTests(unittest.TestCase):
    def test_k12ea_only_cumulative_summary_tables(self):
        dist = [
            {"resourceDescription": f"教育部國民及學前教育署{y}年度截至第{q}季止對民間團體補(捐)助經費彙總表",
             "resourceFormat": "CSV", "resourceDownloadUrl": f"https://example.test/k{y}q{q}.csv"}
            for y in (114, 115) for q in (1, 2, 3, 4) if (y, q) != (115, 4)
        ] + [{"resourceDescription": "教育部國民及學前教育署 110年度第4季對民間團體及個人補(捐)助項目執行情形表",
              "resourceFormat": "CSV", "resourceDownloadUrl": "https://example.test/k110.csv"}]
        files = grants.pick_files(dist, since_roc=110, spec=grants.K12EA)
        self.assertEqual([(f.year, f.quarter) for f in files], [(115, 3), (114, 4)])

    def test_wda_keeps_one_file_per_budget_kind(self):
        t = "{y}年第{q}季勞動部勞動力發展署及所屬{b}對民間團體及個人補(捐)助經費季報表{x}"
        dist = [
            {"resourceDescription": t.format(y=115, q=q, b=b, x=x), "resourceFormat": "CSV",
             "resourceDownloadUrl": f"https://example.test/{q}{b}{x}.csv"}
            for q, b, x in [(2, "公務預算", ""), (3, "公務預算", ""), (2, "特別預算", ""), (3, "特別預算", ""),
                            (2, "特別預算", "(經濟部產業發展署核定)")]
        ] + [{"resourceDescription": t.format(y=115, q=3, b="公務預算", x=""), "resourceFormat": "JSON",
              "resourceDownloadUrl": "https://example.test/x.json"}]
        files = grants.pick_files(dist, since_roc=111, spec=grants.WDA)
        self.assertEqual(sorted((f.quarter, f.variant) for f in files),
                         [(2, "特別預算(經濟部產業發展署核定)"), (3, "公務預算"), (3, "特別預算")])

    def test_nidf_only_individuals_and_groups(self):
        dist = [
            {"resourceDescription": f"115年獎補助經費季報表截至第2季-基金-{who}", "resourceFormat": "CSV",
             "resourceDownloadUrl": f"https://example.test/{who}.csv"} for who in ("個人及團體", "縣市政府")
        ]
        files = grants.pick_files(dist, since_roc=111, spec=grants.NIDF)
        self.assertEqual([f.url for f in files], ["https://example.test/個人及團體.csv"])

    def test_oac_index_and_page_attachment(self):
        dist = list(grants.index_distributions(table("grants_oac_index_big5.csv")))
        self.assertEqual([d["resourceFormat"] for d in dist], ["PDF", "PAGE", "PAGE"])
        files = grants.pick_files(dist, since_roc=111, spec=grants.OAC)
        self.assertEqual([(f.year, f.quarter, f.fmt) for f in files], [(115, 3, "PAGE")])  # PDF 讀不到，112 年沒有
        page = (FX / "grants_oac_page.html").read_text(encoding="utf-8")
        url, fmt = grants.page_attachment(page, files[0].url)
        self.assertEqual(fmt, "ODS")
        self.assertTrue(url.startswith("https://www.oac.gov.tw/filedownload?file=govinfo/202610141657501.ods&"))
        self.assertIsNone(grants.page_attachment("<a href='/x.pdf'>pdf</a>", files[0].url))

    def test_oac_fetch_follows_index_then_page(self):
        index_url = "https://www.oac.gov.tw/index.csv"
        page = (FX / "grants_oac_page.html").read_text(encoding="utf-8")
        page_url = ("https://www.oac.gov.tw/ch/home.jsp?id=1242&parentpath=0,684&mcustomize=multimessages_view.jsp"
                    "&dataserno=202610140004")
        ods_url = "https://www.oac.gov.tw/filedownload?file=govinfo/202610141657501.ods&filedisplay=%E6%B5%B7.ods&flag=doc"
        client = FakeClient({
            grants.DATASET_API.format(id=grants.OAC.id): {"result": {"distribution": [
                {"resourceDescription": "本會主管預算對民間團體及個人補(捐)助經費彙總表", "resourceFormat": "CSV",
                 "resourceDownloadUrl": index_url}]}},
            index_url: (FX / "grants_oac_index_big5.csv").read_bytes(),
            page_url: page.encode("utf-8"),
            ods_url: (FX / "grants_oac_115q3.ods").read_bytes(),
        })
        items = list(grants.fetcher(grants.OAC)(client, since_roc=111, orgs=LK30_ORGS))
        self.assertEqual([(i.ubn, i.data["year"], i.data["quarter"]) for i in items], [("10000005", 115, 3)])
        self.assertEqual(items[0].source_url, "https://data.gov.tw/dataset/139265")


LK108_ORGS = [
    ("88394232", "財團法人富邦人壽美術館基金會"),
    ("42320785", "財團法人拉縴人文化藝術基金會"),
    ("95092633", "社團法人台灣MODO關懷動物協會"),  # 站上名稱跟水利署表上寫法不同：靠統編對
    ("06525720", "台南市國際標準舞發展協會"),
    ("25821601", "佑青醫療財團法人佑青醫院"),
]


def whole_client(spec, fmt, fixture):
    url = f"https://example.test/{spec.id}.{fmt.lower()}"
    return FakeClient({
        grants.DATASET_API.format(id=spec.id): {"result": {"distribution": [
            {"resourceDescription": "整份", "resourceFormat": fmt, "resourceDownloadUrl": url}]}},
        url: (FX / fixture).read_bytes(),
    })


class LK108Tests(unittest.TestCase):
    """LK-108：文化部、客委會、水利署（整份一張表）、醫療發展基金。每個 fixture 都有一列個人、一列對不到名稱的。"""

    def fetch(self, spec, fmt, fixture):
        return list(grants.fetcher(spec)(whole_client(spec, fmt, fixture), since_roc=111, orgs=LK108_ORGS))

    def test_moc_xml_skips_individuals_unmatched_and_old_years(self):
        items = self.fetch(grants.MOC, "XML", "grants_moc_sample.xml")
        self.assertEqual([(i.ubn, i.data["year"], i.data["amount"]) for i in items], [("88394232", 115, 1980000)])
        d = items[0].data
        self.assertEqual(d["agency"], "文化部-藝術發展司")
        self.assertEqual(d["approved_on"], date(2026, 2, 24))
        self.assertEqual(items[0].source_url, "https://data.gov.tw/dataset/24171")
        rows = list(grants.rows_from_table(grants.xml_table((FX / "grants_moc_sample.xml").read_bytes()), grants.MOC.columns))
        self.assertNotIn("王○明", [r["recipient"] for r in rows])  # 申請者類型「個人」在讀表時就丟掉

    def test_hakka_western_dates_and_trailing_spaces(self):
        items = self.fetch(grants.HAKKA, "CSV", "grants_hakka_sample.csv")
        self.assertEqual([(i.ubn, i.data["year"], i.data["amount"], i.data["approved_on"]) for i in items],
                         [("42320785", 115, 200000, date(2026, 7, 6))])
        self.assertEqual(items[0].data["agency"], "客家委員會")
        self.assertEqual(items[0].data["county"], "新北市")

    def test_wra_matches_by_ubn_first(self):
        items = self.fetch(grants.WRA, "CSV", "grants_wra_sample.csv")
        self.assertEqual([(i.ubn, i.data["recipient"]) for i in items],
                         [("95092633", "台灣MO DO關懷動物協會"), ("06525720", "台南市國際標準舞發展協會")])
        self.assertTrue(all(i.data["year"] == 114 and "ubn" not in i.data for i in items))
        # 名稱對不到、只有統編對得到：證明是用統編比的
        self.assertIsNone(grants.OrgMatcher(LK108_ORGS).match("台灣MO DO關懷動物協會"))

    def test_mdf_cumulative_table_with_individual_row(self):
        f = grants.GrantFile(111, 3, "CSV", "x", grants.MDF.id)
        rows = grants.rows_from_table(grants.csv_table((FX / "grants_mdf_111q3.csv").read_bytes()))
        items = list(grants.to_items(f, rows, grants.OrgMatcher(LK108_ORGS), grants.MDF.agency))
        self.assertEqual([(i.ubn, i.data["amount"]) for i in items], [("25821601", 441940)])

    def test_mdf_title_filter_skips_government_quarterly_report(self):
        dist = [
            {"resourceDescription": "醫療發展基金111年度第3季補捐助政府機關或團體季報", "resourceFormat": "ODS",
             "resourceDownloadUrl": "https://example.test/gov.ods"},
            {"resourceDescription": "醫療發展基金111年度第3季對民間團體及個人補(捐)助經費彙總表", "resourceFormat": "CSV",
             "resourceDownloadUrl": "https://example.test/ngo.csv"},
        ]
        files = grants.pick_files(dist, since_roc=111, spec=grants.MDF)
        self.assertEqual([(f.year, f.quarter, f.url) for f in files], [(111, 3, "https://example.test/ngo.csv")])

    def test_html_instead_of_table_is_skipped(self):
        client = whole_client(grants.HAKKA, "CSV", "grants_hakka_sample.csv")
        client.pages["https://example.test/162625.csv"] = b"<!DOCTYPE html><html><body>robot check</body></html>"
        skipped = []
        self.assertEqual(list(grants.dataset_tables(client, grants.HAKKA, 111, skipped)), [])
        self.assertEqual(skipped, ["資料集 162625 下載到的是網頁不是表格"])

    def test_quarter_and_date_spellings(self):
        any_title = grants.DatasetSpec(0, "不限標題")
        self.assertEqual(grants._date("2026/06/15"), date(2026, 6, 15))
        self.assertEqual(grants._date("20250402"), date(2025, 4, 2))
        self.assertEqual(grants._date("1140528"), date(2025, 5, 28))
        dist = [{"resourceDescription": "臺灣菸酒股份有限公司115年度截至第三季止補(捐)助執行情形", "resourceFormat": "CSV",
                 "resourceDownloadUrl": "a"},
                {"resourceDescription": "(115Q2)臺灣銀行對民間團體補(捐)助執行情形", "resourceFormat": "CSV",
                 "resourceDownloadUrl": "b"}]
        self.assertEqual([(f.year, f.quarter) for f in grants.pick_files(dist[:1], spec=any_title)], [(115, 3)])
        self.assertEqual([(f.year, f.quarter) for f in grants.pick_files(dist[1:], spec=any_title)], [(115, 2)])


LK117_ORGS = [
    ("20000001", "社團法人台北市社區大學民間促進會"),
    ("20000002", "財團法人開拓環境保護基金會"),
    ("20000003", "台北市兵役協會"),
    ("20000004", "臺南市文資協會"),
    ("20000005", "桃園市旅館商業同業公會"),
    ("20000006", "財團法人天主教白永恩神父社會福利基金會"),
    ("20000007", "財團法人瑪利亞社會福利基金會"),
    ("20000008", "財團法人勵馨社會福利事業基金會"),
]


def yearly_client(spec, files):
    pages = {grants.DATASET_API.format(id=spec.id): {"result": {"distribution": [
        {"resourceDescription": title, "resourceFormat": "CSV", "resourceDownloadUrl": f"https://example.test/{n}"}
        for n, (title, _) in enumerate(files)]}}}
    for n, (_, fixture) in enumerate(files):
        pages[f"https://example.test/{n}"] = (FX / fixture).read_bytes()
    return FakeClient(pages)


class LK117Tests(unittest.TestCase):
    """LK-117：地方政府（臺北市、臺南市、桃園市）的補助表與衛福部公彩核定表；個人、對不到的不收。"""

    def fetch(self, spec, files, since_roc=111):
        return list(grants.fetcher(spec)(yearly_client(spec, files), since_roc=since_roc, orgs=LK117_ORGS))

    def test_taipei_env_fund_big5_and_person_dropped(self):
        items = self.fetch(grants.TPE_ENV, [("115年臺北市政府環教基金補助情形", "local_tpe_env_115_big5.csv")])
        self.assertEqual([(i.ubn, i.data["amount"], i.data["approved_on"]) for i in items],
                         [("20000001", 240000, date(2026, 4, 13)), ("20000002", 209000, date(2026, 4, 13))])
        self.assertEqual(items[0].data["agency"], "臺北市政府環境保護局")

    def test_taipei_military_whole_table_year_column(self):
        spec = grants.TPE_MIL
        client = FakeClient({
            grants.DATASET_API.format(id=spec.id): {"result": {"distribution": [
                {"resourceDescription": "", "resourceFormat": "CSV", "resourceDownloadUrl": "https://example.test/mil"}]}},
            "https://example.test/mil": (FX / "local_tpe_mil_big5.csv").read_bytes(),
        })
        items = list(grants.fetcher(spec)(client, since_roc=110, orgs=LK117_ORGS))
        self.assertEqual([(i.ubn, i.data["year"], i.data["amount"]) for i in items], [("20000003", 110, 30000)])
        self.assertEqual(list(grants.fetcher(spec)(FakeClient(client.pages), since_roc=111, orgs=LK117_ORGS)), [])

    def test_tainan_tourism_thousands_and_agency_full_name(self):
        items = self.fetch(grants.TNN_TOUR, [("114年臺南市政府觀光旅遊局對民間團體補(捐)助經費明細表", "local_tnn_tour_114.csv")])
        self.assertEqual([(i.ubn, i.data["amount"], i.data["agency"]) for i in items],
                         [("20000004", 30000, "臺南市政府觀光旅遊局")])

    def test_tainan_env_and_taoyuan_tourism(self):
        self.assertEqual(self.fetch(grants.TNN_ENV, [("112年臺南市政府環境保護局對民間團體補(捐)助經費明細表",
                                                     "local_tnn_env_112.csv")]), [])  # 社區發展協會不在名冊
        items = self.fetch(grants.TAO_TOUR, [("桃園市政府觀光旅遊局114年對民間團體補(捐)助經費明細表", "local_tao_tour_114.csv")])
        self.assertEqual([(i.ubn, i.data["year"], i.data["amount"], i.data["agency"]) for i in items],
                         [("20000005", 114, 200000, "桃園市政府觀光旅遊局")])

    def test_lottery_pdf_rows(self):
        rows = grants.lottery_rows((FX / "lottery_mohw_115_p2-3.pdf").read_bytes(), 115)
        got = {r["plan"]: (r["recipient"], r["amount"]) for r in rows}
        # 第 2、3 頁序號 14～40：核定 0 元的 14、18、19、27 不收，剩 23 筆；抽 6 筆對原表「合計」
        self.assertEqual(len(rows), 23)
        # 跨年度計畫（115、116 年各一列）只取 115 年那列：250,000，不是兩列的數字黏在一起
        self.assertEqual(got["1151B1056A"], ("社團法人台灣社會工作督導服務協會", 250000))
        self.assertEqual(got["1151B1265B"], ("財團法人天主教白永恩神父社會福利基金會", 412000))
        self.assertEqual(got["1151B1083B"], ("財團法人靖娟兒童安全文教基金會", 306000))
        self.assertEqual(got["1151B1529B"], ("國立臺中科技大學", 165000))
        self.assertEqual(got["1151B1813B"], ("財團法人基督徒救世會社會福利事業基金會", 204000))
        self.assertEqual(got["1151B1432A"], ("中華民國醫務社會工作協會", 1000000))
        self.assertTrue(rows[11]["purpose"].startswith("「守護社工：打造安全和支持職場」"), rows[11])

    def test_fetch_lottery_matches_orgs(self):
        url = grants.LOTTERY_FILES[-1][1]
        client = FakeClient({url: (FX / "lottery_mohw_115_p2-3.pdf").read_bytes()})
        items = list(grants.fetch_lottery(client, since_roc=111, orgs=LK117_ORGS))
        self.assertEqual(sorted((i.ubn, i.external_id, i.data["amount"]) for i in items), [
            ("20000006", "115-lottery-1151B1265B", 412000),
            ("20000007", "115-lottery-1151B1034B", 201000),
            ("20000008", "115-lottery-1151B1080B", 300000),
        ])
        self.assertEqual(items[0].data["agency"], "衛生福利部（公益彩券回饋金）")
        self.assertEqual(list(grants.fetch_lottery(FakeClient({}), since_roc=116, orgs=LK117_ORGS)), [])


if __name__ == "__main__":
    unittest.main()
