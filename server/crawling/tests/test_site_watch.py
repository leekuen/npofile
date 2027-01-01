"""官網疑似換人（LK-317）：結果怎麼記、什麼時候停、誰跳過、公開輸出、後台三個動作。不連網。"""

from datetime import date, timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone
from npofile_crawler import sitewatch as w

from analytics.search_terms import validate
from crawling import (impact_targets, logo_targets, mission_targets, orgsite_targets, partner_targets, site_watch)
from crawling.ingest import _apply_mission
from crawling.models import CrawlerSource, CrawlRecord, OrgSiteWatch
from orgs import open_data
from orgs.models import Organization, OrgDocument, OrgLogo, OrgMission
from updates.management.commands import crawl_updates
from updates.models import OrgPost, OrgSocial

SITE = "https://npo.org.tw/"
K, S = OrgSiteWatch.Kind, OrgSiteWatch.State


def V(kind, named=False, final=SITE):
    return w.Verdict(kind, "原因", "標題", final, named)


SUSPECT, REVIEW, DNS, UNREAD, OK = V("suspect"), V("review"), V("dns"), V("unreadable"), V("ok", True)


class Base(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn="11111111", name="財團法人測試基金會", website=SITE, phone="02-1")
        Organization.objects.filter(pk=self.org.pk).update(has_data=True)
        self.t = timezone.now()

    def see(self, v, days=0, website=SITE):
        return site_watch.apply_result(self.org.pk, website, v, self.t + timedelta(days=days))

    def held(self):
        self.org.refresh_from_db()
        return site_watch.is_held(self.org)

    def row(self):
        return OrgSiteWatch.objects.get(organization=self.org)


class ApplyTests(Base):
    def test_suspect_holds_review_does_not(self):
        self.see(REVIEW)
        self.assertEqual((self.row().state, self.held()), (S.OPEN, False))
        self.see(SUSPECT, 7)
        self.assertTrue(self.held())

    def test_dns_needs_two_checks_six_days_apart(self):
        self.see(DNS)
        self.assertEqual((self.row().state, self.held()), (S.NONE, False))
        self.see(DNS, 1)
        self.assertFalse(self.held(), "隔天重跑不能湊成兩次")
        self.see(DNS, 7)
        self.assertEqual((self.row().dns_misses, self.held()), (2, True))

    def test_dns_count_restarts_after_readable(self):
        self.see(DNS)
        self.see(OK, 7)
        self.see(DNS, 14)
        self.assertFalse(self.held())

    def test_blocked_page_between_misses_restarts_count(self):
        self.see(DNS)
        self.see(V("unreadable"), 7)  # 有回應（擋機器人、錯誤頁）＝網域在
        self.see(DNS, 14)
        self.assertEqual((self.row().dns_misses, self.held()), (1, False))
        self.see(V("unreadable", final=""), 21)  # 完全連不上：看不出網域在不在，不歸零
        self.see(DNS, 28)
        self.assertTrue(self.held())

    def test_domain_back_without_name_stays_held(self):
        self.see(DNS)
        self.see(DNS, 7)
        self.see(REVIEW, 14)
        self.assertEqual((self.row().kind, self.held()), (K.SUSPECT, True))
        self.see(OK, 21)
        self.assertEqual((self.row().state, self.held()), (S.NONE, False))

    def test_unreadable_keeps_last_result(self):
        self.see(UNREAD)
        self.assertEqual((self.row().state, self.held()), (S.NONE, False))
        self.see(SUSPECT, 7)
        self.see(UNREAD, 14)
        self.assertTrue(self.held())

    def test_website_changed(self):
        self.see(SUSPECT)
        # 名冊匯入走 bulk_update，不發訊號：換了網址馬上恢復，換回來又停
        Organization.objects.filter(pk=self.org.pk).update(website="https://new.org.tw/")
        self.assertFalse(self.held())
        self.assertIsNone(self.see(SUSPECT, 7), "檢查期間官網改掉的不記")
        self.see(OK, 7, "https://new.org.tw/")
        self.assertEqual(self.row().state, S.NONE)

    def test_cleared_only_comes_back_as_new_suspect(self):
        self.see(SUSPECT)
        self.assertEqual(site_watch.clear(self.row()), "")
        self.assertFalse(self.held())
        self.see(SUSPECT, 7)
        self.assertEqual(self.row().state, S.CLEARED)
        self.see(REVIEW, 14)
        self.assertEqual(self.row().state, S.CLEARED)
        self.see(SUSPECT, 21)
        self.assertEqual((self.row().state, self.held()), (S.OPEN, True))

    def test_cleared_comes_back_when_domain_expires(self):
        self.see(REVIEW)
        site_watch.clear(self.row())
        self.see(DNS, 7)
        self.assertEqual((self.row().state, self.held()), (S.CLEARED, False), "只有一次查不到還不列")
        self.see(DNS, 14)
        self.assertEqual((self.row().state, self.row().kind, self.held()), (S.OPEN, K.DNS, True))
        self.see(REVIEW, 21)
        self.assertTrue(self.held(), "網域被買走、換成別的內容，繼續停")

    def test_cleared_dns_is_not_listed_again(self):
        self.see(DNS)
        self.see(DNS, 7)
        site_watch.clear(self.row())
        self.see(DNS, 14)
        self.assertEqual((self.row().state, self.held()), (S.CLEARED, False))


AGAIN = "按過「沒問題」，之後又查不到網域"


class ClaimDoubtTests(Base):
    """組織認領要不要由管理員確認（LK-319）：每種狀態都用檢查與後台動作走出來。"""

    def doubt(self):
        return site_watch.claim_doubt(Organization.objects.get(pk=self.org.pk))

    def clear(self, days):
        with mock.patch("crawling.site_watch.timezone.now", return_value=self.t + timedelta(days=days)):
            self.assertEqual(site_watch.clear(self.row()), "")

    def test_unchecked_unreadable_ok(self):
        self.assertEqual(self.doubt(), "", "還沒檢查")
        self.see(UNREAD)
        self.assertEqual(self.doubt(), "", "讀不到")
        self.see(OK, 7)
        self.assertEqual(self.doubt(), "", "正常")

    def test_first_dns_miss_counts(self):
        self.see(DNS)
        self.assertEqual((self.held(), self.doubt()), (False, "網域查不到"), "第一次就算，不等隱藏官網的連續兩次")
        self.see(V("unreadable"), 7)
        self.assertEqual((self.row().dns_misses, self.doubt()), (0, "網域查不到"), "有回應但讀不到內容，還不算正常")
        self.see(OK, 14)
        self.assertEqual(self.doubt(), "")

    def test_waiting_for_decision(self):
        self.see(REVIEW)
        self.assertEqual(self.doubt(), "待看，等你決定")
        self.see(SUSPECT, 7)
        self.assertEqual(self.doubt(), "疑似換人，等你決定")
        self.see(OK, 14)
        self.assertEqual(self.doubt(), "")

    def test_cleared_until_next_dns_miss(self):
        self.see(REVIEW)
        self.clear(1)
        self.assertEqual(self.doubt(), "")
        self.see(DNS, 7)
        self.assertEqual((self.row().state, self.doubt()), (S.CLEARED, AGAIN))
        self.see(OK, 14)
        self.assertEqual(self.doubt(), "")

    def test_cleared_then_missing_stays_until_ok_or_cleared_again(self):
        """網站有回應但檢查還沒恢復正常的不算；管理員可以再按一次「沒問題」。"""
        self.see(REVIEW)
        self.clear(1)
        self.assertEqual(site_watch.clear(self.row()), "不是「等你決定」的", "沒有新的問題，不用再按")
        self.see(DNS, 7)
        self.see(V("unreadable"), 14)
        self.assertEqual((self.row().dns_misses, self.doubt()), (0, AGAIN), "有回應但讀不到內容")
        self.see(REVIEW, 21)
        self.assertEqual((self.row().state, self.held(), self.doubt()), (S.CLEARED, False, AGAIN), "不重列、不隱藏官網")
        self.clear(22)
        self.assertEqual((self.row().state, self.doubt()), (S.CLEARED, ""))
        self.see(REVIEW, 28)
        self.assertEqual(self.doubt(), "")

    def test_cleared_dns_until_next_dns_miss(self):
        self.see(DNS)
        self.see(DNS, 7)
        self.assertEqual(self.doubt(), "網域查不到，等你決定")
        self.clear(8)
        self.assertEqual(self.doubt(), "")
        self.see(DNS, 14)
        self.assertEqual((self.row().state, self.doubt()), (S.CLEARED, AGAIN))

    def test_confirmed_and_filled_back(self):
        self.see(SUSPECT)
        self.assertEqual(site_watch.confirm(self.row()), "")
        self.assertEqual(self.doubt(), "已確認換人", "官網已經清空，管理員還是要看得出來")
        Organization.objects.filter(pk=self.org.pk).update(website=SITE)
        self.assertEqual(self.doubt(), "已確認換人")

    def test_compares_domain_only(self):
        self.see(DNS)
        Organization.objects.filter(pk=self.org.pk).update(website="http://www.npo.org.tw/index.php")
        self.assertTrue(self.doubt(), "同一個網域，只是網址寫法不同")
        Organization.objects.filter(pk=self.org.pk).update(website="https://new.org.tw/")
        self.assertEqual(self.doubt(), "", "換成別的網域，等下次檢查")
        Organization.objects.filter(pk=self.org.pk).update(website="")
        self.assertEqual(self.doubt(), "", "沒有官網、也沒有確認換人")


class ReadersTests(Base):
    """每個讀官網的地方：停了就跳過（指定統編也一樣），網址換了就恢復。"""

    def readers(self):
        ubn = [self.org.ubn]
        fns = {"報告": orgsite_targets.targets, "介紹": mission_targets.targets, "成果": impact_targets.targets,
               "標誌": logo_targets.targets, "夥伴": partner_targets.targets}
        out = {k: len(list(f(ubn))) for k, f in fns.items()}
        out["動態"] = crawl_updates.targets(self.org.ubn).count()
        self.org.refresh_from_db()
        out["別名出處"] = int(validate.on_own_site(self.org.website + "a", self.org))
        return out

    def test_skip_and_resume(self):
        self.assertEqual(set(self.readers().values()), {1})
        self.see(SUSPECT)
        self.assertEqual(set(self.readers().values()), {0})
        Organization.objects.filter(pk=self.org.pk).update(website="https://new.org.tw/")
        self.assertEqual(set(self.readers().values()), {1})

    def test_partner_still_reads_collected_reports(self):
        OrgDocument.objects.create(organization=self.org, kind=OrgDocument.Kind.ANNUAL, year=113, url="https://x.tw/a.pdf")
        self.see(SUSPECT)
        [(_, _, site, docs)] = partner_targets.targets([self.org.ubn])
        self.assertEqual((site, len(docs)), ("", 1))


class PublicTests(Base):
    def outputs(self):
        d = self.client.get(f"/api/orgs/{self.org.ubn}").json()
        v1 = self.client.get(f"/api/v1/orgs/{self.org.ubn}").json()
        v1 = v1.get("data", v1)
        od = next(r for r in open_data.organizations_rows() if r["ubn"] == self.org.ubn)
        return d["website"], d["donate_url"], v1["website"], od["website"]

    def test_hidden_only_while_held(self):
        donate = "https://www.npo.org.tw/donate"
        Organization.objects.filter(pk=self.org.pk).update(donate_url=donate)
        self.assertEqual(self.outputs(), (SITE, donate, SITE, SITE))
        level = self.client.get(f"/api/orgs/{self.org.ubn}").json()["levels"]
        self.see(SUSPECT)
        self.assertEqual(self.outputs(), ("", "", "", ""))
        body = self.client.get(f"/api/orgs/{self.org.ubn}")
        self.assertEqual(body.json()["levels"], level, "揭露層級不能因為先不顯示官網而變")
        self.assertNotIn("site_watch", body.content.decode())
        Organization.objects.filter(pk=self.org.pk).update(donate_url="https://pay.example.com/x")
        self.assertEqual(self.outputs()[1], "https://pay.example.com/x", "別的網站的捐款頁照給")


class DecideTests(Base):
    def setUp(self):
        super().setUp()
        o = self.org
        self.logo = OrgLogo.objects.create(organization=o, sha256="a", page_url=SITE, note="原備註")
        self.post = OrgPost.objects.create(organization=o, title="娛樂城", url=SITE + "p/1", published_on=date.today(), found_on=SITE)
        self.other = OrgPost.objects.create(organization=o, title="別站", url="https://else.com/1", published_on=date.today(), found_on="https://else.com/")
        self.social = OrgSocial.objects.create(organization=o, facebook_url="https://facebook.com/bad", website=SITE)
        self.mission = OrgMission.objects.create(organization=o, text="文", summary="摘", source_url=SITE + "about", fetched_on=date(2026, 12, 1))
        src = CrawlerSource.objects.get(key="orgsite_mission")
        self.rec = CrawlRecord.objects.create(source=src, kind="mission", ubn=o.ubn, payload={"page_url": SITE}, content_hash="h")
        self.see(SUSPECT)

    def state(self):
        o = Organization.objects.get(pk=self.org.pk)
        m = OrgMission.objects.filter(organization=o).values("text", "summary", "source_url", "fetched_on", "origin").first()
        return (o.website, o.locked_fields, o.disclosure_level,
                list(OrgLogo.objects.values_list("status", "note")), list(OrgPost.objects.order_by("pk").values_list("hidden", "hidden_note")),
                OrgSocial.objects.get().facebook_url, m, list(CrawlRecord.objects.values_list("status", "review_note")))

    def test_confirm_then_restore_is_identical(self):
        before = self.state()
        self.assertEqual(site_watch.confirm(self.row()), "")
        web, locked, _, logos, posts, fb, mission, recs = self.state()
        self.assertEqual((web, locked, fb, mission), ("", ["website"], "", None))
        self.assertEqual((logos[0][0], posts[0][0], posts[1][0], recs[0][0]), ("hidden", True, False, "rejected"))
        self.assertFalse(self.held())
        self.assertEqual(site_watch.restore(self.row()), "")
        self.assertEqual(self.state(), before)
        self.assertTrue(self.held(), "復原後回到等你決定，官網照樣先不顯示")

    def test_admin_edits_untouched(self):
        OrgLogo.objects.update(manual=True)
        OrgSocial.objects.update(locked=True)
        OrgMission.objects.update(locked=True)
        site_watch.confirm(self.row())
        self.assertEqual((OrgLogo.objects.get().status, OrgSocial.objects.get().facebook_url), ("shown", "https://facebook.com/bad"))
        self.assertEqual(OrgMission.objects.count(), 1)

    def test_restore_skips_what_changed_since(self):
        site_watch.confirm(self.row())
        OrgLogo.objects.update(note="管理員另外下架")
        site_watch.restore(self.row())
        self.assertEqual(OrgLogo.objects.get().status, "hidden")
        site_watch.confirm(self.row())
        Organization.objects.filter(pk=self.org.pk).update(website="https://new.org.tw/")
        self.assertIn("重新填過", site_watch.restore(self.row()))

    def test_same_bad_url_filled_back_stays_held(self):
        site_watch.confirm(self.row())
        Organization.objects.filter(pk=self.org.pk).update(website=SITE, locked_fields=[])
        self.assertTrue(self.held())

    def test_mission_import_respects_lock(self):
        site_watch.confirm(self.row())
        org = Organization.objects.get(pk=self.org.pk)
        rec = CrawlRecord(ubn=org.ubn, payload={"website": SITE})
        _apply_mission(rec, org, "x")
        self.assertEqual(Organization.objects.get(pk=org.pk).website, "")
        Organization.objects.filter(pk=org.pk).update(locked_fields=[])
        _apply_mission(rec, Organization.objects.get(pk=org.pk), "x")
        self.assertEqual(Organization.objects.get(pk=org.pk).website, SITE, "沒鎖定的空白官網照補")

    def test_org_can_still_be_deleted_in_admin(self):
        self.client.force_login(get_user_model().objects.create_superuser("d", "d@x.tw", "p"))
        for m in (OrgLogo, OrgPost, OrgSocial, OrgMission):
            m.objects.all().delete()
        r = self.client.post(f"/admin/orgs/organization/{self.org.pk}/delete/", {"post": "yes"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Organization.objects.filter(pk=self.org.pk).exists())

    def test_admin(self):
        url = "/admin/crawling/orgsitewatch/"
        U = get_user_model()
        OrgSiteWatch.objects.update(title="<script>x</script>")
        self.client.force_login(U.objects.create_superuser("a", "a@x.tw", "p"))
        page = self.client.get(url)
        self.assertContains(page, "財團法人測試基金會")
        self.assertNotContains(page, "<script>x</script>")
        self.assertEqual(self.client.get(f"{url}{self.row().pk}/change/").status_code, 200)
        for action, state in (("confirm_changed", S.CONFIRMED), ("undo_confirm", S.OPEN), ("mark_fine", S.CLEARED)):
            r = self.client.post(url + "?state=all", {"action": action, "_selected_action": [self.row().pk]}, follow=True)
            self.assertEqual((r.status_code, self.row().state), (200, state), action)
        viewer = U.objects.create_user("v", "v@x.tw", "p", is_staff=True)
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(url).status_code, 403)
        viewer.user_permissions.add(*Permission.objects.filter(codename__in=["view_orgsitewatch", "change_orgsitewatch"]))
        OrgSiteWatch.objects.update(state=S.OPEN)
        self.client.post(url, {"action": "confirm_changed", "_selected_action": [self.row().pk]})
        self.assertEqual(self.row().state, S.OPEN, "沒有改組織的權限不能確認")


class CommandTests(Base):
    def run_with(self, pages, **kw):
        out = StringIO()
        with mock.patch.object(w, "read_all", side_effect=lambda urls, **k: [(u, pages(u)) for u in urls]):
            call_command("check_org_sites", stdout=out, **kw)
        return out.getvalue()

    def bad(self, url):
        return w.Page(200, url, "<title>娛樂城</title>娛樂城 百家樂")

    def test_writes_and_dry_run(self):
        Organization.objects.create(ubn="22222222", name="臉書協會", website="https://www.facebook.com/x")
        Organization.objects.create(ubn="33333333", name="已解散協會", website="https://gone.org.tw/", status="dissolved")
        self.assertIn("檢查了 1 家", self.run_with(self.bad, dry_run=True))
        self.assertEqual(OrgSiteWatch.objects.count(), 0)
        self.run_with(self.bad)
        self.assertTrue(self.held())

    def test_schedule_waits_for_first_manual_run(self):
        self.assertIn("第一輪還沒手動跑過", self.run_with(self.bad, scheduled=True))
        self.assertEqual(OrgSiteWatch.objects.count(), 0)
        self.run_with(self.bad)
        self.assertIn("檢查了 1 家", self.run_with(self.bad, scheduled=True))

    def test_too_many_dns_failures_write_nothing(self):
        Organization.objects.bulk_create([Organization(ubn=f"{i:08d}", name=f"協會{i}", website=f"https://n{i}.org.tw/") for i in range(60)])
        with self.assertRaises(CommandError):
            self.run_with(lambda u: w.Page(error=w.DNS, note="x"))
        self.assertEqual(OrgSiteWatch.objects.count(), 0)
