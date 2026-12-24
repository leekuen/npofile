import io
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from PIL import Image

from orgs.management.commands.indexnow_ping import collect_paths
from orgs.models import Organization, OrgLogo
from press import org_cards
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


CARDS = """前言

[組織卡片]
環境保護｜山和海的事
10000001｜海邊的垃圾，誰來撿？｜號召大家清沙灘。
10000002|留一塊荒野？|帶人走進自然。

動物保護｜替牠們說話
10000003｜誰替牠發聲？｜為動物發聲。
[/組織卡片]

結尾"""


class OrgCardsTests(TestCase):
    """組織卡片（LK-315）"""

    def setUp(self):
        for ubn, name in (
            ("10000001", "社團法人台灣海洋協會"), ("10000002", "財團法人荒野基金會"), ("10000003", "動物協會"),
        ):
            Organization.objects.create(ubn=ubn, name=name)
        self.client.force_login(get_user_model().objects.create_superuser("cards", "c@example.org", "x"))

    def save(self, body, status="draft"):
        return self.client.post("/admin/press/pressrelease/add/", {
            "title": "標題", "summary": "摘要", "body": body, "slug": "cards", "status": status,
            "published_at_0": "", "published_at_1": "",
            "images-TOTAL_FORMS": "0", "images-INITIAL_FORMS": "0", "images-MIN_NUM_FORMS": "0", "images-MAX_NUM_FORMS": "1000",
        })

    def assertBlocked(self, body, message):
        resp = self.save(body)
        self.assertContains(resp, message)
        self.assertFalse(PressRelease.objects.filter(slug="cards").exists())

    def test_published_brings_names_and_order(self):
        self.assertEqual(self.save(CARDS, "published").status_code, 302)
        orgs = self.client.get("/api/press/cards").json()["orgs"]
        self.assertEqual([o["ubn"] for o in orgs], ["10000001", "10000002", "10000003"])
        self.assertEqual([o["name"] for o in orgs], ["台灣海洋協會", "荒野基金會", "動物協會"])
        self.assertIsNone(orgs[0]["logo_url"])

    def test_logo_url_when_shown(self):
        org = Organization.objects.get(ubn="10000001")
        OrgLogo.objects.create(organization=org, status=OrgLogo.Status.SHOWN, sha256="a" * 64)
        make(slug="cards", body=CARDS)
        self.assertIn("/api/orgs/10000001/logo", self.client.get("/api/press/cards").json()["orgs"][0]["logo_url"])

    def test_draft_is_404(self):
        self.save(CARDS)
        self.assertEqual(self.client.get("/api/press/cards").status_code, 404)

    def test_plain_release_has_no_orgs(self):
        make(slug="plain", body="統編 10000001｜不是卡片")
        self.assertEqual(self.client.get("/api/press/plain").json()["orgs"], [])

    def test_windows_newlines(self):
        self.assertEqual(self.save(CARDS.replace("\n", "\r\n"), "published").status_code, 302)
        self.assertEqual(len(self.client.get("/api/press/cards").json()["orgs"]), 3)

    def test_bad_format_blocked(self):
        for body, message in (
            (CARDS.replace("[/組織卡片]", ""), "少了一行 [/組織卡片]"),
            (CARDS.replace("[組織卡片]\n", "", 1), "[/組織卡片] 前面沒有 [組織卡片]"),
            (CARDS.replace("環境保護", "環保"), "「環保」不是領域名稱"),
            (CARDS.replace("動物保護", "環境保護"), "領域「環境保護」重複了"),
            (CARDS.replace("｜號召大家清沙灘。", ""), "要寫成：統編｜問題｜介紹"),
            (CARDS.replace("10000002", "10000001"), "10000001 重複了"),
            (CARDS.replace("10000003", "1000003"), "看不懂"),
            (CARDS.replace("10000003｜誰替牠發聲？｜為動物發聲。\n", ""), "「動物保護」下面沒有組織"),
            (CARDS.replace("環境保護｜山和海的事\n", ""), "前面要先有一行領域"),
            ("[組織卡片]\n[/組織卡片]", "裡面沒有領域"),
        ):
            with self.subTest(message):
                self.assertBlocked(body, message)

    def test_missing_end_says_only_that(self):
        _, errors = org_cards.check(CARDS.replace("[/組織卡片]", "") + "\n\n一般段落\n- 條列")
        self.assertEqual(errors, ["[組織卡片] 後面少了一行 [/組織卡片]"])

    def test_unknown_org_blocked(self):
        self.assertBlocked(CARDS.replace("10000003", "99999999"), "統編 99999999 在網站上查不到組織")

    def test_one_query_for_many_orgs(self):
        make(slug="cards", body=CARDS)
        with self.assertNumQueries(1):
            org_cards.orgs(CARDS)
        with self.assertNumQueries(0):
            org_cards.orgs("沒有卡片")
