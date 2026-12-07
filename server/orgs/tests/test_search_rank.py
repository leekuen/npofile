"""搜尋符合程度排序（LK-185）：完全符合＞名稱開頭符合（去掉法人類別、縣市等前綴）＞只是中間包含。"""

from django.test import TestCase
from rest_framework.test import APIClient

from orgs import name_search
from orgs.models import OrgAlias, Organization

FUND = "52628812"
HEAD = "11111111"  # 名稱開頭是「家扶」（去掉前綴後），沒有資料
STACKED = "22222222"  # 疊好幾層前綴：財團法人＋縣市＋私立
ROTARY_RICH = "72828280"  # 扶輪社：有資料、募款最多
ROTARY = "72953505"


def make_org(ubn, name, **kw):
    org = Organization.objects.create(ubn=ubn, name=name)
    # has_data、募款金額是 save 時重算的欄位：直接寫進資料庫
    Organization.objects.filter(pk=org.pk).update(**kw)
    return org


class SearchRankTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        fund = make_org(FUND, "財團法人台灣兒童暨家庭扶助基金會", has_data=True, public_raised_5y=700)
        make_org(HEAD, "社團法人台中市家扶之友協會")
        make_org(STACKED, "財團法人臺北市私立家扶關懷中心")
        make_org(ROTARY_RICH, "社團法人新北市綠家扶輪社", has_data=True, public_raised_5y=900)
        make_org(ROTARY, "台北大航海家扶輪社")
        OrgAlias.objects.create(organization=fund, name="家扶", source=OrgAlias.Source.CURATED)

    def ubns(self, q, path="/api/orgs", **params):
        return [r["ubn"] for r in self.client.get(path, {"q": q, **params}).json()["results"]]

    def test_exact_then_prefix_then_contains(self):
        # 開頭符合的兩個沒有資料，照樣排在有資料的扶輪社前面；同一層內維持原排序（有資料先、再依名稱）
        self.assertEqual(self.ubns("家扶"), [FUND, HEAD, STACKED, ROTARY_RICH, ROTARY])

    def test_nothing_hidden(self):
        self.assertEqual(len(self.ubns("家扶")), 5)

    def test_tai_variant_in_query(self):
        # 打「台中市家扶」＝「臺中市家扶」：開頭符合
        self.assertEqual(self.ubns("台中市家扶")[0], HEAD)

    def test_full_name_exact_first(self):
        self.assertEqual(self.ubns("台北大航海家扶輪社")[0], ROTARY)
        self.assertEqual(self.ubns("臺北大航海家扶輪社")[0], ROTARY)

    def test_ubn_search(self):
        """W2：打 8 碼統編直接找到該組織。"""
        self.assertEqual(self.ubns(HEAD), [HEAD])

    def test_other_orderings_unchanged(self):
        """W3：選了依名稱、依裁罰筆數就照選的排（別名完全相同排第一是 LK-142 原有的）。"""
        by_name = self.ubns("家扶", ordering="name")
        self.assertEqual(by_name[0], FUND)
        # 依名稱：有資料的先（綠家扶輪社），再依名稱；開頭符合的不會被往前拉
        self.assertEqual(by_name.index(ROTARY_RICH), 1)
        self.assertEqual(self.ubns("家扶", ordering="penalties")[:2], [FUND, ROTARY_RICH])

    def test_api_v1_same_rank(self):
        self.assertEqual(self.ubns("家扶", path="/api/v1/orgs"), [FUND, HEAD, STACKED, ROTARY_RICH, ROTARY])

    def test_regex_special_chars_in_query(self):
        make_org("33333333", "財團法人C++(程式)教育基金會")
        self.assertEqual(self.ubns("C++(程式)"), ["33333333"])
        # 「家扶.*」不當正規表示式：完全符合 0 筆；LK-252 起核心字「家扶」對到別名，改列成相近結果
        data = self.client.get("/api/orgs", {"q": "家扶.*"}).json()
        self.assertTrue(data["approximate"])

    def test_same_prefix_twice_is_not_head(self):
        """縣市只去一次：「台中市台中扶輪社」搜「扶輪」算中間包含；「台東扶輪社」算開頭。"""
        make_org("44444444", "台中市台中扶輪社")
        make_org("55555555", "台東扶輪社")
        rows = self.ubns("扶輪")
        self.assertEqual(rows[0], "55555555")
        # 其他都是中間包含：有資料的綠家扶輪社先，「台中市台中扶輪社」沒被拉到前面
        self.assertEqual(rows[1], ROTARY_RICH)

    def test_alias_only_hit_is_not_head(self):
        """只靠別名中間含關鍵字找到的（名稱本身不含）：不能因為名稱前面是空字串就算開頭符合。"""
        fund = Organization.objects.get(ubn=FUND)
        OrgAlias.objects.create(organization=fund, name="台灣家扶", source=OrgAlias.Source.CURATED)
        make_org("66666666", "兒童暨家庭扶助之友會")
        # 「庭扶」：本尊名稱含、別名不含；這裡改搜「灣家」——只有別名含
        self.assertEqual(self.ubns("灣家"), [FUND])
        qs = name_search.alias_folded(Organization.objects.all(), "name").annotate(
            alias_exact=name_search.alias_exact("灣家")
        )
        self.assertEqual(dict(name_search.match_rank(qs, "灣家").values_list("ubn", "match_rank"))[FUND], name_search.CONTAINS)

    def test_rank_values(self):
        qs = name_search.alias_folded(Organization.objects.all(), "name").annotate(
            alias_exact=name_search.alias_exact("家扶")
        )
        ranks = dict(name_search.match_rank(qs, "家扶").values_list("ubn", "match_rank"))
        self.assertEqual(ranks[FUND], name_search.EXACT)
        self.assertEqual(ranks[HEAD], name_search.PREFIX)
        self.assertEqual(ranks[STACKED], name_search.PREFIX)
        self.assertEqual(ranks[ROTARY], name_search.CONTAINS)
