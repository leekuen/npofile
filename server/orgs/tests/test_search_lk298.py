"""英中黏字切開（LK-298）：「Apa中華民國保護動物協會」要找得到。"""

from django.test import TestCase
from rest_framework.test import APIClient

from orgs import name_search
from orgs.models import OrgAlias, Organization


def make_org(ubn, name):
    return Organization.objects.create(ubn=ubn, name=name)


def found(q, synonyms=False):
    return set(name_search.search(Organization.objects.all(), q, synonyms).values_list("ubn", flat=True))


class MixedScriptSearchTests(TestCase):
    def setUp(self):
        make_org("04861698", "社團法人中華民國保護動物協會")
        make_org("10000002", "社團法人臺中市愛心動物協會")
        org = make_org("10000003", "財團法人為台灣而教教育基金會")
        OrgAlias.objects.create(organization=org, name="TFT")
        make_org("10000004", "社團法人台灣公益APP推廣協會")
        make_org("10000005", "社團法人中華民國ABC協會")

    def test_english_part_missing_falls_back_to_chinese(self):
        self.assertEqual(found("Apa中華民國保護動物協會"), {"04861698"})
        self.assertEqual(found("中華民國保護動物協會APA"), {"04861698"})
        self.assertEqual(found("Ａｐａ中華民國保護動物協會"), {"04861698"})  # 全形英文也切

    def test_both_parts_split(self):
        """英文是別名、中文是名稱：兩段都要出現。"""
        self.assertEqual(found("TFT為台灣而教"), {"10000003"})
        self.assertEqual(found("APP公益"), {"10000004"})

    def test_generic_chinese_part_does_not_fall_back(self):
        """中文段只剩泛稱（協會、中華民國）時不退回，不能列出全部協會。"""
        self.assertEqual(found("XYZ協會"), set())
        self.assertEqual(found("XYZ中華民國協會"), set())

    def test_original_hit_is_not_widened(self):
        self.assertEqual(found("ABC協會"), {"10000005"})

    def test_pure_queries_unchanged(self):
        self.assertEqual(found("保護動物"), {"04861698"})
        self.assertEqual(found("TFT"), {"10000003"})
        self.assertEqual(found("04861698"), {"04861698"})
        self.assertEqual(found("Apa"), set())
        self.assertEqual(found("Apa 中華民國保護動物協會"), set())  # 有空白的照 LK-212，每個詞都要出現

    def test_rank_first_on_both_apis(self):
        """退回中文段時，名稱去掉前綴就是中文段的排第一。"""
        make_org("10000006", "財團法人附設中華民國保護動物協會紀念館")
        client = APIClient()
        for url in ("/api/orgs", "/api/v1/orgs"):
            rows = client.get(url, {"q": "Apa中華民國保護動物協會"}).json()["results"]
            self.assertEqual(rows[0]["ubn"], "04861698", url)
