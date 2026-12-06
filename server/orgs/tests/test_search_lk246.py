"""LK-246：搜尋紀錄裡搜不到的叫法——補別名、補建台權會、「你可能在找」別名含核心字與同結尾優先。"""

import importlib

from django.apps import apps
from django.test import TestCase

from orgs import name_search, search_suggest
from orgs.models import DonationCode, OrgAlias, Organization

migration = importlib.import_module("orgs.migrations.0062_lk246_aliases_tahr")


def make_org(ubn, name, **kw):
    org = Organization.objects.create(ubn=ubn, name=name)
    if kw:
        Organization.objects.filter(pk=org.pk).update(**kw)
    return org


class SuggestAliasAndTailTests(TestCase):
    def setUp(self):
        # 學校資料比較多（has_data、揭露層級高），舊排序會排在基金會前面
        for i, name in enumerate(["中信學校財團法人", "中信國際學校財團法人新北市私立中信高級中等學校"]):
            make_org(f"9100000{i}", name, has_data=True, disclosure_level=3)
        self.ctbc = make_org("29249233", "財團法人中國信託慈善基金會")
        OrgAlias.objects.create(organization=self.ctbc, name="中信慈善基金會", source="curated")

    def test_alias_containing_core_and_same_tail_first(self):
        rows = search_suggest.suggest("中信基金會")
        self.assertEqual(rows[0].ubn, "29249233")
        self.assertEqual(len(rows), 3)

    def test_tail_of(self):
        self.assertEqual(search_suggest.tail_of("中信基金會"), "基金會")
        self.assertEqual(search_suggest.tail_of("高雄野鳥學會"), "學會")
        self.assertEqual(search_suggest.tail_of("基金會"), "")
        self.assertEqual(search_suggest.tail_of("RE-THINK"), "")

    def test_no_tail_keeps_old_order(self):
        rows = search_suggest.suggest("中信")
        self.assertEqual(len(rows), 3)
        self.assertNotEqual(rows[0].ubn, "29249233")  # 沒有結尾可比，照原本的資料多寡排


class MigrationTests(TestCase):
    def setUp(self):
        self.rethink = make_org("72157711", "社團法人台灣重新思考環境教育協會")
        self.dfc = make_org("26398814", "社團法人臺灣童心創意行動協會")

    def run_migration(self):
        migration.forward(apps, None)

    def test_aliases_found_by_spellings(self):
        self.run_migration()
        qs = Organization.objects.all()
        for q in ["RE-THINK", "Rethink", "Re-think", "rethink"]:
            self.assertEqual(list(name_search.search(qs, q).values_list("ubn", flat=True)), ["72157711"], q)
        self.assertEqual(list(name_search.search(qs, "DFC").values_list("ubn", flat=True)), ["26398814"])

    def test_tahr_created_only_when_on_donation_code_list(self):
        self.run_migration()
        self.assertFalse(Organization.objects.filter(ubn=migration.TAHR).exists())

        DonationCode.objects.create(
            source_name=migration.EINVOICE_NAME, code="1984", ubn=migration.TAHR,
            registered_name="社團法人台灣人權促進會", short_name="台權會", county="臺北市",
        )
        self.run_migration()
        org = Organization.objects.get(ubn=migration.TAHR)
        self.assertEqual((org.name, org.city, org.status), ("社團法人台灣人權促進會", "臺北市", "active"))
        self.assertEqual(org.source_links[0]["url"], migration.EINVOICE_URL)
        qs = Organization.objects.all()
        for q in ["台灣人權促進會", "臺灣人權促進會", "人權促進會", "台權會", migration.TAHR]:
            self.assertIn(migration.TAHR, name_search.search(qs, q).values_list("ubn", flat=True), q)

    def test_rerun_is_harmless(self):
        DonationCode.objects.create(
            source_name=migration.EINVOICE_NAME, code="1984", ubn=migration.TAHR, registered_name="社團法人台灣人權促進會",
        )
        self.run_migration()
        self.run_migration()
        self.assertEqual(Organization.objects.filter(ubn=migration.TAHR).count(), 1)
        self.assertEqual(OrgAlias.objects.count(), 3)
