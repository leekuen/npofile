"""縣市正規化：台→臺、改制前的縣與縣轄市併入現行縣市（LK-137）。"""

import unittest

from npofile_crawler import city, fia, fia_business, mohw
from npofile_crawler.judicial import CourtMatcher


class NormalizeCityTest(unittest.TestCase):
    def test_current_names_unchanged(self):
        for name in city.COUNTIES:
            self.assertEqual(city.normalize_city(name), name)

    def test_tai_to_formal(self):
        self.assertEqual(city.normalize_city("台北市"), "臺北市")
        self.assertEqual(city.normalize_city("台東縣"), "臺東縣")

    def test_old_counties_merged(self):
        cases = {"臺北縣": "新北市", "台北縣": "新北市", "桃園縣": "桃園市", "臺中縣": "臺中市",
                 "台南縣": "臺南市", "高雄縣": "高雄市"}
        for old, new in cases.items():
            self.assertEqual(city.normalize_city(old), new, old)

    def test_taoyuan_former_county_towns(self):
        for old in ("中壢市", "八德市", "平鎮市", "楊梅市", "蘆竹市", "大溪鎮", "龜山鄉", "龍潭鄉"):
            self.assertEqual(city.normalize_city(old), "桃園市", old)

    def test_county_seats_to_county(self):
        cases = {"板橋市": "新北市", "鳳山市": "高雄市", "豐原市": "臺中市", "新營市": "臺南市",
                 "竹北市": "新竹縣", "頭份市": "苗栗縣", "員林市": "彰化縣", "斗六市": "雲林縣",
                 "太保市": "嘉義縣", "台東市": "臺東縣", "馬公市": "澎湖縣"}
        for town, county in cases.items():
            self.assertEqual(city.normalize_city(town), county, town)

    def test_unknown_and_blank_kept(self):
        self.assertEqual(city.normalize_city(""), "")
        self.assertEqual(city.normalize_city(None), "")
        self.assertEqual(city.normalize_city(" 某某市 "), "某某市")

    def test_city_of_address(self):
        self.assertEqual(city.city_of_address("台北市中正區重慶南路"), "臺北市")
        self.assertEqual(city.city_of_address("桃園縣中壢市中正路"), "桃園市")
        self.assertEqual(city.city_of_address("中壢市中正路 100 號"), "桃園市")
        self.assertEqual(city.city_of_address(" 臺北縣 板橋市文化路"), "新北市")
        self.assertEqual(city.city_of_address("中正區重慶南路"), "")
        self.assertEqual(city.city_of_address(""), "")


class SourcesUseNormalizedCityTest(unittest.TestCase):
    def test_fia_csv(self):
        text = "統一編號,名稱,縣市,異動日期,原因\n12345678,財團法人測試基金會,桃園縣,1000101,\n"
        (item,) = fia.parse_csv(text)
        self.assertEqual(item.data["city"], "桃園市")

    def test_fia_business_address(self):
        self.assertEqual(fia_business.city_of("中壢市中正路１號"), "桃園市")
        self.assertEqual(fia_business.city_of("台中縣豐原市中正路"), "臺中市")

    def test_mohw_address(self):
        self.assertEqual(mohw.normalize_city("桃園縣八德市介壽路"), "桃園市")
        self.assertEqual(mohw.normalize_city("楊梅市環東路"), "桃園市")

    def test_court_matcher_uses_normalized_city(self):
        m = CourtMatcher([("11111111", "財團法人同名基金會", "中壢市"), ("22222222", "財團法人同名基金會", "臺北市")])
        self.assertEqual(m.match("財團法人同名基金會", "臺灣桃園地方法院"), "11111111")


if __name__ == "__main__":
    unittest.main()
