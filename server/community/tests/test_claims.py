"""組織認領（LK-193）：信箱網域判斷、驗證碼、人工核准、撤銷、只看得到自己的。"""

import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from npofile_crawler import sitewatch
from rest_framework.test import APIClient

from community import claims
from community.models import OrgClaim
from crawling import site_watch
from crawling.models import OrgSiteWatch
from orgs.models import Organization

SMTP = dict(EMAIL_HOST="smtp.example.com", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            REPORT_NOTIFY_EMAIL=["admin@example.com"])


class DomainRuleTests(TestCase):
    def test_same_domain_and_subdomain(self):
        self.assertTrue(claims.email_matches_site("a@abc.org.tw", "https://www.abc.org.tw/about"))
        self.assertTrue(claims.email_matches_site("a@mail.abc.org.tw", "http://abc.org.tw"))
        self.assertTrue(claims.email_matches_site("A@ABC.ORG.TW", "https://abc.org.tw"))

    def test_other_domain_or_lookalike(self):
        self.assertFalse(claims.email_matches_site("a@xabc.org.tw", "https://abc.org.tw"))
        self.assertFalse(claims.email_matches_site("a@abc.org.tw.evil.com", "https://abc.org.tw"))
        self.assertFalse(claims.email_matches_site("a@other.org.tw", "https://abc.org.tw"))

    def test_shared_platform_and_free_mail_never_count(self):
        self.assertEqual(claims.site_domain("https://www.facebook.com/abc"), "")
        self.assertFalse(claims.email_matches_site("a@facebook.com", "https://www.facebook.com/abc"))
        self.assertFalse(claims.email_matches_site("a@sites.google.com", "https://sites.google.com/view/abc"))
        self.assertFalse(claims.email_matches_site("a@gmail.com", "https://gmail.com"))
        self.assertFalse(claims.email_matches_site("a@abc.org.tw", ""))

    def test_more_shared_platforms(self):
        """LK-203 補的架站平台與短網址：網域不是組織的。"""
        for site in ("https://lihi1.com/abc", "https://abc.mystrikingly.com", "https://abc.jimdosite.com",
                     "https://abc.netlify.app", "https://portaly.cc/abc"):
            self.assertEqual(claims.site_domain(site), "", site)
        self.assertTrue(claims.email_matches_site("a@abc.org.tw", "https://www.abc.org.tw"))


def verdict(kind):
    return sitewatch.Verdict(kind, "原因", "標題", "https://www.good.org.tw/", kind == "ok")


class ClaimBase(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(ubn="12345678", name="好好基金會", website="https://www.good.org.tw",
                                               phone="02-1234-5678")
        self.user = get_user_model().objects.create_user("u1", "u1@gmail.com")
        self.client = APIClient(enforce_csrf_checks=False)
        self.client.force_authenticate(self.user)
        self.url = "/api/orgs/12345678/claim"

    def apply(self, email="staff@good.org.tw", name="王小明", client=None):
        return (client or self.client).post(self.url, {"name": name, "email": email}, format="json")

    def sent_code(self):
        return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)


class ClaimApiTests(ClaimBase):
    def test_requires_login(self):
        anon = APIClient()
        self.assertIn(anon.get(self.url).status_code, (401, 403))
        self.assertIn(anon.post(self.url, {"name": "x", "email": "a@good.org.tw"}, format="json").status_code, (401, 403))

    def test_unknown_org_404(self):
        self.assertEqual(self.client.get("/api/orgs/99999999/claim").status_code, 404)

    @override_settings(**SMTP)
    def test_domain_email_gets_code_and_approves(self):
        r = self.apply()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["claim"]["status"], "pending_code")
        self.assertNotIn("code_hash", r.json()["claim"])
        self.assertEqual(mail.outbox[-1].to, ["staff@good.org.tw"])
        self.assertFalse(claims.can_manage(self.user, self.org))
        r = self.client.post(self.url + "/verify", {"code": self.sent_code()}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["claim"]["status"], "approved")
        self.assertTrue(claims.can_manage(self.user, self.org))

    @override_settings(**SMTP)
    def test_wrong_code_five_times_then_must_resend(self):
        self.apply()
        good = self.sent_code()
        wrong = "000000" if good != "000000" else "111111"
        for _ in range(5):
            r = self.client.post(self.url + "/verify", {"code": wrong}, format="json")
            self.assertEqual(r.status_code, 400)
        r = self.client.post(self.url + "/verify", {"code": good}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("錯太多次", r.json()["error"]["message"])
        self.assertFalse(claims.can_manage(self.user, self.org))

    @override_settings(**SMTP)
    def test_code_expires(self):
        self.apply()
        OrgClaim.objects.update(code_sent_at=timezone.now() - timedelta(minutes=31))
        r = self.client.post(self.url + "/verify", {"code": self.sent_code()}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("過期", r.json()["error"]["message"])

    @override_settings(**SMTP)
    def test_resend_waits_60_seconds(self):
        self.apply()
        r = self.apply()
        self.assertEqual(r.status_code, 429)
        OrgClaim.objects.update(code_sent_at=timezone.now() - timedelta(seconds=61))
        self.assertEqual(self.apply().status_code, 201)
        self.assertEqual(len([m for m in mail.outbox if m.to == ["staff@good.org.tw"]]), 2)

    @override_settings(**SMTP)
    def test_other_email_goes_to_manual_review_and_notifies_admin(self):
        r = self.apply(email="someone@gmail.com")
        self.assertEqual(r.json()["claim"]["status"], "pending_review")
        self.assertEqual(mail.outbox[-1].to, ["admin@example.com"])
        self.assertIn("02-1234-5678", mail.outbox[-1].body)

    @override_settings(**SMTP)
    def test_resubmitting_same_manual_claim_notifies_admin_once(self):
        """LK-203：同一筆人工確認的申請反覆重送，管理員只收第一封；改了信箱才再寄。"""
        for _ in range(4):
            self.assertEqual(self.apply(email="someone@gmail.com").status_code, 201)
        admin_mails = lambda: [m for m in mail.outbox if m.to == ["admin@example.com"]]
        self.assertEqual(len(admin_mails()), 1)
        self.apply(email="other@gmail.com")
        self.assertEqual(len(admin_mails()), 2)

    @override_settings(**SMTP)
    def test_admin_notify_daily_cap(self):
        """LK-203：全站每天最多 ADMIN_NOTIFY_PER_DAY 封管理員通知，超過不寄、申請照樣成立。"""
        with mock.patch.object(claims, "ADMIN_NOTIFY_PER_DAY", 2):
            for i in range(4):
                org = Organization.objects.create(ubn=f"8765432{i}", name=f"組織{i}")
                r = self.client.post(f"/api/orgs/{org.ubn}/claim", {"name": "王小明", "email": f"x{i}@gmail.com"},
                                     format="json")
                self.assertEqual(r.json()["claim"]["status"], "pending_review")
        self.assertEqual(len([m for m in mail.outbox if m.to == ["admin@example.com"]]), 2)
        self.assertEqual(OrgClaim.objects.filter(status=OrgClaim.Status.PENDING_REVIEW).count(), 4)

    @override_settings(EMAIL_HOST="", REPORT_NOTIFY_EMAIL=[])
    def test_no_smtp_falls_back_to_manual_review(self):
        r = self.apply()
        self.assertEqual(r.json()["claim"]["status"], "pending_review")
        self.assertFalse(r.json()["mail_enabled"])

    @override_settings(**SMTP)
    def test_send_failure_falls_back_to_manual_review(self):
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=OSError("smtp down")):
            r = self.apply()
        self.assertEqual(r.json()["claim"]["status"], "pending_review")
        self.assertEqual(OrgClaim.objects.get().method, "manual")

    def test_revoke_takes_effect_and_shows_reason(self):
        OrgClaim.objects.create(user=self.user, organization=self.org, name="王", email="a@gmail.com",
                                method="manual", status="approved")
        self.assertTrue(claims.can_manage(self.user, self.org))
        OrgClaim.objects.update(status="revoked", reason="已離職")
        self.assertFalse(claims.can_manage(self.user, self.org))
        self.assertEqual(self.client.get(self.url).json()["claim"]["reason"], "已離職")

    def test_withdraw_deletes_personal_data(self):
        self.apply(email="a@gmail.com")
        r = self.client.delete(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["claim"])
        self.assertFalse(OrgClaim.objects.exists())

    def test_others_cannot_see_my_claim(self):
        self.apply(email="a@gmail.com")
        other = get_user_model().objects.create_user("u2", "u2@gmail.com")
        c2 = APIClient()
        c2.force_authenticate(other)
        self.assertIsNone(c2.get(self.url).json()["claim"])
        # 組織頁 API 不帶任何認領資料
        body = APIClient().get("/api/orgs/12345678").content.decode()
        self.assertNotIn("a@gmail.com", body)
        self.assertNotIn("王小明", body)

    def test_staff_can_manage_any_org(self):
        admin = get_user_model().objects.create_user("adm", "adm@x.com", is_staff=True)
        self.assertTrue(claims.can_manage(admin, self.org))

    def test_validation(self):
        r = self.apply(name="", email="not-an-email")
        self.assertEqual(r.status_code, 400)
        r = self.apply(name="名" * 31)
        self.assertEqual(r.status_code, 400)


@override_settings(**SMTP)
class SiteCheckTests(ClaimBase):
    """官網檢查有問題的組織暫停認領（LK-319）。"""

    def check(self, kind, days=0):
        site_watch.apply_result(self.org.pk, self.org.website, verdict(kind), timezone.now() + timedelta(days=days))

    def confirm(self):
        self.check("suspect")
        self.assertEqual(site_watch.confirm(OrgSiteWatch.objects.get()), "")

    def state(self):
        return self.client.get(self.url).json()

    def verify(self, code):
        return self.client.post(self.url + "/verify", {"code": code}, format="json")

    def assert_closed(self, why):
        """頁面拿到暫停；直接打介面也送不出去：什麼都不存、誰都不通知。"""
        self.assertTrue(self.state()["paused"], why)
        for email in ("staff@good.org.tw", "someone@gmail.com"):
            r = self.client.post(self.url, {"name": "王小明", "email": email}, format="json")
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "claim_paused"), why)
        self.assertFalse(OrgClaim.objects.exists(), why)
        self.assertEqual(mail.outbox, [], why)

    def test_every_problem_closes_claims(self):
        for kind in ("dns", "review", "suspect"):
            self.check(kind)
            self.assert_closed(kind)
            OrgSiteWatch.objects.all().delete()

    def test_confirmed_closes_claims_until_other_domain(self):
        self.confirm()
        self.assert_closed("官網清空")
        Organization.objects.update(website="http://good.org.tw/index.php")
        self.assert_closed("同一個網域填回來")
        Organization.objects.update(website="https://www.new.org.tw")
        self.assertFalse(self.state()["paused"])
        self.assertEqual(self.apply().json()["claim"]["status"], "pending_review", "舊網域的信箱不再寄驗證碼")
        OrgClaim.objects.all().delete()
        r = self.client.post(self.url, {"name": "王小明", "email": "a@new.org.tw"}, format="json")
        self.assertEqual(r.json()["claim"]["status"], "pending_code")

    def test_restored_follows_the_check(self):
        self.confirm()
        self.assertEqual(site_watch.restore(OrgSiteWatch.objects.get()), "")
        self.assert_closed("復原後回到等管理員決定")
        self.assertEqual(site_watch.clear(OrgSiteWatch.objects.get()), "")
        self.assertFalse(self.state()["paused"])

    def test_closed_after_code_sent(self):
        for how in ("dns", "suspect", "confirm"):
            OrgClaim.objects.all().delete()
            OrgSiteWatch.objects.all().delete()
            Organization.objects.update(website="https://www.good.org.tw")
            cache.clear()
            self.assertEqual(self.apply().json()["claim"]["status"], "pending_code", how)
            code = self.sent_code()
            self.confirm() if how == "confirm" else self.check(how)
            sent = len(mail.outbox)
            r = self.verify(code)
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "claim_paused"), how)
            self.assertEqual(self.apply().status_code, 409, "也不能重寄")
            self.assertEqual((OrgClaim.objects.get().status, len(mail.outbox)), ("pending_code", sent), how)
            self.assertFalse(claims.can_manage(self.user, self.org), how)

    def test_code_for_old_website_does_not_approve(self):
        """寄出驗證碼之後官網換成別的網域：舊網域信箱的驗證碼不能核准，改成等管理員確認。"""
        self.apply()
        code = self.sent_code()
        self.confirm()
        Organization.objects.update(website="https://www.new.org.tw")
        self.assertEqual(self.verify(code).json()["claim"]["status"], "pending_review")
        self.assertEqual(self.verify(code).status_code, 400)
        self.assertFalse(claims.can_manage(self.user, self.org))
        self.assertEqual(len([m for m in mail.outbox if m.to == ["admin@example.com"]]), 1)

    def test_opens_again_by_itself(self):
        self.check("dns")
        self.assertTrue(self.state()["paused"])
        self.check("ok", 7)
        self.assertFalse(self.state()["paused"])
        self.check("review", 14)
        self.assertTrue(self.state()["paused"])
        self.assertEqual(site_watch.clear(OrgSiteWatch.objects.get()), "")
        self.assertEqual(self.apply().json()["claim"]["status"], "pending_code")
        self.assertEqual(self.verify(self.sent_code()).json()["claim"]["status"], "approved")

    def test_approved_and_pending_are_untouched(self):
        self.apply()
        self.verify(self.sent_code())
        self.check("dns")
        self.assertEqual(self.state()["claim"]["status"], "approved")
        self.assertEqual(self.apply().json()["claim"]["status"], "approved")
        self.assertTrue(claims.can_manage(self.user, self.org))
        OrgClaim.objects.update(status="pending_review", method="manual")
        self.assertEqual(self.apply().status_code, 409)
        self.assertEqual(self.state()["claim"]["status"], "pending_review", "等審核的不改狀態")
        self.assertIsNone(self.client.delete(self.url).json()["claim"], "可以撤回")

    def test_never_had_own_site_is_unchanged(self):
        for site in ("", "https://www.facebook.com/abc"):
            OrgClaim.objects.all().delete()
            Organization.objects.update(website=site)
            self.assertEqual((self.state()["paused"], self.state()["domain"]), (False, ""), site)
            self.assertEqual(self.apply().json()["claim"]["status"], "pending_review", site)


class ClaimAdminTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn="12345678", name="好好基金會", phone="02-1234-5678")
        self.admin = get_user_model().objects.create_superuser("root", "root@x.com", "pw-Strong-123")
        self.client.force_login(self.admin)
        applicant = get_user_model().objects.create_user("u1", "u1@gmail.com")
        self.claim = OrgClaim.objects.create(user=applicant, organization=self.org, name="王小明", email="a@gmail.com",
                                             method="manual", status="pending_review")
        self.change = f"/admin/community/orgclaim/{self.claim.pk}/change/"

    def test_changelist_and_change_page_show_contact(self):
        self.assertEqual(self.client.get("/admin/community/orgclaim/").status_code, 200)
        r = self.client.get(self.change)
        self.assertContains(r, "02-1234-5678")

    def test_paused_is_shown_on_change_page(self):
        """暫停之前就送出的申請（LK-319）：單筆頁看得出來現在暫停，也看得到原因。"""
        site = "https://www.good.org.tw"
        Organization.objects.update(website=site)
        self.assertNotContains(self.client.get(self.change), "暫停認領")
        site_watch.apply_result(self.org.pk, site, verdict("dns"))
        self.assertContains(self.client.get(self.change), "目前暫停認領（官網檢查：網域查不到）")

    def test_reject_requires_reason_and_records_admin(self):
        r = self.client.post(self.change, {"status": "rejected", "reason": ""})
        self.assertEqual(r.status_code, 200)  # 表單錯誤，留在原頁
        self.claim.refresh_from_db()
        self.assertEqual(self.claim.status, "pending_review")
        self.client.post(self.change, {"status": "rejected", "reason": "電話確認不是承辦人"})
        self.claim.refresh_from_db()
        self.assertEqual((self.claim.status, self.claim.decided_by), ("rejected", self.admin))

    def test_bulk_approve(self):
        self.client.post("/admin/community/orgclaim/", {"action": "approve_selected", "_selected_action": [self.claim.pk]})
        self.claim.refresh_from_db()
        self.assertEqual(self.claim.status, "approved")
        self.assertTrue(claims.can_manage(self.claim.user, self.org))
