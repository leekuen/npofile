"""LK-240：政治人物捐過、站上還沒收錄的受贈方，依政府名冊新增組織。"""

import io
from datetime import date

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from orgs.models import Organization, RegistryEntry
from politicians import recipient_orgs as ro
from politicians.models import FundGift

LOCAL = "地方政府人民團體與社區發展協會名冊"
TEMPLES = "全國宗教資訊系統資料-寺廟"


def gift(recipient, ubn="", area="臺中市", hidden=False, n=1):
    return FundGift.objects.create(declarant="王小明", election="111年臺中市議員選舉", area=area, report="1",
                                   gift_date=date(2023, 1, 1), recipient_name=recipient, recipient_ubn=ubn,
                                   amount=1000 * n, dataset_id="170001", fetched_at=timezone.now(), hidden=hidden,
                                   occurrence=n)


def entry(name, county="臺中市", source=LOCAL, external_id=None, registry_ubn="", org=None, manual=False):
    return RegistryEntry.objects.create(
        source_name=source, external_id=external_id or f"{source}-{name}", authority="臺中市政府社會局",
        registry_name=name, county=county, group_type="社區發展協會", registry_ubn=registry_ubn,
        source_url="https://data.gov.tw/dataset/91949", organization=org, org_manual=manual)


class RecipientOrgTests(TestCase):
    def test_creates_org_from_registry_and_links(self):
        g = gift("台中市北屯區和平社區發展協會", "21832000")  # 申報寫「台」、名冊寫「臺」
        e = entry("臺中市北屯區和平社區發展協會")
        stats, created = ro.add()
        self.assertEqual(stats["created"], 1)
        org = Organization.objects.get(ubn="21832000")
        self.assertEqual((org.name, org.city), ("臺中市北屯區和平社區發展協會", "臺中市"))  # 名冊的寫法
        self.assertEqual((org.phone, org.registered_address, org.representative), ("", "", ""))
        self.assertEqual([s["name"] for s in org.source_links], [LOCAL, ro.FUND_SOURCE])
        self.assertEqual(org.source_links[1]["url"], "https://data.gov.tw/dataset/170001")
        g.refresh_from_db(); e.refresh_from_db()
        self.assertEqual((g.organization, e.organization), (org, org))
        self.assertEqual(created, ["21832000 臺中市北屯區和平社區發展協會"])
        self.assertEqual(ro.add()[0]["created"], 0)  # 跑第二次不重複建

    def test_gov_and_school_never_created(self):
        for name, ubn in (("臺中市政府社會局", "09306100"), ("臺中市立東山高級中學", "15577966"),
                          ("臺中市北屯區大坑國小", "47458210"), ("臺中市義勇消防總隊第一大隊", "08241621")):
            gift(name, ubn)
            entry(name)
        stats, _ = ro.add()
        self.assertEqual((stats["created"], stats["skip_gov_school"]), (0, 4))
        self.assertFalse(Organization.objects.exists())

    def test_alumni_association_is_not_a_school(self):
        gift("臺中市北屯區軍功國民小學校友會", "21832000")
        entry("臺中市北屯區軍功國民小學校友會")
        self.assertEqual(ro.add()[0]["created"], 1)

    def test_needs_ubn_and_valid_checksum(self):
        gift("臺中市北屯區平德社區發展協會")  # 沒統編
        gift("臺中市南區樹義社區發展協會", "00000000")
        gift("臺中市南區和平社區發展協會", "12345678")  # 檢查碼不對
        for n in ("臺中市北屯區平德社區發展協會", "臺中市南區樹義社區發展協會", "臺中市南區和平社區發展協會"):
            entry(n)
        self.assertEqual(ro.add()[0]["created"], 0)

    def test_not_in_registry_or_other_county(self):
        gift("臺中市東區合作社區發展協會", "21832000")
        gift("高雄市湖內區公舘社區發展協會", "09306100", area="高雄市")
        entry("高雄市湖內區公舘社區發展協會", county="臺南市")  # 名稱寫高雄、名冊在臺南：不連
        stats, _ = ro.add()
        self.assertEqual((stats["created"], stats["skip_not_in_registry"]), (0, 2))

    def test_name_without_county_uses_election_area_and_must_be_unique(self):
        gift("大東社區發展協會", "21832000", area="臺中市")
        entry("大東社區發展協會", county="桃園市")  # 名冊只有桃園有、捐的是臺中市議員：不連
        self.assertEqual(ro.add()[0]["created"], 0)
        entry("大東社區發展協會", county="臺中市", external_id="tc")  # 兩個縣市都有：分不出來
        self.assertEqual(ro.add()[0]["created"], 0)

    def test_name_without_county_single_registry_same_area(self):
        gift("松山聚福廟", "15577966", area="臺北市")
        entry("松山聚福廟", county="臺北市", source=TEMPLES, registry_ubn="15577966")
        self.assertEqual(ro.add()[0]["created"], 1)
        self.assertEqual(Organization.objects.get().city, "臺北市")

    def test_registry_ubn_conflict(self):
        gift("松山聚福廟", "15577966", area="臺北市")
        entry("松山聚福廟", county="臺北市", source=TEMPLES, registry_ubn="47458210")
        stats, _ = ro.add()
        self.assertEqual((stats["created"], stats["skip_ubn_conflict"]), (0, 1))

    def test_existing_org_or_linked_registry_untouched(self):
        org = Organization.objects.create(ubn="21832000", name="臺中市北屯區和平社區發展協會", city="臺中市")
        gift("臺中市北屯區和平社區發展協會", "21832000")
        other = Organization.objects.create(ubn="09306100", name="某組織", city="臺中市")
        gift("臺中市南區和平社區發展協會", "08241621")
        e = entry("臺中市南區和平社區發展協會", org=other, manual=True)  # 名冊列已連（管理員指定）：不再用
        self.assertEqual(ro.add()[0]["created"], 0)
        e.refresh_from_db()
        self.assertEqual(e.organization, other)
        self.assertEqual(Organization.objects.count(), 2)
        self.assertEqual(Organization.objects.get(pk=org.pk).name, "臺中市北屯區和平社區發展協會")

    def test_hidden_gifts_ignored(self):
        gift("臺中市北屯區和平社區發展協會", "21832000", hidden=True)
        entry("臺中市北屯區和平社區發展協會")
        self.assertEqual(ro.add()[0]["created"], 0)

    def test_two_spellings_same_ubn(self):
        gift("台北市大安區錦華社區發展協會", "21832000", area="臺北市")
        gift("台北市大安區錦華里社區發長協會", "21832000", area="臺北市", n=2)  # 錯字那筆對不到名冊，不影響
        entry("臺北市大安區錦華社區發展協會", county="臺北市")
        stats, _ = ro.add()
        self.assertEqual((stats["created"], stats["gifts_linked"]), (1, 2))

    def test_command(self):
        gift("臺中市北屯區和平社區發展協會", "21832000")
        entry("臺中市北屯區和平社區發展協會")
        out = io.StringIO()
        call_command("add_recipient_orgs", stdout=out)
        self.assertIn("新增組織 1 個", out.getvalue())
        self.assertTrue(Organization.objects.filter(ubn="21832000").exists())

    def test_helpers(self):
        self.assertEqual(ro.name_county("台中縣大甲鎮大甲社區發展協會"), "臺中市")
        self.assertEqual(ro.name_county("社團法人高雄市黃氏宗親會"), "高雄市")
        self.assertEqual(ro.name_county("大東社區發展協會"), "")
        self.assertTrue(ro.is_gov_or_school("金門縣政府社會處(金門縣社會救助金專戶)"))
        self.assertTrue(ro.is_gov_or_school("台北市中山區民防大隊民權一中隊"))
        self.assertFalse(ro.is_gov_or_school("臺中市大台中警察之友會"))
        self.assertFalse(ro.is_gov_or_school("台中市台中一中校友會"))
