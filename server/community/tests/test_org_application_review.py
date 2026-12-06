"""申請收錄的後台審核（LK-222）：核准並建立組織頁、統編已在站上不重建、認領、組織提供的報告、退回、訊號。"""

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.test import TestCase

from community import applications
from community.models import OrgApplication, OrgClaim, OrgSubmission
from community.signals import org_application_approved, org_application_rejected
from orgs import mission
from orgs.models import Organization, OrgMission

User = get_user_model()


def make_app(user, **kw):
    data = {
        "user": user, "ubn": "87654321", "name": "財團法人小小測試基金會", "org_type": "foundation",
        "authority": "衛生福利部", "registration_no": "衛部救字第 1 號", "address": "臺北市中正區測試路 1 號",
        "city": "臺北市", "website": "https://small.example.org", "public_contact": "02-1234-5678",
        "intro": "我們陪伴偏鄉兒童課後學習。每週三天到校。", "report_url": "https://small.example.org/report-113.pdf",
        "evidence_urls": ["https://gov.example.tw/notice/1", "https://gov.example.tw/notice/2"],
        "applicant_name": "王小明", "applicant_email": "ming@small.example.org", "relation": "staff",
        "email_verified": True, **kw,
    }
    return OrgApplication.objects.create(**data)


class Catcher:
    def __init__(self, signal):
        self.calls = []
        self.signal = signal

    def __call__(self, sender, **kw):
        self.calls.append(kw)

    def __enter__(self):
        self.signal.connect(self, dispatch_uid=f"test-{id(self)}")
        return self

    def __exit__(self, *exc):
        self.signal.disconnect(dispatch_uid=f"test-{id(self)}")


class ApproveTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ming", "ming@x.com", "pw")
        self.admin = User.objects.create_superuser("root", "root@x.com", "pw-Strong-123")

    def test_creates_org_claim_mission_submission_and_sends_signal(self):
        app = make_app(self.user)
        with Catcher(org_application_approved) as got:
            org, created = applications.approve(app, self.admin)
        self.assertTrue(created)
        self.assertEqual((org.ubn, org.name, org.org_type, org.registered_address, org.city, org.phone, org.website, org.status),
                         ("87654321", "財團法人小小測試基金會", "財團法人", "臺北市中正區測試路 1 號", "臺北市", "02-1234-5678",
                          "https://small.example.org", "active"))
        self.assertEqual(org.locked_fields, [])
        self.assertTrue(org.source_links[0]["name"].startswith("組織自行申請（管理員 "))
        self.assertEqual(org.source_links[0]["url"], "https://gov.example.tw/notice/1")
        self.assertEqual(org.source_links[1]["url"], "https://gov.example.tw/notice/2")
        claim = OrgClaim.objects.get(user=self.user, organization=org)
        self.assertEqual((claim.status, claim.method, claim.name, claim.decided_by),
                         (OrgClaim.Status.APPROVED, OrgClaim.Method.DOMAIN, "王小明", self.admin))
        m = OrgMission.objects.get(organization=org)
        self.assertEqual((m.summary, m.source_name, m.locked), ("我們陪伴偏鄉兒童課後學習", "組織提供", True))
        self.assertEqual(mission.for_org(org)["origin_label"], "組織提供")
        sub = OrgSubmission.objects.get(organization=org)
        self.assertEqual((sub.url, sub.status), ("https://small.example.org/report-113.pdf", OrgSubmission.Status.QUEUED))
        app.refresh_from_db()
        self.assertEqual((app.status, app.organization, app.decided_by), ("approved", org, self.admin))
        self.assertIsNotNone(app.decided_at)
        self.assertEqual(len(got.calls), 1)
        self.assertEqual((got.calls[0]["application"].pk, got.calls[0]["organization"], got.calls[0]["created"]),
                         (app.pk, org, True))

    def test_existing_ubn_links_without_creating(self):
        existing = Organization.objects.create(ubn="87654321", name="財團法人小小測試基金會（政府名冊）", city="新北市")
        app = make_app(self.user)
        with Catcher(org_application_approved) as got:
            org, created = applications.approve(app, self.admin)
        self.assertFalse(created)
        self.assertEqual(org.pk, existing.pk)
        self.assertEqual(Organization.objects.count(), 1)
        org.refresh_from_db()
        self.assertEqual((org.name, org.city), ("財團法人小小測試基金會（政府名冊）", "新北市"))  # 政府資料不被申請蓋掉
        self.assertFalse(OrgMission.objects.filter(organization=org).exists())
        self.assertTrue(OrgClaim.objects.filter(user=self.user, organization=org).exists())
        self.assertFalse(got.calls[0]["created"])

    def test_unverified_email_claim_waits_unless_admin_ticks(self):
        org, _ = applications.approve(make_app(self.user, email_verified=False), self.admin)
        claim = OrgClaim.objects.get(organization=org)
        self.assertEqual((claim.status, claim.method), (OrgClaim.Status.PENDING_REVIEW, OrgClaim.Method.MANUAL))
        self.assertIsNone(claim.decided_by)

        other = User.objects.create_user("hua", "hua@x.com", "pw")
        org2, _ = applications.approve(make_app(other, ubn="11223344", email_verified=False), self.admin,
                                       also_approve_claim=True)
        claim2 = OrgClaim.objects.get(organization=org2)
        self.assertEqual((claim2.status, claim2.method), (OrgClaim.Status.APPROVED, OrgClaim.Method.MANUAL))

    def test_existing_approved_claim_not_downgraded(self):
        org = Organization.objects.create(ubn="87654321", name="既有")
        OrgClaim.objects.create(user=self.user, organization=org, name="王小明", email="a@b.c",
                                method=OrgClaim.Method.DOMAIN, status=OrgClaim.Status.APPROVED)
        applications.approve(make_app(self.user, email_verified=False), self.admin)
        self.assertEqual(OrgClaim.objects.get().status, OrgClaim.Status.APPROVED)

    def test_optional_fields_empty(self):
        org, _ = applications.approve(make_app(self.user, intro="", report_url="", public_contact="hi@small.example.org",
                                               website=""), self.admin)
        self.assertEqual((org.phone, org.website), ("", ""))
        self.assertFalse(OrgMission.objects.filter(organization=org).exists())
        self.assertFalse(OrgSubmission.objects.exists())

    def test_cannot_decide_twice(self):
        app = make_app(self.user)
        applications.approve(app, self.admin)
        with self.assertRaises(applications.NotPending):
            applications.approve(app, self.admin)
        with self.assertRaises(applications.NotPending):
            applications.reject(app, self.admin, "原因")
        self.assertEqual(Organization.objects.count(), 1)

    def test_withdrawn_cannot_be_approved(self):
        app = make_app(self.user, status=OrgApplication.Status.WITHDRAWN)
        with self.assertRaises(applications.NotPending):
            applications.approve(app, self.admin)
        self.assertFalse(Organization.objects.exists())

    def test_applicant_data_not_in_public_api(self):
        org, _ = applications.approve(make_app(self.user), self.admin)
        body = self.client.get(f"/api/orgs/{org.ubn}").content.decode()
        self.assertIn("財團法人小小測試基金會", body)
        for secret in ("王小明", "ming@small.example.org"):
            self.assertNotIn(secret, body)


class RejectTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ming", "ming@x.com", "pw")
        self.admin = User.objects.create_superuser("root", "root@x.com", "pw-Strong-123")

    def test_reject_requires_reason_and_sends_signal(self):
        app = make_app(self.user)
        with self.assertRaises(ValueError):
            applications.reject(app, self.admin, "  ")
        with self.assertRaises(ValueError):
            applications.reject(app, self.admin, "字" * 301)
        with Catcher(org_application_rejected) as got:
            applications.reject(app, self.admin, "佐證看不到統編")
        app.refresh_from_db()
        self.assertEqual((app.status, app.reject_reason, app.decided_by), ("rejected", "佐證看不到統編", self.admin))
        self.assertEqual(got.calls[0]["application"].pk, app.pk)
        self.assertFalse(Organization.objects.exists())


class AdminTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ming", "ming@x.com", "pw")
        self.admin = User.objects.create_superuser("root", "root@x.com", "pw-Strong-123")
        self.client.force_login(self.admin)

    def url(self, app):
        return f"/admin/community/orgapplication/{app.pk}/change/"

    def post(self, app, **kw):
        data = {f: getattr(app, f) or "" for f in applications.EDITABLE_ORG_FIELDS}
        data.update({"decision": "save", "reject_reason": "", "common_reason": "", **kw})
        return self.client.post(self.url(app), data)

    def test_list_defaults_to_pending_oldest_first(self):
        a = make_app(self.user, ubn="11111111", name="甲協會")
        make_app(self.user, ubn="22222222", name="乙協會", status=OrgApplication.Status.REJECTED)
        c = make_app(self.user, ubn="33333333", name="丙協會")
        body = self.client.get("/admin/community/orgapplication/").content.decode()
        self.assertNotIn("乙協會", body)
        self.assertLess(body.index("甲協會"), body.index("丙協會"))
        self.assertIn("乙協會", self.client.get("/admin/community/orgapplication/?review=all").content.decode())
        self.assertIn("丙協會", self.client.get("/admin/community/orgapplication/?q=33333333").content.decode())
        del a, c

    def test_change_page_shows_check_links_and_duplicates(self):
        Organization.objects.create(ubn="99999999", name="財團法人小小測試基金會")
        app = make_app(self.user)
        body = self.client.get(self.url(app)).content.decode()
        self.assertIn("etax.nat.gov.tw", body)
        self.assertIn("貼上統編 87654321", body)
        self.assertIn("https://www.google.com/search?q=%2287654321%22", body)
        self.assertIn("https://gov.example.tw/notice/2", body)
        self.assertIn("99999999", body)  # 你可能在找
        self.assertIn('target="_blank"', body)

    def test_edit_keeps_original_then_approve_uses_edited_values(self):
        app = make_app(self.user)
        r = self.post(app, name="財團法人小小測試基金會（修正）", decision="approve")
        self.assertEqual(r.status_code, 302)
        app.refresh_from_db()
        self.assertEqual(app.original["name"], "財團法人小小測試基金會")
        org = Organization.objects.get(ubn="87654321")
        self.assertEqual(org.name, "財團法人小小測試基金會（修正）")
        log = LogEntry.objects.get(object_id=str(app.pk), change_message__contains="核准並建立組織頁")
        self.assertEqual(log.user, self.admin)

    def test_reject_needs_reason_common_reason_works(self):
        app = make_app(self.user)
        r = self.post(app, decision="reject")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "退回要寫原因")
        app.refresh_from_db()
        self.assertEqual(app.status, "pending")
        reason = applications.COMMON_REJECT_REASONS[1]
        r = self.post(app, decision="reject", common_reason=reason)
        self.assertEqual(r.status_code, 302)
        app.refresh_from_db()
        self.assertEqual((app.status, app.reject_reason), ("rejected", reason))
        self.assertTrue(LogEntry.objects.filter(object_id=str(app.pk), change_message__startswith="退回：").exists())

    def test_decided_application_is_read_only(self):
        app = make_app(self.user)
        applications.reject(app, self.admin, "原因")
        r = self.post(app, decision="approve", name="改名")
        app.refresh_from_db()
        self.assertEqual((app.status, app.name), ("rejected", "財團法人小小測試基金會"))
        self.assertFalse(Organization.objects.exists())
        self.assertNotContains(self.client.get(self.url(app)), 'name="decision"')
        del r

    def test_non_staff_cannot_open(self):
        self.client.force_login(self.user)
        r = self.client.get("/admin/community/orgapplication/")
        self.assertNotEqual(r.status_code, 200)
