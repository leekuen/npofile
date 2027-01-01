"""LK-342 資料來源連續失敗的提醒：後台列表標示、每週一封信。"""

from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from crawling import health
from crawling.ingest import ensure_sources
from crawling.models import CrawlerSource, CrawlRun

CERT = ("ConnectError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate has expired (_ssl.c:1011)")
TOO_MANY = "HTTPStatusError: Client error '429 Too Many Requests' for url 'https://sasw.example/x?key=secret-in-url'"
AGE_GATE = "HTTPStatusError: Client error '406 Not Acceptable' for url 'https://wabay.example/projects/x/adult_restricted'"
FORBIDDEN = "HTTPStatusError: Client error '403 Forbidden' for url 'https://cy.example/'"
MAIL_ON = dict(EMAIL_HOST="smtp.example.com", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
               REPORT_NOTIFY_EMAIL=["admin@example.com"], SITE_URL="https://npofile.test")


class HealthBase(TestCase):
    # 週一早上 09:30（台灣時間），每週檢查跑的時刻
    NOW = timezone.make_aware(datetime(2026, 12, 28, 9, 30))

    def setUp(self):
        ensure_sources()
        CrawlRun.objects.all().delete()

    def run_at(self, key, days_ago, ok=False, error="", status=None):
        """幾天前的凌晨 03:00 跑過一次。started_at 是 auto_now_add，建好再改。"""
        status = status or (CrawlRun.Status.SUCCESS if ok else CrawlRun.Status.FAILED)
        run = CrawlRun.objects.create(source=CrawlerSource.objects.get(key=key), status=status, error=error)
        day = timezone.localdate(self.NOW) - timedelta(days=days_ago)
        CrawlRun.objects.filter(pk=run.pk).update(
            started_at=timezone.make_aware(datetime(day.year, day.month, day.day, 3, 0)))

    def nightly(self, key, nights, error=""):
        """之前成功，最近連續 nights 晚失敗（最後一晚是今天凌晨）。"""
        self.run_at(key, nights, ok=True)
        for i in range(nights):
            self.run_at(key, i, error=error)

    def alert_keys(self):
        return [s.key for s in health.alerts(now=self.NOW)]


class StreakTests(HealthBase):
    def test_nightly_source_needs_three_nights(self):
        self.nightly("wabay", 2)
        self.nightly("mohw", 3)
        self.assertEqual(self.alert_keys(), ["mohw"])
        s = health.with_health(now=self.NOW).get(key="mohw")
        self.assertEqual(s.fail_streak, 3)
        self.assertEqual(health.streak_text(s), "連續失敗 3 次，從 2026-12-26 起；最後一次成功 2026-12-25")

    def test_weekly_source_needs_two_runs(self):
        for key, fails in (("orgsite_mission", (1,)), ("orgsite_impact", (1, 8))):
            self.run_at(key, 15, ok=True)
            for d in fails:
                self.run_at(key, d)
        self.assertEqual(self.alert_keys(), ["orgsite_impact"])

    def test_success_resets_streak(self):
        for d in (9, 8, 7, 6):
            self.run_at("wabay", d)
        self.run_at("wabay", 1, ok=True)
        s = health.with_health(now=self.NOW).get(key="wabay")
        self.assertEqual((s.fail_streak, s.fail_since, s.needs_attention), (0, None, False))

    def test_never_succeeded_counts_even_once(self):
        self.run_at("control_yuan", 0, error=FORBIDDEN)
        self.assertEqual(self.alert_keys(), ["control_yuan"])
        self.assertEqual(health.streak_text(health.alerts(now=self.NOW)[0]), "跑過 1 次，從來沒有成功過")

    def test_never_run_disabled_and_running_do_not_count(self):
        self.nightly("wabay", 5)
        CrawlerSource.objects.filter(key="wabay").update(enabled=False)
        self.run_at("mohw", 3, ok=True)
        for d in (2, 1):
            self.run_at("mohw", d, status=CrawlRun.Status.RUNNING)
        self.assertEqual(self.alert_keys(), [])

    def test_longest_failing_first_with_latest_error(self):
        self.nightly("wabay", 4)
        self.run_at("mohw_grants", 22, ok=True)
        for d in range(21, 0, -1):
            self.run_at("mohw_grants", d, error="舊的錯誤")
        self.run_at("mohw_grants", 0, error=CERT)
        first = health.alerts(now=self.NOW)[0]
        self.assertEqual((first.key, first.fail_streak, first.last_error), ("mohw_grants", 22, CERT))
        self.assertEqual(self.alert_keys(), ["mohw_grants", "wabay"])


class PlainReasonTests(SimpleTestCase):
    def test_real_errors_map_to_plain_words(self):
        for error, words in (
            (CERT, "憑證過期"), (TOO_MANY, "太頻繁"), (AGE_GATE, "對方拒絕"), (FORBIDDEN, "對方拒絕"),
            ("HTTPStatusError: Client error '404 Not Found' for url 'https://x/'", "不見了"),
            ("HTTPStatusError: server error 503", "對方網站自己出錯"),
            ("ConnectTimeout: timed out", "連不上"),
            ("沒有正常結束：程式被中斷（多半是 container 重啟或自動更新）", "被中斷"),
            # LK-344 挖貝的寫法
            ("ProjectsUnread: 對方要求放慢，這一輪先停；讀不到的專案：a（HTTP 429）", "太頻繁"),
            ("ProjectsUnread: 1 個專案讀不到（其餘都讀完了）：a（HTTP 503）", "對方網站自己出錯"),
            ("ProjectsUnread: 1 個專案讀不到（其餘都讀完了）：a（逾時）", "連不上"),
            ("KeyError: 'x'", "程式讀資料時出錯"), ("", "程式讀資料時出錯"),
        ):
            with self.subTest(error[:50]):
                self.assertIn(words, health.plain_reason(error))


class NotifyCommandTests(HealthBase):
    def call(self, *args):
        out = StringIO()
        with mock.patch("django.utils.timezone.now", return_value=self.NOW):
            call_command("notify_failing_sources", *args, stdout=out)
        return out.getvalue()

    @override_settings(**MAIL_ON)
    def test_sends_one_mail_in_plain_words(self):
        self.nightly("mohw_grants", 21, CERT)
        self.nightly("mohw_activities", 8, TOO_MANY)
        self.call()
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual((m.to, m.subject), (["admin@example.com"], "[NPOFile] 有 2 個資料來源一直沒抓成功"))
        self.assertIn("連續失敗 21 次，從 2026-12-08 起；最後一次成功 2026-12-07", m.body)
        self.assertIn("憑證過期", m.body)
        self.assertIn("太頻繁", m.body)
        self.assertIn("https://npofile.test/admin/crawling/crawlersource/", m.body)
        for raw in ("SSL", "HTTPStatusError", "secret-in-url"):  # 不放錯誤訊息原文（網址可能帶金鑰）
            self.assertNotIn(raw, m.body)

    @override_settings(**MAIL_ON)
    def test_no_alert_no_mail(self):
        self.nightly("wabay", 2)
        self.assertIn("不寄信", self.call())
        self.assertEqual(mail.outbox, [])

    @override_settings(**MAIL_ON)
    def test_dry_run_prints_only(self):
        self.nightly("wabay", 4, AGE_GATE)
        self.assertIn("有 1 個資料來源", self.call("--dry-run"))
        self.assertEqual(mail.outbox, [])

    @override_settings(**{**MAIL_ON, "REPORT_NOTIFY_EMAIL": []})
    def test_without_mail_settings_prints_only(self):
        self.nightly("wabay", 4)
        self.assertIn("沒有寄", self.call())
        self.assertEqual(mail.outbox, [])

    @override_settings(**MAIL_ON)
    def test_send_failure_fails_the_job(self):
        self.nightly("wabay", 4)
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=OSError("x")), self.assertRaises(CommandError):
            self.call()


class AdminListTests(HealthBase):
    NOW = timezone.now()  # 後台用真的現在時間算

    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_superuser("boss", "boss@example.invalid", "a-strong-pass-123"))
        self.url = reverse("admin:crawling_crawlersource_changelist")

    def test_columns_red_mark_and_order(self):
        self.nightly("wabay", 4, AGE_GATE)
        self.nightly("fia", 1)
        self.run_at("mohw", 0, ok=True)
        resp = self.client.get(self.url)
        rows = list(resp.context["cl"].result_list)
        self.assertEqual(rows[0].key, "wabay")  # 需要注意的排最上面
        self.assertEqual([s.key for s in rows[1:]], sorted(s.key for s in rows[1:]))
        html = resp.content.decode()
        self.assertIn("最後一次成功", html)
        self.assertEqual(html.count("var(--error-fg)"), 1)  # 只有 wabay 紅字；fia 只失敗 1 次，不紅
        self.assertIn("連續 4 次", html)
        self.assertIn("連續 1 次", html)
        self.assertIn("對方拒絕我們讀取", html)

    def test_editing_and_actions_still_work(self):
        """W1：啟用開關存得進去、兩個動作都還在。"""
        self.nightly("wabay", 4)
        resp = self.client.get(self.url)
        for action in ("queue_full_crawl", "trial_run"):
            self.assertContains(resp, f'value="{action}"')
        formset = resp.context["cl"].formset
        data = {"form-TOTAL_FORMS": len(formset.forms), "form-INITIAL_FORMS": len(formset.forms), "_save": "儲存"}
        for i, f in enumerate(formset.forms):
            s = f.instance
            data.update({f"form-{i}-id": s.pk, f"form-{i}-max_items": s.max_items, f"form-{i}-max_minutes": s.max_minutes})
            if s.enabled and s.key != "wabay":
                data[f"form-{i}-enabled"] = "on"
            if s.auto_approve:
                data[f"form-{i}-auto_approve"] = "on"
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(list(CrawlerSource.objects.filter(enabled=False).values_list("key", flat=True)), ["wabay"])

    def test_sorting_by_column_and_source_filters_elsewhere(self):
        """點欄位排序照點的排；別頁的「來源」篩選不受這裡的排序影響。"""
        self.nightly("wabay", 4)
        for column in range(1, 10):
            self.assertEqual(self.client.get(self.url, {"o": column}).status_code, 200, column)
        rows = self.client.get(self.url, {"o": "-2"}).context["cl"].result_list
        self.assertEqual([s.key for s in rows], sorted((s.key for s in rows), reverse=True))
        for name in ("crawlrecord", "crawlrun"):
            self.assertEqual(self.client.get(reverse(f"admin:crawling_{name}_changelist")).status_code, 200)

    def test_change_page_opens(self):
        s = CrawlerSource.objects.get(key="wabay")
        self.assertEqual(self.client.get(reverse("admin:crawling_crawlersource_change", args=[s.pk])).status_code, 200)


class CrontabTests(SimpleTestCase):
    def test_both_schedules_have_the_job(self):
        root = Path(__file__).resolve().parents[3]
        # Docker 映像檔裡只有 docker/crontab：有哪份查哪份
        found = [root / n for n in ("deploy/crontab", "docker/crontab") if (root / n).exists()]
        if not found:
            self.skipTest("這個環境沒有排程檔")
        for path in found:
            line = next(l for l in path.read_text(encoding="utf-8").splitlines() if "notify_failing_sources" in l)
            self.assertTrue(line.startswith("30 9 * * 1 "), str(path))
