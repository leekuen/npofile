"""關注組織與通知信（LK-187）。測試信只寄到 Django 的 locmem 信箱（mail.outbox），不會真的寄出去。"""

from datetime import date, timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from community import watch
from community.models import Follow, FollowSetting, GoogleAccount, WatchCursor, WatchDelivery, WatchEvent
from orgs.models import AnnualDonorList, OrgDocument, Organization, Penalty, Project

from .test_community import AuthFlowMixin

User = get_user_model()
MAIL = dict(EMAIL_HOST="smtp.example.org", SITE_URL="https://npofile.test", WATCH_WEEKLY_WEEKDAY=0)
# 「下一個」週一與週二（事件的發現時間是真的現在，要落在寄信的 8 天範圍內）
_now = timezone.localtime()
MONDAY = (_now + timedelta(days=7 - _now.weekday())).replace(hour=6, minute=15)
TUESDAY = MONDAY + timedelta(days=1)


def donor(email="a@example.org"):
    u = User.objects.create_user(username=email, email=email)
    GoogleAccount.objects.create(user=u, sub=f"sub-{email}", email=email)
    return u


def penalty(org, ext, level=None, **kw):
    content = "未經許可募款" if level == "major" else "未依規定辦理"
    return Penalty.objects.create(
        organization=org, source_name="衛福部", external_id=ext, content=content, authority="衛生福利部",
        decided_on=date(2026, 11, 20), **kw,
    )


class FollowApiTests(AuthFlowMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.org = Organization.objects.create(ubn="12345678", name="甲協會")
        self.client = APIClient()

    def test_anonymous_cannot_follow_and_sees_false(self):
        r = self.client.get("/api/orgs/12345678/follow")
        self.assertEqual(r.json(), {"following": False})
        r = self.client.post("/api/orgs/12345678/follow")
        self.assertEqual(r.status_code, 403)  # DRF：沒登入（session 驗證）回 403＋未登入訊息
        self.assertEqual(Follow.objects.count(), 0)
        self.assertEqual(self.client.get("/api/watch").status_code, 403)

    def test_follow_unfollow_idempotent(self):
        self.google(self.client, sub="s1", email="a@example.org")
        for _ in range(2):
            r = self.client.post("/api/orgs/12345678/follow")
            self.assertEqual(r.json(), {"following": True})
        self.assertEqual(Follow.objects.count(), 1)
        self.assertEqual(self.client.get("/api/orgs/12345678/follow").json(), {"following": True})
        data = self.client.get("/api/watch").json()
        self.assertEqual(data["frequency"], "weekly")
        self.assertEqual(data["email"], "a@example.org")
        self.assertEqual([f["ubn"] for f in data["follows"]], ["12345678"])
        self.assertIsNone(data["follows"][0]["last_notified_at"])
        for _ in range(2):
            self.assertEqual(self.client.delete("/api/orgs/12345678/follow").json(), {"following": False})
        self.assertEqual(Follow.objects.count(), 0)

    def test_unknown_org_404(self):
        self.google(self.client, sub="s1", email="a@example.org")
        self.assertEqual(self.client.post("/api/orgs/99999999/follow").status_code, 404)

    def test_password_account_without_google_cannot_follow(self):
        u = User.objects.create_user(username="old@example.org", email="old@example.org", password="x")
        self.client.force_authenticate(u)
        r = self.client.post("/api/orgs/12345678/follow")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"]["message"], "請用 Google 帳號登入後再關注")

    def test_other_user_cannot_see_my_follows(self):
        """W 權限：清單只回登入者自己的；換一個帳號拿不到，也沒有參數能查別人；組織 API 不帶關注人數。"""
        a = donor("a@example.org")
        Follow.objects.create(user=a, organization=self.org)
        b = donor("b@example.org")
        self.client.force_authenticate(b)
        data = self.client.get("/api/watch", {"user": a.pk}).json()
        self.assertEqual(data["follows"], [])
        self.assertEqual(data["email"], "b@example.org")
        self.assertEqual(self.client.get("/api/orgs/12345678/follow").json(), {"following": False})
        org = APIClient().get("/api/orgs/12345678").content.decode()
        self.assertNotIn("follow", org)
        self.assertNotIn("a@example.org", org)

    def test_settings(self):
        self.google(self.client, sub="s1", email="a@example.org")
        r = self.client.post("/api/watch/settings", {"frequency": "daily"}, format="json")
        self.assertEqual(r.json()["frequency"], "daily")
        r = self.client.post("/api/watch/settings", {"frequency": "hourly"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(FollowSetting.objects.get().frequency, "daily")

    def test_follow_requires_csrf_when_logged_in(self):
        csrf = APIClient(enforce_csrf_checks=True)
        u = donor()
        csrf.force_login(u)
        self.assertEqual(csrf.post("/api/orgs/12345678/follow").status_code, 403)
        self.assertEqual(Follow.objects.count(), 0)


@override_settings(**MAIL)
class ScanAndSendTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn="12345678", name="甲協會")
        self.other = Organization.objects.create(ubn="87654321", name="乙基金會")
        watch.scan()  # 第一次：只記下現況
        self.user = donor()
        Follow.objects.create(user=self.user, organization=self.org)

    def test_first_scan_does_not_backfill(self):
        WatchCursor.objects.all().delete()
        penalty(self.org, "old")
        self.assertEqual(sum(watch.scan().values()), 0)
        self.assertEqual(WatchEvent.objects.count(), 0)

    def test_new_records_of_followed_org_become_events_once(self):
        penalty(self.org, "p1")
        penalty(self.other, "p2")  # 沒人關注
        AnnualDonorList.objects.create(organization=self.org, year=114, direction="receive", title="清冊", url="https://a.org/l.pdf")
        OrgDocument.objects.create(organization=self.org, year=114, kind="financial", title="114 財報", url="https://a.org/f.pdf")
        Project.objects.create(organization=self.org, name="愛心募款", permit_no="衛部救字第1141234567號")
        Project.objects.create(organization=self.org, name="地方同一檔", permit_no="北市社團字第1141234567號", authority="臺北市政府社會局")
        Project.objects.create(organization=self.org, name="挖貝集資", channel="crowdfunding")
        counts = watch.scan()
        self.assertEqual(counts, {"penalty": 1, "annual_list": 1, "document": 1, "permit": 1})
        self.assertEqual(sum(watch.scan().values()), 0)  # 重跑不重記
        self.assertFalse(WatchEvent.objects.filter(organization=self.other).exists())

    def test_weekly_digest_on_monday_only_with_link_and_unsubscribe(self):
        penalty(self.org, "p1")
        watch.scan()
        self.assertEqual(watch.send(TUESDAY), {"sent": 0, "failed": 0, "left": 0})  # 一般裁罰：等週一
        self.assertEqual(watch.send(MONDAY)["sent"], 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, ["a@example.org"])
        self.assertIn("甲協會", m.subject)
        self.assertIn("https://npofile.test/orgs/12345678?tab=penalties", m.body)
        self.assertIn("https://npofile.test/watch/unsubscribe?token=", m.body)
        self.assertIn("List-Unsubscribe", m.extra_headers)
        self.assertEqual(m.extra_headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")
        self.assertIsNotNone(Follow.objects.get().last_notified_at)
        self.assertEqual(watch.send(MONDAY)["sent"], 0)  # 重跑不重寄
        self.assertEqual(len(mail.outbox), 1)

    def test_major_penalty_sent_same_day_even_weekly(self):
        p = penalty(self.org, "p1", level="major")
        self.assertEqual(p.level, "major")
        penalty(self.org, "p2")
        watch.scan()
        self.assertEqual(watch.send(TUESDAY)["sent"], 1)
        m = mail.outbox[0]
        self.assertIn("重大裁罰", m.subject)
        self.assertIn("未經許可募款", m.body)
        self.assertEqual(m.body.count("・新裁罰"), 1)  # 一般的那筆留到週一
        watch.send(MONDAY)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[1].body.count("・新裁罰"), 1)

    def test_daily_and_off(self):
        FollowSetting.objects.create(user=self.user, frequency="daily")
        penalty(self.org, "p1")
        watch.scan()
        self.assertEqual(watch.send(TUESDAY)["sent"], 1)
        self.assertIn("你關注的組織有新資料", mail.outbox[0].subject)
        penalty(self.org, "p3", level="major")
        watch.scan()
        watch.send(TUESDAY)
        self.assertIn("重大裁罰與新資料", mail.outbox[1].subject)  # 每日彙整裡有重大的，主旨要看得出來
        FollowSetting.objects.filter(user=self.user).update(frequency="off")
        penalty(self.org, "p2", level="major")
        watch.scan()
        self.assertEqual(watch.send(MONDAY)["sent"], 0)

    def test_events_before_follow_not_sent(self):
        late = donor("late@example.org")
        penalty(self.org, "p1")
        watch.scan()
        Follow.objects.create(user=late, organization=self.org)
        watch.send(MONDAY)
        self.assertEqual([m.to for m in mail.outbox], [["a@example.org"]])

    def test_no_email_host_no_send_events_kept(self):
        penalty(self.org, "p1")
        watch.scan()
        with self.settings(EMAIL_HOST=""):
            self.assertEqual(watch.send(MONDAY)["sent"], 0)
        self.assertEqual(WatchDelivery.objects.count(), 0)
        self.assertEqual(watch.send(MONDAY)["sent"], 1)

    def test_cap_per_run_leaves_rest_for_next_run(self):
        for i in range(3):
            Follow.objects.create(user=donor(f"u{i}@example.org"), organization=self.org)
        penalty(self.org, "p1")
        watch.scan()
        with self.settings(WATCH_NOTIFY_MAX_PER_RUN=2):
            self.assertEqual(watch.send(MONDAY), {"sent": 2, "failed": 0, "left": 2})
            self.assertEqual(watch.send(MONDAY), {"sent": 2, "failed": 0, "left": 0})
        self.assertEqual(len({m.to[0] for m in mail.outbox}), 4)

    def test_send_failure_retried_next_run_and_report_mail_unaffected(self):
        penalty(self.org, "p1")
        watch.scan()
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=OSError("smtp down")):
            self.assertEqual(watch.send(MONDAY)["failed"], 1)
        self.assertEqual(WatchDelivery.objects.count(), 0)
        self.assertEqual(watch.send(MONDAY)["sent"], 1)

    def test_command(self):
        penalty(self.org, "p1", level="major")
        out = StringIO()
        call_command("send_watch_notifications", stdout=out)
        self.assertIn("penalty 1", out.getvalue())
        self.assertEqual(len(mail.outbox), 1)


@override_settings(**MAIL)
class UnsubscribeTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn="12345678", name="甲協會")
        self.user = donor()
        Follow.objects.create(user=self.user, organization=self.org)
        self.client = APIClient(enforce_csrf_checks=True)

    def test_org_token_unfollows_without_login(self):
        token = watch.unsubscribe_token(self.user.pk, "12345678")
        for _ in range(2):  # 重複點也安全
            r = self.client.post("/api/watch/unsubscribe", {"token": token}, format="json")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json(), {"scope": "org", "name": "甲協會"})
        self.assertFalse(Follow.objects.exists())

    def test_all_token_turns_off_via_list_unsubscribe_post(self):
        token = watch.unsubscribe_token(self.user.pk)
        r = self.client.post(f"/api/watch/unsubscribe?token={token}", "List-Unsubscribe=One-Click",
                             content_type="application/x-www-form-urlencoded")
        self.assertEqual(r.json(), {"scope": "all"})
        self.assertEqual(FollowSetting.objects.get(user=self.user).frequency, "off")
        self.assertTrue(Follow.objects.exists())  # 清單留著，只是不寄

    def test_bad_or_tampered_token(self):
        token = watch.unsubscribe_token(self.user.pk, "12345678")
        for bad in ("", "abc", token[:-2] + "xx"):
            r = self.client.post("/api/watch/unsubscribe", {"token": bad}, format="json")
            self.assertEqual(r.status_code, 400)
        self.assertTrue(Follow.objects.exists())

    def test_get_does_not_unsubscribe(self):
        """信箱掃描器會先打開連結（GET）：只有 POST 才取消。"""
        token = watch.unsubscribe_token(self.user.pk, "12345678")
        self.assertEqual(self.client.get(f"/api/watch/unsubscribe?token={token}").status_code, 405)
        self.assertTrue(Follow.objects.exists())
