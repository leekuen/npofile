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


# ── LK-231：鄉鎮市長、區長、前任、參選人 ─────────────────────────────


class FakeClient:
    def __init__(self, pages):
        self.pages, self.urls = pages, []

    def get(self, url):
        import json

        self.urls.append(url)
        if url not in self.pages:
            raise AssertionError(f"沒準備的網址 {url}")

        class R:
            content = json.dumps(self.pages[url], ensure_ascii=False).encode("utf-8")

            def raise_for_status(self):
                pass

        return R()


def _theme(session, tid, level, ltype="00"):
    return {"session": session, "theme_id": tid, "legislator_type_id": ltype, "has_data": True, "data_level": level}


def _row(name, area, won, party="甲黨"):
    return {"cand_name": name, "area_name": area, "party_name": party, "is_victor": "*" if won else " "}


B = pc.CEC_BASE
AREA_LIST = {"00_000_00_000_0000": [{"prv_code": "10", "city_code": "004", "area_name": "新竹縣"}]}
LOCAL_PAGES = {
    f"{B}/list/ELC_C1.json": [{"theme_items": []}],
    f"{B}/list/ELC_C2.json": [{"theme_items": [_theme(115, "c115", "C"), _theme(111, "c111", "C"), _theme(107, "c107", "C")]}],
    f"{B}/list/ELC_T1.json": [{"theme_items": []}],
    f"{B}/list/ELC_T2.json": [{"theme_items": []}],
    f"{B}/list/ELC_D1.json": [{"theme_items": []}],
    f"{B}/list/ELC_D2.json": [{"theme_items": [_theme(115, "d115", "D"), _theme(111, "d111", "D")]}],
    f"{B}/list/ELC_V0.json": [{"theme_items": []}],
    f"{B}/list/ELC_R1.json": [{"theme_items": []}],
    f"{B}/list/ELC_R2.json": [{"theme_items": []}],
    f"{B}/data/tickets/ELC/C2/00/c115/C/00_000_00_000_0000.json": {"x": [_row("楊縣長", "新竹縣", True),
                                                                            _row("落選甲", "新竹縣", False)]},
    f"{B}/data/tickets/ELC/C2/00/c111/C/00_000_00_000_0000.json": {"x": [_row("楊縣長", "新竹縣", True),
                                                                            _row("落選乙", "新竹縣", False)]},
    f"{B}/data/areas/ELC/D2/00/d115/C/00_000_00_000_0000.json": AREA_LIST,
    f"{B}/data/areas/ELC/D2/00/d111/C/00_000_00_000_0000.json": AREA_LIST,
    f"{B}/data/tickets/ELC/D2/00/d115/D/10_004_00_000_0000.json": {"x": [_row("鄭鎮長", "竹北市", True),
                                                                           _row("林參選", "竹北市", False)]},
    f"{B}/data/tickets/ELC/D2/00/d111/D/10_004_00_000_0000.json": {"x": [_row("鄭鎮長", "竹北市", True),
                                                                           _row("老鄉長", "湖口鄉", True)]},
}


class ExpandedRosterTest(unittest.TestCase):
    def test_local_current_candidate_and_former(self):
        people = pc.fetch_local(FakeClient(LOCAL_PAGES))
        got = {(p.name, p.role, p.area, p.term, p.standing) for p in people}
        self.assertEqual(got, {
            ("楊縣長", pc.MAYOR, "新竹縣", "115", pc.CURRENT),
            ("落選甲", pc.MAYOR, "新竹縣", "115", pc.CANDIDATE),
            ("楊縣長", pc.MAYOR, "新竹縣", "111", pc.FORMER),
            ("落選乙", pc.MAYOR, "新竹縣", "111", pc.CANDIDATE),  # LK-242：上一次沒當選的也收
            ("鄭鎮長", pc.TOWNSHIP, "新竹縣竹北市", "115", pc.CURRENT),
            ("林參選", pc.TOWNSHIP, "新竹縣竹北市", "115", pc.CANDIDATE),
            ("鄭鎮長", pc.TOWNSHIP, "新竹縣竹北市", "111", pc.FORMER),
            ("老鄉長", pc.TOWNSHIP, "新竹縣湖口鄉", "111", pc.FORMER),
        })
        # 107 年（再上一次）不抓
        self.assertFalse(any("c107" in u for u in FakeClient(LOCAL_PAGES).urls))

    def test_local_winners_still_current_only(self):
        people = pc.fetch_local_winners(FakeClient(LOCAL_PAGES))
        self.assertEqual({p.name for p in people}, {"楊縣長", "鄭鎮長"})

    def test_legislator_candidates_skip_party_list_and_winners(self):
        pages = {
            f"{B}/list/ELC_L0.json": [{"theme_items": [_theme(11, "l1", "A", "L1"), _theme(11, "l2", "N", "L2"),
                                                      _theme(11, "l4", "N", "L4"), _theme(10, "old", "A", "L1")]}],
            f"{B}/data/areas/ELC/L0/L1/l1/C/00_000_00_000_0000.json":
                {"00_000_00_000_0000": [{"prv_code": "63", "city_code": "000", "area_name": "臺北市"}]},
            f"{B}/data/tickets/ELC/L0/L1/l1/A/63_000_00_000_0000.json":
                {"x": [_row("吳當選", "臺北市第01選區", True), _row("張落選", "臺北市第01選區", False)]},
            f"{B}/data/tickets/ELC/L0/L2/l2/N/00_000_00_000_0000.json": {"x": [_row("高原民", "全國", False)]},
        }
        people = pc.fetch_legislator_candidates(FakeClient(pages), 11)
        self.assertEqual({(p.name, p.area, p.term, p.standing) for p in people},
                         {("張落選", "臺北市第01選區", "11", pc.CANDIDATE), ("高原民", "平地原住民", "11", pc.CANDIDATE)})
        self.assertEqual(people[0].county, "臺北市")

    def test_former_legislators_keep_those_who_left(self):
        data = {"dataList": [{"name": "王前委", "areaName": "臺南市第6選舉區", "party": "甲黨", "leaveFlag": "是"}]}
        self.assertEqual(pc.parse_legislators(data, 11), [])
        self.assertEqual([p.standing for p in pc.parse_legislators(data, 10, pc.FORMER)], [pc.FORMER])

    def test_place_and_county(self):
        p = P("鄭鎮長", pc.TOWNSHIP, "新竹縣竹北市", "", "115", pc.CEC_PAGE)
        self.assertEqual((p.county, p.place), ("新竹縣", "竹北市"))
        self.assertEqual(P("周區長", pc.DISTRICT, "新北市烏來區", "", "115", pc.CEC_PAGE).place, "烏來區")


def town(name, area, pk, standing=pc.CURRENT, term="115"):
    return pk, P(name, pc.TOWNSHIP, area, "某黨", term, pc.CEC_PAGE, standing)


class ExpandedPickTest(unittest.TestCase):
    def test_township_mayor_by_role_word_and_place(self):
        cands = [town("鄭明", "新竹縣竹北市", 1), council("鄭明", "臺北市", 2)]
        self.assertEqual(pc.pick("竹北市長鄭明捐贈救護車", "鄭明", cands), 1)
        self.assertEqual(pc.pick("鄉長鄭明捐款", "鄭明", cands), 1)
        self.assertEqual(pc.pick("烏來區長周勇捐款", "周勇", [(7, P("周勇", pc.DISTRICT, "新北市烏來區", "", "115", "u"))]), 7)

    def test_same_person_different_terms_links_current(self):
        cands = [(1, P("王小明", pc.COUNCILOR, "臺北市", "某黨", "111", pc.CEC_PAGE, pc.FORMER)), council("王小明", "臺北市", 2)]
        self.assertEqual(pc.pick("議員王小明捐款", "王小明", cands), 2)
        # 只剩前任那筆也認得
        self.assertEqual(pc.pick("前議員王小明捐款", "王小明", cands[:1]), 1)

    def test_same_name_different_people_still_dropped(self):
        cands = [(1, P("王小明", pc.COUNCILOR, "臺北市", "某黨", "111", pc.CEC_PAGE, pc.FORMER)), council("王小明", "高雄市", 2)]
        self.assertIsNone(pc.pick("議員王小明捐款", "王小明", cands))
        self.assertEqual(pc.pick("高雄市議員王小明捐款", "王小明", cands), 2)

    def test_lost_twice_links_newer_candidate(self):
        """LK-242：115、111 兩次都沒當選，新聞連 115 那筆；111 落選、115 當選的連現任。"""
        old = (1, P("林參選", pc.TOWNSHIP, "新竹縣竹北市", "", "111", pc.CEC_PAGE, pc.CANDIDATE))
        new = (2, P("林參選", pc.TOWNSHIP, "新竹縣竹北市", "", "115", pc.CEC_PAGE, pc.CANDIDATE))
        self.assertEqual(pc.pick("竹北市長參選人林參選捐款", "林參選", [old, new]), 2)
        won = (3, P("林參選", pc.TOWNSHIP, "新竹縣竹北市", "", "115", pc.CEC_PAGE, pc.CURRENT))
        self.assertEqual(pc.pick("竹北市長林參選捐款", "林參選", [old, won]), 3)

    def test_candidate_matches_with_candidate_word(self):
        cands = [(3, P("林參選", pc.TOWNSHIP, "新竹縣竹北市", "", "115", pc.CEC_PAGE, pc.CANDIDATE))]
        self.assertEqual(pc.pick("竹北市長參選人林參選捐款", "林參選", cands), 3)
        self.assertIsNone(pc.pick("林參選捐款", "林參選", cands))


# ── LK-241：村里長、鄉鎮市民代表 ─────────────────────────────────────

VILLAGE_PAGES = {
    **{k: v for k, v in LOCAL_PAGES.items() if "/list/" in k and "V0" not in k and "R2" not in k},
    f"{B}/list/ELC_C2.json": [{"theme_items": [_theme(115, "c115", "C")]}],
    f"{B}/list/ELC_D2.json": [{"theme_items": []}],
    f"{B}/data/tickets/ELC/C2/00/c115/C/00_000_00_000_0000.json": {"x": [_row("楊縣長", "新竹縣", True)]},
    f"{B}/list/ELC_V0.json": [{"theme_items": [_theme(115, "v115", "L")]}],
    f"{B}/list/ELC_R2.json": [{"theme_items": [_theme(115, "r115", "A", "R1")]}],
    f"{B}/data/areas/ELC/V0/00/v115/C/00_000_00_000_0000.json": AREA_LIST,
    f"{B}/data/areas/ELC/V0/00/v115/D/10_004_00_000_0000.json":
        {"10_004_00_000_0000": [{"dept_code": "010", "area_name": "竹北市"}, {"dept_code": "020", "area_name": "湖口鄉"}]},
    f"{B}/data/tickets/ELC/V0/00/v115/L/10_004_00_000_0000.json": {
        "10_004_00_010_0000": [_row("陳里長", "中正里", True, ""), _row("黃落選", "中正里", False, "")],
        "10_004_00_020_0000": [_row("劉村長", "長安村", True, "")],
        "10_004_00_999_0000": [_row("沒對到", "某某里", True, "")],  # 鄉鎮市區對不到 → 不收
    },
    f"{B}/data/areas/ELC/R2/R1/r115/C/00_000_00_000_0000.json": AREA_LIST,
    f"{B}/data/tickets/ELC/R2/R1/r115/A/10_004_00_000_0000.json": {"x": [_row("蔡代表", "竹北市第01選舉區", True),
                                                                            _row("許參選", "湖口鄉第02選舉區", False)]},
}


class VillageDelegateTest(unittest.TestCase):
    def test_fetch_village_and_delegate(self):
        people = pc.fetch_local(FakeClient(VILLAGE_PAGES))
        got = {(p.name, p.role, p.area, p.standing) for p in people if p.role in (pc.VILLAGE, pc.DELEGATE)}
        self.assertEqual(got, {
            ("陳里長", pc.VILLAGE, "新竹縣竹北市中正里", pc.CURRENT),
            ("黃落選", pc.VILLAGE, "新竹縣竹北市中正里", pc.CANDIDATE),
            ("劉村長", pc.VILLAGE, "新竹縣湖口鄉長安村", pc.CURRENT),
            ("蔡代表", pc.DELEGATE, "新竹縣竹北市第01選舉區", pc.CURRENT),
            ("許參選", pc.DELEGATE, "新竹縣湖口鄉第02選舉區", pc.CANDIDATE),
        })

    def test_place_and_town(self):
        v = P("陳里長", pc.VILLAGE, "臺北市松山區莊敬里", "", "115", pc.CEC_PAGE)
        self.assertEqual((v.county, v.town, v.place), ("臺北市", "松山區", "莊敬里"))
        d = P("蔡代表", pc.DELEGATE, "新竹縣竹北市第01選舉區", "", "115", pc.CEC_PAGE)
        self.assertEqual((d.county, d.place), ("新竹縣", "竹北市"))
        self.assertEqual(P("許代表", pc.DELEGATE, "臺東縣蘭嶼鄉選舉區", "", "115", pc.CEC_PAGE).place, "蘭嶼鄉")

    def test_pick_village_chief_and_delegate(self):
        v1 = (1, P("王小明", pc.VILLAGE, "臺北市松山區莊敬里", "", "115", pc.CEC_PAGE))
        v2 = (2, P("王小明", pc.VILLAGE, "臺南市東區大學里", "", "115", pc.CEC_PAGE))
        d = (3, P("林大同", pc.DELEGATE, "新竹縣竹北市第01選舉區", "", "115", pc.CEC_PAGE))
        self.assertEqual(pc.pick("莊敬里長王小明捐贈白米給家扶", "王小明", [v1, v2]), 1)
        self.assertEqual(pc.pick("松山區里長王小明捐款", "王小明", [v1, v2]), 1)
        self.assertIsNone(pc.pick("里長王小明捐款", "王小明", [v1, v2]))  # 分不出是哪一位
        self.assertEqual(pc.pick("竹北市民代表林大同捐款", "林大同", [d]), 3)
        self.assertIsNone(pc.pick("公司代表林大同捐款", "林大同", [d]))  # 單獨的「代表」不算身分字
        self.assertIsNone(pc.pick("議員王小明捐款", "王小明", [v1]))  # 身分字對不上


if __name__ == "__main__":
    unittest.main()
