"""名稱比對的快取（LK-355）：名冊內容變了就要重建，不能只看筆數。

原本的快取只記「組織數」「公司數」。組織改名、或刪一筆又加一筆（筆數一樣）之後，同一個行程會繼續拿舊名冊比對；
測試之間也一樣——兩個測試剛好各建 2 個組織時，後面那個會拿到前面那個的名冊，所以有七個測試檔各自在 setUp 手動清快取。
這裡的測試都**不清快取**：清了才會過，就代表毛病還在。
"""

from django.test import TestCase

from crawling import ingest
from orgs.models import CompanyESG, Organization

A, B, C = "00000011", "00000022", "00000033"


class OrgMatcherCacheTests(TestCase):
    def setUp(self):
        self.a = Organization.objects.create(ubn=A, name="財團法人甲基金會")
        self.b = Organization.objects.create(ubn=B, name="社團法人乙協會")

    def hit(self, name, loose_prefix=False):
        found = ingest.org_matcher(loose_prefix=loose_prefix).match(name)
        return found[0] if found else None

    def test_rename_with_same_count_rebuilds(self):
        self.assertEqual(self.hit("財團法人甲基金會"), A)
        self.a.name = "財團法人丙基金會"
        self.a.save()
        self.assertEqual(Organization.objects.count(), 2)
        self.assertEqual(self.hit("財團法人丙基金會"), A)
        self.assertIsNone(self.hit("財團法人甲基金會"))

    def test_rename_through_queryset_update_rebuilds(self):
        """不經過 save()（整批更新不會發訊號）也要看得出來。"""
        self.assertEqual(self.hit("社團法人乙協會"), B)
        Organization.objects.filter(ubn=B).update(name="社團法人丁協會")
        self.assertEqual(self.hit("社團法人丁協會"), B)
        self.assertIsNone(self.hit("社團法人乙協會"))

    def test_one_removed_one_added_rebuilds(self):
        """筆數一樣、成員不同：兩個測試各建 2 個組織時就是這種情形（原本偶爾失敗的來源）。"""
        self.assertEqual(self.hit("社團法人乙協會"), B)
        self.b.delete()
        Organization.objects.create(ubn=C, name="社團法人戊協會")
        self.assertEqual(Organization.objects.count(), 2)
        self.assertEqual(self.hit("社團法人戊協會"), C)
        self.assertIsNone(self.hit("社團法人乙協會"))

    def test_name_moves_to_another_org_rebuilds(self):
        """兩個組織互換名稱：筆數、編號都沒變，統編對到的名稱變了。"""
        self.assertEqual(self.hit("財團法人甲基金會"), A)
        Organization.objects.filter(ubn=A).update(name="暫時的名稱")
        Organization.objects.filter(ubn=B).update(name="財團法人甲基金會")
        Organization.objects.filter(ubn=A).update(name="社團法人乙協會")
        self.assertEqual(self.hit("財團法人甲基金會"), B)
        self.assertEqual(self.hit("社團法人乙協會"), A)

    def test_unchanged_roster_is_reused(self):
        """名冊沒變就不重建（重建要把全部組織讀一次）。"""
        first = ingest.org_matcher(loose_prefix=False)
        self.assertIs(ingest.org_matcher(loose_prefix=False), first)
        self.a.website = "https://example.org"  # 名稱、統編以外的欄位不影響比對
        self.a.save()
        self.assertIs(ingest.org_matcher(loose_prefix=False), first)

    def test_loose_and_strict_matchers_both_rebuild(self):
        """寬鬆（支付清冊、企業捐贈）與嚴格（裁罰）各有一份快取，兩份都要跟著變。"""
        self.assertEqual(self.hit("甲基金會", loose_prefix=True), A)
        self.assertEqual(self.hit("財團法人甲基金會"), A)
        Organization.objects.filter(ubn=A).update(name="財團法人己基金會")
        self.assertEqual(self.hit("己基金會", loose_prefix=True), A)
        self.assertIsNone(self.hit("甲基金會", loose_prefix=True))
        self.assertEqual(self.hit("財團法人己基金會"), A)


class EsgRosterCacheTests(TestCase):
    """上市櫃公司名冊（名稱 → 統編）是同一種寫法，一起修。"""

    def company(self, **kw):
        return CompanyESG.objects.create(**{"market": "listed", "code": "2327", "name": "範例電子股份有限公司",
                                            "short_name": "範例", "ubn": "12345678", "report_year": 113, **kw})

    def lookup(self, name):
        return ingest._esg_ubns().get(ingest.donor_names.identity_key(name)[:200], "")

    def test_ubn_change_with_same_count_rebuilds(self):
        row = self.company()
        self.assertEqual(self.lookup("範例電子股份有限公司"), "12345678")
        row.ubn = "87654321"
        row.save()
        self.assertEqual(self.lookup("範例電子股份有限公司"), "87654321")

    def test_one_removed_one_added_rebuilds(self):
        row = self.company()
        self.assertEqual(self.lookup("範例電子股份有限公司"), "12345678")
        row.delete()
        self.company(code="2330", name="另一家股份有限公司", ubn="22222222")
        self.assertEqual(self.lookup("另一家股份有限公司"), "22222222")
        self.assertEqual(self.lookup("範例電子股份有限公司"), "")

    def test_unchanged_roster_is_reused(self):
        self.company()
        first = ingest._esg_ubns()
        self.assertIs(ingest._esg_ubns(), first)


class FingerprintTests(TestCase):
    def test_empty_table(self):
        self.assertEqual(ingest._fingerprint(Organization, "ubn", "name"), (0, 0, 0))

    def test_order_does_not_matter_but_content_does(self):
        Organization.objects.create(ubn=A, name="財團法人甲基金會")
        Organization.objects.create(ubn=B, name="社團法人乙協會")
        before = ingest._fingerprint(Organization, "ubn", "name")
        self.assertEqual(ingest._fingerprint(Organization, "ubn", "name"), before)
        Organization.objects.filter(ubn=B).update(name="社團法人乙協會 ")  # 多一個空白也算變了
        self.assertNotEqual(ingest._fingerprint(Organization, "ubn", "name"), before)
