"""組織標誌（LK-68）：抓到直接上架、組織頁與列表看得到、管理員換圖／下架／不再抓取、不進 crawl all。"""

import base64
import io
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import TestCase
from npofile_crawler import logo as crawler_logo
from npofile_crawler.items import Item
from PIL import Image

from crawling import logo_targets
from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRecord, OrgLogoCheck
from orgs.models import Organization, OrgLogo

UBN = "00968297"


def webp(w=120, h=120, color=(10, 120, 200, 255)):
    buf = io.BytesIO()
    Image.new("RGBA", (w, h), color).save(buf, "WEBP")
    return buf.getvalue()


def item(data=None, ubn=UBN, method="logo_img", page_url="https://npo.example.org/"):
    data = data or webp()
    logo = crawler_logo.Logo(data, 120, 120, method, page_url + "img/logo.png", page_url)
    return logo.item(ubn)


class LogoIngestTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite_logo")
        self.org = Organization.objects.create(ubn=UBN, name="財團法人自閉症基金會", website="https://npo.example.org/")

    def detail(self):
        return self.client.get(f"/api/orgs/{UBN}").json()["logo"]

    def test_published_directly_and_shown(self):
        self.assertTrue(self.source.auto_approve)
        run = run_source(self.source, items=[item()])
        self.assertEqual((run.created, run.applied, run.pending), (1, 1, 0))
        logo = self.detail()
        self.assertTrue(logo["url"].startswith(f"/api/orgs/{UBN}/logo?v="))
        self.assertEqual((logo["width"], logo["height"], logo["page_url"]), (120, 120, "https://npo.example.org/"))
        resp = self.client.get(logo["url"])
        self.assertEqual((resp.status_code, resp["Content-Type"]), (200, "image/webp"))
        self.assertIn("max-age=604800", resp["Cache-Control"])
        self.assertEqual(self.client.get(logo["url"], HTTP_IF_NONE_MATCH=resp["ETag"]).status_code, 304)
        saved = OrgLogo.objects.get()
        self.assertEqual((saved.method, saved.image_url), ("logo_img", "https://npo.example.org/img/logo.png"))
        self.assertIsNotNone(saved.fetched_on)

    def test_record_keeps_no_image_bytes(self):
        run_source(self.source, items=[item()])
        payload = CrawlRecord.objects.get(kind="logo").payload
        self.assertNotIn("image_b64", payload)
        self.assertEqual(len(payload["sha256"]), 64)

    def test_no_logo_is_null_and_endpoint_404(self):
        self.assertIsNone(self.detail())
        self.assertEqual(self.client.get(f"/api/orgs/{UBN}/logo").status_code, 404)

    def test_new_image_replaces_old(self):
        run_source(self.source, items=[item()])
        first = self.detail()["url"]
        run_source(self.source, items=[item(webp(color=(200, 10, 10, 255)))])
        self.assertNotEqual(self.detail()["url"], first)
        self.assertEqual(OrgLogo.objects.count(), 1)

    def test_hidden_not_shown_but_still_updated(self):
        run_source(self.source, items=[item()])
        OrgLogo.objects.update(status=OrgLogo.Status.HIDDEN)
        self.assertIsNone(self.detail())
        self.assertEqual(self.client.get(f"/api/orgs/{UBN}/logo").status_code, 404)
        old = OrgLogo.objects.get().sha256
        run_source(self.source, items=[item(webp(color=(0, 200, 0, 255)))])
        logo = OrgLogo.objects.get()
        self.assertNotEqual(logo.sha256, old)
        self.assertEqual(logo.status, OrgLogo.Status.HIDDEN)

    def test_blocked_and_manual_not_overwritten(self):
        for kw in ({"status": OrgLogo.Status.BLOCKED}, {"manual": True}):
            OrgLogo.objects.all().delete()
            OrgLogo.objects.create(organization=self.org, sha256="a" * 64, image=b"x", **kw)
            run_source(self.source, items=[item(webp(color=(kw.get("manual") and 1 or 2, 0, 0, 255)))])
            self.assertEqual(OrgLogo.objects.get().sha256, "a" * 64)
        self.assertIn("沒有覆蓋", CrawlRecord.objects.filter(kind="logo").last().review_note)

    def test_list_has_logo_url(self):
        Organization.objects.create(ubn="11111111", name="沒有標誌協會", has_data=True)
        self.org.has_data = True
        self.org.save()
        run_source(self.source, items=[item()])
        rows = {r["ubn"]: r for r in self.client.get("/api/orgs").json()["results"]}
        self.assertTrue(rows[UBN]["logo_url"].startswith(f"/api/orgs/{UBN}/logo?v="))
        self.assertIsNone(rows["11111111"]["logo_url"])

    def test_bad_image_data_does_not_break_batch(self):
        bad = Item("logo", UBN, {"image_b64": "", "sha256": "", "width": 0, "height": 0}, external_id=UBN)
        run = run_source(self.source, items=[bad])
        self.assertEqual(run.status, "success")
        self.assertFalse(OrgLogo.objects.exists())


class PlatformDuplicateTests(TestCase):
    """LK-177：不同網站的組織抓到同一張圖＝平台圖示，都不顯示；同一個官網的兩個組織可以共用。"""

    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite_logo")
        Organization.objects.create(ubn=UBN, name="社團法人甲協會", website="https://a.oen.tw/")
        Organization.objects.create(ubn="00968298", name="社團法人乙協會", website="https://b.oen.tw/")

    def test_same_image_on_two_sites_dropped(self):
        run_source(self.source, items=[item(page_url="https://a.oen.tw/")])
        self.assertEqual(OrgLogo.objects.count(), 1)
        run_source(self.source, items=[item(ubn="00968298", page_url="https://b.oen.tw/")])
        self.assertEqual(OrgLogo.objects.count(), 0)
        self.assertIn("同一張圖", CrawlRecord.objects.filter(kind="logo").order_by("-pk").first().review_note)

    def test_same_site_sister_orgs_share(self):
        run_source(self.source, items=[item(page_url="https://www.npo.example.org/")])
        run_source(self.source, items=[item(ubn="00968298", page_url="https://npo.example.org/")])
        self.assertEqual(OrgLogo.objects.count(), 2)

    def test_manual_logo_not_counted(self):
        run_source(self.source, items=[item(page_url="https://a.oen.tw/")])
        OrgLogo.objects.update(manual=True)
        run_source(self.source, items=[item(ubn="00968298", page_url="https://b.oen.tw/")])
        self.assertEqual(OrgLogo.objects.count(), 2)


class LogoTargetTests(TestCase):
    def test_skips_blocked_manual_social_and_no_website(self):
        mk = Organization.objects.create
        a = mk(ubn="11111111", name="甲", website="https://a.example.org/")
        b = mk(ubn="22222222", name="乙", website="https://b.example.org/")
        c = mk(ubn="33333333", name="丙", website="https://c.example.org/")
        mk(ubn="44444444", name="丁", website="https://www.facebook.com/d")
        mk(ubn="55555555", name="戊")
        OrgLogo.objects.create(organization=b, status=OrgLogo.Status.BLOCKED)
        OrgLogo.objects.create(organization=c, manual=True)
        self.assertEqual([t[0] for t in logo_targets.targets()], [a.ubn])
        self.assertTrue(OrgLogoCheck.objects.filter(ubn=a.ubn).exists())

    def test_least_recently_checked_first(self):
        Organization.objects.create(ubn="11111111", name="甲", website="https://a.example.org/")
        Organization.objects.create(ubn="22222222", name="乙", website="https://b.example.org/")
        list(logo_targets.targets())  # 兩家都找過了；甲先
        self.backdate()
        gen = logo_targets.targets()
        self.assertEqual(next(gen)[0], "11111111")
        self.backdate()
        self.assertEqual([t[0] for t in logo_targets.targets()], ["22222222", "11111111"])

    def backdate(self, days=8):
        from datetime import timedelta

        from django.utils import timezone

        for check in OrgLogoCheck.objects.all():  # 一筆一筆往前推，保留彼此先後
            OrgLogoCheck.objects.filter(pk=check.pk).update(checked_at=check.checked_at - timedelta(days=days))

    def test_checked_this_week_skipped_unless_website_changed(self):
        """LK-121：每天跑，但一週內找過、官網沒換的不再找；官網換了隔天就找；--ubn 不管一週內找過沒。"""
        a = Organization.objects.create(ubn="11111111", name="甲", website="https://a.example.org/")
        Organization.objects.create(ubn="22222222", name="乙", website="https://b.example.org/")
        list(logo_targets.targets())
        self.assertEqual(list(logo_targets.targets()), [])
        a.website = "https://new-a.example.org/"
        a.save()
        self.assertEqual([t[0] for t in logo_targets.targets()], ["11111111"])
        self.assertEqual([t[0] for t in logo_targets.targets(only=["22222222"])], ["22222222"])
        self.backdate(days=6)
        self.assertEqual(list(logo_targets.targets()), [])
        self.backdate(days=2)
        self.assertEqual(len(list(logo_targets.targets())), 2)


class LogoScheduleTests(TestCase):
    def test_crawl_all_skips_weekly_source(self):
        CrawlerSource.objects.exclude(key="orgsite_logo").update(enabled=False)
        out = StringIO()
        with mock.patch("crawling.management.commands.crawl.run_source") as run:
            call_command("crawl", "all", stdout=out)
        run.assert_not_called()
        self.assertIn("另外排程", out.getvalue())

    def test_named_run_uses_targets(self):
        Organization.objects.create(ubn=UBN, name="甲", website="https://npo.example.org/")
        with mock.patch("npofile_crawler.logo.pick", return_value=None) as pick:
            run = run_source(CrawlerSource.objects.get(key="orgsite_logo"), client=mock.Mock())
        self.assertEqual(run.status, "success")
        self.assertEqual(pick.call_args.args[1:], ("https://npo.example.org/", "甲"))

    def test_no_due_targets_is_success(self):
        """LK-300：一週內都找過了（候選 0 家），抓到 0 筆是正常的：不算失敗、執行紀錄寫原因。"""
        Organization.objects.create(ubn=UBN, name="甲", website="https://npo.example.org/")
        list(logo_targets.targets())  # 剛找過，今天沒有到期的
        out, err = StringIO(), StringIO()
        with mock.patch("npofile_crawler.logo.pick") as pick:
            call_command("crawl", "orgsite_logo", stdout=out, stderr=err)
        pick.assert_not_called()
        self.assertNotIn("一筆都沒抓到", err.getvalue())
        self.assertIn(logo_targets.NOTHING_DUE_NOTE, out.getvalue())
        run = CrawlerSource.objects.get(key="orgsite_logo").runs.latest("started_at")
        self.assertEqual(run.status, "success")
        self.assertIn(logo_targets.NOTHING_DUE_NOTE, run.note)

    def test_due_targets_but_nothing_found_still_fails(self):
        """LK-300：有候選、卻一張標誌都沒找到，照舊當成來源可能改版（LK-12）。"""
        Organization.objects.create(ubn=UBN, name="甲", website="https://npo.example.org/")
        err = StringIO()
        with mock.patch("npofile_crawler.logo.pick", return_value=None) as pick:
            with self.assertRaises(CommandError):
                call_command("crawl", "orgsite_logo", stdout=StringIO(), stderr=err)
        pick.assert_called_once()
        self.assertIn("一筆都沒抓到", err.getvalue())
        run = CrawlerSource.objects.get(key="orgsite_logo").runs.latest("started_at")
        self.assertNotIn(logo_targets.NOTHING_DUE_NOTE, run.note)

    def test_default_minutes(self):
        self.assertEqual(CrawlerSource.objects.get(key="orgsite_logo").max_minutes, 180)

    def test_crontab_has_own_slot(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[3]
        # Docker 映像檔裡只有 docker/crontab、沒有 deploy/crontab：有哪份查哪份，一份都沒有才跳過
        found = [root / n for n in ("deploy/crontab", "docker/crontab") if (root / n).exists()]
        if not found:
            self.skipTest("這個環境沒有排程檔")
        for path in found:
            self.assertIn("crawl orgsite_logo", path.read_text(encoding="utf-8"), str(path))


class LogoAdminTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(self.admin)
        self.org = Organization.objects.create(ubn=UBN, name="甲基金會", website="https://npo.example.org/")

    def test_upload_replaces_and_locks(self):
        buf = io.BytesIO()
        Image.new("RGB", (600, 300), (255, 0, 0)).save(buf, "PNG")
        resp = self.client.post("/admin/orgs/orglogo/add/", {
            "organization": self.org.pk, "status": "shown", "note": "組織寄來新標誌",
            "upload": SimpleUploadedFile("logo.png", buf.getvalue(), content_type="image/png"),
        })
        self.assertEqual(resp.status_code, 302, getattr(resp, "context", None) and resp.context["adminform"].form.errors)
        logo = OrgLogo.objects.get()
        self.assertEqual((logo.width, logo.height, logo.manual, logo.method), (256, 128, True, "manual"))
        self.assertEqual(Image.open(io.BytesIO(bytes(logo.image))).format, "WEBP")
        self.assertIsNotNone(self.client.get(f"/api/orgs/{UBN}").json()["logo"])
        self.assertEqual(self.client.get(f"/admin/orgs/orglogo/{logo.pk}/change/").status_code, 200)
        self.assertEqual(self.client.get("/admin/orgs/orglogo/").status_code, 200)

    def test_bad_upload_rejected(self):
        resp = self.client.post("/admin/orgs/orglogo/add/", {
            "organization": self.org.pk, "status": "shown",
            "upload": SimpleUploadedFile("x.png", b"not an image", content_type="image/png"),
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(OrgLogo.objects.exists())

    def test_actions_hide_show_block(self):
        logo = OrgLogo.objects.create(organization=self.org, image=webp(), sha256="b" * 64, width=120, height=120)
        for action, status in (("hide", "hidden"), ("show", "shown"), ("block", "blocked")):
            self.client.post("/admin/orgs/orglogo/", {"action": action, "_selected_action": [str(logo.pk)]})
            logo.refresh_from_db()
            self.assertEqual(logo.status, status)
        self.assertIsNone(self.client.get(f"/api/orgs/{UBN}").json()["logo"])


class ImageReportKindTests(TestCase):
    def test_image_kind_accepted(self):
        from django.core.cache import cache
        from rest_framework.test import APIClient

        from community.models import DataReport

        cache.clear()
        Organization.objects.create(ubn=UBN, name="甲基金會")
        c = APIClient(enforce_csrf_checks=True)
        c.get("/api/auth/csrf")
        resp = c.post("/api/reports", {"ubn": UBN, "page_url": f"/orgs/{UBN}", "kind": "image",
                                       "message": "這不是我們的標誌，請移除"}, format="json",
                      HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value)
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(DataReport.objects.get().get_kind_display(), "圖片（標誌）有誤或希望移除")


class DecodeTests(TestCase):
    def test_item_payload_roundtrip(self):
        d = item().payload()
        self.assertEqual(Image.open(io.BytesIO(base64.b64decode(d["image_b64"]))).format, "WEBP")
