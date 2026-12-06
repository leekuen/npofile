"""政治人物名冊與「新聞是不是以公職身分寫他」（LK-227）。"""

import unittest

from npofile_crawler import politicians as pc

P = pc.Person


def council(name, area, pk=1):
    return pk, P(name, pc.COUNCILOR, area, "某黨", "115", pc.CEC_PAGE)


def legislator(name, area, pk=9):
    return pk, P(name, pc.LEGISLATOR, area, "某黨", "11", pc.LY_PAGE)


class ParseTest(unittest.TestCase):
    def test_legislators_skip_left(self):
        data = {"dataList": [
            {"name": "王小明", "areaName": "臺南市第6選舉區", "party": "甲黨", "leaveFlag": "否"},
            {"name": "陳大華", "areaName": "全國不分區", "party": "乙黨", "leaveFlag": "是"},
            {"name": "高金素梅 Ciwas Ali", "areaName": "山地原住民", "party": "無黨籍", "leaveFlag": ""},
        ]}
        people = pc.parse_legislators(data, 11)
        self.assertEqual([p.name for p in people], ["王小明", "高金素梅"])
        self.assertEqual(people[0].county, "臺南市")
        self.assertEqual(people[1].county, "")
        self.assertEqual(people[0].term, "11")

    def test_winners_only_victor(self):
        data = {"63_000_00_000_0000": [
            {"cand_name": "甲", "is_victor": " ", "area_name": "臺北市", "party_name": "A"},
            {"cand_name": "林乙乙", "is_victor": "*", "area_name": "臺北市", "party_name": "B"},
        ]}
        people = pc.parse_winners("C1", data, 115)
        self.assertEqual([(p.name, p.role, p.area, p.term) for p in people], [("林乙乙", pc.MAYOR, "臺北市", "115")])

    def test_themes_and_latest_session(self):
        data = [{"theme_items": [
            {"session": 111, "theme_id": "a", "legislator_type_id": "00", "has_data": True},
            {"session": 115, "theme_id": "b", "legislator_type_id": "00", "has_data": True},
            {"session": 119, "theme_id": "c", "legislator_type_id": "00", "has_data": False},
        ]}]
        themes = pc.parse_themes("C1", data)
        self.assertEqual(pc.latest_session(themes), 115)


class RoleTest(unittest.TestCase):
    def test_role_word_before_or_after(self):
        self.assertEqual(pc.roles_mentioned("議員王小明捐款給育幼院", "王小明"), {pc.COUNCILOR})
        self.assertEqual(pc.roles_mentioned("王小明議員今天捐出", "王小明"), {pc.COUNCILOR})
        self.assertEqual(pc.roles_mentioned("民進黨立委王小明捐款", "王小明"), {pc.LEGISLATOR})
        self.assertEqual(pc.roles_mentioned("市長參選人「王小明」捐款", "王小明"), {"any"})

    def test_no_role_word(self):
        self.assertEqual(pc.roles_mentioned("王小明捐款給育幼院", "王小明"), set())
        self.assertIsNone(pc.pick("善心人士王小明捐款", "王小明", [council("王小明", "臺北市")]))

    def test_pick_single(self):
        self.assertEqual(pc.pick("臺北市議員王小明捐款", "王小明", [council("王小明", "臺北市", 5)]), 5)

    def test_role_must_match(self):
        # 新聞寫「立委」，名冊上同名的只有議員：不收
        self.assertIsNone(pc.pick("立委王小明捐款", "王小明", [council("王小明", "臺北市")]))

    def test_same_name_disambiguated_by_county(self):
        cands = [council("王小明", "臺北市", 1), council("王小明", "高雄市", 2)]
        self.assertEqual(pc.pick("高雄市議員王小明捐款給育幼院", "王小明", cands), 2)
        self.assertEqual(pc.pick("台北市議員王小明捐款", "王小明", cands), 1)  # 台／臺 視為同字

    def test_same_name_not_distinguishable(self):
        cands = [council("王小明", "臺北市", 1), council("王小明", "高雄市", 2)]
        self.assertIsNone(pc.pick("議員王小明捐款給育幼院", "王小明", cands))

    def test_any_role_word_across_roles(self):
        cands = [council("王小明", "臺北市", 1), legislator("王小明", "高雄市第1選舉區", 2)]
        self.assertIsNone(pc.pick("參選人王小明捐款", "王小明", cands))
        self.assertEqual(pc.pick("立委王小明捐款", "王小明", cands), 2)


if __name__ == "__main__":
    unittest.main()
