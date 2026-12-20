"""LK-139：捐款明細「用途」欄，來源寫「無」「NA」這類沒有意義的值一律當空值（前台顯示「—」）。"""

from datetime import date

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from orgs.donor_rules import clean_purpose
from orgs.models import Donation, Donor, Organization

PLACEHOLDERS = ("無", "NA", "na", "N/A", "n/a", "Ｎ／Ａ", "N.A.", "none", "NULL", "-", "－", "—", "--", "/", "  ", "", " 無 ")


class CleanPurposeTests(SimpleTestCase):
    def test_placeholders_become_empty(self):
        for v in PLACEHOLDERS:
            self.assertEqual(clean_purpose(v), "", repr(v))
        self.assertEqual(clean_purpose(None), "")

    def test_real_purposes_kept(self):
        for v in ("社會公益", "無指定用途", "急難救助－弱勢家庭", "NAS 設備", "無障礙設施"):
            self.assertEqual(clean_purpose(v), v)
        self.assertEqual(clean_purpose(" 社會公益 "), "社會公益")


class PurposeApiTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.org = Organization.objects.create(ubn="14545566", name="某基金會")
        self.donor = Donor.objects.create(name="元大人壽保險股份有限公司", kind=Donor.Kind.COMPANY)
        for i, purpose in enumerate(("無", "NA", "社會公益")):
            Donation.objects.create(organization=self.org, donor=self.donor, donor_name=self.donor.name,
                                    amount=100 + i, donated_on=date(2025, 1, 1 + i), purpose=purpose)

    def test_org_page_donations(self):
        rows = self.api.get(f"/api/orgs/{self.org.ubn}").json()["donations"]
        self.assertEqual(sorted(r["purpose"] for r in rows), ["", "", "社會公益"])

    def test_donor_page_donations(self):
        rows = self.api.get(f"/api/donors/{self.donor.pk}").json()["donations"]
        self.assertEqual(sorted(r["purpose"] for r in rows), ["", "", "社會公益"])

    def test_source_text_kept_in_database(self):
        self.assertEqual(sorted(Donation.objects.values_list("purpose", flat=True)), ["NA", "無", "社會公益"])


class SitemapDonorsTests(TestCase):
    """LK-148：sitemap 列公開的捐款企業頁（近 5 年有捐款），附最近一筆捐款日；沒捐款、隱藏的不列。"""

    def test_lists_public_donors_only(self):
        org = Organization.objects.create(ubn="14545566", name="某基金會")
        shown = Donor.objects.create(name="甲公司", kind=Donor.Kind.COMPANY)
        Donor.objects.create(name="乙公司", kind=Donor.Kind.COMPANY)  # 沒有捐款
        hidden = Donor.objects.create(name="丙公司", kind=Donor.Kind.COMPANY, hidden=True)
        for d in (shown, hidden):
            Donation.objects.create(organization=org, donor=d, donor_name=d.name, amount=50_000, donated_on=date(2025, 3, 1))
        rows = APIClient().get("/api/sitemap/donors").json()["results"]
        self.assertEqual(rows, [{"id": shown.pk, "last_donated_on": "2025-03-01"}])

    def test_small_total_not_indexed(self):
        """LK-305：近 5 年總額未滿 5 萬的捐款企業頁不進網站地圖、indexable 是 False；滿 5 萬（兩筆加總）的照列。"""
        org = Organization.objects.create(ubn="14545567", name="某協會")
        small = Donor.objects.create(name="丁公司", kind=Donor.Kind.COMPANY)
        enough = Donor.objects.create(name="戊公司", kind=Donor.Kind.COMPANY)
        Donation.objects.create(organization=org, donor=small, donor_name=small.name, amount=49_999, donated_on=date(2025, 3, 1))
        Donation.objects.create(organization=org, donor=enough, donor_name=enough.name, amount=30_000, donated_on=date(2025, 3, 1))
        Donation.objects.create(organization=org, donor=enough, donor_name=enough.name, amount=20_000, donated_on=date(2025, 4, 1))
        api = APIClient()
        ids = [r["id"] for r in api.get("/api/sitemap/donors").json()["results"]]
        self.assertEqual(ids, [enough.pk])
        self.assertFalse(api.get(f"/api/donors/{small.pk}").json()["indexable"])
        self.assertTrue(api.get(f"/api/donors/{enough.pk}").json()["indexable"])
