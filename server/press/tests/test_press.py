from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from orgs.management.commands.indexnow_ping import collect_paths
from press.models import PressKit, PressRelease
from press.views import DEFAULT_ABOUT


def make(**kw):
    data = {"title": "標題", "summary": "摘要", "body": "內文", "status": PressRelease.Status.PUBLISHED}
    data.update(kw)
    return PressRelease.objects.create(**data)


class PressApiTests(TestCase):
    def setUp(self):
        PressRelease.objects.all().delete()  # 0002 放的第一篇草稿不影響測試

    def test_draft_hidden_everywhere(self):
        make(slug="draft-one", status=PressRelease.Status.DRAFT)
        self.assertEqual(self.client.get("/api/press").json()["releases"], [])
        self.assertEqual(self.client.get("/api/press/draft-one").status_code, 404)

    def test_publish_then_unpublish(self):
        r = make(slug="pub", status=PressRelease.Status.DRAFT)
        r.status = PressRelease.Status.PUBLISHED
        r.save()
        self.assertIsNotNone(r.published_at)  # 發布時自動填現在
        rows = self.client.get("/api/press").json()["releases"]
        self.assertEqual([x["slug"] for x in rows], ["pub"])
        detail = self.client.get("/api/press/pub").json()
        self.assertEqual(detail["body"], "內文")
        r.status = PressRelease.Status.DRAFT
        r.save()
        self.assertEqual(self.client.get("/api/press/pub").status_code, 404)

    def test_future_publish_time_hidden(self):
        make(slug="later", published_at=timezone.now() + timedelta(days=1))
        self.assertEqual(self.client.get("/api/press").json()["releases"], [])
        self.assertEqual(self.client.get("/api/press/later").status_code, 404)

    def test_newest_first(self):
        now = timezone.now()
        make(slug="old", published_at=now - timedelta(days=3))
        make(slug="new", published_at=now - timedelta(days=1))
        self.assertEqual([x["slug"] for x in self.client.get("/api/press").json()["releases"]], ["new", "old"])

    def test_auto_slug_from_date(self):
        a = make(published_at=timezone.now())
        b = make(published_at=timezone.now())
        self.assertRegex(a.slug, r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(b.slug, f"{a.slug}-2")

    def test_kit_defaults_and_override(self):
        kit = self.client.get("/api/press").json()["kit"]
        self.assertEqual(kit, {"about": DEFAULT_ABOUT, "contact": ""})
        PressKit.objects.create(about="自訂簡介", contact="press@example.org")
        kit = self.client.get("/api/press").json()["kit"]
        self.assertEqual(kit, {"about": "自訂簡介", "contact": "press@example.org"})


class FirstDraftMigrationTests(TestCase):
    def test_first_draft_is_draft(self):
        r = PressRelease.objects.get(slug="2026-year-end-giving")
        self.assertEqual(r.status, PressRelease.Status.DRAFT)
        self.assertIn("102,093", r.body)
        self.assertFalse(r.is_public)


class PressAdminTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("boss", "boss@example.org", "pw-for-tests-only")
        self.client.force_login(self.admin)

    def test_admin_pages_open(self):
        r = PressRelease.objects.get(slug="2026-year-end-giving")
        self.assertEqual(self.client.get("/admin/press/pressrelease/").status_code, 200)
        self.assertEqual(self.client.get(f"/admin/press/pressrelease/{r.pk}/change/").status_code, 200)
        self.assertEqual(self.client.get("/admin/press/presskit/add/").status_code, 200)

    def test_publish_action(self):
        r = PressRelease.objects.get(slug="2026-year-end-giving")
        self.client.post(
            "/admin/press/pressrelease/", {"action": "publish", "_selected_action": [r.pk]}, follow=True
        )
        r.refresh_from_db()
        self.assertTrue(r.is_public)


class IndexNowTests(TestCase):
    def test_recent_press_in_daily_ping(self):
        PressRelease.objects.all().delete()
        self.assertNotIn("/press", collect_paths(False, 26))
        make(slug="fresh")
        make(slug="hidden", status=PressRelease.Status.DRAFT)
        paths = collect_paths(False, 26)
        self.assertIn("/press", paths)
        self.assertIn("/press/fresh", paths)
        self.assertNotIn("/press/hidden", paths)
