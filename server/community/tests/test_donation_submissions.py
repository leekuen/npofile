"""當事方提供的捐贈（LK-149）：送件 API 的規則、通知信、管理員核准上架。"""

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from community.donation_submissions import NotReady, approve
from community.models import DonationSubmission
from orgs import period
from orgs.models import Donation, Donor, Organization


@override_settings(EMAIL_HOST="smtp.example.org", REPORT_NOTIFY_EMAIL=["admin@example.org"], SITE_URL="https://npofile.test")
class DonationSubmissionApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(ubn="12345678", name="測試基金會")
        self.c = APIClient(enforce_csrf_checks=True)
        self.c.get("/api/auth/csrf")
        self.token = self.c.cookies["csrftoken"].value
        self.year = period.today().year - 1911 - 1

    def post(self, **data):
        body = {"role": "donor", "donor_name": "好棒棒股份有限公司", "donor_ubn": "87654321",
                "recipient_name": "測試基金會", "recipient_ubn": "12345678", "year": self.year, "amount": 500000,
                "form": "cash", "evidence_url": "https://example.com/esg-2024.pdf", "note": "永續報告書第 45 頁",
                "contact": "csr@example.com", "consent": True, **data}
        return self.c.post("/api/donation-submissions", body, format="json", HTTP_X_CSRFTOKEN=self.token)

    def test_saved_pending_with_org_matched_and_email_sent(self):
        self.assertEqual(self.post().status_code, 201)
        s = DonationSubmission.objects.get()
        self.assertEqual((s.status, s.organization, s.amount), ("pending", self.org, 500000))
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.reply_to, ["csr@example.com"])
        self.assertIn("好棒棒股份有限公司", m.subject)
        self.assertIn(f"https://npofile.test/admin/community/donationsubmission/{s.pk}/change/", m.body)
        self.assertIn("https://example.com/esg-2024.pdf", m.body)

    def test_unknown_recipient_ubn_saved_without_org(self):
        self.assertEqual(self.post(recipient_ubn="").status_code, 201)
        self.assertIsNone(DonationSubmission.objects.get().organization)

    def test_amount_optional(self):
        self.assertEqual(self.post(amount=None).status_code, 201)
        self.assertIsNone(DonationSubmission.objects.get().amount)

    def test_rules_rejected(self):
        cases = {
            "evidence_url": {"evidence_url": ""},
            "contact": {"contact": ""},
            "consent": {"consent": False},
            "donor_ubn": {"donor_ubn": "123"},
            "year": {"year": self.year - 10},
            "amount": {"amount": 0},
            "role": {"role": "someone"},
        }
        for field, data in cases.items():
            r = self.post(**data)
            self.assertEqual(r.status_code, 400, field)
            self.assertIn(field, r.json()["error"]["fields"], field)
        r = self.post(evidence_url="ftp://example.com/a.pdf")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(DonationSubmission.objects.exists())

    def test_requires_csrf(self):
        self.assertEqual(APIClient(enforce_csrf_checks=True).post("/api/donation-submissions", {}).status_code, 403)

    def test_honeypot_not_saved(self):
        self.assertEqual(self.post(website="http://spam.example").status_code, 201)
        self.assertFalse(DonationSubmission.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_rate_limit_shared_with_reports(self):
        for _ in range(10):
            self.c.post("/api/reports", {"message": "財報的總收入多了一個零"}, format="json", HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(self.post().status_code, 429)


class ApproveTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn="12345678", name="測試基金會")
        self.sub = DonationSubmission.objects.create(
            role="recipient", donor_name="好棒棒股份有限公司", donor_ubn="87654321", recipient_name="測試基金會",
            year=113, amount=None, form="goods", evidence_url="https://example.org/thanks", note="捐贈電腦 20 台",
            contact="staff@example.org",
        )

    def test_needs_org(self):
        with self.assertRaises(NotReady):
            approve(self.sub)
        self.assertFalse(Donation.objects.exists())

    def test_creates_donation_once(self):
        self.sub.organization = self.org
        self.sub.save()
        d = approve(self.sub)
        self.assertEqual((d.organization, d.year, d.amount, d.amount_note), (self.org, 113, 0, "金額未公開"))
        self.assertEqual((d.source_name, d.source_url), ("當事方提供", "https://example.org/thanks"))
        self.assertEqual(d.purpose, "物資：捐贈電腦 20 台")
        self.assertEqual((d.donor.name, d.donor.ubn, d.donor.kind), ("好棒棒股份有限公司", "87654321", Donor.Kind.COMPANY))
        self.sub.refresh_from_db()
        self.assertEqual((self.sub.status, self.sub.donation), ("approved", d))
        approve(self.sub)
        self.assertEqual(Donation.objects.count(), 1)

    def test_uses_existing_donor_by_ubn(self):
        existing = Donor.objects.create(name="好棒棒(股)公司", kind=Donor.Kind.COMPANY, ubn="87654321")
        self.sub.organization = self.org
        self.sub.save()
        self.assertEqual(approve(self.sub).donor, existing)
