"""申請收錄的進度頁 API 與結果通知信（LK-223）。

資料用 ORM 建，核准／退回用 community.signals 自己 send（審核動作是 LK-222 的）。
"""

from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from community.models import OrgApplication
from community.signals import org_application_approved, org_application_rejected
from orgs.models import Organization

SMTP = dict(EMAIL_HOST="smtp.example.com", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            DEFAULT_FROM_EMAIL="noreply@npofile.test", SITE_URL="https://npofile.test", ORG_APPLICATION_NOTIFY=True,
            REPORT_NOTIFY_EMAIL=["admin@example.com"])

FORM = {
    "name": "好好協會", "org_type": "assoc_corp", "authority": "內政部", "registration_no": "台內社字第1號",
    "founded_on": "2001-02-03", "address": "台北市中正區某路 1 號", "city": "臺北市", "website": "https://good.org.tw",
    "public_contact": "02-1234-5678", "intro": "我們幫助人", "report_url": "",
    "evidence_urls": ["https://good.org.tw/about"],
    "applicant_name": "王小明", "applicant_email": "staff@good.org.tw", "relation": "staff", "relation_note": "",
    "confirm": True,
}


def make_app(user, **kw):
    data = {k: v for k, v in FORM.items() if k not in ("founded_on", "confirm")}
    data.update(ubn="12345675", email_verified=True)
    data.update(kw)
    return OrgApplication.objects.create(user=user, **data)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.user = User.objects.create_user("u1", "u1@gmail.com")
        self.other = User.objects.create_user("u2", "u2@gmail.com")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def as_other(self):
        c = APIClient()
        c.force_authenticate(self.other)
        return c


class MineApiTests(Base):
    def test_login_required(self):
        self.assertIn(APIClient().get("/api/org-applications/mine").status_code, (401, 403))

    def test_lists_only_mine_newest_first_with_four_states(self):
        org = Organization.objects.create(ubn="11111111", name="已核准協會")
        make_app(self.user, ubn="11111111", name="已核准協會", status="approved", organization=org)
        make_app(self.user, ubn="22222222", name="退回協會", status="rejected", reject_reason="佐證網址打不開")
        make_app(self.user, ubn="33333333", name="撤回協會", status="withdrawn")
        make_app(self.user, ubn="44444444", name="審核中協會", email_verified=False, code_hash="x")
        make_app(self.other, ubn="55555555", name="別人的協會")

        rows = self.client.get("/api/org-applications/mine").json()["results"]
        self.assertEqual([r["name"] for r in rows], ["審核中協會", "撤回協會", "退回協會", "已核准協會"])
        pending, withdrawn, rejected, approved = rows
        self.assertTrue(pending["can_withdraw"] and pending["needs_verification"])
        self.assertFalse(withdrawn["can_withdraw"] or withdrawn["can_edit"])
        self.assertEqual(rejected["reject_reason"], "佐證網址打不開")
        self.assertTrue(rejected["can_edit"])
        self.assertEqual((approved["org_url"], approved["manage_url"]), ("/orgs/11111111", "/orgs/11111111/manage"))
        self.assertEqual(pending["reject_reason"], "")

    def test_me_flag_only_when_has_applications(self):
        self.assertFalse(self.client.get("/api/auth/me").json()["user"]["has_org_applications"])
        make_app(self.user)
        self.assertTrue(self.client.get("/api/auth/me").json()["user"]["has_org_applications"])

    def test_detail_only_mine(self):
        app = make_app(self.user)
        self.assertEqual(self.client.get(f"/api/org-applications/{app.pk}").json()["applicant_name"], "王小明")
        self.assertEqual(self.as_other().get(f"/api/org-applications/{app.pk}").status_code, 404)


class WithdrawTests(Base):
    def test_withdraw_pending_clears_personal_data(self):
        app = make_app(self.user)
        r = self.client.delete(f"/api/org-applications/{app.pk}")
        self.assertEqual(r.status_code, 200)
        app.refresh_from_db()
        self.assertEqual(app.status, "withdrawn")
        self.assertEqual((app.applicant_name, app.applicant_email, app.relation_note), ("", "", ""))

    def test_other_account_cannot_withdraw(self):
        app = make_app(self.user)
        self.assertEqual(self.as_other().delete(f"/api/org-applications/{app.pk}").status_code, 404)
        app.refresh_from_db()
        self.assertEqual(app.status, "pending")

    def test_only_pending_can_withdraw(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        self.assertEqual(self.client.delete(f"/api/org-applications/{app.pk}").status_code, 409)


class ResubmitTests(Base):
    def test_resubmit_same_row_back_to_pending_keeps_old_reason(self):
        app = make_app(self.user, status="rejected", reject_reason="佐證網址打不開", previous_reasons=["第一次的原因"])
        body = {**FORM, "evidence_urls": ["https://good.org.tw/new"], "ubn": "99999999"}
        r = self.client.patch(f"/api/org-applications/{app.pk}", body, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        app.refresh_from_db()
        self.assertEqual(app.status, "pending")
        self.assertEqual(app.ubn, "12345675")  # 統編不能改
        self.assertEqual(app.reject_reason, "")
        self.assertEqual(app.previous_reasons, ["第一次的原因", "佐證網址打不開"])
        self.assertEqual(app.evidence_urls, ["https://good.org.tw/new"])
        self.assertEqual(OrgApplication.objects.count(), 1)  # 同一筆，不新開
        self.assertTrue(app.email_verified)  # 信箱沒改，驗證保留

    def test_changing_email_needs_verification_again(self):
        app = make_app(self.user, status="rejected", reject_reason="x", code_hash="old")
        with override_settings(EMAIL_HOST=""):  # 沒設 SMTP：不寄碼，只清掉驗證
            self.client.patch(f"/api/org-applications/{app.pk}", {**FORM, "applicant_email": "new@good.org.tw"},
                              format="json")
        app.refresh_from_db()
        self.assertFalse(app.email_verified)
        self.assertEqual(app.code_hash, "")

    @override_settings(**SMTP)
    def test_changed_email_on_site_domain_gets_new_code(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        r = self.client.patch(f"/api/org-applications/{app.pk}", {**FORM, "applicant_email": "New@Good.org.tw"},
                              format="json")
        self.assertTrue(r.json()["needs_verification"])
        app.refresh_from_db()
        self.assertEqual(app.applicant_email, "new@good.org.tw")
        self.assertFalse(app.email_verified)
        self.assertTrue(app.code_hash)
        self.assertEqual([m.to for m in mail.outbox], [["new@good.org.tw"]])
        self.assertIn("驗證碼", mail.outbox[0].subject)

    @override_settings(**SMTP)
    def test_changed_email_off_domain_no_code(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        r = self.client.patch(f"/api/org-applications/{app.pk}", {**FORM, "applicant_email": "me@gmail.com"}, format="json")
        self.assertFalse(r.json()["needs_verification"])  # 免費信箱：不寄碼，等管理員核對
        self.assertEqual(mail.outbox, [])

    @override_settings(**SMTP)
    def test_changing_website_resets_verification(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        body = {**FORM, "website": "https://other.org.tw", "applicant_email": "staff@other.org.tw"}
        self.client.patch(f"/api/org-applications/{app.pk}", body, format="json")
        app.refresh_from_db()
        self.assertFalse(app.email_verified)

    @override_settings(**SMTP)
    def test_unchanged_verified_email_sends_nothing(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        self.client.patch(f"/api/org-applications/{app.pk}", FORM, format="json")
        self.assertEqual(mail.outbox, [])

    def test_original_snapshot_follows_resubmission(self):
        app = make_app(self.user, status="rejected", reject_reason="x", original={"name": "舊名協會"})
        self.client.patch(f"/api/org-applications/{app.pk}", {**FORM, "name": "新名協會"}, format="json")
        app.refresh_from_db()
        self.assertEqual((app.original["name"], app.original["ubn"]), ("新名協會", "12345675"))

    def test_other_account_rejected(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        self.assertEqual(self.as_other().patch(f"/api/org-applications/{app.pk}", FORM, format="json").status_code, 404)
        app.refresh_from_db()
        self.assertEqual(app.status, "rejected")

    def test_only_rejected_can_be_edited(self):
        for st in ("pending", "approved", "withdrawn"):
            app = make_app(self.user, ubn=f"1000000{'pawx'.index(st[0])}", status=st)
            self.assertEqual(self.client.patch(f"/api/org-applications/{app.pk}", FORM, format="json").status_code, 409, st)

    def test_blocked_when_someone_else_pending_same_ubn(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        make_app(self.other, status="pending")
        r = self.client.patch(f"/api/org-applications/{app.pk}", FORM, format="json")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "pending_exists"))

    def test_validation(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        url = f"/api/org-applications/{app.pk}"

        def bad(**kw):
            r = self.client.patch(url, {**FORM, **kw}, format="json")
            self.assertEqual(r.status_code, 400)
            return r.json()["error"]["fields"]

        self.assertIn("evidence_urls", bad(evidence_urls=[]))
        self.assertIn("evidence_urls", bad(evidence_urls=["https://a.tw", "https://b.tw", "https://c.tw", "https://d.tw"]))
        self.assertIn("name", bad(name="某某股份有限公司"))
        self.assertIn("website", bad(website="ftp://x.org"))
        self.assertIn("relation_note", bad(relation="other", relation_note=""))
        self.assertIn("confirm", bad(confirm=False))  # 同 LK-221 表單：要勾確認
        self.assertIn("city", bad(city="火星"))


@override_settings(**SMTP)
class NotifyTests(Base):
    def test_approved_mail(self):
        app = make_app(self.user)
        org = Organization.objects.create(ubn="12345675", name="好好協會")
        with self.captureOnCommitCallbacks(execute=True):
            org_application_approved.send(sender=OrgApplication, application=app, organization=org, created=True)
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.subject, "[NPOFile] 你的組織已收錄：好好協會")
        self.assertEqual(m.to, ["staff@good.org.tw"])
        self.assertEqual(m.from_email, "noreply@npofile.test")
        self.assertIn("https://npofile.test/orgs/12345675", m.body)
        self.assertIn("https://npofile.test/orgs/12345675/manage", m.body)

    def test_rejected_mail(self):
        app = make_app(self.user, status="rejected", reject_reason="佐證網址打不開")
        with self.captureOnCommitCallbacks(execute=True):
            org_application_rejected.send(sender=OrgApplication, application=app)
        m = mail.outbox[0]
        self.assertEqual(m.subject, "[NPOFile] 收錄申請需要補正：好好協會")
        self.assertIn("佐證網址打不開", m.body)
        self.assertIn("https://npofile.test/orgs/apply/mine", m.body)
        self.assertNotIn("admin@example.com", m.to)

    @override_settings(ORG_APPLICATION_NOTIFY=False)
    def test_switch_off(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        with self.captureOnCommitCallbacks(execute=True):
            org_application_rejected.send(sender=OrgApplication, application=app)
        self.assertEqual(mail.outbox, [])

    @override_settings(EMAIL_HOST="")
    def test_no_smtp_no_mail(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        with self.captureOnCommitCallbacks(execute=True):
            org_application_rejected.send(sender=OrgApplication, application=app)
        self.assertEqual(mail.outbox, [])

    def test_send_failure_does_not_break_review(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=OSError("smtp down")), \
                self.assertLogs("community.application_progress", "ERROR"), \
                self.captureOnCommitCallbacks(execute=True):
            org_application_rejected.send(sender=OrgApplication, application=app)  # 不能丟例外

    def test_receiver_bug_does_not_break_review(self):
        with self.assertLogs("community.application_progress", "ERROR"):
            org_application_approved.send(sender=OrgApplication, application=None, organization=None, created=True)

    def test_not_sent_when_review_rolls_back(self):
        app = make_app(self.user, status="rejected", reject_reason="x")
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            org_application_rejected.send(sender=OrgApplication, application=app)
        self.assertEqual(len(callbacks), 1)  # 等審核交易提交才寄
        self.assertEqual(mail.outbox, [])

    def test_admin_report_mail_unchanged(self):
        """W2：資料回報的管理員通知信照常寄到 REPORT_NOTIFY_EMAIL。"""
        Organization.objects.create(ubn="87654321", name="回報協會")
        r = APIClient().post("/api/reports", {"ubn": "87654321", "kind": "wrong", "message": "第三年的捐款金額跟官網公布的不一樣"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.content)
        self.assertEqual(mail.outbox[-1].to, ["admin@example.com"])
