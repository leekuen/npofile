"""搜尋找不到時幫忙找（LK-204）：部分統編、忽略空白標點全半形大小寫、零結果的「你可能在找」。"""

from django.test import TestCase
from rest_framework.test import APIClient

from orgs import name_search, search_suggest
from orgs.models import OrgAlias, Organization
from orgs.name_key import name_key

TZUCHI = "94800552"
FUND = "52628812"
BLUE = "11112222"
ONE = "33334444"


def make_org(ubn, name, **kw):
    org = Organization.objects.create(ubn=ubn, name=name)
    if kw:
        Organization.objects.filter(pk=org.pk).update(**kw)
    return org


class NameKeyTests(TestCase):
    def test_python_and_db_agree(self):
        """資料庫算的 name_key 跟 Python 的 name_key() 一樣（全形英數、全形空白、括號、台）。"""
        names = [
            "社團法人ＯｖｅｒＢｌｕｅ陪伴憂鬱者協會",
            "嘉義縣阿里山鄉ｔａｓｏ　ｃｉ　ｃｏｕ　有機農業發展協會",
            "財團法人台灣兒童暨家庭扶助基金會（附設）",
            "One-Forty 協會",
            "財團法人C++(程式)教育基金會",
        ]
        for i, n in enumerate(names):
            make_org(f"9000000{i}", n)
        for n, key in Organization.objects.values_list("name", "name_key"):
            self.assertEqual(key, name_key(n), n)

    def test_key_rules(self):
        self.assertEqual(name_key("One forty"), "ONEFORTY")
        self.assertEqual(name_key("ｏｎｅ－ｆｏｒｔｙ"), "ONEFORTY")
        self.assertEqual(name_key("台灣（兒童）"), "臺灣兒童")
        # + # & 有意義，不拿掉
        self.assertEqual(name_key("C++ & C#"), "C++&C#")

    def test_bulk_create_and_update_also_keyed(self):
        """爬蟲用 bulk_create、update 不經 save()，資料庫照樣算好。"""
        Organization.objects.bulk_create([Organization(ubn="90000010", name="ＡＢＣ 協會")])
        self.assertEqual(Organization.objects.get(ubn="90000010").name_key, "ABC協會")
        Organization.objects.filter(ubn="90000010").update(name="X-Y 協會")
        self.assertEqual(Organization.objects.get(ubn="90000010").name_key, "XY協會")

    def test_alias_keyed(self):
        org = make_org("90000020", "財團法人某某基金會")
        OrgAlias.objects.create(organization=org, name="One-Forty")
        self.assertEqual(OrgAlias.objects.get().name_key, "ONEFORTY")


class SearchTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        make_org(TZUCHI, "財團法人中華民國佛教慈濟慈善事業基金會", has_data=True, public_raised_5y=900)
        fund = make_org(FUND, "財團法人台灣兒童暨家庭扶助基金會", has_data=True, public_raised_5y=700)
        OrgAlias.objects.create(organization=fund, name="家扶", source=OrgAlias.Source.CURATED)
        make_org(BLUE, "社團法人ＯｖｅｒＢｌｕｅ陪伴憂鬱者協會")
        one = make_org(ONE, "社團法人台灣一四〇協會")
        OrgAlias.objects.create(organization=one, name="One-Forty", source=OrgAlias.Source.CURATED)
        make_org("94801234", "社團法人某某協會")

    def ubns(self, q, path="/api/orgs"):
        return [r["ubn"] for r in self.client.get(path, {"q": q}).json()["results"]]

    def test_seven_digits_missing_one(self):
        """prod 實例：打少一碼的「9480055」找得到 94800552。"""
        self.assertEqual(self.ubns("9480055"), [TZUCHI])
        # 少的是中間那碼也找得到
        self.assertEqual(self.ubns("9480552"), [TZUCHI])

    def test_partial_ubn_prefix(self):
        """4～6 碼比開頭；兩個都開頭 9480 的都列出。"""
        self.assertCountEqual(self.ubns("9480"), [TZUCHI, "94801234"])
        self.assertEqual(self.ubns("948005"), [TZUCHI])
        # 3 碼不當統編找
        self.assertEqual(self.ubns("948"), [])

    def test_eight_digits_unchanged(self):
        """8 碼維持完全相同：打錯一碼不算符合。LK-252 起完全符合 0 筆時改列成「相近結果」（approximate），不混進一般結果。"""
        self.assertEqual(self.ubns(TZUCHI), [TZUCHI])
        self.assertNotIn("approximate", self.client.get("/api/orgs", {"q": TZUCHI}).json())
        data = self.client.get("/api/orgs", {"q": "94800553"}).json()
        self.assertTrue(data["approximate"])
        self.assertEqual([r["ubn"] for r in data["results"]], [TZUCHI])

    def test_ubn_with_spaces(self):
        self.assertEqual(self.ubns("9480 0552"), [TZUCHI])

    def test_ignore_space_hyphen_case(self):
        """prod 實例：「One forty」「one-forty」「ONEFORTY」都對到別名 One-Forty。"""
        for q in ("One forty", "one-forty", "ONEFORTY", "ｏｎｅ ｆｏｒｔｙ"):
            self.assertEqual(self.ubns(q), [ONE], q)

    def test_halfwidth_finds_fullwidth_name(self):
        self.assertEqual(self.ubns("overblue"), [BLUE])
        self.assertEqual(self.ubns("Over Blue 陪伴"), [BLUE])

    def test_punctuation_only_query_finds_nothing(self):
        self.assertEqual(self.ubns("-"), [])

    def test_api_v1_same(self):
        self.assertEqual(self.ubns("9480055", path="/api/v1/orgs"), [TZUCHI])
        self.assertEqual(self.ubns("one forty", path="/api/v1/orgs"), [ONE])

    def test_matched_aliases_uses_key(self):
        rows = self.client.get("/api/orgs", {"q": "one forty"}).json()["results"]
        self.assertEqual(rows[0]["matched_aliases"], ["One-Forty"])


class SuggestTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        make_org(TZUCHI, "財團法人中華民國佛教慈濟慈善事業基金會", has_data=True)
        fund = make_org(FUND, "財團法人台灣兒童暨家庭扶助基金會", has_data=True, public_raised_5y=700)
        OrgAlias.objects.create(organization=fund, name="家扶", source=OrgAlias.Source.CURATED)
        make_org("12345678", "財團法人喜憨兒社會福利基金會", has_data=True)
        make_org("22223333", "社團法人台中市喜樂協會")
        make_org("44445555", "社團法人新北市綠家扶輪社")

    def suggest(self, q):
        return [r["ubn"] for r in self.client.get("/api/orgs-suggest", {"q": q}).json()["results"]]

    def test_ubn_one_digit_wrong(self):
        self.assertEqual(self.suggest("94800553"), [TZUCHI])

    def test_ubn_two_digits_swapped(self):
        self.assertEqual(self.suggest("94805052"), [TZUCHI])

    def test_ubn_partial_contains(self):
        self.assertEqual(self.suggest("0055"), [TZUCHI])

    def test_drop_legal_words(self):
        """「社團法人喜憨兒協會」整串找不到；去掉法人類別與協會後「喜憨兒」對到。"""
        self.assertEqual(self.suggest("社團法人喜憨兒協會")[0], "12345678")

    def test_alias_inside_query(self):
        """打「台灣兒童家扶基金會」：別名「家扶」被整個包住 → 家扶基金會排第一。"""
        self.assertEqual(self.suggest("台灣兒童家扶基金會")[0], FUND)

    def test_fragments_threshold(self):
        """片段大多沒對上的不列（只對到「喜」不算喜憨兒）。"""
        self.assertEqual(self.suggest("歡喜"), [])

    def test_at_most_five(self):
        for i in range(8):
            make_org(f"5555000{i}", f"社團法人測試喜憨兒{i}協會")
        self.assertEqual(len(self.suggest("喜憨兒")), search_suggest.LIMIT)

    def test_empty(self):
        self.assertEqual(self.client.get("/api/orgs-suggest").json(), {"results": []})
        self.assertEqual(self.suggest("協會"), [])

    def test_fields(self):
        row = self.client.get("/api/orgs-suggest", {"q": "94800553"}).json()["results"][0]
        self.assertEqual(set(row), {"ubn", "name", "city", "org_type", "status", "status_label"})


class UbnHelperTests(TestCase):
    def test_one_slot(self):
        seven = name_search.one_slot_ubns("9480055", skip=0)
        self.assertIn("94800552", seven)
        self.assertIn("19480055", seven)
        self.assertTrue(all(len(u) == 8 for u in seven))
        eight = name_search.one_slot_ubns("94800552", skip=1)
        self.assertEqual(len(eight), 72)
        self.assertNotIn("94800552", eight)
