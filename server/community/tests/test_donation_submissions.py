"""當事方提供的捐贈（LK-149）：送件 API 的規則、通知信、管理員核准上架。"""

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from community.donation_submissions import NotReady, approve, privacy_warnings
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


class PrivacyWarningTests(TestCase):
    """LK-384：疑似有個人資料時只提醒、不擋。"""

    def setUp(self):
        self.org = Organization.objects.create(ubn="12345678", name="測試基金會")
        self.admin = get_user_model().objects.create_superuser("boss", "boss@example.org", "pw-for-test-1")
        self.client.force_login(self.admin)

    def sub(self, **kw):
        return DonationSubmission.objects.create(**{
            "role": "donor", "donor_name": "好棒棒股份有限公司", "recipient_name": "測試基金會", "year": 113, "amount": 1000,
            "form": "cash", "evidence_url": "https://example.org/r", "note": "年報第 102 頁，物資 1,200,000 元，統編 01234567",
            "contact": "a@example.org", "organization": self.org, **kw,
        })

    def page(self, sub):
        return self.client.get(reverse("admin:community_donationsubmission_change", args=[sub.pk])).content.decode()

    def approve_from_list(self, *subs):
        r = self.client.post(reverse("admin:community_donationsubmission_changelist"),
                             {"action": "approve_selected", "_selected_action": [s.pk for s in subs]}, follow=True)
        return r.content.decode()

    def test_which_field_is_named(self):
        for name in ("王測試", "範例股份有限公司 王測試", "王測試李範例陳示範林樣本測禪"):
            self.assertIn("捐款方名稱", "".join(privacy_warnings(self.sub(donor_name=name))), name)
        for note, word in (("聯絡 a.b@example.org", "Email"), ("請打 0900-000-000", "電話"), ("電話(02)0000-0000", "電話"),
                           ("02-0000-0000", "電話"), ("+886 900 000 000", "電話")):
            got = "".join(privacy_warnings(self.sub(note=note)))
            self.assertIn("補充說明", got, note)
            self.assertIn(word, got, note)
            self.assertNotIn("捐款方名稱", got, note)

    def test_same_name_as_a_known_donor(self):
        Donor.objects.create(name="花測試", kind=Donor.Kind.COMPANY)
        self.assertEqual(privacy_warnings(self.sub(donor_name="花測試")), [])
        Donor.objects.create(name="王測試", kind=Donor.Kind.INDIVIDUAL)
        self.assertTrue(privacy_warnings(self.sub(donor_name="王測試")))

    def test_page_warns_and_still_approves(self):
        sub = self.sub(donor_name="王測試", note="請打 0900-000-000")
        html = self.page(sub)
        self.assertIn("「捐款方名稱」像個人姓名", html)
        self.assertIn("「補充說明」有電話", html)
        listing = self.client.get(reverse("admin:community_donationsubmission_changelist")).content.decode()
        self.assertIn("「捐款方名稱」像個人姓名、「補充說明」有電話", listing)  # 核准是在列表做的，勾選前就要看得到
        html = self.approve_from_list(sub)
        self.assertIn("已上架 1 筆", html)
        self.assertIn(f"#{sub.pk} 已核准，請確認：「捐款方名稱」", html)
        sub.refresh_from_db()
        self.assertEqual(sub.status, "approved")
        self.assertEqual((sub.donor_name, sub.note), ("王測試", "請打 0900-000-000"))  # 內容不自動改

    def test_no_warning_when_nothing_is_suspicious(self):
        sub = self.sub()
        self.assertNotIn("核准前請看", self.page(sub))
        listing = self.client.get(reverse("admin:community_donationsubmission_changelist")).content.decode()
        self.assertNotIn("「捐款方名稱」", listing)
        self.assertNotIn("「補充說明」", listing)
        html = self.approve_from_list(sub)
        self.assertIn("已上架 1 筆", html)
        self.assertNotIn("請確認", html)

    def test_no_warning_after_review(self):
        self.assertNotIn("核准前請看", self.page(self.sub(donor_name="王測試", status="rejected")))
