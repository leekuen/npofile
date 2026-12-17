"""組織別名搜尋（LK-142）：簡稱找得到本尊、別名完全相同排第一、結果卡的「又稱」、官網理念自動抽簡稱。"""

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from orgs import aliases
from orgs.models import OrgAlias, Organization, OrgMission


def make_org(ubn, name, **kw):
    return Organization.objects.create(ubn=ubn, name=name, **kw)


class AliasSearchTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.fund = make_org("52628812", "財團法人台灣兒童暨家庭扶助基金會", has_data=True, public_raised_5y=700)
        # 名稱含「家扶」、募款又比較多的扶輪社：沒有別名時它會排在前面
        make_org("72828280", "社團法人新北市綠家扶輪社", has_data=True, public_raised_5y=900)
        make_org("72953505", "台北大航海家扶輪社")
        self.tft = make_org("72700376", "財團法人為台灣而教教育基金會", has_data=True, public_raised_5y=50)
        OrgAlias.objects.create(organization=self.fund, name="家扶", source=OrgAlias.Source.CURATED)
        OrgAlias.objects.create(organization=self.fund, name="家扶基金會", source=OrgAlias.Source.CURATED)
        OrgAlias.objects.create(organization=self.tft, name="TFT", source=OrgAlias.Source.CURATED)

    def search(self, q, **params):
        return self.client.get("/api/orgs", {"q": q, **params}).json()["results"]

    def test_exact_alias_ranks_first_with_aka(self):
        rows = self.search("家扶")
        self.assertEqual(rows[0]["ubn"], "52628812")
        self.assertEqual(rows[0]["matched_aliases"], ["家扶", "家扶基金會"])
        # 名稱本身含「家扶」的扶輪社照樣在，排在後面、沒有「又稱」
        self.assertEqual({r["ubn"] for r in rows[1:]}, {"72828280", "72953505"})
        self.assertTrue(all(r["matched_aliases"] == [] for r in rows[1:]))

    def test_exact_alias_first_in_every_ordering(self):
        for ordering in ("raised", "level", "name"):
            self.assertEqual(self.search("家扶", ordering=ordering)[0]["ubn"], "52628812", ordering)

    def test_alias_case_insensitive_and_partial(self):
        self.assertEqual([r["ubn"] for r in self.search("tft")], ["72700376"])
        # 別名包含關鍵字也找得到，但不算「完全相同」：照原本的排序
        self.assertEqual([r["ubn"] for r in self.search("家扶基金")], ["52628812"])

    def test_alias_tai_variant(self):
        OrgAlias.objects.create(organization=self.tft, name="為台灣而教")
        self.assertEqual([r["ubn"] for r in self.search("為臺灣而教")], ["72700376"])

    def test_no_aka_when_name_matches(self):
        OrgAlias.objects.create(organization=self.tft, name="為台灣而教")
        rows = self.search("為台灣而教")
        self.assertEqual(rows[0]["matched_aliases"], [])

    def test_no_aka_without_query(self):
        rows = self.client.get("/api/orgs").json()["results"]
        self.assertTrue(all(r["matched_aliases"] == [] for r in rows))

    def test_other_queries_unchanged(self):
        """沒有別名的關鍵字：結果與順序跟原本一樣（W1）。"""
        self.assertEqual(sorted(r["ubn"] for r in self.search("扶輪社")), ["72828280", "72953505"])
        self.assertEqual([r["ubn"] for r in self.search("52628812")], ["52628812"])

    def test_filters_still_apply(self):
        self.fund.city = "臺北市"
        self.fund.save()
        self.assertEqual(self.search("家扶", city="新北市"), [])

    def test_admin_alias_add_then_delete(self):
        self.assertEqual(self.search("測試別名"), [])
        alias = OrgAlias.objects.create(organization=self.tft, name="測試別名")
        self.assertEqual([r["ubn"] for r in self.search("測試別名")], ["72700376"])
        alias.delete()
        self.assertEqual(self.search("測試別名"), [])

    def test_admin_inline_creates_admin_alias(self):
        """後台組織頁的「別名」區塊新增一筆：來源記成管理員新增，前台馬上搜得到。"""
        admin = get_user_model().objects.create_superuser("admin", "a@example.com", "pw")
        self.client.force_login(admin)
        url = f"/admin/orgs/organization/{self.tft.pk}/change/"
        self.assertContains(self.client.get(url), "別名")
        existing = list(self.tft.aliases.all())
        data = {
            "ubn": self.tft.ubn, "name": self.tft.name, "status": "active", "org_type": "", "representative": "",
            "registered_address": "", "contact_address": "", "phone": "", "website": "", "city": "", "purposes": "",
            "source_links": "[]", "locked_fields": "[]",
            "aliases-TOTAL_FORMS": str(len(existing) + 1), "aliases-INITIAL_FORMS": str(len(existing)),
        }
        for i, a in enumerate(existing):
            data.update({f"aliases-{i}-id": str(a.pk), f"aliases-{i}-organization": str(self.tft.pk),
                         f"aliases-{i}-name": a.name, f"aliases-{i}-source_url": ""})
        n = len(existing)
        data.update({f"aliases-{n}-organization": str(self.tft.pk), f"aliases-{n}-name": "測試別名",
                     f"aliases-{n}-source_url": ""})
        for prefix in ("categories", "annual_records", "financials", "documents", "donations", "projects", "penalties",
                       "donor_list_urls"):
            data.update({f"{prefix}-TOTAL_FORMS": "0", f"{prefix}-INITIAL_FORMS": "0"})
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 302, r.content[:1500])
        self.assertEqual(OrgAlias.objects.get(name="測試別名").source, OrgAlias.Source.ADMIN)
        self.client.logout()
        self.assertEqual([r["ubn"] for r in self.search("測試別名")], ["72700376"])


class DetailAliasesTests(TestCase):
    """LK-302：組織詳情回傳簡稱給組織頁標題、摘要、問答與 JSON-LD 用；舊名稱與跟全名相同的不列。"""

    def test_detail_lists_aliases_in_order_without_former_name(self):
        org = make_org("52628812", "財團法人台灣兒童暨家庭扶助基金會", has_data=True)
        OrgAlias.objects.create(organization=org, name="家扶", source=OrgAlias.Source.CURATED)
        OrgAlias.objects.create(organization=org, name="家扶基金會", source=OrgAlias.Source.MISSION)
        OrgAlias.objects.create(organization=org, name="台灣家扶舊名", source=OrgAlias.Source.FORMER_NAME)
        OrgAlias.objects.create(organization=org, name=org.name, source=OrgAlias.Source.ADMIN)
        data = APIClient().get(f"/api/orgs/{org.ubn}").json()
        self.assertEqual(data["aliases"], ["家扶", "家扶基金會"])

    def test_detail_without_aliases_is_empty_list(self):
        org = make_org("72700376", "財團法人為台灣而教教育基金會", has_data=True)
        self.assertEqual(APIClient().get(f"/api/orgs/{org.ubn}").json()["aliases"], [])


class FromMissionTests(SimpleTestCase):
    def test_extracts_self_abbreviation(self):
        text = "財團法人台東縣私立牧心智能發展中心(以下簡稱牧心)，解決了台東縣身心障礙者的照顧問題"
        self.assertEqual(aliases.from_mission(text, "財團法人台東縣私立牧心智能發展中心"), ["牧心"])

    def test_quoted_and_english(self):
        text = "財團法人基督徒救世會社會福利事業基金會(以下簡稱基督徒救世會，英文簡稱CSS)創立於民國72年"
        self.assertEqual(aliases.from_mission(text, "財團法人基督徒救世會社會福利事業基金會"), ["基督徒救世會", "CSS"])
        text = "財團法人青少年自立發展社會福利基金會，簡稱「青立會」（Teen Independence）"
        self.assertEqual(aliases.from_mission(text, "財團法人青少年自立發展社會福利基金會"), ["青立會"])

    def test_city_prefix_and_tai(self):
        text = "臺北基督教女青年會（Young Women's Christian Association， 簡稱YWCA）起緣於1855年"
        self.assertEqual(aliases.from_mission(text, "財團法人台北基督教女青年會"), ["YWCA"])

    def test_generic_excluded(self):
        for alias in ("本會", "本基金會", "促進會", "協會"):
            text = f"社團法人台北市社區大學民間促進會（以下簡稱{alias}）"
            self.assertEqual(aliases.from_mission(text, "社團法人台北市社區大學民間促進會"), [], alias)

    def test_other_subject_excluded(self):
        name = "社團法人中華愛悅公益慈善發展協會"
        self.assertEqual(aliases.from_mission("本會於台東成立「莿桐書屋」（以下簡稱書屋）", name), [])
        name = "財團法人台南市樂扶社會福利慈善事業基金會"
        self.assertEqual(aliases.from_mission("既不在山上、且不在市區（簡稱非山非市）之中小學", name), [])

    def test_cut_off_alias_excluded(self):
        text = "臺灣童心創意行動協會推動 Design for Change 學習法（簡稱 DFC 學習法）"
        self.assertEqual(aliases.from_mission(text, "社團法人臺灣童心創意行動協會"), [])

    def test_single_char_excluded(self):
        self.assertEqual(aliases.from_mission("牧心智能發展中心（簡稱牧）", "財團法人牧心智能發展中心"), [])


class SyncFromMissionTests(TestCase):
    def test_sync_adds_once_and_keeps_existing(self):
        org = make_org("93859484", "財團法人台東縣私立牧心智能發展中心")
        text = "財團法人台東縣私立牧心智能發展中心(以下簡稱牧心)"
        self.assertEqual(aliases.sync_from_mission(org, text), 1)
        self.assertEqual(aliases.sync_from_mission(org, text), 0)
        self.assertEqual(list(org.aliases.values_list("name", "source")), [("牧心", "mission")])

    def test_ingest_hook(self):
        """官網理念進資料庫時順便補別名。"""
        from datetime import datetime

        from django.utils import timezone

        from crawling import ingest

        org = make_org("93859484", "財團法人台東縣私立牧心智能發展中心")
        rec = type("Rec", (), {
            "payload": {"text": "牧心智能發展中心(以下簡稱牧心)提供日間照顧", "summary": "提供日間照顧", "origin": "website"},
            "source_url": "https://example.org", "review_note": "",
            "created_at": timezone.make_aware(datetime(2026, 12, 1)),
        })()
        ingest._apply_mission(rec, org, "官網")
        self.assertTrue(OrgMission.objects.filter(organization=org).exists())
        self.assertEqual(list(org.aliases.values_list("name", flat=True)), ["牧心"])
