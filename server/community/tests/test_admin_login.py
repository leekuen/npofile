"""後台登入失敗鎖定（LK-150）。"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from community.admin_login import LOCKED_MESSAGE
from community.models import AdminLoginAttempt

PW = "Str0ng-admin-pass-9"


class AdminLoginLockoutTests(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_user("boss@example.com", "boss@example.com", PW, is_staff=True, is_superuser=True)
        self.other = User.objects.create_user("other@example.com", "other@example.com", PW, is_staff=True)

    def login(self, username, password, client=None, **extra):
        c = client or Client()
        return c, c.post("/admin/login/?next=/admin/", {"username": username, "password": password}, **extra)

    def assertLoggedIn(self, client):
        self.assertEqual(client.get("/admin/").status_code, 200)

    def assertNotLoggedIn(self, client):
        self.assertEqual(client.get("/admin/").status_code, 302)

    def fail_logins(self, username, n):
        for _ in range(n):
            self.login(username, "wrong-password")

    def test_correct_password_logs_in_and_is_recorded(self):
        c, r = self.login("boss@example.com", PW, HTTP_CF_CONNECTING_IP="203.0.113.7")
        self.assertEqual(r.status_code, 302)
        self.assertLoggedIn(c)
        a = AdminLoginAttempt.objects.get()
        self.assertTrue(a.success)
        self.assertEqual(a.ip, "203.0.113.7")

    def test_five_failures_lock_even_correct_password(self):
        self.fail_logins("boss@example.com", 5)
        c, r = self.login("boss@example.com", PW)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, LOCKED_MESSAGE)
        self.assertNotLoggedIn(c)

    def test_four_failures_do_not_lock(self):
        self.fail_logins("boss@example.com", 4)
        c, _ = self.login("boss@example.com", PW)
        self.assertLoggedIn(c)

    def test_lock_is_per_account_and_case_insensitive(self):
        self.fail_logins("BOSS@example.com", 5)
        _, r = self.login("boss@example.com", PW)
        self.assertContains(r, LOCKED_MESSAGE)
        c, _ = self.login("other@example.com", PW)
        self.assertLoggedIn(c)

    def test_changing_ip_does_not_bypass_lock(self):
        for i in range(5):
            self.login("boss@example.com", "wrong", HTTP_CF_CONNECTING_IP=f"198.51.100.{i}")
        _, r = self.login("boss@example.com", PW, HTTP_CF_CONNECTING_IP="198.51.100.99")
        self.assertContains(r, LOCKED_MESSAGE)

    def test_lock_expires_after_15_minutes(self):
        self.fail_logins("boss@example.com", 5)
        AdminLoginAttempt.objects.update(created_at=timezone.now() - timedelta(minutes=16))
        c, _ = self.login("boss@example.com", PW)
        self.assertLoggedIn(c)

    def test_success_resets_the_count(self):
        self.fail_logins("boss@example.com", 4)
        self.login("boss@example.com", PW)
        self.fail_logins("boss@example.com", 4)
        c, _ = self.login("boss@example.com", PW)
        self.assertLoggedIn(c)

    def test_old_records_are_purged(self):
        AdminLoginAttempt.objects.create(username="x", success=False)
        AdminLoginAttempt.objects.update(created_at=timezone.now() - timedelta(days=91))
        self.fail_logins("boss@example.com", 1)
        self.assertFalse(AdminLoginAttempt.objects.filter(username="x").exists())

    def test_records_are_read_only_in_admin(self):
        self.fail_logins("other@example.com", 1)
        c, _ = self.login("boss@example.com", PW)
        r = c.get("/admin/community/adminloginattempt/")
        self.assertContains(r, "other@example.com")
        pk = AdminLoginAttempt.objects.filter(username="other@example.com").first().pk
        r = c.post(f"/admin/community/adminloginattempt/{pk}/change/", {"username": "changed"})
        self.assertNotEqual(AdminLoginAttempt.objects.get(pk=pk).username, "changed")
        self.assertEqual(c.get("/admin/community/adminloginattempt/add/").status_code, 403)

    def test_front_password_login_gone(self):
        """LK-163：前台密碼登入關掉（410），管理員只能從後台登入，不能拿前台 API 繞過後台鎖定。"""
        self.fail_logins("boss@example.com", 5)
        r = APIClient().post("/api/auth/login", {"email": "boss@example.com", "password": PW}, format="json")
        self.assertEqual(r.status_code, 410)
