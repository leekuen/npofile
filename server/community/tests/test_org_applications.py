"""申請收錄（LK-221）：統編預查、送出驗證、限次、官網網域信箱驗證碼、管理員通知、只看得到自己的、過期刪除。"""

import re
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from npofile_crawler import sitewatch
from rest_framework.test import APIClient

from community import applications
from community.models import DonorProfile, GoogleAccount, OrgApplication
from crawling import site_watch
from orgs.models import Organization

SMTP = dict(EMAIL_HOST="smtp.example.com", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            REPORT_NOTIFY_EMAIL=["admin@example.com"])

# 檢查碼正確的統編
UBN_A, UBN_B, UBN_C, UBN_D, UBN_E = "12345670", "12345671", "12345675", "12345676", "12345681"


def make_user(name="u1", *, google=True, profile=True):
    user = get_user_model().objects.create_user(name, f"{name}@gmail.com")
    if google:
        GoogleAccount.objects.create(user=user, sub=f"sub-{name}", email=user.email)
    if profile:
        DonorProfile.objects.create(user=user, display_name=name)
    return user


def form(**over):
    data = {
        "ubn": UBN_A, "name": "財團法人好好基金會", "org_type": "foundation", "authority": "衛生福利部",
        "registration_no": "衛部救字第 1234 號", "founded_on": "2001-05-01", "address": "臺北市中正區某路 1 號",
        "city": "臺北市", "website": "https://www.good.org.tw", "public_contact": "02-1234-5678",
        "intro": "照顧弱勢家庭", "report_url": "", "evidence_urls": ["https://www.good.org.tw/about", ""],
        "applicant_name": "王小明", "applicant_email": "staff@good.org.tw", "relation": "staff",
        "relation_note": "", "confirm": True,
    }
    data.update(over)
    return data


class UbnChecksumTests(TestCase):
    def test_known_numbers(self):
        for ubn in ("04595257", "22099131", UBN_A, UBN_B):
            self.assertTrue(applications.ubn_checksum_ok(ubn), ubn)
        for ubn in ("12345678", "04595258", "1234567", "abcdefgh", ""):
            self.assertFalse(applications.ubn_checksum_ok(ubn), ubn)

    def test_seventh_digit_seven(self):
        # 第 7 位是 7：總和加 1 能被 5 整除也算（10458575 是財政部舉的例子）
        self.assertTrue(applications.ubn_checksum_ok("10458575"))

    def test_normalize(self):
        self.assertEqual(applications.normalize_ubn(" 1234-5670 "), UBN_A)


class PrecheckTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def get(self, ubn, client=None):
        return (client or self.client).get("/api/org-applications/precheck", {"ubn": ubn})

    def test_requires_login(self):
        self.assertIn(self.get(UBN_A, APIClient()).status_code, (401, 403))

    def test_four_results(self):
        Organization.objects.create(ubn=UBN_B, name="已收錄協會")
        OrgApplication.objects.create(user=make_user("other"), ubn=UBN_C, name="別人申請的", org_type="other",
                                      authority="x", registration_no="x", address="x", city="臺北市",
                                      evidence_urls=["https://x.tw"], applicant_name="祕密申請人",
                                      applicant_email="secret@x.tw", relation="staff")
        self.assertEqual(self.get("1234 5670").json(), {"ubn": UBN_A, "result": "available"})
        listed = self.get(UBN_B).json()
        self.assertEqual(listed["result"], "listed")
        self.assertEqual(listed["org"], {"ubn": UBN_B, "name": "已收錄協會"})
        pending = self.get(UBN_C).json()
        self.assertEqual(pending, {"ubn": UBN_C, "result": "pending"})  # 不透露申請人與內容
        self.assertNotIn("祕密", str(pending))
        self.assertEqual(self.get("12345678").json()["result"], "checksum")
        self.assertEqual(self.get("1234").json()["result"], "format")

    def test_rejected_application_does_not_block(self):
        OrgApplication.objects.create(user=self.user, ubn=UBN_C, name="退回的", org_type="other", authority="x",
                                      registration_no="x", address="x", city="臺北市", evidence_urls=["https://x.tw"],
                                      applicant_name="a", applicant_email="a@x.tw", relation="staff",
                                      status=OrgApplication.Status.REJECTED)
        self.assertEqual(self.get(UBN_C).json()["result"], "available")


class CreateTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def post(self, client=None, **over):
        return (client or self.client).post("/api/org-applications", form(**over), format="json")

    def sent_code(self):
        return re.search(r"\b(\d{6})\b", mail.outbox[0].body).group(1)

    def test_requires_login_google_and_display_name(self):
        self.assertIn(self.post(APIClient()).status_code, (401, 403))
        for user in (make_user("nog", google=False), make_user("nop", profile=False)):
            c = APIClient()
            c.force_authenticate(user)
            self.assertEqual(self.post(c).status_code, 403)
        self.assertFalse(OrgApplication.objects.exists())

    def test_creates_pending_with_snapshot(self):
        r = self.post(ubn="1234-5670")
        self.assertEqual(r.status_code, 201, r.content)
        app = OrgApplication.objects.get()
        self.assertEqual(app.user, self.user)
        self.assertEqual(app.status, OrgApplication.Status.PENDING)
        self.assertEqual(app.ubn, UBN_A)
        self.assertEqual(app.evidence_urls, ["https://www.good.org.tw/about"])
        self.assertEqual(app.original["name"], "財團法人好好基金會")
        self.assertEqual(app.original["founded_on"], "2001-05-01")
        self.assertEqual(app.original["evidence_urls"], ["https://www.good.org.tw/about"])
        self.assertNotIn("applicant_name", app.original)
        body = r.json()
        self.assertEqual(body["status"], "pending")
        self.assertNotIn("code_hash", body)

    def test_validation_errors(self):
        cases = {
            "ubn": dict(ubn="12345678"),
            "name": dict(name="某某股份有限公司"),
            "city": dict(city="火星"),
            "website": dict(website="ftp://good.org.tw"),
            "evidence_urls": dict(evidence_urls=["", " "]),
            "confirm": dict(confirm=False),
            "relation_note": dict(relation="other", relation_note=""),
            "founded_on": dict(founded_on=(timezone.localdate() + timedelta(days=1)).isoformat()),
            "applicant_email": dict(applicant_email="not-an-email"),
        }
        for field, over in cases.items():
            r = self.post(**over)
            self.assertEqual(r.status_code, 400, field)
            self.assertIn(field, r.json()["error"]["fields"], field)
        self.assertIn("公司行號", self.post(name="某某股份有限公司").json()["error"]["fields"]["name"][0])
        self.assertIn("最多 3 個", self.post(evidence_urls=[f"https://x.tw/{i}" for i in range(4)]).json()["error"]["fields"]["evidence_urls"][0])
        self.assertFalse(OrgApplication.objects.exists())

    def test_listed_or_pending_ubn_rejected(self):
        Organization.objects.create(ubn=UBN_B, name="已收錄")
        self.assertEqual(self.post(ubn=UBN_B).json()["error"]["code"], "listed")
        self.assertEqual(self.post().status_code, 201)
        other = APIClient()
        other.force_authenticate(make_user("u2"))
        r = self.post(other)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "pending")

    def test_daily_limit_three(self):
        for ubn in (UBN_A, UBN_B, UBN_C):
            self.assertEqual(self.post(ubn=ubn).status_code, 201)
        r = self.post(ubn=UBN_D)
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.json()["error"]["code"], "daily_limit")
        # 隔天又可以
        OrgApplication.objects.update(created_at=timezone.now() - timedelta(days=1))
        self.assertEqual(self.post(ubn=UBN_D).status_code, 201)

    @override_settings(**SMTP)
    def test_domain_email_gets_code_and_admin_notified(self):
        r = self.post()
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.json()["code_pending"])
        self.assertEqual(mail.outbox[0].to, ["staff@good.org.tw"])
        self.assertEqual(mail.outbox[1].to, ["admin@example.com"])
        self.assertIn("/admin/community/orgapplication/", mail.outbox[1].body)
        app_id = r.json()["id"]
        r = self.client.post(f"/api/org-applications/{app_id}/verify", {"code": self.sent_code()}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["email_verified"])
        self.assertFalse(r.json()["code_pending"])
        self.assertTrue(OrgApplication.objects.get().email_verified)

    @override_settings(**SMTP)
    def test_site_check_does_not_change_applications(self):
        """LK-319 只改站上既有組織的認領，申請收錄的驗證碼照舊。"""
        other = Organization.objects.create(ubn=UBN_B, name="別的組織", website="https://www.good.org.tw")
        site_watch.apply_result(other.pk, other.website, sitewatch.Verdict("dns", "原因", "", "", False))
        self.assertTrue(self.post().json()["code_pending"])

    @override_settings(**SMTP)
    def test_free_mail_not_verified_but_submitted(self):
        r = self.post(applicant_email="someone@gmail.com", website="https://gmail.com")
        self.assertEqual(r.status_code, 201)
        self.assertFalse(r.json()["code_pending"])
        self.assertFalse(OrgApplication.objects.get().email_verified)
        self.assertEqual([m.to for m in mail.outbox], [["admin@example.com"]])
        self.assertIn("未驗證", mail.outbox[0].body)

    def test_no_smtp_no_mail_no_code(self):
        r = self.post()
        self.assertEqual(r.status_code, 201)
        self.assertFalse(r.json()["code_pending"])
        self.assertEqual(mail.outbox, [])

    @override_settings(**SMTP)
    def test_wrong_code_five_times_expire_and_resend_wait(self):
        app_id = self.post().json()["id"]
        good = self.sent_code()
        wrong = "000000" if good != "000000" else "111111"
        url = f"/api/org-applications/{app_id}"
        for _ in range(5):
            self.assertEqual(self.client.post(url + "/verify", {"code": wrong}, format="json").status_code, 400)
        r = self.client.post(url + "/verify", {"code": good}, format="json")
        self.assertIn("錯太多次", r.json()["error"]["message"])
        self.assertEqual(self.client.post(url + "/resend").status_code, 429)  # 60 秒內
        OrgApplication.objects.update(code_sent_at=timezone.now() - timedelta(seconds=61))
        self.assertEqual(self.client.post(url + "/resend").status_code, 200)
        new_code = re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)
        OrgApplication.objects.update(code_sent_at=timezone.now() - timedelta(minutes=31))
        r = self.client.post(url + "/verify", {"code": new_code}, format="json")
        self.assertIn("過期", r.json()["error"]["message"])

    @override_settings(**SMTP)
    def test_claim_code_does_not_work_for_application(self):
        """認領與申請的 id 會重號：同一組數字的雜湊不能互通。"""
        from community import claims

        app = OrgApplication.objects.get(pk=self.post().json()["id"])
        self.assertNotEqual(applications._hash(app, "123456"), claims.code_hash(str(app.pk), "123456"))

    @override_settings(**SMTP)
    def test_other_user_cannot_touch_application(self):
        app_id = self.post().json()["id"]
        other = APIClient()
        other.force_authenticate(make_user("u2"))
        for path in ("verify", "resend"):
            r = other.post(f"/api/org-applications/{app_id}/{path}", {"code": self.sent_code()}, format="json")
            self.assertEqual(r.status_code, 404, path)
            self.assertNotIn("王小明", r.content.decode())
        self.assertIn(APIClient().post(f"/api/org-applications/{app_id}/verify", {"code": "1"}).status_code, (401, 403))
        self.assertFalse(OrgApplication.objects.get().email_verified)

    def test_applicant_data_not_in_public_api(self):
        self.post()
        for path in ("/api/v1/organizations?q=好好", "/api/orgs?q=好好", f"/api/orgs/{UBN_A}"):
            r = APIClient().get(path)
            self.assertNotIn("王小明", r.content.decode(), path)
            self.assertNotIn("staff@good.org.tw", r.content.decode(), path)


class PruneTests(TestCase):
    def test_prune_old_rejected_and_withdrawn_only(self):
        user = make_user()
        base = dict(user=user, name="x", org_type="other", authority="x", registration_no="x", address="x",
                    city="臺北市", evidence_urls=["https://x.tw"], applicant_name="a", applicant_email="a@x.tw",
                    relation="staff")
        old = timezone.now() - timedelta(days=181)
        keep_pending = OrgApplication.objects.create(ubn=UBN_A, **base)
        keep_recent = OrgApplication.objects.create(ubn=UBN_B, status="rejected", **base)
        gone_rejected = OrgApplication.objects.create(ubn=UBN_C, status="rejected", **base)
        gone_withdrawn = OrgApplication.objects.create(ubn=UBN_D, status="withdrawn", **base)
        keep_approved = OrgApplication.objects.create(ubn=UBN_E, status="approved", **base)
        OrgApplication.objects.filter(pk__in=[keep_pending.pk, gone_rejected.pk, gone_withdrawn.pk,
                                              keep_approved.pk]).update(updated_at=old)
        call_command("prune_org_applications", stdout=StringIO())
        self.assertEqual(set(OrgApplication.objects.values_list("pk", flat=True)),
                         {keep_pending.pk, keep_recent.pk, keep_approved.pk})
