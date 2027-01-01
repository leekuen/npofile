"""同議題資助者誰看得到幾名（LK-255、LK-387）、records 403、快取標頭、來源記錄、解鎖統計。"""

import json

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from analytics import stats
from analytics.models import ActionEvent
from analytics.tests.test_analytics import CHROME
from community.models import OrgClaim
from orgs import peer_funders
from orgs.models import Donation, Donor, Grant, OrgCategory, Organization

from .test_peer_funders import roc_now

User = get_user_model()


def funder_name(i):
    # 不用數字編號：「資助者0股份有限公司」這種中文字中間夾 0 的，會被當成遮住的名稱（LK-322）
    return f"資助者{'甲乙丙丁戊己庚辛壬癸子丑'[i]}股份有限公司"


class PeerFunderLockTests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = APIClient()
        self.n = 0
        y = roc_now()
        self.me = self.org("本會")
        self.other = self.org("別家本會")
        peers = [self.org(f"同議題{i}") for i in range(6)]
        # 企業與基金會 5 家：第 i 家資助 6-i 個組織 → 排序固定 d0..d4
        self.donors = []
        for i in range(5):
            d = Donor.objects.create(name=funder_name(i), kind=Donor.Kind.COMPANY)
            self.donors.append(d)
            for p in peers[: 6 - i]:
                Donation.objects.create(organization=p, donor=d, donor_name=d.name, amount=100, year=y,
                                        source_name="清冊", source_url="https://example.org/a.pdf")
        # 政府補助 4 個機關：第 i 個補助 5-i 家
        for i in range(4):
            for j, p in enumerate(peers[: 5 - i]):
                self.n += 1
                Grant.objects.create(organization=p, external_id=f"g{self.n}", year=y, agency=f"機關{i}署", amount=10,
                                     recipient=p.name, purpose=f"計畫{self.n}", source_name="補助表",
                                     source_url="https://example.org/g")

    def org(self, name):
        self.n += 1
        o = Organization.objects.create(ubn=f"{self.n:08d}", name=name)
        for c in ("welfare", "welfare.family"):
            OrgCategory.objects.create(organization=o, code=c, source=OrgCategory.Source.INFERRED)
        return o

    def get(self, client=None, org=None):
        r = (client or self.api).get(f"/api/orgs/{(org or self.me).ubn}/peer-funders")
        self.assertEqual(r.status_code, 200)
        return r, r.json()["peer_funders"]

    def records(self, key, client=None, org=None):
        return (client or self.api).get(f"/api/orgs/{(org or self.me).ubn}/peer-funders/records", {"funder": key})

    def manager(self, org, status=OrgClaim.Status.APPROVED, username="m1"):
        user = User.objects.create_user(username, f"{username}@x.org")
        OrgClaim.objects.create(user=user, organization=org, name="承辦人", email=f"{username}@x.org",
                                method="manual", status=status)
        client = APIClient()
        client.force_authenticate(user)
        return client

    def test_public_sees_top_three_and_locked_counts(self):
        r, data = self.get()
        groups = {g["key"]: g["funders"] for g in data["groups"]}
        self.assertEqual([f["name"] for f in groups["private"]], [funder_name(i) for i in range(3)])
        self.assertEqual([f["name"] for f in groups["government"]], ["機關0署", "機關1署", "機關2署"])
        self.assertEqual((data["tier"], data["locked"]), ("public", {"private": 2, "government": 1}))
        body = r.content.decode()
        self.assertNotIn(funder_name(3), body)
        self.assertNotIn("機關3署", body)

    def test_unlisted_names_take_no_place(self):
        """遮住的名稱（LK-322）與代收款（LK-325）不佔訪客看到的前 3 名，也不算進「還有 N 家」；認領的管理者同樣看不到。"""
        unlisted = []
        for name in ("甲OO乙股份有限公司", "OO投資有限公司", "測□試□局", "測試藥局 募款箱零錢捐", "測試有限公司暨全體消費群"):
            donor = Donor.objects.create(name=name, kind=Donor.Kind.COMPANY)
            unlisted.append(donor)
            for peer in Organization.objects.filter(name__startswith="同議題"):  # 六家都資助、金額最高：沒擋掉一定排第一
                Donation.objects.create(organization=peer, donor=donor, donor_name=name, amount=9_000_000, year=roc_now(),
                                        source_name="清冊", source_url="https://example.org/a.pdf")
        _r, data = self.get()
        groups = {g["key"]: g["funders"] for g in data["groups"]}
        self.assertEqual([f["name"] for f in groups["private"]], [funder_name(i) for i in range(3)])
        self.assertEqual(data["locked"], {"private": 2, "government": 1})
        manager = self.manager(self.me)
        _r, full = self.get(manager)
        self.assertEqual([f["name"] for g in full["groups"] if g["key"] == "private" for f in g["funders"]],
                         [funder_name(i) for i in range(5)])
        for donor in unlisted:
            self.assertEqual(self.records(f"d{donor.pk}").status_code, 404)
            self.assertEqual(self.records(f"d{donor.pk}", manager).status_code, 404)

    def test_records_only_top_three_for_public(self):
        self.assertEqual(self.records(f"d{self.donors[0].pk}").status_code, 200)
        self.assertEqual(self.records("g:機關2署").status_code, 200)
        r = self.records(f"d{self.donors[3].pk}")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["detail"], "這個資助者的紀錄沒有開放")
        self.assertEqual(self.records("g:機關3署").status_code, 403)
        self.assertEqual(self.records("g:不存在").status_code, 404)  # 不認得的照舊 404

    def test_cache_control_private(self):
        for r in (self.get()[0], self.records(f"d{self.donors[0].pk}"), self.records(f"d{self.donors[4].pk}")):
            self.assertIn("private", r["Cache-Control"])
            self.assertNotIn("public", r["Cache-Control"])
            self.assertIn("Cookie", r["Vary"])

    def more_donors(self):
        """再加 7 家只資助 1 個組織、金額遞減的企業，排在原本 5 家後面：共 12 家。"""
        peer = Organization.objects.get(name="同議題0")
        for i in range(5, 12):
            d = Donor.objects.create(name=funder_name(i), kind=Donor.Kind.COMPANY)
            self.donors.append(d)
            Donation.objects.create(organization=peer, donor=d, donor_name=d.name, amount=90 - i, year=roc_now(),
                                    source_name="清冊", source_url="https://example.org/a.pdf")
        cache.clear()

    def test_claimed_manager_sees_top_ten_companies_and_all_government(self):
        """LK-387：認領後企業與基金會只看前 10 名，第 11 名起連逐筆都看不到；政府補助照舊全部。"""
        self.more_donors()
        client = self.manager(self.me)
        r, data = self.get(client)
        groups = {g["key"]: g["funders"] for g in data["groups"]}
        self.assertEqual([f["name"] for f in groups["private"]], [funder_name(i) for i in range(10)])
        self.assertEqual(len(groups["government"]), 4)
        self.assertEqual((data["tier"], data["locked"]), ("claimed", {"private": 2, "government": 0}))
        self.assertNotIn(funder_name(10), r.content.decode())
        self.assertEqual(self.records(f"d{self.donors[9].pk}", client).status_code, 200)
        self.assertEqual(self.records(f"d{self.donors[10].pk}", client).status_code, 403)
        self.assertEqual(self.records("g:機關3署", client).status_code, 200)
        # 沒認領的人還是前 3 名；本站管理員 12 家都看得到
        self.assertEqual(self.get()[1]["locked"], {"private": 9, "government": 1})
        staff = APIClient()
        staff.force_authenticate(User.objects.create_user("staff2", "s2@x.org", is_staff=True))
        _r, full = self.get(staff)
        self.assertEqual((full["tier"], full["locked"]), ("full", None))
        self.assertEqual(sum(len(g["funders"]) for g in full["groups"]), 16)
        self.assertEqual(self.records(f"d{self.donors[11].pk}", staff).status_code, 200)

    def test_approved_manager_sees_more_only_for_own_org(self):
        client = self.manager(self.me)
        _r, data = self.get(client)
        self.assertEqual(data["locked"], {"private": 0, "government": 0})
        self.assertEqual(sum(len(g["funders"]) for g in data["groups"]), 9)
        self.assertEqual(self.records(f"d{self.donors[4].pk}", client).status_code, 200)
        # 認領 A 的人看 B 頁，跟沒認領一樣
        _r, other = self.get(client, self.other)
        self.assertEqual(other["locked"], {"private": 2, "government": 1})
        self.assertEqual(self.records(f"d{self.donors[4].pk}", client, self.other).status_code, 403)

    def test_pending_or_revoked_claim_is_public(self):
        for i, st in enumerate((OrgClaim.Status.PENDING_REVIEW, OrgClaim.Status.REVOKED)):
            client = self.manager(self.me, st, username=f"p{i}")
            self.assertEqual(self.get(client)[1]["tier"], "public")

    def test_staff_sees_full_everywhere(self):
        admin = User.objects.create_user("staff", "s@x.org", is_staff=True)
        client = APIClient()
        client.force_authenticate(admin)
        for org in (self.me, self.other):
            self.assertIsNone(self.get(client, org)[1]["locked"])
        self.assertEqual(self.records("g:機關3署", client).status_code, 200)

    def test_visible_keys_match_payload(self):
        self.more_donors()
        for tier in (peer_funders.PUBLIC, peer_funders.CLAIMED, peer_funders.FULL):
            shown = {f["key"] for g in peer_funders.for_org(self.me, tier)["groups"] for f in g["funders"]}
            self.assertEqual(peer_funders.visible_keys(self.me, tier), shown, tier)

    def test_few_funders_have_zero_locked(self):
        Donation.objects.filter(donor__in=self.donors[3:]).delete()
        Grant.objects.filter(agency="機關3署").delete()
        cache.clear()
        self.assertEqual(self.get()[1]["locked"], {"private": 0, "government": 0})


class ClaimSourceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(ubn="12345678", name="好好基金會")
        self.user = User.objects.create_user("u1", "u1@gmail.com")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def apply(self, **extra):
        return self.client.post("/api/orgs/12345678/claim", {"name": "王小明", "email": "a@gmail.com", **extra},
                                format="json")

    def test_source_saved_and_not_returned(self):
        r = self.apply(source="peer-funders")
        self.assertEqual(r.status_code, 201)
        self.assertNotIn("source", json.dumps(r.json()))
        self.assertEqual(OrgClaim.objects.get().source, "peer-funders")

    def test_unknown_source_is_other_and_blank_stays_blank(self):
        self.apply(source="<script>")
        self.assertEqual(OrgClaim.objects.get().source, "other")
        OrgClaim.objects.all().delete()
        self.apply()
        self.assertEqual(OrgClaim.objects.get().source, "")

    def test_resubmit_without_source_keeps_first(self):
        self.apply(source="kit")
        self.apply(name="王小明二")
        self.assertEqual(OrgClaim.objects.get().source, "kit")


class UnlockStatsTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_unlock_click_event_and_funnel(self):
        r = self.client.post("/api/ev", json.dumps({"kind": "unlock_click", "ubn": "12345678"}), content_type="text/plain",
                             HTTP_USER_AGENT=CHROME, HTTP_CF_CONNECTING_IP="1.2.3.4")
        self.assertEqual(r.status_code, 204)
        ev = ActionEvent.objects.get()
        self.assertEqual((ev.kind, ev.org_ubn, ev.detail), ("unlock_click", "12345678", ""))
        # 沒帶統編不記
        self.client.post("/api/ev", json.dumps({"kind": "unlock_click"}), content_type="text/plain",
                         HTTP_USER_AGENT=CHROME, HTTP_CF_CONNECTING_IP="5.6.7.8")
        self.assertEqual(ActionEvent.objects.count(), 1)

        org = Organization.objects.create(ubn="12345678", name="好好基金會")
        org2 = Organization.objects.create(ubn="87654321", name="別家")
        for i, (o, st, src) in enumerate([
            (org, "approved", "peer-funders"), (org2, "pending_review", "peer-funders"), (org, "approved", "kit"),
        ]):
            u = User.objects.create_user(f"u{i}", f"u{i}@x.org")
            OrgClaim.objects.create(user=u, organization=o, name="x", email=f"u{i}@x.org", method="manual",
                                    status=st, source=src)
        rows = stats.unlock_funnel(timezone.localdate())
        self.assertEqual([(r["days"], r["clicks"], r["claims"], r["approved"]) for r in rows],
                         [(7, 1, 2, 1), (30, 1, 2, 1)])

    def test_dashboard_and_admin_filter(self):
        admin = User.objects.create_superuser("root", "root@x.com", "pw-Strong-123")
        self.client.force_login(admin)
        self.assertContains(self.client.get("/admin/analytics/pageview/"), "同議題資助者解鎖")
        org = Organization.objects.create(ubn="12345678", name="好好基金會")
        u = User.objects.create_user("u1", "u1@x.org")
        OrgClaim.objects.create(user=u, organization=org, name="王小明", email="u1@x.org", method="manual",
                                status="pending_review", source="peer-funders")
        r = self.client.get("/admin/community/orgclaim/", {"source__exact": "peer-funders"})
        self.assertContains(r, "王小明")
        r = self.client.get("/admin/community/orgclaim/", {"source__exact": "kit"})
        self.assertNotContains(r, "王小明")
