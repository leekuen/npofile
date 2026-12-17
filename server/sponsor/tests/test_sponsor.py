"""贊助 API（LK-295）：建結帳、付款通知、每月贊助管理連結。Portaly 一律用 mock，不連外。"""

import io
import json
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.cache import caches
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from sponsor import portaly, signature
from sponsor.models import SponsorCheckout, SponsorEvent

SECRET = "test_callback_secret"
ON = dict(PORTALY_API_KEY="pcs_test_fake", PORTALY_CALLBACK_SECRET=SECRET, SITE_URL="https://npofile.com")


def _client():
    c = APIClient(enforce_csrf_checks=True)
    c.get("/api/auth/csrf")
    c.credentials(HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value)
    return c


@override_settings(**ON)
class CheckoutTests(TestCase):
    def setUp(self):
        caches["ratelimit"].clear()

    def _post(self, body, data=None, exc=None):
        with mock.patch.object(portaly, "create_checkout") as create:
            if exc:
                create.side_effect = exc
            else:
                create.return_value = data or {"sessionId": "sess_1", "checkoutUrl": "https://portaly.ai/c/sess_1", "amount": 100}
            resp = _client().post("/api/sponsor/checkout", body, format="json")
        return resp, create

    def test_fixed_plan(self):
        resp, create = self._post({"plan": "coffee"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["checkoutUrl"], "https://portaly.ai/c/sess_1")
        payload = create.call_args.args[0]
        self.assertEqual(payload["planId"], "X5040bvCdQl2KKUB8wKg")
        self.assertNotIn("amount", payload)
        self.assertEqual(payload["callbackUrl"], "https://npofile.com/api/sponsor/portaly/callback")
        rec = SponsorCheckout.objects.get()
        self.assertEqual((rec.session_id, rec.plan, rec.amount, rec.mode, rec.status), ("sess_1", "coffee", 100, "test", "created"))
        self.assertIn(rec.ref, payload["successRedirectUrl"])

    def test_monthly_plan(self):
        resp, create = self._post({"plan": "monthly"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(create.call_args.args[0]["planId"], "LgSJ07iQ5fg6Y7dGyvGO")

    def test_all_plans_map_to_portaly(self):
        """四個方案（2026-12-17 跟傳送門一致）各自對到 Portaly 方案編號，金額由本站決定、不讀前台送來的 amount。"""
        expect = {"coffee": ("X5040bvCdQl2KKUB8wKg", 100), "guardian": ("P56d0O8kYMzpkSMAZ4lS", 200), "annual": ("d7sWF5IOvalzdqfsPaEv", 1200), "monthly": ("LgSJ07iQ5fg6Y7dGyvGO", 100)}
        for key, (pid, amount) in expect.items():
            with self.subTest(plan=key):
                resp, create = self._post({"plan": key, "amount": 1}, {"sessionId": f"s_{key}", "checkoutUrl": "https://x/y"})
                self.assertEqual(resp.status_code, 201)
                self.assertEqual(create.call_args.args[0]["planId"], pid)
                self.assertNotIn("amount", create.call_args.args[0])
                self.assertEqual(SponsorCheckout.objects.get(session_id=f"s_{key}").amount, amount)

    def test_old_plan_keys_rejected(self):
        for key in ("server", "custom"):
            with self.subTest(plan=key):
                resp, create = self._post({"plan": key})
                self.assertEqual(resp.status_code, 400)
                create.assert_not_called()

    def test_unknown_plan(self):
        resp, _ = self._post({"plan": "yearly"})
        self.assertEqual(resp.status_code, 400)

    def test_plan_inactive(self):
        resp, _ = self._post({"plan": "coffee"}, exc=portaly.PortalyError(422, "PLAN_INACTIVE"))
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(SponsorCheckout.objects.count(), 0)

    def test_portaly_down(self):
        resp, _ = self._post({"plan": "coffee"}, exc=portaly.Unavailable())
        self.assertEqual(resp.status_code, 502)

    def test_csrf_required(self):
        resp = APIClient(enforce_csrf_checks=True).post("/api/sponsor/checkout", {"plan": "coffee"}, format="json")
        self.assertEqual(resp.status_code, 403)

    @override_settings(PORTALY_API_KEY="")
    def test_closed_without_key(self):
        resp, create = self._post({"plan": "coffee"})
        self.assertEqual(resp.status_code, 503)
        create.assert_not_called()


class StatusTests(TestCase):
    """贊助頁開場查詢：有沒有開、測試還是正式；回應不含金鑰。"""

    @override_settings(**ON)
    def test_test_mode(self):
        resp = APIClient().get("/api/sponsor/status")
        self.assertEqual(resp.json(), {"enabled": True, "mode": "test"})
        self.assertNotIn("pcs_", resp.content.decode())

    @override_settings(PORTALY_API_KEY="pcs_live_fake", PORTALY_CALLBACK_SECRET=SECRET)
    def test_live_mode(self):
        self.assertEqual(APIClient().get("/api/sponsor/status").json(), {"enabled": True, "mode": "live"})

    @override_settings(PORTALY_API_KEY="")
    def test_closed(self):
        self.assertEqual(APIClient().get("/api/sponsor/status").json(), {"enabled": False, "mode": None})


@override_settings(**ON)
class CallbackTests(TestCase):
    def setUp(self):
        self.rec = SponsorCheckout.objects.create(session_id="sess_9", plan="monthly", amount=100, mode="test")

    def _send(self, payload, *, event=None, stamp=None, sig=None, secret=SECRET):
        stamp = stamp or timezone.now().strftime("%Y-%m-%dT%H:%M:%S.000Z")
        event = event or payload["event"]
        sig = sig or signature.sign_callback(secret, payload, stamp)
        return self.client.post(
            "/api/sponsor/portaly/callback",
            data=json.dumps(payload, ensure_ascii=False),
            content_type="application/json",
            HTTP_X_PORTALY_EVENT=event,
            HTTP_X_PORTALY_TIMESTAMP=stamp,
            HTTP_X_PORTALY_SIGNATURE=sig,
        )

    def completed(self, **extra):
        return {
            "event": "creator_subscription.checkout.completed",
            "sessionId": "sess_9",
            "subscriptionId": "sess_9",
            "planId": "LgSJ07iQ5fg6Y7dGyvGO",
            "mode": "test",
            "status": "completed",
            "amount": 100,
            "currency": "TWD",
            "customerEmail": "fan@example.com",
            "customerName": "某某人",
            "completedAt": "2026-12-12T01:00:00.000Z",
            "paymentMethod": "tappay",
            **extra,
        }

    def test_completed_updates_record(self):
        resp = self._send(self.completed())
        self.assertEqual(resp.status_code, 200)
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.status, "completed")
        self.assertEqual(self.rec.email, "fan@example.com")
        self.assertEqual(self.rec.subscription_status, "active")
        self.assertIsNotNone(self.rec.last_paid_at)
        self.assertEqual(SponsorEvent.objects.get().checkout, self.rec)

    def test_duplicate_recorded_once(self):
        self._send(self.completed())
        self._send(self.completed())
        self.assertEqual(SponsorEvent.objects.count(), 1)

    def test_wrong_signature_rejected(self):
        resp = self._send(self.completed(), secret="other")
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(SponsorEvent.objects.count(), 0)
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.status, "created")

    def test_stale_timestamp_rejected(self):
        old = (timezone.now() - timedelta(minutes=6)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        self.assertEqual(self._send(self.completed(), stamp=old).status_code, 401)
        future = (timezone.now() + timedelta(minutes=6)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        self.assertEqual(self._send(self.completed(), stamp=future).status_code, 401)
        self.assertEqual(SponsorEvent.objects.count(), 0)

    def test_small_clock_skew_ok(self):
        ahead = (timezone.now() + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        self.assertEqual(self._send(self.completed(), stamp=ahead).status_code, 200)

    def test_event_mismatch_rejected(self):
        resp = self._send(self.completed(), event="creator_subscription.canceled")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(SponsorEvent.objects.count(), 0)

    def test_missing_headers(self):
        resp = self.client.post("/api/sponsor/portaly/callback", data="{}", content_type="application/json")
        self.assertEqual(resp.status_code, 400)

    def test_unsupported_metadata_key_rejected(self):
        resp = self._send(self.completed(metadata={"userId": "u1"}), sig="0" * 64)
        self.assertEqual(resp.status_code, 401)

    def test_failed_checkout(self):
        payload = {"event": "creator_subscription.checkout.failed", "sessionId": "sess_9", "mode": "test", "amount": 100, "failureReason": "declined", "failedAt": "2026-12-12T01:00:00.000Z"}
        self.assertEqual(self._send(payload).status_code, 200)
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.status, "failed")

    def test_renewals_keyed_per_attempt(self):
        base = {"subscriptionId": "sess_9", "mode": "test", "amount": 100, "status": "past_due", "failureCount": 1, "paymentReference": ""}
        self._send({"event": "creator_subscription.payment.failed", **base, "failedAt": "2027-01-12T01:00:00.000Z"})
        self._send({"event": "creator_subscription.payment.failed", **base, "failedAt": "2027-01-13T01:00:00.000Z"})
        self.assertEqual(SponsorEvent.objects.count(), 2)
        self._send({"event": "creator_subscription.payment.succeeded", "subscriptionId": "sess_9", "status": "active", "amount": 100, "chargedAt": "2027-01-14T01:00:00.000Z", "nextBillingAt": "2027-02-14T01:00:00.000Z"})
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.subscription_status, "active")
        self.assertEqual(self.rec.next_billing_at.year, 2027)

    def test_cancel_and_resume_repeatable(self):
        cancel = {"event": "creator_subscription.cancel_requested", "subscriptionId": "sess_9", "status": "active", "cancelAtPeriodEnd": True}
        active = {"event": "creator_subscription.active", "subscriptionId": "sess_9", "status": "active", "cancelAtPeriodEnd": False}
        for payload in (cancel, active, cancel):
            self._send(payload)
        self.assertEqual(SponsorEvent.objects.count(), 3)
        self.rec.refresh_from_db()
        self.assertTrue(self.rec.cancel_at_period_end)
        self._send({"event": "creator_subscription.canceled", "subscriptionId": "sess_9", "status": "canceled", "canceledAt": "2027-02-01T00:00:00.000Z"})
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.subscription_status, "canceled")

    def test_unknown_session_still_ack(self):
        payload = self.completed(sessionId="other", subscriptionId="other")
        self.assertEqual(self._send(payload).status_code, 200)
        self.assertIsNone(SponsorEvent.objects.get().checkout)


@override_settings(**ON, EMAIL_HOST="smtp.example.com", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ManageTests(TestCase):
    def setUp(self):
        caches["ratelimit"].clear()

    def _post(self, email, subs, **body):
        with (
            mock.patch.object(portaly, "subscriptions_for", return_value=subs) as find,
            mock.patch.object(portaly, "create_portal", return_value="https://portaly.ai/portal/p1?token=t") as portal,
        ):
            resp = _client().post("/api/sponsor/manage", {"email": email, **body}, format="json")
        return resp, find, portal

    def test_sends_link_when_monthly_exists(self):
        resp, _, portal = self._post("fan@example.com", [{"billingPeriod": "monthly", "status": "active"}])
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("https://portaly.ai/portal/p1?token=t", mail.outbox[0].body)
        self.assertEqual(portal.call_args.args, ("fan@example.com", "https://npofile.com/support"))

    def test_same_reply_when_no_subscription(self):
        yes, _, _ = self._post("fan@example.com", [{"billingPeriod": "monthly"}])
        caches["ratelimit"].clear()
        no, _, portal = self._post("nobody@example.com", [])
        self.assertEqual(yes.json(), no.json())
        portal.assert_not_called()
        self.assertEqual(len(mail.outbox), 1)

    def test_one_time_only_does_not_send(self):
        self._post("fan@example.com", [{"billingPeriod": "one-time"}])
        self.assertEqual(len(mail.outbox), 0)

    def test_cooldown_per_email(self):
        subs = [{"billingPeriod": "monthly"}]
        self._post("fan@example.com", subs)
        _, find, _ = self._post("FAN@example.com", subs)
        find.assert_not_called()
        self.assertEqual(len(mail.outbox), 1)

    def test_daily_quota(self):
        subs = [{"billingPeriod": "monthly"}]
        with mock.patch("sponsor.views.MANAGE_PER_DAY", 1), mock.patch("sponsor.views._admin_notify_quota", side_effect=[True, False]):
            self._post("a@example.com", subs)
            self._post("b@example.com", subs)
        self.assertEqual(len(mail.outbox), 1)

    def test_honeypot(self):
        resp, find, _ = self._post("fan@example.com", [{"billingPeriod": "monthly"}], website="spam")
        self.assertEqual(resp.status_code, 200)
        find.assert_not_called()
        self.assertEqual(len(mail.outbox), 0)

    def test_bad_email(self):
        resp, _, _ = self._post("not-an-email", [])
        self.assertEqual(resp.status_code, 400)


class PruneTests(TestCase):
    def test_clears_old_emails_only(self):
        old = SponsorCheckout.objects.create(session_id="a", plan="coffee", amount=100, mode="live", email="old@example.com", last_paid_at=timezone.now() - timedelta(days=731))
        new = SponsorCheckout.objects.create(session_id="b", plan="coffee", amount=100, mode="live", email="new@example.com", last_paid_at=timezone.now() - timedelta(days=10))
        call_command("prune_sponsors", stdout=io.StringIO())
        old.refresh_from_db()
        new.refresh_from_db()
        self.assertEqual(old.email, "")
        self.assertEqual(new.email, "new@example.com")
        self.assertEqual(old.amount, 100)
