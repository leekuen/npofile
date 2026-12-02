from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from community.models import Comment, DonorProfile
from orgs.models import Organization

from .google_tokens import CLIENT_ID, google_keys, make_token

PW = "Str0ng-pass-9"


class AuthFlowMixin:
    """LK-163：捐款人一律用 Google 帳號登入（測試用自己簽的 token，見 google_tokens.py）。"""

    def setUp(self):
        super().setUp()
        cache.clear()
        for ctx in (self.settings(GOOGLE_CLIENT_ID=CLIENT_ID), google_keys()):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__, None, None, None)

    def google(self, client, token=None, **claims):
        return client.post("/api/auth/google", {"credential": token or make_token(**claims)}, format="json")

    def register(self, client, email="donor@example.com", name="小明"):
        """Google 登入＋設定顯示名稱（取代 LK-04 的 Email 註冊）。"""
        r = self.google(client, sub=f"sub-{email}", email=email)
        assert r.status_code == 200, r.content
        return client.post("/api/auth/profile", {"display_name": name}, format="json")


class GoogleLoginTests(AuthFlowMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.User = get_user_model()

    def test_first_login_creates_account_and_asks_display_name(self):
        r = self.google(self.client)
        self.assertEqual(r.status_code, 200)
        user = r.json()["user"]
        self.assertEqual(user["email"], "donor@example.com")
        self.assertTrue(user["google"])
        self.assertTrue(user["needs_display_name"])
        self.assertEqual(user["suggested_name"], "王小明")
        u = self.User.objects.get(username="donor@example.com")
        self.assertFalse(u.has_usable_password())
        self.assertEqual(u.google_account.sub, "google-sub-1")
        # 還沒設顯示名稱不能留言
        Organization.objects.create(ubn="12345678", name="甲協會")
        r = self.client.post("/api/orgs/12345678/comments", {"body": "你好"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"]["message"], "請先設定顯示名稱")

    def test_set_display_name_then_not_asked_again(self):
        self.google(self.client)
        r = self.client.post("/api/auth/profile", {"display_name": "  小明  "}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["user"]["display_name"], "小明")
        self.assertFalse(r.json()["user"]["needs_display_name"])
        self.client.post("/api/auth/logout")
        again = self.google(self.client).json()["user"]
        self.assertEqual((again["display_name"], again["needs_display_name"]), ("小明", False))
        self.assertEqual(self.User.objects.count(), 1)

    def test_display_name_length(self):
        self.google(self.client)
        self.assertEqual(self.client.post("/api/auth/profile", {"display_name": "   "}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/auth/profile", {"display_name": "字" * 31}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/auth/profile", {"display_name": "字" * 30}, format="json").status_code, 200)
        self.assertEqual(APIClient().post("/api/auth/profile", {"display_name": "x"}, format="json").status_code, 403)

    def test_rejects_bad_tokens(self):
        cases = {
            "forged": make_token(forged=True),
            "expired": make_token(iat=1_600_000_000, exp=1_600_003_600),
            "other_aud": make_token(aud="someone-else.apps.googleusercontent.com"),
            "other_iss": make_token(iss="https://evil.example.com"),
            "garbage": "not-a-jwt",
        }
        for name, token in cases.items():
            with self.subTest(name):
                r = self.google(APIClient(), token=token)
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.json()["error"]["code"], "invalid_token")
        r = self.client.post("/api/auth/google", {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(self.User.objects.exists())

    def test_rejects_unverified_email(self):
        r = self.google(self.client, email_verified=False)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "email_unverified"))
        self.assertFalse(self.User.objects.exists())

    def test_binds_old_email_account_keeps_comments(self):
        old = self.User.objects.create_user(username="old@example.com", email="old@example.com", password=PW)
        DonorProfile.objects.create(user=old, display_name="老朋友")
        org = Organization.objects.create(ubn="12345678", name="甲協會")
        Comment.objects.create(organization=org, author=old, body="舊留言", status=Comment.Status.APPROVED)
        r = self.google(self.client, sub="new-sub", email="OLD@example.com")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["user"]["display_name"], "老朋友")
        self.assertFalse(r.json()["user"]["needs_display_name"])
        self.assertEqual(self.User.objects.count(), 1)
        self.assertEqual(old.google_account.sub, "new-sub")
        rows = self.client.get("/api/orgs/12345678/comments").json()["results"]
        self.assertTrue(rows[0]["is_mine"])
        self.assertEqual(self.client.post("/api/orgs/12345678/comments", {"body": "新留言"}, format="json").status_code, 201)

    def test_same_google_account_twice_one_user(self):
        self.google(self.client)
        self.google(APIClient())
        self.assertEqual(self.User.objects.count(), 1)

    def test_email_change_on_google_side_follows_sub(self):
        self.google(self.client)
        r = self.google(APIClient(), email="renamed@example.com")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.User.objects.count(), 1)
        # 另一個 Google 帳號拿舊帳號的 Email 來：不搶
        r = self.google(APIClient(), sub="other-sub", email="donor@example.com")
        self.assertEqual(r.status_code, 409)

    def test_staff_cannot_login_with_google(self):
        self.User.objects.create_superuser("admin@example.com", "admin@example.com", PW)
        r = self.google(self.client, email="admin@example.com")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (403, "staff_account"))
        self.assertIsNone(self.client.get("/api/auth/me").json()["user"])
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_deactivated_user_cannot_login(self):
        self.google(self.client)
        self.User.objects.update(is_active=False)
        r = self.google(APIClient())
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (403, "inactive"))

    def test_requires_csrf(self):
        c = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.google(c).status_code, 403)
        c.get("/api/auth/csrf")
        r = c.post("/api/auth/google", {"credential": make_token()}, format="json",
                   HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value)
        self.assertEqual(r.status_code, 200)

    @override_settings(GOOGLE_CLIENT_ID="")
    def test_not_configured(self):
        r = self.google(self.client)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (503, "google_disabled"))

    def test_password_register_and_login_gone(self):
        self.User.objects.create_user(username="old@example.com", email="old@example.com", password=PW)
        for path, body in (
            ("/api/auth/register", {"email": "n@example.com", "display_name": "n", "password": PW}),
            ("/api/auth/login", {"email": "old@example.com", "password": PW}),
        ):
            r = self.client.post(path, body, format="json")
            self.assertEqual(r.status_code, 410)
            self.assertEqual(r.json()["error"]["code"], "gone")
        self.assertIsNone(self.client.get("/api/auth/me").json()["user"])
        self.assertEqual(self.User.objects.count(), 1)

    def test_sub_and_email_never_in_public_responses(self):
        self.register(self.client, "alice@example.com", "愛麗絲")
        org = Organization.objects.create(ubn="12345678", name="甲協會")
        self.client.post("/api/orgs/12345678/comments", {"body": "收據很快"}, format="json")
        Comment.objects.update(status=Comment.Status.APPROVED)
        me = self.client.get("/api/auth/me").content.decode()
        self.assertNotIn("sub-alice@example.com", me)
        for c in (self.client, APIClient()):
            body = c.get(f"/api/orgs/{org.ubn}/comments").content.decode()
            self.assertNotIn("alice@example.com", body)
            self.assertNotIn("sub-alice", body)
        self.assertIn("愛麗絲", body)

    def test_staff_me_keeps_username_as_display_name(self):
        self.User.objects.create_superuser("boss", "boss@example.com", PW)
        c = APIClient()
        c.login(username="boss", password=PW)
        me = c.get("/api/auth/me").json()["user"]
        self.assertEqual((me["display_name"], me["needs_display_name"], me["google"]), ("boss", False, False))

    def test_admin_sees_google_flag_not_sub(self):
        self.register(self.client, "alice@example.com", "愛麗絲")
        self.User.objects.create_superuser("admin", "admin@example.com", PW)
        admin = APIClient()
        admin.login(username="admin", password=PW)
        page = admin.get("/admin/community/donorprofile/").content.decode()
        self.assertIn("Google 登入", page)
        self.assertIn("愛麗絲", page)
        self.assertNotIn("sub-alice", page)
        pk = DonorProfile.objects.get().pk
        self.assertNotIn("sub-alice", admin.get(f"/admin/community/donorprofile/{pk}/change/").content.decode())

    def test_donor_cannot_enter_admin(self):
        self.register(self.client)
        r = self.client.get("/admin/")
        self.assertEqual(r.status_code, 302)


class CommentTests(AuthFlowMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.org = Organization.objects.create(ubn="12345678", name="甲協會")
        self.alice = APIClient()
        self.register(self.alice, "alice@example.com", "愛麗絲")
        self.bob = APIClient()
        self.register(self.bob, "bob@example.com", "鮑伯")
        self.anon = APIClient()
        self.url = "/api/orgs/12345678/comments"

    def post(self, client, body="捐款後很快收到收據"):
        return client.post(self.url, {"body": body}, format="json")

    def test_anonymous_cannot_post(self):
        r = self.post(self.anon)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"]["message"], "登入後才能留言")

    def test_pending_visible_only_to_author_until_approved(self):
        r = self.post(self.alice)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["status_label"], "審核中")
        self.assertEqual(len(self.alice.get(self.url).json()["results"]), 1)
        self.assertEqual(self.bob.get(self.url).json()["results"], [])
        self.assertEqual(self.anon.get(self.url).json()["results"], [])

        Comment.objects.update(status=Comment.Status.APPROVED)
        rows = self.anon.get(self.url).json()["results"]
        self.assertEqual(rows[0]["author_name"], "愛麗絲")
        self.assertNotIn("email", rows[0])
        self.assertNotIn("alice@example.com", str(self.anon.get(self.url).content))

    def test_reject_reason_only_for_author(self):
        self.post(self.alice)
        Comment.objects.update(status=Comment.Status.REJECTED, reject_reason="內容無法查證")
        mine = self.alice.get(self.url).json()["results"][0]
        self.assertEqual((mine["status_label"], mine["reject_reason"]), ("未通過", "內容無法查證"))
        self.assertEqual(self.bob.get(self.url).json()["results"], [])

    def test_delete_own_only(self):
        cid = self.post(self.alice).json()["id"]
        Comment.objects.update(status=Comment.Status.APPROVED)
        self.assertEqual(self.bob.delete(f"/api/comments/{cid}").status_code, 403)
        self.assertEqual(self.anon.delete(f"/api/comments/{cid}").status_code, 403)
        self.assertEqual(self.alice.delete(f"/api/comments/{cid}").status_code, 204)
        self.assertFalse(Comment.objects.exists())

    def test_length_validation(self):
        self.assertEqual(self.post(self.alice, "   ").status_code, 400)
        self.assertEqual(self.post(self.alice, "字" * 1001).status_code, 400)
        self.assertEqual(self.post(self.alice, "字" * 1000).status_code, 201)

    def test_throttle_fourth_comment_in_a_minute(self):
        for i in range(3):
            self.assertEqual(self.post(self.alice, f"第{i}則").status_code, 201)
        r = self.post(self.alice, "第四則")
        self.assertEqual(r.status_code, 429)
        self.assertIn("每分鐘最多 3 則", r.json()["error"]["message"])

    def test_password_account_without_google_cannot_comment(self):
        """舊 Email＋密碼帳號還沒綁 Google（session 還在）：不能留言。"""
        old = get_user_model().objects.create_user(username="old@example.com", email="old@example.com", password=PW)
        DonorProfile.objects.create(user=old, display_name="老朋友")
        c = APIClient()
        c.force_login(old)
        r = self.post(c)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"]["message"], "請用 Google 帳號登入後再留言")

    def test_admin_moderation_actions(self):
        self.post(self.alice)
        get_user_model().objects.create_superuser("admin", "admin@example.com", "pw-123456789")
        self.client.login(username="admin", password="pw-123456789")
        listing = self.client.get("/admin/community/comment/")
        self.assertEqual(listing.context["cl"].result_count, 1)
        cid = Comment.objects.get().pk
        self.client.post("/admin/community/comment/", {"action": "approve", "_selected_action": [str(cid)]})
        self.assertEqual(Comment.objects.get().status, "approved")
        self.assertEqual(len(self.anon.get(self.url).json()["results"]), 1)


class DataReportTests(TestCase):
    """資料有誤回報（LK-61）：不用登入、要 CSRF、限次數、機器人陷阱欄有值就不存。"""

    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(ubn="12345678", name="測試基金會")
        self.c = APIClient(enforce_csrf_checks=True)
        self.c.get("/api/auth/csrf")
        self.token = self.c.cookies["csrftoken"].value

    def post(self, **data):
        body = {"ubn": "12345678", "page_url": "/orgs/12345678", "kind": "ai", "message": "財報的總收入多了一個零", **data}
        return self.c.post("/api/reports", body, format="json", HTTP_X_CSRFTOKEN=self.token)

    def test_anonymous_report_saved_with_org(self):
        from community.models import DataReport

        self.assertEqual(self.post(contact="me@example.org").status_code, 201)
        r = DataReport.objects.get()
        self.assertEqual((r.organization, r.kind, r.contact, r.handled), (self.org, "ai", "me@example.org", False))

    def test_unknown_ubn_still_saved(self):
        from community.models import DataReport

        self.assertEqual(self.post(ubn="99999999").status_code, 201)
        self.assertIsNone(DataReport.objects.get().organization)

    def test_requires_csrf_and_message(self):
        self.assertEqual(APIClient(enforce_csrf_checks=True).post("/api/reports", {"message": "x" * 10}).status_code, 403)
        r = self.post(message="短")
        self.assertEqual(r.status_code, 400)
        self.assertIn("message", r.json()["error"]["fields"])

    def test_honeypot_not_saved(self):
        from community.models import DataReport

        self.assertEqual(self.post(website="http://spam.example").status_code, 201)
        self.assertFalse(DataReport.objects.exists())

    def test_rate_limited(self):
        codes = [self.post().status_code for _ in range(11)]
        self.assertEqual(codes[:10], [201] * 10)
        self.assertEqual(codes[10], 429)


@override_settings(EMAIL_HOST="smtp.example.org", REPORT_NOTIFY_EMAIL=["admin@example.org"], SITE_URL="https://npofile.test")
class DataReportNotifyTests(DataReportTests):
    """新的資料回報寄 Email 給管理員（LK-99）。"""

    def test_sends_email_with_admin_link_and_reply_to(self):
        from django.core import mail

        from community.models import DataReport

        self.assertEqual(self.post(contact="boss@org.example").status_code, 201)
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        r = DataReport.objects.get()
        self.assertEqual(m.to, ["admin@example.org"])
        self.assertEqual(m.reply_to, ["boss@org.example"])
        self.assertIn("測試基金會", m.subject)
        self.assertIn("AI 摘要或讀出的數字不對", m.subject)
        self.assertIn("財報的總收入多了一個零", m.body)
        self.assertIn("https://npofile.test/orgs/12345678", m.body)
        self.assertIn(f"https://npofile.test/admin/community/datareport/{r.pk}/change/", m.body)

    def test_contact_not_email_no_reply_to(self):
        from django.core import mail

        self.post(contact="LINE: abc123")
        self.assertEqual(mail.outbox[0].reply_to, [])

    def test_honeypot_sends_nothing(self):
        from django.core import mail

        self.post(website="http://spam.example")
        self.assertEqual(mail.outbox, [])

    @override_settings(REPORT_NOTIFY_EMAIL=[])
    def test_not_configured_sends_nothing(self):
        from django.core import mail

        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(mail.outbox, [])

    def test_send_failure_still_saves(self):
        from unittest import mock

        from community.models import DataReport

        with mock.patch("django.core.mail.EmailMessage.send", side_effect=OSError("smtp down")), self.assertLogs("community.notify", "ERROR"):
            self.assertEqual(self.post().status_code, 201)
        self.assertEqual(DataReport.objects.count(), 1)
