"""搜尋模糊比對（LK-212）：多個詞分開比對、「你可能在找」容許錯一個字（中文）與英文拼錯。"""

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from orgs import name_search, search_suggest
from orgs.models import OrgAlias, Organization


def make_org(ubn, name):
    return Organization.objects.create(ubn=ubn, name=name)


def found(q):
    return set(name_search.search(Organization.objects.all(), q).values_list("ubn", flat=True))


def suggested(q):
    return [o.ubn for o in search_suggest.suggest(q)]


class MultiWordSearchTests(TestCase):
    def setUp(self):
        make_org("10000001", "社團法人臺中市兒童家扶關懷協會")
        make_org("10000002", "財團法人台灣世界展望會")
        make_org("10000003", "社團法人臺北市家長協會")
        org = make_org("10000004", "社團法人台灣四十分之一移工教育文化協會")
        OrgAlias.objects.create(organization=org, name="One-Forty")
        make_org("94800552", "財團法人中華民國佛教慈濟慈善事業基金會")

    def test_words_in_any_order(self):
        """每個詞都出現就算，不必連著、不管順序。"""
        self.assertEqual(found("家扶 台中"), {"10000001"})
        self.assertEqual(found("台中　家扶"), {"10000001"})  # 全形空白也算分開

    def test_every_word_required(self):
        self.assertEqual(found("家扶 臺北"), set())

    def test_joined_still_works(self):
        """黏起來包含的照舊找得到（LK-204 的規則）。"""
        self.assertEqual(found("世界 展望"), {"10000002"})
        self.assertEqual(found("One forty"), {"10000004"})

    def test_word_in_alias_and_word_in_name(self):
        """一個詞對到別名、一個詞對到名稱也算。"""
        self.assertEqual(found("One 移工"), {"10000004"})

    def test_ubn_with_space_not_split(self):
        self.assertEqual(found("9480 0552"), {"94800552"})

    def test_words_of(self):
        self.assertEqual(name_search.words_of("家扶"), [])
        self.assertEqual(name_search.words_of("家扶 - 台中"), ["家扶", "台中"])  # 只有標點的詞不算
        self.assertEqual(len(name_search.words_of("a b c d e f g")), name_search.MAX_WORDS)

    def test_list_api_and_public_api(self):
        client = APIClient()
        r = client.get("/api/orgs", {"q": "家扶 台中"})
        self.assertEqual([o["ubn"] for o in r.json()["results"]], ["10000001"])
        r = client.get("/api/v1/orgs", {"q": "家扶 台中"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("10000001", r.content.decode())


class TypoSuggestTests(TestCase):
    def setUp(self):
        cache.delete(search_suggest.LATIN_CACHE_KEY)
        make_org("20000001", "財團法人報導者文化基金會")
        make_org("20000002", "財團法人癌症希望基金會")
        make_org("20000003", "財團法人癌症關懷基金會")
        make_org("20000004", "財團法人為台灣而教教育基金會")
        OrgAlias.objects.create(organization=Organization.objects.get(ubn="20000004"), name="Teach For Taiwan")
        org = make_org("20000005", "社團法人台灣四十分之一移工教育文化協會")
        OrgAlias.objects.create(organization=org, name="One-Forty")
        make_org("20000006", "社團法人ＯｖｅｒＢｌｕｅ陪伴憂鬱者協會")

    def tearDown(self):
        cache.delete(search_suggest.LATIN_CACHE_KEY)

    def test_wrong_char(self):
        """換掉一個字：報道者 → 報導者。"""
        self.assertEqual(suggested("報道者"), ["20000001"])

    def test_missing_char(self):
        """漏打一個字：癌症望基金會 → 癌症希望；只含「癌症」的不相干基金會不列。"""
        self.assertEqual(suggested("癌症望基金會"), ["20000002"])

    def test_three_char_core_edges_not_wildcarded(self):
        """3 個字的核心字不換頭尾：「癌症.」等於只比「癌症」兩個字。"""
        pats = search_suggest.typo_patterns("癌症望")
        self.assertNotIn("癌症.", pats)
        self.assertNotIn(".症望", pats)
        self.assertIn("癌.望", pats)
        self.assertIn("癌症.望", pats)

    def test_short_or_latin_core_no_patterns(self):
        self.assertEqual(search_suggest.typo_patterns("家服"), [])
        self.assertEqual(search_suggest.typo_patterns("ABCDE"), [])
        self.assertEqual(search_suggest.typo_patterns("一二三四五六七八九十一"), [])

    def test_latin_misspelling(self):
        self.assertEqual(suggested("One Fourty"), ["20000005"])
        self.assertEqual(suggested("Teech for taiwan"), ["20000004"])
        self.assertEqual(suggested("ovreblue"), ["20000006"])

    def test_latin_too_short(self):
        """英數 4 字以下不比編輯距離。"""
        self.assertEqual(search_suggest.latin_typo_ids("Onee"), [])

    def test_typo_ranks_after_core_match(self):
        """含核心字的排在錯字對到的前面。"""
        make_org("20000007", "社團法人報信者協會")  # 「報.者」對得到
        self.assertEqual(suggested("報導者聯盟"), ["20000001", "20000007"])

    def test_edit_distance(self):
        self.assertEqual(search_suggest.edit_distance("ONEFOURTY", "ONEFORTY", 2), 1)
        self.assertEqual(search_suggest.edit_distance("ABC", "XYZ", 1), 2)
        self.assertEqual(search_suggest.edit_distance("ABCDEFGH", "A", 2), 3)

    def test_suggest_api(self):
        r = APIClient().get("/api/orgs-suggest", {"q": "報道者"})
        self.assertEqual([o["ubn"] for o in r.json()["results"]], ["20000001"])
