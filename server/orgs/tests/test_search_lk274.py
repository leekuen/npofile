"""LK-274：搜尋零結果第二輪——通稱同義詞（腦麻＝腦性麻痺）與兩種新的相近結果（字序不同、3 字錯中間一個同音字）。"""

from django.core.cache import cache
from django.test import TestCase

from orgs import name_search, search_suggest
from orgs.models import Organization


def make_org(ubn, name):
    return Organization.objects.create(ubn=ubn, name=name)


class SynonymTests(TestCase):
    def setUp(self):
        cache.clear()
        make_org("10000001", "財團法人腦性麻痺基金會")
        make_org("10000002", "社團法人台中市腦性麻痺關懷協會")
        make_org("10000003", "社團法人中華民國身障關懷協會")
        make_org("10000004", "社團法人臺中市身心障礙者福利關懷協會")
        make_org("10000005", "社團法人嘉義市殘障者服務協會")
        make_org("10000006", "中華民國救難搜索犬協會")
        make_org("10000007", "台北市環境保護協會")

    def ubns(self, path="/api/orgs", **params):
        data = self.client.get(path, params).json()
        return [o["ubn"] for o in data["results"]], data

    def test_short_form_finds_full_form(self):
        ubns, data = self.ubns(q="腦麻")
        self.assertEqual(sorted(ubns), ["10000001", "10000002"])
        self.assertNotIn("approximate", data)  # 算一般結果，不是相近結果

    def test_full_form_counts_as_head_match(self):
        # 「腦性麻痺基金會」去掉財團法人就是開頭符合，排在「台中市…」之前也一樣是開頭符合（縣市是前綴）
        qs = name_search.match_rank(name_search.search(Organization.objects.all(), "腦麻", synonyms=True), "腦麻", synonyms=True)
        self.assertEqual({o.ubn: o.match_rank for o in qs}, {"10000001": name_search.PREFIX, "10000002": name_search.PREFIX})

    def test_one_short_form_two_full_forms(self):
        ubns, _ = self.ubns(q="身障")
        self.assertEqual(sorted(ubns), ["10000003", "10000004", "10000005"])

    def test_search_dog(self):
        self.assertEqual(self.ubns(q="搜救犬")[0], ["10000006"])
        self.assertEqual(self.ubns(q="搜救犬協會")[0], ["10000006"])

    def test_words_expand_too(self):
        self.assertEqual(self.ubns(q="腦麻 臺中")[0], ["10000002"])

    def test_public_api_v1_unchanged(self):
        data = self.client.get("/api/v1/orgs", {"q": "腦麻"}).json()
        self.assertEqual(data["count"], 0)

    def test_no_short_form_no_extra_condition(self):
        self.assertEqual(name_search.synonym_keys("環境保護"), [])
        self.assertEqual(name_search.synonym_keys("台灣腦麻協會"), ["臺灣腦性麻痺協會"])
        self.assertEqual(self.ubns(q="環境保護")[0], ["10000007"])


class NewApproximateRuleTests(TestCase):
    def setUp(self):
        cache.clear()
        make_org("20000001", "社團法人台灣防止虐待動物協會")
        make_org("20000002", "財團法人報導者文化基金會")
        make_org("20000003", "財團法人羅慧夫顱顏基金會")
        make_org("20000004", "社團法人中華安得烈慈善協會")
        make_org("20000005", "財團法人臺灣省彰化縣私立精誠高級中學")
        make_org("20000006", "彰化縣私立精誠高級中學學生家長會")
        make_org("20000007", "五福天仙廟")
        make_org("20000008", "南投縣菩提心佛學會")
        make_org("20000009", "財團法人台北市臺灣省城隍廟")
        make_org("20000010", "台灣福音中途之家協會")
        make_org("20000011", "財團法人基督教芥菜種會")
        make_org("20000012", "社團法人台北市好撒瑪利亞人關懷協會")

    def get(self, **params):
        return self.client.get("/api/orgs", params).json()

    def assert_rescued(self, q, ubns):
        data = self.get(q=q)
        self.assertTrue(data.get("approximate"), q)
        self.assertEqual([o["ubn"] for o in data["results"]], ubns, q)

    def assert_not_rescued(self, q):
        data = self.get(q=q)
        self.assertEqual(data["count"], 0, q)
        self.assertNotIn("approximate", data, q)

    def test_reordered(self):
        self.assert_rescued("防止動物虐待", ["20000001"])

    def test_homophone_typo(self):
        self.assert_rescued("報到者", ["20000002"])
        self.assert_rescued("羅惠夫", ["20000003"])
        self.assert_rescued("安德烈", ["20000004"])  # 名稱開頭的「中華」不算

    def test_parents_association_needs_to_be_asked(self):
        self.assert_rescued("精誠中學", ["20000005"])

    def test_wrong_ones_not_rescued(self):
        for q in ("五月天", "菩薩心", "府城隍廟", "浪宿中途之家", "芥樹種"):
            self.assert_not_rescued(q)

    def test_homophone_must_start_the_core(self):
        # 撒瑪利亞人裡也有「瑪利亞」，但不在核心字開頭
        self.assert_not_rescued("瑪麗亞")

    def test_filters_still_not_rescued(self):
        data = self.client.get("/api/orgs", {"q": "防止動物虐待", "city": "臺北市"}).json()
        self.assertNotIn("approximate", data)

    def test_rule_helpers(self):
        self.assertTrue(search_suggest.reordered("社工實務發展", "社團法人臺灣社會工作實務發展協會"))
        self.assertFalse(search_suggest.reordered("國際人權組織", "臺灣國際移民人權保護組織協會"))
        self.assertFalse(search_suggest.reordered("消防", "消防"))  # 不到 4 字不比
        self.assertFalse(search_suggest.homophone_typo("唐山症", "財團法人中華民國唐氏症基金會"))
        self.assertTrue(search_suggest.homophone_typo("臻吉祥", "社團法人臺北市臻佶祥社會服務協會"))
