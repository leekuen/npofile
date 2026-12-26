"""後台首頁（LK-345）：「等你決定」的筆數要跟點進去的清單一樣，沒有權限的不顯示。"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.utils import timezone

from analytics.models import PageView, SearchTermReview
from community import admin_home
from community.models import Comment, DataReport, DonationSubmission, OrgApplication, OrgClaim
from crawling.models import CrawlerSource, CrawlRecord, CrawlRun, OrgSiteWatch
from orgs.models import Donor, DonorMergeCandidate, Organization


def make_data():
    """每一種待辦各放「要算的」2 筆與「不該算的」至少 1 筆。"""
    User = get_user_model()
    user = User.objects.create_user("u@example.com", "u@example.com", "x-Str0ng-pass-9")
    orgs = [Organization.objects.create(ubn=f"{10000000 + i}", name=f"測試基金會{i}") for i in range(3)]
    now = timezone.now()

    app = dict(user=user, org_type="other", authority="x", registration_no="x", address="x", city="臺北市",
               evidence_urls=["https://x.tw"], applicant_name="a", applicant_email="a@x.tw", relation="staff")
    for i, status in enumerate(["pending", "pending", "rejected"]):
        OrgApplication.objects.create(ubn=f"{20000000 + i}", name=f"申請{i}", status=status, **app)
    for i, status in enumerate(["pending_review", "pending_review", "pending_code"]):
        OrgClaim.objects.create(user=user, organization=orgs[i], name="王", email="a@gmail.com", method="manual",
                                status=status)
    for handled in (False, False, True):
        DataReport.objects.create(organization=orgs[0], message="錯了", handled=handled)
    for status in ("pending", "pending", "rejected"):
        DonationSubmission.objects.create(role="recipient", donor_name="某公司", recipient_name="某會", year=113,
                                          form="cash", evidence_url="https://example.org/", contact="a@x.tw",
                                          status=status)
    for status in ("pending", "pending", "approved"):
        Comment.objects.create(organization=orgs[0], author=user, body="讚", status=status)

    source = CrawlerSource.objects.create(key="t1", name="測試來源")
    for i, (status, ubn) in enumerate([("pending", "10000000"), ("pending", "10000001"), ("pending", ""),
                                       ("approved", "10000000")]):
        CrawlRecord.objects.create(source=source, kind="org", ubn=ubn, external_id=f"e{i}", payload={}, content_hash=f"h{i}",
                                   status=status)
    for i, state in enumerate(["open", "open", "cleared"]):
        OrgSiteWatch.objects.create(organization=orgs[i], state=state, found_at=now - timedelta(days=5))
    for i, status in enumerate(["pending", "pending", "approved"]):
        SearchTermReview.objects.create(key=f"k{i}", query=f"k{i}", status=status, judged_at=now)
    keep = Donor.objects.create(name="保留公司")
    for i, status in enumerate(["pending", "pending", "rejected"]):
        DonorMergeCandidate.objects.create(source=Donor.objects.create(name=f"併掉{i}"), source_old_id=900 + i,
                                           source_name=f"併掉{i}", target=keep, rule="同名", status=status)
    return source


class AdminHomeTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.boss = User.objects.create_user("boss@example.com", "boss@example.com", "x-Str0ng-pass-9",
                                             is_staff=True, is_superuser=True)
        self.client.force_login(self.boss)

    def test_every_card_matches_its_changelist(self):
        make_data()
        todo = self.client.get("/admin/").context["todo"]
        items = [i for g in todo["groups"] for i in g["items"]]
        self.assertEqual(len(items), len(admin_home.QUEUES))
        for item in items:
            with self.subTest(item["name"]):
                self.assertEqual(item["count"], 2)
                cl = self.client.get(item["url"]).context["cl"]
                self.assertEqual(cl.result_count, item["count"])
        self.assertEqual(todo["total"], 2 * len(admin_home.QUEUES))

    def test_waiting_days_uses_oldest(self):
        for days in (1, 9):
            r = DataReport.objects.create(message="錯了")
            DataReport.objects.filter(pk=r.pk).update(created_at=timezone.now() - timedelta(days=days))
        self.assertContains(self.client.get("/admin/"), "最久的已等 9 天")

    def test_empty_state(self):
        r = self.client.get("/admin/")
        self.assertContains(r, "目前沒有要你決定的事")
        self.assertContains(r, "沒有連續抓不成功的來源")
        self.assertContains(r, "再前 7 天沒有資料")
        self.assertContains(r, "全部功能")
        # 少了 clear，「最近的動作」會往上滑、蓋住整份功能清單（2026-12-26 正式站發生過）
        self.assertRegex(r.content.decode(), r"\.dashboard #content-related \{[^}]*clear: both")

    def test_only_shows_what_staff_may_view(self):
        make_data()
        User = get_user_model()
        helper = User.objects.create_user("h@example.com", "h@example.com", "x-Str0ng-pass-9", is_staff=True)
        helper.user_permissions.add(Permission.objects.get(content_type__app_label="community",
                                                           codename="view_comment"))
        self.client.force_login(helper)
        r = self.client.get("/admin/")
        items = [i for g in r.context["todo"]["groups"] for i in g["items"]]
        self.assertEqual([i["name"] for i in items], ["留言"])
        self.assertNotContains(r, "home-dashboard")
        self.assertNotContains(r, "組織收錄申請")

    def test_app_index_has_no_dashboard(self):
        r = self.client.get("/admin/community/")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "home-decisions")

    def test_dashboard_numbers_and_failing_source(self):
        source = make_data()
        CrawlRun.objects.create(source=source, status=CrawlRun.Status.FAILED, error="403 Forbidden")
        # 今天 2 筆不算；1～7 天前算這一期（3 筆）；8～14 天前算上一期（2 筆）；15 天前兩邊都不算
        for visitor, days in (("a", 0), ("b", 0), ("a", 1), ("a", 1), ("b", 7), ("a", 8), ("a", 14), ("a", 15)):
            v = PageView.objects.create(path="/", visitor=visitor)
            PageView.objects.filter(pk=v.pk).update(created_at=timezone.now() - timedelta(days=days))
        board = self.client.get("/admin/").context["board"]
        cards = {c["label"]: c for c in board["cards"]}
        views, visitors = cards["前 7 天瀏覽頁數（不含今天）"], cards["前 7 天訪客人次（不含今天）"]
        self.assertEqual((views["value"], views["note"]), (3, "比再前 7 天多 50%"))
        self.assertEqual((visitors["value"], visitors["note"]), (2, "和再前 7 天差不多"))
        self.assertEqual(board["traffic"]["daily"][-1]["views"], 2)  # 長條圖照樣有今天
        self.assertEqual(cards["收錄組織"]["value"], 3)
        self.assertEqual([s["name"] for s in board["sources"]["items"]], ["測試來源"])
