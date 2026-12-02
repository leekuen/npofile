"""LK-188：前台 proxy 送出組織頁／捐款企業頁前先問有沒有這一筆，查無才回得出 HTTP 404。"""

from datetime import date

from django.test import TestCase
from rest_framework.test import APIClient

from orgs import donor_merge
from orgs.models import Donation, Donor, DonorMergeCandidate, Organization


class OrgExistsTests(TestCase):
    def setUp(self):
        self.api = APIClient()

    def test_known_org_is_204_without_body(self):
        Organization.objects.create(ubn="52628812", name="甲協會")
        r = self.api.get("/api/orgs/52628812/exists")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r.content, b"")

    def test_cancelled_org_still_exists(self):
        # W3：已註銷、已撤銷的組織頁照常有頁面
        Organization.objects.create(ubn="92088452", name="乙協會", status="註銷")
        self.assertEqual(self.api.get("/api/orgs/92088452/exists").status_code, 204)

    def test_unknown_or_malformed_ubn_is_404(self):
        for ubn in ("00000000", "abc"):
            self.assertEqual(self.api.get(f"/api/orgs/{ubn}/exists").status_code, 404, ubn)


class DonorExistsTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.org = Organization.objects.create(ubn="11111111", name="甲協會")

    def donor(self, name, ubn="", **kw):
        d = Donor.objects.create(name=name, kind=Donor.Kind.COMPANY, ubn=ubn, **kw)
        Donation.objects.create(organization=self.org, donor=d, amount=100, donated_on=date.today())
        return d

    def test_same_rule_as_detail(self):
        shown = self.donor("甲公司股份有限公司")
        hidden = self.donor("乙公司股份有限公司", hidden=True)
        no_gift = Donor.objects.create(name="丙公司股份有限公司", kind=Donor.Kind.COMPANY)
        for d in (shown, hidden, no_gift):
            detail = self.api.get(f"/api/donors/{d.pk}").status_code
            exists = self.api.get(f"/api/donors/{d.pk}/exists").status_code
            self.assertEqual((detail, exists), (200, 204) if d is shown else (404, 404), d.name)
        self.assertEqual(self.api.get("/api/donors/999999/exists").status_code, 404)

    def test_merged_old_id_exists_so_the_page_can_redirect(self):
        keep = self.donor("富邦人壽保險股份有限公司", "27935073")
        gone = self.donor("富邦人壽")
        old_id = gone.pk
        donor_merge.list_candidates(Donor, DonorMergeCandidate)
        self.assertTrue(donor_merge.merge_candidate(DonorMergeCandidate.objects.get()))
        self.assertEqual(self.api.get(f"/api/donors/{old_id}").json(), {"moved_to": keep.pk})
        self.assertEqual(self.api.get(f"/api/donors/{old_id}/exists").status_code, 204)
