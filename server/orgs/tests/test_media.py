"""組織自己上傳的標誌與活動照片（LK-70）：權限、授權聲明、格式大小、去 EXIF、標誌優先、刪除。"""

import io

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image
from rest_framework.test import APIClient

from community.models import OrgClaim
from orgs import logo as org_logo
from orgs import media
from orgs.models import Organization, OrgLogo, OrgMedia


def jpeg_with_gps(size=(800, 600), orientation=None) -> bytes:
    img = Image.new("RGB", size, (200, 30, 30))
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"  # Make
    exif[0x8825] = {1: "N", 2: (25.0, 2.0, 3.0), 3: "E", 4: (121.0, 30.0, 0.0)}  # GPS
    if orientation:
        exif[0x0112] = orientation
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


def png_bytes(size=(300, 300)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", size, (0, 0, 255, 128)).save(buf, "PNG")
    return buf.getvalue()


class ProcessTests(TestCase):
    def test_strips_exif_and_gps(self):
        out, w, h = media.process(jpeg_with_gps(), OrgMedia.Kind.PHOTO)
        img = Image.open(io.BytesIO(out))
        self.assertEqual(img.format, "WEBP")
        self.assertEqual(len(img.getexif()), 0)
        self.assertNotIn(b"SecretCam", out)
        self.assertEqual((w, h), (800, 600))

    def test_applies_orientation_before_stripping(self):
        _, w, h = media.process(jpeg_with_gps((800, 600), orientation=6), OrgMedia.Kind.PHOTO)
        self.assertEqual((w, h), (600, 800))

    def test_photo_resized_and_logo_thumbnailed(self):
        _, w, h = media.process(jpeg_with_gps((4000, 2000)), OrgMedia.Kind.PHOTO)
        self.assertEqual((w, h), (1600, 800))
        _, w, h = media.process(png_bytes((1000, 500)), OrgMedia.Kind.LOGO)
        self.assertEqual(max(w, h), 256)

    def test_rejects_bad_files(self):
        with self.assertRaises(media.MediaError):
            media.process(b"not an image", OrgMedia.Kind.PHOTO)
        buf = io.BytesIO()
        Image.new("RGB", (10, 10)).save(buf, "GIF")
        with self.assertRaisesRegex(media.MediaError, "JPG、PNG 或 WebP"):
            media.process(buf.getvalue(), OrgMedia.Kind.PHOTO)
        with self.assertRaisesRegex(media.MediaError, "5 MB"):
            media.process(b"x" * (media.MAX_BYTES + 1), OrgMedia.Kind.PHOTO)

    def test_rejects_too_many_pixels(self):
        with self.settings():
            old = media.MAX_PIXELS
            media.MAX_PIXELS = 100
            try:
                with self.assertRaisesRegex(media.MediaError, "像素"):
                    media.process(png_bytes((20, 20)), OrgMedia.Kind.PHOTO)
            finally:
                media.MAX_PIXELS = old


class MediaApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(ubn="12345678", name="好好基金會", website="https://good.org.tw")
        self.other_org = Organization.objects.create(ubn="87654321", name="別的協會")
        User = get_user_model()
        self.manager = User.objects.create_user("m", "m@good.org.tw")
        OrgClaim.objects.create(user=self.manager, organization=self.org, name="王", email="m@good.org.tw",
                                method="domain", status="approved")
        self.client = APIClient()
        self.client.force_authenticate(self.manager)
        self.url = "/api/orgs/12345678/media"

    def upload(self, kind="photo", data=None, consent=True, client=None, url=None, **extra):
        body = {"kind": kind, "file": SimpleUploadedFile("a.jpg", data or jpeg_with_gps(), "image/jpeg"), **extra}
        if consent:
            body.update(consent_rights="true", consent_people="true")
        return (client or self.client).post(url or self.url, body, format="multipart", REMOTE_ADDR="203.0.113.9")

    def test_upload_requires_both_consents_and_records_them(self):
        r = self.upload(consent=False)
        self.assertEqual(r.status_code, 400)
        r = self.upload(consent=False, consent_rights="true")
        self.assertEqual(r.status_code, 400)
        r = self.upload(caption="淨灘活動", photographer="李小華")
        self.assertEqual(r.status_code, 201, r.content)
        m = OrgMedia.objects.get()
        self.assertEqual((m.uploaded_by, m.consent_ip), (self.manager, "203.0.113.9"))
        self.assertTrue(m.consent_rights and m.consent_people and m.consent_at)

    def test_only_manager_of_this_org_can_upload_or_delete(self):
        anon = APIClient()
        self.assertIn(self.upload(client=anon).status_code, (401, 403))
        donor = APIClient()
        donor.force_authenticate(get_user_model().objects.create_user("d", "d@gmail.com"))
        self.assertEqual(self.upload(client=donor).status_code, 403)
        # 別的組織的管理者
        self.assertEqual(self.upload(url="/api/orgs/87654321/media").status_code, 403)
        # 待核准、撤銷的不算
        OrgClaim.objects.update(status="revoked")
        self.assertEqual(self.upload().status_code, 403)

    def test_public_listing_hides_uploader_and_consent(self):
        self.upload(caption="說明", photographer="攝影者")
        body = APIClient().get(self.url).json()
        self.assertFalse(body["can_manage"])
        self.assertEqual(body["photos"][0]["caption"], "說明")
        detail = APIClient().get("/api/orgs/12345678").content.decode()
        for secret in ("203.0.113.9", "consent", "uploaded_by", "m@good.org.tw"):
            self.assertNotIn(secret, detail)
        self.assertIn('"photographer":"攝影者"', detail.replace(" ", ""))

    def test_image_served_without_exif(self):
        self.upload()
        photo = APIClient().get(self.url).json()["photos"][0]
        r = APIClient().get(photo["url"])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/webp")
        self.assertNotIn(b"SecretCam", r.content)

    def test_max_photos(self):
        for _ in range(media.MAX_PHOTOS):
            self.assertEqual(self.upload().status_code, 201)
        r = self.upload()
        self.assertEqual(r.status_code, 400)
        self.assertIn("先刪掉一張", r.json()["error"]["message"])

    def test_uploaded_logo_wins_and_delete_falls_back(self):
        auto = OrgLogo.objects.create(organization=self.org, image=b"auto", sha256="a" * 64, width=10, height=10)
        self.assertEqual(org_logo.for_org(self.org)["url"], org_logo.url(self.org.ubn, auto.sha256))
        self.upload(kind="logo", data=png_bytes())
        self.upload(kind="logo", data=png_bytes((400, 200)))  # 第二張換掉第一張
        self.assertEqual(OrgMedia.objects.filter(kind="logo").count(), 1)
        mine = OrgMedia.objects.get(kind="logo")
        info = org_logo.for_org(self.org)
        self.assertTrue(info["uploaded"])
        self.assertEqual(info["url"], org_logo.url(self.org.ubn, mine.sha256))
        listed = org_logo.with_logo(Organization.objects.filter(pk=self.org.pk)).get()
        self.assertEqual(listed.logo_sha, mine.sha256)
        self.assertEqual(APIClient().get("/api/orgs/12345678/logo").content, bytes(mine.image))
        # 官網的被下架也照樣顯示上傳的
        OrgLogo.objects.update(status=OrgLogo.Status.BLOCKED)
        self.assertTrue(org_logo.for_org(self.org)["uploaded"])
        OrgLogo.objects.update(status=OrgLogo.Status.SHOWN)
        # 刪掉上傳的 → 退回官網抓的
        r = self.client.delete(f"{self.url}/{mine.pk}")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(org_logo.for_org(self.org)["uploaded"])
        self.assertEqual(APIClient().get("/api/orgs/12345678/logo").content, b"auto")

    def test_delete_is_idempotent_and_scoped(self):
        self.upload()
        pk = OrgMedia.objects.get().pk
        self.assertEqual(self.client.delete(f"{self.url}/{pk}").status_code, 200)
        self.assertEqual(self.client.delete(f"{self.url}/{pk}").status_code, 200)
        self.assertFalse(OrgMedia.objects.exists())
        # 用別的組織的網址刪不到這個組織的圖
        self.upload()
        pk = OrgMedia.objects.get().pk
        other = get_user_model().objects.create_user("o", "o@x.org.tw")
        OrgClaim.objects.create(user=other, organization=self.other_org, name="李", email="o@x.org.tw",
                                method="manual", status="approved")
        c = APIClient()
        c.force_authenticate(other)
        c.delete(f"/api/orgs/87654321/media/{pk}")
        self.assertTrue(OrgMedia.objects.filter(pk=pk).exists())
        self.assertEqual(c.delete(f"{self.url}/{pk}").status_code, 403)

    def test_staff_can_manage(self):
        staff = APIClient()
        staff.force_authenticate(get_user_model().objects.create_user("s", "s@x.com", is_staff=True))
        self.assertEqual(self.upload(client=staff).status_code, 201)


class MediaAdminTests(TestCase):
    def test_admin_lists_consent_record(self):
        org = Organization.objects.create(ubn="12345678", name="好好基金會")
        admin = get_user_model().objects.create_superuser("root", "root@x.com", "pw-Strong-123")
        data, w, h = media.process(png_bytes(), OrgMedia.Kind.PHOTO)
        from django.utils import timezone

        m = OrgMedia.objects.create(organization=org, kind="photo", image=data, sha256=media.sha(data), width=w, height=h,
                                    uploaded_by=admin, consent_rights=True, consent_people=True,
                                    consent_at=timezone.now(), consent_ip="198.51.100.7")
        self.client.force_login(admin)
        self.assertEqual(self.client.get("/admin/orgs/orgmedia/").status_code, 200)
        self.assertContains(self.client.get(f"/admin/orgs/orgmedia/{m.pk}/change/"), "198.51.100.7")


class ConsentIpRetentionTests(TestCase):
    """LK-203：勾選聲明的 IP 只留 90 天，之後由每天的 prune_old_records 清空；勾選時間與帳號照留。"""

    def test_old_consent_ip_cleared(self):
        from datetime import timedelta
        from io import StringIO

        from django.core.management import call_command
        from django.utils import timezone

        org = Organization.objects.create(ubn="12345678", name="好好基金會")
        user = get_user_model().objects.create_user("u", "u@x.com")
        data, w, h = media.process(png_bytes(), OrgMedia.Kind.PHOTO)
        common = dict(organization=org, kind="photo", image=data, sha256=media.sha(data), width=w, height=h,
                      uploaded_by=user, consent_rights=True, consent_people=True)
        old = OrgMedia.objects.create(**common, consent_at=timezone.now() - timedelta(days=91), consent_ip="198.51.100.7")
        new = OrgMedia.objects.create(**{**common, "sha256": "x" * 64}, consent_at=timezone.now() - timedelta(days=10),
                                      consent_ip="198.51.100.8")
        out = StringIO()
        call_command("prune_old_records", "--dry-run", stdout=out)
        self.assertIn("圖片聲明 IP（清空） 1 筆", out.getvalue())
        old.refresh_from_db()
        self.assertEqual(old.consent_ip, "198.51.100.7")  # 試算不動
        call_command("prune_old_records", stdout=StringIO())
        old.refresh_from_db()
        new.refresh_from_db()
        self.assertIsNone(old.consent_ip)
        self.assertEqual((old.uploaded_by, old.consent_rights), (user, True))
        self.assertEqual(new.consent_ip, "198.51.100.8")
