"""分事務所也能用總會的別名搜到（LK-217）：名稱開頭就是有別名的組織全名，就繼承它的別名來比對。"""

from django.test import TestCase
from rest_framework.test import APIClient

from orgs import name_search
from orgs.models import OrgAlias, Organization


def make_org(ubn, name, *aliases):
    org = Organization.objects.create(ubn=ubn, name=name)
    for a in aliases:
        OrgAlias.objects.create(organization=org, name=a)
    return org


def found(q):
    return set(name_search.search(Organization.objects.all(), q).values_list("ubn", flat=True))


def ranked(q):
    qs = name_search.match_rank(name_search.search(Organization.objects.all(), q), q)
    return list(qs.order_by("match_rank", "ubn").values_list("ubn", flat=True))


class BranchAliasTests(TestCase):
    def setUp(self):
        make_org("10000001", "財團法人台灣兒童暨家庭扶助基金會", "家扶", "家扶基金會")
        make_org("10000002", "財團法人台灣兒童暨家庭扶助基金會台中市北區分事務所")
        make_org("10000003", "財團法人臺灣兒童暨家庭扶助基金會臺中市南區分事務所")  # 台臺混寫也算同一個總會
        make_org("10000004", "財團法人台灣兒童暨家庭扶助基金會彰化縣分事務所")
        make_org("20000001", "中華民國紅十字會總會", "紅十字會")
        make_org("20000002", "中華民國紅十字會總會彰化縣支會")
        make_org("30000001", "財團法人伊甸社會福利基金會", "伊甸")
        make_org("30000002", "新北市政府社會局委託財團法人伊甸社會福利基金會辦理新北市身障服務中心")
        make_org("10000005", "臺中市政府委託財團法人台灣兒童暨家庭扶助基金會辦理臺中市兒少福利中心")
        make_org("40000001", "財團法人中華民國佛教慈濟慈善事業基金會", "慈濟")
        make_org("40000002", "財團法人中華民國佛教慈濟慈善事業基金會附設臺北居家長照機構")
        make_org("50000001", "愛心會", "愛會")  # 全名太短，不讓別人繼承
        make_org("50000002", "愛心會館協會")

    def test_branch_found_with_parent_alias_and_place(self):
        self.assertEqual(found("家扶 台中"), {"10000002", "10000003"})
        self.assertEqual(found("紅十字會 彰化"), {"20000002"})
        self.assertEqual(found("家扶 彰化"), {"10000004"})

    def test_single_alias_lists_branches_parent_first(self):
        self.assertEqual(ranked("家扶")[0], "10000001")
        self.assertEqual(set(ranked("家扶")), {"10000001", "10000002", "10000003", "10000004"})

    def test_contracted_institution_not_a_branch(self):
        """總會全名在名稱中間的（政府委託經營）不算分支：不會靠繼承的別名被搜到。
        名稱字面就含關鍵字的（「…伊甸…新北市…」搜「伊甸 新北」）照 LK-212 本來就找得到，這張票不動。"""
        self.assertEqual(found("家扶 台中"), {"10000002", "10000003"})  # 不含 10000005
        self.assertNotIn("10000005", found("家扶"))
        self.assertEqual(found("伊甸 新北"), {"30000002"})  # 上線前就是這樣

    def test_parent_itself_not_duplicated_and_tzu_chi_unchanged(self):
        """慈濟分支本來名稱就含「慈濟」，結果不變；總會仍是完全符合排第一。"""
        self.assertEqual(ranked("慈濟"), ["40000001", "40000002"])
        self.assertEqual(found("94800552"), set())

    def test_short_parent_name_not_inherited(self):
        self.assertEqual(found("愛會"), {"50000001"})

    def test_branch_card_has_no_alias_label(self):
        client = APIClient()
        r = client.get("/api/orgs", {"q": "家扶 台中"})
        results = r.json()["results"]
        self.assertEqual({o["ubn"] for o in results}, {"10000002", "10000003"})
        for o in results:
            self.assertFalse(o.get("matched_aliases"))

    def test_public_api_same_as_list(self):
        r = APIClient().get("/api/v1/orgs", {"q": "家扶 台中"})
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        self.assertIn("10000002", body)
        self.assertIn("10000003", body)
        self.assertNotIn("10000004", body)
