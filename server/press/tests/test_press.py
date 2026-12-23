import io
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from PIL import Image

from orgs.management.commands.indexnow_ping import collect_paths
from press.models import PressImage, PressKit, PressRelease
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


def png(color="red", size=(1080, 1350), fmt="PNG", exif=None):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, fmt, **({"exif": exif} if exif else {}))
    return buf.getvalue()


class PressImageTests(TestCase):
    """新聞稿內文的圖（LK-314）：從後台表單存，從公開網址看。"""

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("boss", "boss@example.org", "pw-for-tests-only")
        self.client.force_login(self.admin)
        self.r = make(slug="with-image", body="前\n\n[圖1]\n\n後")
        self.url = f"/admin/press/pressrelease/{self.r.pk}/change/"

    def save(self, *images, body=None, status="published"):
        """images：每張 {number, alt, upload?, id?, DELETE?}；回傳後台的回應（302＝存檔成功）"""
        data = {
            "title": "標題", "summary": "摘要", "body": self.r.body if body is None else body, "status": status,
            "slug": "with-image", "published_at_0": "2026-12-01", "published_at_1": "00:00:00",
            "images-TOTAL_FORMS": len(images), "images-INITIAL_FORMS": sum("id" in i for i in images),
        }
        for n, image in enumerate(images):
            row = {"alt": "說明", "caption": "", "release": self.r.pk, **image}
            if isinstance(row.get("upload"), bytes):
                row["upload"] = SimpleUploadedFile("a.png", row["upload"])
            data.update({f"images-{n}-{k}": v for k, v in row.items()})
        return self.client.post(self.url, data)

    def images(self):
        return self.client.get("/api/press/with-image").json()["images"]

    def test_upload_publish_and_withdraw(self):
        self.assertEqual(self.save({"number": 1, "upload": png(), "alt": "四步驟", "caption": "圖說"}).status_code, 302)
        [m] = self.images()
        self.assertEqual((m["number"], m["width"], m["height"], m["alt"], m["caption"]), (1, 1080, 1350, "四步驟", "圖說"))
        self.assertEqual(self.client.get(self.url).status_code, 200)  # 有預覽圖時編輯頁打得開
        self.client.logout()
        resp = self.client.get(m["url"])
        self.assertEqual((resp.status_code, resp["Content-Type"]), (200, "image/webp"))
        self.assertEqual(self.client.get(m["url"], headers={"If-None-Match": resp["ETag"]}).status_code, 304)
        for change in ({"status": "draft"}, {"status": "published", "published_at": timezone.now() + timedelta(days=1)}):
            PressRelease.objects.filter(pk=self.r.pk).update(**change)
            self.assertEqual(self.client.get(m["url"]).status_code, 404)
            # 瀏覽器帶著舊的 ETag 回來問，也要是 404
            self.assertEqual(self.client.get(m["url"], headers={"If-None-Match": resp["ETag"]}).status_code, 404)

    def test_replace_changes_url(self):
        self.save({"number": 1, "upload": png()})
        old, pk = self.images()[0]["url"], self.r.images.get().pk
        self.assertEqual(self.save({"id": pk, "number": 1, "alt": "只改字"}).status_code, 302)
        self.assertEqual(self.images()[0]["url"], old)
        self.save({"id": pk, "number": 1, "upload": png("blue")})
        self.assertNotEqual(self.images()[0]["url"], old)

    def test_swap_numbers(self):
        self.save({"number": 1, "upload": png(), "alt": "甲"}, {"number": 2, "upload": png("blue"), "alt": "乙"})
        a, b = self.r.images.order_by("number")
        resp = self.save({"id": a.pk, "number": 2, "alt": "甲"}, {"id": b.pk, "number": 1, "alt": "乙"})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual([m["alt"] for m in self.images()], ["乙", "甲"])

    def test_rejected(self):
        ok = {"number": 1, "upload": png()}
        cases = [
            ([], "內文寫了 [圖1]"),
            ([{**ok, "number": 2}], "內文寫了 [圖1]"),
            ([{**ok, "alt": ""}], "此為必需欄位"),
            ([{"number": 1}], "請選擇圖片"),
            ([ok, {**ok, "upload": png("blue")}], "編號重複：1"),
            ([{**ok, "upload": b"<svg xmlns='http://www.w3.org/2000/svg'/>"}], "讀不了這個檔案"),
            ([{**ok, "upload": b"x" * (5 * 1024 * 1024 + 1)}], "檔案超過 5 MB"),
        ]
        for images, message in cases:
            with self.subTest(message=message, n=len(images)):
                resp = self.save(*images)
                self.assertContains(resp, message)
                self.assertEqual(self.r.images.count(), 0)

    def test_delete_image_still_used(self):
        self.save({"number": 1, "upload": png()})
        pk = self.r.images.get().pk
        self.assertContains(self.save({"id": pk, "number": 1, "DELETE": "on"}), "內文寫了 [圖1]")
        self.assertEqual(self.save({"id": pk, "number": 1, "DELETE": "on"}, body="沒有圖").status_code, 302)
        self.assertEqual(self.r.images.count(), 0)

    def test_no_image_release_saves_as_before(self):
        self.assertEqual(self.save(body="前\r\n\r\n見 [圖1] 說明").status_code, 302)
        self.assertEqual(self.images(), [])

    def test_exif_removed(self):
        exif = Image.Exif()
        exif[0x010F] = "CameraMaker"
        exif.get_ifd(0x8825)[1] = "N"
        photo = png(fmt="JPEG", exif=exif.tobytes())
        self.assertIn(b"CameraMaker", photo)
        self.save({"number": 1, "upload": photo})
        out = self.client.get(self.images()[0]["url"]).content
        self.assertNotIn(b"CameraMaker", out)
        self.assertEqual(len(Image.open(io.BytesIO(out)).getexif()), 0)

    def test_deleted_with_release(self):
        self.save({"number": 1, "upload": png()})
        self.r.delete()
        self.assertEqual(PressImage.objects.count(), 0)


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
