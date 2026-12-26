import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from orgs import period, scoring
from orgs.models import AnnualFundraising, Donation, Grant, OrgCategory, Organization, OrgLogo, OrgMission, Penalty, Project


def make_org(ubn="12345678", **kw):
    kw.setdefault("name", f"測試協會{ubn}")
    return Organization.objects.create(ubn=ubn, **kw)


class OrganizationModelTests(TestCase):
    def test_ubn_must_be_8_digits(self):
        org = Organization(ubn="1234", name="x")
        with self.assertRaises(ValidationError):
            org.full_clean()

    def test_anonymous_donor_name_is_hidden(self):
        org = make_org()
        self.assertEqual(Donation(organization=org, donor_name="王小明", is_anonymous=True, amount=1).public_donor_name, "匿名")
        self.assertEqual(Donation(organization=org, donor_name="  ", amount=1).public_donor_name, "匿名")
        self.assertEqual(Donation(organization=org, donor_name="王小明", amount=1).public_donor_name, "個人")  # LK-281


def full_identity(ubn="12345678", **kw):
    """第 1 層的條件全部有。"""
    base = dict(org_type="財團法人", registered_address="臺北市", phone="02", purposes="教育事業")
    base.update(kw)
    return make_org(ubn, **base)


def roc_now():
    return scoring.today().year - 1911


def on_year(roc):
    """專案的年度依開始日期算（Project.compute_period_year）。"""
    return date(roc + 1911, 3, 1)


class LevelTests(TestCase):
    """LK-35 揭露層級：四層依序達成，每一層的條件全部達到才算。"""

    def fin(self, org, year, **kw):
        from orgs.models import FinancialYear
        kw.setdefault("total_revenue", 100)
        kw.setdefault("total_expenses", 90)
        return FinancialYear.objects.create(organization=org, year=year, **kw)

    def doc(self, org, year, kind="annual"):
        from orgs.models import OrgDocument
        return OrgDocument.objects.create(organization=org, year=year, kind=kind, title="年報",
                                          url=f"https://a.tw/{kind}-{year}.pdf")

    def level(self, org):
        org.refresh_from_db()
        return org.disclosure_level

    def test_empty_org_has_no_level(self):
        org = make_org()
        lv = scoring.levels(org)
        self.assertEqual((lv["level"], lv["medal"], lv["name"]), (0, "資料不足", "資料不足"))
        self.assertEqual([l["medal"] for l in lv["layers"]], ["銅", "銀", "金", "鑽石"])
        self.assertEqual(self.level(org), 0)
        missing = [c["key"] for c in lv["layers"][0]["checks"] if not c["met"]]
        self.assertEqual(missing, ["org_type", "address", "purpose", "contact"])

    def test_layer1_needs_every_identity_check(self):
        org = full_identity()
        self.assertEqual(self.level(org), 1)
        for i, field in enumerate(("org_type", "registered_address", "phone", "purposes")):
            other = full_identity(f"2000000{i}", **{field: ""})
            self.assertEqual(self.level(other), 0, field)

    def test_website_or_contact_address_also_count(self):
        org = full_identity(phone="", website="https://a.tw", registered_address="", contact_address="新北市")
        self.assertEqual(self.level(org), 1)

    def test_registry_purpose_counts_as_purpose(self):
        from orgs.models import RegistryEntry
        org = full_identity(purposes="")
        self.assertEqual(self.level(org), 0)
        RegistryEntry.objects.create(organization=org, external_id="1", authority="教育部", registry_name=org.name,
                                     purpose="推廣教育")
        self.assertEqual(self.level(org), 1)

    def test_not_active_is_level_0(self):
        org = full_identity(status=Organization.Status.CANCELLED)
        lv = scoring.levels(org)
        self.assertEqual(lv["level"], 0)
        self.assertFalse(lv["active"])

    def test_layer2_activity_and_due_results(self):
        org = full_identity()
        p = Project.objects.create(organization=org, name="a", raised=10, start_date=on_year(roc_now() - 1))
        lv = scoring.levels(org)
        self.assertEqual(lv["level"], 1)  # 去年募到款的活動還沒成果備查
        self.assertEqual((lv["results_due"], lv["results_filed"]), (1, 0))
        p.result_filed_on = date(2026, 1, 1)
        p.save()
        self.assertEqual(self.level(org), 2)

    def test_activity_page_filing_counts_as_filed(self):
        """LK-43：團體頁列表只列最近幾筆，舊活動的備查狀態從活動頁讀（逾期補交也算交了）。"""
        org = full_identity()
        p = Project.objects.create(organization=org, name="a", raised=10, start_date=on_year(roc_now() - 1))
        self.assertEqual(self.level(org), 1)
        p.result_done, p.result_late = True, True
        p.save()
        self.assertEqual(self.level(org), 2)

    def test_due_follows_legal_deadline(self):
        """LK-43：到期看活動頁的法定期限（期滿後 30 日），不是活動年度。"""
        today = scoring.today()
        org = full_identity()
        # 去年開始、下個月才結束的活動：還沒到期
        Project.objects.create(organization=org, name="跨年", raised=10, start_date=on_year(roc_now() - 1),
                               end_date=today + timedelta(days=30), result_due_on=today + timedelta(days=60),
                               result_done=False)
        lv = scoring.levels(org)
        self.assertEqual((lv["level"], lv["results_due"]), (2, 0))
        # 今年開始、上個月期限已過、沒備查：到期了
        Project.objects.create(organization=org, name="今年逾期", raised=10, start_date=on_year(roc_now()),
                               result_due_on=today - timedelta(days=1), result_done=False, result_late=True)
        lv = scoring.levels(org)
        self.assertEqual((lv["level"], lv["results_due"], lv["results_filed"]), (1, 1, 0))

    def test_end_date_plus_30_days_when_no_deadline(self):
        today = scoring.today()
        org = full_identity()
        Project.objects.create(organization=org, name="期滿未滿 30 日", raised=10, start_date=on_year(roc_now() - 1),
                               end_date=today - timedelta(days=29))
        self.assertEqual(scoring.levels(org)["results_due"], 0)
        Project.objects.create(organization=org, name="期滿 31 日", raised=10, start_date=on_year(roc_now()),
                               end_date=today - timedelta(days=31))
        self.assertEqual(scoring.levels(org)["results_due"], 1)

    def test_this_year_and_unknown_year_are_not_due(self):
        org = full_identity()
        Project.objects.create(organization=org, name="今年", raised=10, start_date=on_year(roc_now()))
        Project.objects.create(organization=org, name="年度不明", raised=10, )
        lv = scoring.levels(org)
        self.assertEqual((lv["level"], lv["results_due"]), (2, 0))

    def test_unfunded_and_old_projects_are_not_due(self):
        org = full_identity()
        Project.objects.create(organization=org, name="沒募到", raised=0, start_date=on_year(roc_now() - 1))
        Project.objects.create(organization=org, name="很久以前", raised=10, start_date=on_year(roc_now() - 6))
        lv = scoring.levels(org)
        self.assertEqual((lv["level"], lv["results_due"]), (2, 0))

    def activity(self, lv):
        return lv["layers"][1]["checks"][0]

    def test_own_report_counts_as_activity(self):
        """LK-275：沒有勸募、補助、名冊業務，但近 5 年有年報／工作報告，就算有活動，並寫明是組織自己公開的。"""
        since = scoring.period.since_roc_year()
        for i, kind in enumerate(("annual", "work")):
            org = full_identity(f"3000000{i}")
            d = self.doc(org, since, kind)
            d.source_name = "組織官網"
            d.save()
            act = self.activity(scoring.levels(org))
            self.assertTrue(act["met"], kind)
            self.assertIn("組織自己公開的年報／工作報告", act["hint"])
            self.assertIn("本站沒查到勸募、政府補助或主管機關名冊的紀錄", act["hint"])
            self.assertEqual((act["source_name"], act["source_url"], act["year"]), ("組織官網", d.url, since))
            scoring.recompute()  # 批次重算（每天 05:30 排程）跟組織頁算出來一樣
            self.assertEqual(self.level(org), 2)

    def test_old_report_and_plain_financials_are_not_activity(self):
        old = full_identity("30000010")
        self.doc(old, scoring.period.since_roc_year() - 1)
        plain = full_identity("30000011")
        d = self.doc(plain, roc_now() - 1, "financial")
        for org in (old, plain):
            act = self.activity(scoring.levels(org))
            self.assertEqual((act["met"], act["hint"]), (False, ""))
        d.also_report = True  # 財報與工作報告合訂本（LK-122）算
        d.save()
        self.assertTrue(self.activity(scoring.levels(plain))["met"])

    def test_government_records_come_before_own_report(self):
        """有政府紀錄時，出處照舊用政府紀錄，也不寫「組織自己公開的」。"""
        from orgs.models import RegistryEntry
        permit, grant, registry = (full_identity(f"3000002{i}") for i in range(3))
        for org in (permit, grant, registry):
            self.doc(org, roc_now() - 1)
        Project.objects.create(organization=permit, name="a", start_date=on_year(roc_now() - 1), source_name="衛福部公益勸募管理系統")
        Grant.objects.create(organization=grant, external_id="g1", year=roc_now() - 1, agency="教育部", recipient=grant.name,
                             purpose="營隊", amount=1000, source_name="政府補助公開資料")
        RegistryEntry.objects.create(organization=registry, external_id="1", authority="教育部", registry_name=registry.name,
                                     main_business="辦理獎學金", source_name="教育部名冊")
        for org, name in ((permit, "衛福部公益勸募管理系統"), (grant, "政府補助公開資料"), (registry, "教育部名冊")):
            act = self.activity(scoring.levels(org, grants=list(org.grants.all())))
            self.assertEqual((act["met"], act["hint"], act["source_name"]), (True, "", name))
        # 批次重算只給「有沒有補助」、沒有補助清單：不能因此改寫成報告
        act = self.activity(scoring.levels(grant, has_grants=True))
        self.assertEqual((act["met"], act["hint"], act["source_name"]), (True, "", ""))

    def monthly(self, org, ages, today):
        """一起夢想月報：ages＝幾個月前的報告。"""
        from orgs.models import AgencyReport
        for age in ages:
            year, month = divmod(today.year * 12 + today.month - 1 - age, 12)
            AgencyReport.objects.create(organization=org, year=year, month=month + 1, raised=100, source_name="台灣一起夢想公益協會",
                                        url=f"https://510.org.tw/credit-investment/{org.pk}{age:02d}")

    def test_six_monthly_reports_count_as_activity(self):
        """LK-272：近 12 個月至少 6 份一起夢想月報算有活動，出處是一起夢想；5 份不算、13 個月前的不算、隱藏的不算。"""
        today = scoring.today()
        cases = (("30000030", range(1, 7), True), ("30000031", range(1, 6), False), ("30000032", (1, 2, 3, 4, 5, 13), False),
                 ("30000033", (1, 2, 3, 4, 5, 12), True))
        for ubn, ages, met in cases:
            org = full_identity(ubn)
            self.monthly(org, ages, today)
            act = self.activity(scoring.levels(org))
            self.assertEqual(act["met"], met, ubn)
            scoring.recompute()  # 批次重算跟組織頁算出來一樣
            self.assertEqual(self.level(org), 2 if met else 1, ubn)
        act = self.activity(scoring.levels(Organization.objects.get(ubn="30000030")))
        self.assertIn("近 12 個月 6 份", act["hint"])
        self.assertEqual((act["source_name"], act["source_url"][-2:]), ("台灣一起夢想公益協會", "01"))
        org = Organization.objects.get(ubn="30000030")
        org.agency_reports.filter(url__endswith="03").update(hidden=True)
        self.assertFalse(self.activity(scoring.levels(org))["met"])
        scoring.recompute()
        self.assertEqual(self.level(org), 1)

    def test_monthly_reports_rank_between_government_and_own_reports(self):
        org = full_identity("30000040")
        self.monthly(org, range(1, 9), scoring.today())
        self.doc(org, roc_now() - 1)
        self.assertEqual(self.activity(scoring.levels(org))["source_name"], "台灣一起夢想公益協會")
        Project.objects.create(organization=org, name="a", start_date=on_year(roc_now() - 1), source_name="衛福部公益勸募管理系統")
        act = self.activity(scoring.levels(org))
        self.assertEqual((act["hint"], act["source_name"]), ("", "衛福部公益勸募管理系統"))

    def test_crowdfunding_is_not_an_activity(self):
        org = full_identity()
        Project.objects.create(organization=org, name="集資", raised=10, channel=Project.Channel.CROWDFUNDING,
                               start_date=on_year(roc_now() - 1))
        self.assertEqual(self.level(org), 1)

    def test_grant_or_registry_business_counts_as_activity(self):
        from orgs.models import Grant, RegistryEntry
        org = full_identity()
        Grant.objects.create(organization=org, external_id="g1", year=roc_now() - 1, agency="衛福部",
                             recipient=org.name, purpose="補助", amount=100)
        self.assertEqual(self.level(org), 2)
        other = full_identity("87654321")
        RegistryEntry.objects.create(organization=other, external_id="2", authority="教育部",
                                     registry_name=other.name, main_business="辦理講座")
        self.assertEqual(self.level(other), 2)

    def layer2_org(self, ubn="12345678"):
        org = full_identity(ubn)
        Project.objects.create(organization=org, name="今年", raised=10, start_date=on_year(roc_now()))
        return org

    def test_layer3_needs_recent_financials_with_numbers(self):
        org = self.layer2_org()
        self.fin(org, roc_now() - 3)
        self.assertEqual(self.level(org), 2)  # 太舊
        f = self.fin(org, roc_now() - 2, total_expenses=None)
        self.assertEqual(self.level(org), 2)  # 沒有總支出
        f.total_expenses = 90
        f.save()
        self.assertEqual(self.level(org), 3)

    def test_layer3_report_file_counts_without_numbers(self):
        # LK-71：自律聯盟財報有檔案、讀不到支出（或都讀不到）也算公開了財報；沒檔案就還是要有數字
        org = self.layer2_org()
        y = roc_now() - 1
        self.fin(org, y, total_expenses=None)
        self.assertEqual(self.level(org), 2)  # 沒檔案、缺總支出
        url = "https://drive.google.com/file/d/x/view"
        FinancialYear = type(self.fin(org, y - 1, total_revenue=None, total_expenses=None, document_url=url))
        self.assertEqual(self.level(org), 3)
        FinancialYear.objects.filter(organization=org, year=y).update(document_url=url)
        self.fin(org, y - 2, total_revenue=None, total_expenses=None, document_url=url)
        self.doc(org, y, kind="work")
        self.assertEqual(self.level(org), 4)  # 有檔案的年度也算進連續 3 年

    def test_financial_document_counts_as_report(self):
        # LK-86：官網的財報檔存成報告文件（沒有財務年度那一列）也算公開了財報，連續年度一樣算
        org = self.layer2_org()
        y = roc_now() - 1
        self.doc(org, y, kind="annual")
        self.assertEqual(self.level(org), 2)  # 年報不算財報
        self.doc(org, y, kind="financial")
        self.assertEqual(self.level(org), 3)
        self.doc(org, y - 1, kind="financial")
        self.fin(org, y - 2)  # 混著來：一年是報告文件、一年是財務年度
        self.assertEqual(self.level(org), 4)

    def test_layer4_consecutive_and_report(self):
        org = self.layer2_org()
        y = roc_now() - 1
        self.fin(org, y)
        self.fin(org, y - 1)
        self.assertEqual(self.level(org), 3)
        self.fin(org, y - 3)  # 跳過一年，不連續
        self.doc(org, y, kind="work")
        self.assertEqual(self.level(org), 3)
        self.fin(org, y - 2)
        self.assertEqual(self.level(org), 4)

    def test_layer4_does_not_require_audit(self):
        # LK-45：衛福部決算不寫有沒有查核（audited=None），沒查核也一樣能到鑽石
        org = self.layer2_org()
        y = roc_now() - 1
        self.fin(org, y, audited=False)
        self.fin(org, y - 1, audited=None)
        self.fin(org, y - 2, audited=None)
        self.doc(org, y)
        lv = scoring.levels(org)
        self.assertEqual(lv["level"], 4)
        self.assertEqual([c["key"] for c in lv["layers"][3]["checks"]], ["financial_consecutive", "report"])

    def test_layers_must_be_reached_in_order(self):
        org = make_org()  # 第 1 層沒過
        y = roc_now() - 1
        for i in range(3):
            self.fin(org, y - i, audited=True)
        self.doc(org, y)
        lv = scoring.levels(org)
        self.assertEqual(lv["level"], 0)
        self.assertTrue(lv["layers"][3]["met"])  # 第 4 層的條件達到了，但前面沒過就不算

    def test_penalty_does_not_change_level(self):
        org = full_identity()
        before = self.level(org)
        Penalty.objects.create(organization=org, decided_on=date.today(), content="罰")
        self.assertEqual(self.level(org), before)


class CheckSourceTests(TestCase):
    """LK-91 揭露檢核表：每一項附「為什麼重要」、來源名稱、網址、民國年度；查不到就留空。不影響層級。"""

    fin = LevelTests.fin
    doc = LevelTests.doc

    FIELDS = {"key", "label", "met", "hint", "why", "source_name", "source_url", "year"}

    def all_checks(self, lv):
        return [c for layer in lv["layers"] for c in layer["checks"]]

    def test_empty_org_has_why_but_blank_source(self):
        lv = scoring.levels(make_org())
        for c in self.all_checks(lv):
            self.assertEqual(set(c), self.FIELDS)
            self.assertTrue(c["why"], c["key"])
            self.assertEqual((c["source_name"], c["source_url"], c["year"]), ("", "", None), c["key"])

    def test_sources_and_years(self):
        org = full_identity(source_links=[{"name": "財政部非營利名冊", "url": "https://fia.example/x"}])
        Project.objects.create(organization=org, name="舊活動", raised=10, start_date=on_year(roc_now() - 2),
                               result_filed_on=on_year(roc_now() - 1),
                               source_name="衛福部公益勸募管理系統", source_url="https://mohw.example/p1")
        y = roc_now() - 1
        self.fin(org, y, source_name="衛福部社家署決算", document_url="https://mohw.example/f.pdf")
        self.fin(org, y - 1, source_name="衛福部社家署決算")
        self.fin(org, y - 2, source_name="衛福部社家署決算")
        d = self.doc(org, y - 1)
        d.source_name = "組織官網"
        d.save()
        lv = scoring.levels(org)
        by = {c["key"]: c for c in self.all_checks(lv)}
        self.assertEqual(lv["level"], 4)  # 加了出處，層級照舊
        self.assertEqual((by["ubn"]["source_name"], by["ubn"]["source_url"]), ("財政部非營利名冊", "https://fia.example/x"))
        self.assertIsNone(by["ubn"]["year"])
        self.assertEqual((by["activity"]["source_name"], by["activity"]["year"]), ("衛福部公益勸募管理系統", roc_now() - 2))
        self.assertEqual(by["results_filed"]["year"], roc_now() - 2)  # 到期的那一筆
        self.assertEqual((by["financial_recent"]["source_name"], by["financial_recent"]["source_url"],
                          by["financial_recent"]["year"]), ("衛福部社家署決算", "https://mohw.example/f.pdf", y))
        self.assertEqual(by["financial_consecutive"]["year"], y)
        self.assertIn(str(y - 2), by["financial_consecutive"]["hint"])
        self.assertEqual((by["report"]["source_name"], by["report"]["source_url"], by["report"]["year"]),
                         ("組織官網", f"https://a.tw/annual-{y - 1}.pdf", y - 1))

    def test_grant_source_when_no_permit(self):
        org = full_identity()
        g = Grant.objects.create(organization=org, external_id="g1", year=roc_now() - 1, agency="教育部",
                                 recipient=org.name, purpose="營隊", amount=1000,
                                 source_name="政府補助公開資料", source_url="https://grant.example/1")
        lv = scoring.levels(org, grants=[g])
        act = lv["layers"][1]["checks"][0]
        self.assertTrue(act["met"])
        self.assertEqual((act["source_name"], act["year"]), ("政府補助公開資料", roc_now() - 1))

    def test_api_returns_check_sources(self):
        org = full_identity("10000091", source_links=[{"name": "財政部非營利名冊", "url": "https://fia.example/x"}])
        checks = APIClient().get(f"/api/orgs/{org.ubn}").json()["levels"]["layers"][0]["checks"]
        self.assertEqual(set(checks[0]), self.FIELDS)
        self.assertEqual(checks[0]["source_name"], "財政部非營利名冊")


class ApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        today = scoring.today()
        self.a = make_org("11111111", name="甲公益協會", city="臺北市", website="https://a.tw")
        self.b = make_org("22222222", name="乙基金會", city="臺中市", status=Organization.Status.CANCELLED)
        self.c = make_org("33333333", name="丙協會", city="臺北市")
        Penalty.objects.create(organization=self.a, decided_on=today - timedelta(days=30), content="近期")
        Penalty.objects.create(organization=self.a, decided_on=today - timedelta(days=365 * 6), content="很久以前")
        Penalty.objects.create(organization=self.c, decided_on=today - timedelta(days=365 * 7), content="很久以前")
        AnnualFundraising.objects.create(organization=self.b, year=period.since_roc_year(), raised=0, target=0)
        Donation.objects.create(organization=self.a, donor_name="王大明", amount=500)
        Donation.objects.create(organization=self.a, donor_name="王大明", amount=700)
        Donation.objects.create(organization=self.a, donor_name="陳小華", amount=1000)
        Donation.objects.create(organization=self.a, donor_name="秘密捐款人", is_anonymous=True, amount=99999)

    def test_stats(self):
        r = self.client.get("/api/stats").json()
        self.assertEqual(
            r, {"organizations": 3, "with_data": 3, "diamond": 0, "with_fundraising": 1, "penalized_5y": 1, "since_roc_year": period.since_roc_year(),
                "donor_individual_threshold": settings.DONOR_INDIVIDUAL_THRESHOLD}
        )

    def test_list_default_order_and_penalty_count(self):
        r = self.client.get("/api/orgs").json()
        self.assertEqual(r["count"], 3)
        a = next(o for o in r["results"] if o["ubn"] == "11111111")
        self.assertEqual(a["penalty_count_5y"], 1)
        levels = [o["disclosure_level"] for o in r["results"]]
        self.assertEqual(levels, sorted(levels, reverse=True))

    def test_search_and_filters(self):
        self.assertEqual([o["ubn"] for o in self.client.get("/api/orgs?q=22222222").json()["results"]], ["22222222"])
        self.assertEqual(self.client.get("/api/orgs?q=協會").json()["count"], 2)
        self.assertEqual(self.client.get("/api/orgs?city=臺北市").json()["count"], 2)
        self.assertEqual(self.client.get("/api/orgs?status=cancelled").json()["count"], 1)
        names = [o["name"] for o in self.client.get("/api/orgs?ordering=name").json()["results"]]
        self.assertEqual(names, sorted(names))

    def test_level_min_and_unrated_filter(self):
        # LK-93：查資料庫的層級下拉（金以上＝level_min=3；資料不足＝level=0）
        Organization.objects.filter(pk=self.a.pk).update(disclosure_level=4)
        Organization.objects.filter(pk=self.b.pk).update(disclosure_level=3)
        Organization.objects.filter(pk=self.c.pk).update(disclosure_level=0)
        ubns = lambda qs: sorted(o["ubn"] for o in self.client.get("/api/orgs" + qs).json()["results"])
        self.assertEqual(ubns("?level_min=3"), ["11111111", "22222222"])
        self.assertEqual(ubns("?level_min=4"), ["11111111"])
        self.assertEqual(ubns("?level=0"), ["33333333"])
        self.assertEqual(ubns("?level_min=3&city=臺北市"), ["11111111"])
        self.assertEqual(len(ubns("?level_min=abc")), 3)  # 不是數字就不篩
        # 防 N+1：多建幾筆，查詢次數不跟著筆數變
        with self.assertNumQueries(3):  # 筆數、列表、分類一次預取
            self.client.get("/api/orgs?level_min=0")
        for i in range(5):
            make_org(f"4444444{i}", name=f"丁{i}協會")
        with self.assertNumQueries(3):
            self.client.get("/api/orgs?level_min=0")

    def test_detail_hides_anonymous_donor(self):
        r = self.client.get("/api/orgs/11111111").json()
        self.assertEqual(r["penalty_count_5y"], 1)
        self.assertEqual(len(r["penalties"]), 2)
        # 個人只給人次與金額（LK-281）；這幾筆沒有日期以外的清冊資訊，王大明兩筆算一人次
        self.assertEqual(r["individual_donations"], {"count": 2, "amount": 2200})
        self.assertNotIn("王大明", str(r))
        self.assertNotIn("陳小華", str(r))
        self.assertEqual(r["corporate_donors"], [])
        self.assertIsNone(r["donor_summary"])
        names = {d["donor_name"] for d in r["donations"]}
        self.assertIn("匿名", names)
        self.assertNotIn("秘密捐款人", str(r))
        self.assertEqual(r["levels"]["level"], r["disclosure_level"])
        self.assertEqual(len(r["levels"]["layers"]), 4)

    def test_detail_404(self):
        self.assertEqual(self.client.get("/api/orgs/99999999").status_code, 404)

    def test_share_card_fields_match_detail(self):
        """分享預覽圖（LK-95）與推薦小卡（AGY-01）：只給圖上用的欄位，數字跟組織頁同口徑；查無統編 404"""
        r = self.client.get("/api/orgs/11111111/share")
        self.assertEqual(r.status_code, 200)
        self.assertIn("public", r["Cache-Control"])
        share = r.json()
        detail = self.client.get("/api/orgs/11111111").json()
        self.assertEqual(
            set(share),
            {
                "ubn", "name", "status", "has_data", "disclosure_level", "public_raised_5y",
                "penalty_count_5y", "penalty_major_count", "penalty_categories",
                "mission_summary", "logo_url", "primary_field",
            },
        )
        for key in ("ubn", "name", "status", "has_data", "disclosure_level", "penalty_count_5y", "penalty_major_count"):
            self.assertEqual(share[key], detail[key], key)
        self.assertEqual(share["mission_summary"], "")
        self.assertIsNone(share["logo_url"])
        self.assertIsNone(share["primary_field"])
        self.assertEqual(share["penalty_count_5y"], 1)
        # LK-143：類型只數直接顯示的那幾筆（6 年前的一般不算）
        shown_categories = {p["category"] for p in detail["penalties"] if p["shown"]}
        self.assertEqual(set(share["penalty_categories"]), shown_categories)
        self.assertEqual(len(share["penalty_categories"]), 1)
        self.assertEqual(self.client.get("/api/orgs/99999999/share").status_code, 404)

    def test_share_card_recommend_extras_and_logo_png(self):
        """AGY-01：share API 帶出已公開的一句話介紹（遵守 LK-97）、主領域、標誌網址；logo 支援 ?format=png 轉檔"""
        import io
        from PIL import Image

        org = make_org("55555555", name="戊基金會", has_data=True)
        OrgCategory.objects.create(organization=org, code="education", source="admin")
        # first_sentence 未經 AI 整理且未鎖定：依 LK-97 不得露出一句話介紹
        mission = OrgMission.objects.create(
            organization=org,
            summary="原文第一句不該露出",
            summary_method=OrgMission.Method.FIRST_SENTENCE,
            locked=False,
        )
        share_raw = self.client.get("/api/orgs/55555555/share").json()
        self.assertEqual(share_raw["mission_summary"], "")
        self.assertEqual(share_raw["primary_field"], "education")
        self.assertIsNone(share_raw["logo_url"])

        # AI 整理過後才露出
        mission.summary = "陪伴偏鄉孩子閱讀與課後學習。"
        mission.summary_method = OrgMission.Method.CLAUDE
        mission.save()

        # 建一張合法 WebP 縮圖
        buf = io.BytesIO()
        Image.new("RGBA", (32, 32), (15, 58, 66, 255)).save(buf, format="WEBP")
        webp_bytes = buf.getvalue()
        OrgLogo.objects.create(
            organization=org,
            status=OrgLogo.Status.SHOWN,
            image=webp_bytes,
            sha256="a" * 64,
            width=32,
            height=32,
            content_type="image/webp",
        )

        share = self.client.get("/api/orgs/55555555/share").json()
        self.assertEqual(share["mission_summary"], "陪伴偏鄉孩子閱讀與課後學習。")
        self.assertEqual(share["logo_url"], "/api/orgs/55555555/logo?v=aaaaaaaaaaaa")

        # 預設回 WebP，?format=png 回合法 PNG 且有獨立 ETag
        r_webp = self.client.get(share["logo_url"])
        self.assertEqual(r_webp.status_code, 200)
        self.assertEqual(r_webp["Content-Type"], "image/webp")
        r_png = self.client.get(f'{share["logo_url"]}&format=png')
        self.assertEqual(r_png.status_code, 200)
        self.assertEqual(r_png["Content-Type"], "image/png")
        self.assertTrue(r_png.content.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertNotEqual(r_png["ETag"], r_webp["ETag"])
        r_304 = self.client.get(f'{share["logo_url"]}&format=png', HTTP_IF_NONE_MATCH=r_png["ETag"])
        self.assertEqual(r_304.status_code, 304)

    def test_share_card_penalty_categories_order(self):
        """LK-143：類型依筆數多到少；輕微與超過 5 年的一般不算，任何時期的重大算"""
        today = date.today()
        org = make_org("44444444", name="丁協會")
        for cat, level, days in [
            ("environment", "general", 10),
            ("environment", "general", 20),
            ("labor", "general", 30),
            ("fundraising", "minor", 40),
            ("labor", "general", 365 * 6),
            ("procurement", "major", 365 * 9),
        ]:
            Penalty.objects.create(
                organization=org, decided_on=today - timedelta(days=days), content="罰", category=cat, level=level,
                level_source=Penalty.LevelSource.ADMIN,
            )
        share = self.client.get("/api/orgs/44444444/share").json()
        self.assertEqual(share["penalty_count_5y"], 4)
        self.assertEqual(share["penalty_major_count"], 1)
        self.assertEqual(share["penalty_categories"], ["environment", "labor", "procurement"])

    def test_achievement_rate(self):
        AnnualFundraising.objects.create(organization=self.c, year=period.since_roc_year() + 1, raised=66358, target=1500000)
        rows = self.client.get("/api/orgs/33333333").json()["annual_records"]
        self.assertEqual(rows[0]["achievement_rate"], 4.4)
        self.assertIsNone(self.client.get("/api/orgs/22222222").json()["annual_records"][0]["achievement_rate"])

    def test_filters(self):
        r = self.client.get("/api/filters").json()
        self.assertEqual(r["cities"], ["臺中市", "臺北市"])
        self.assertEqual(r["statuses"][0], {"value": "active", "label": "營運中"})


class AdminAccessTests(TestCase):
    def test_admin_requires_staff(self):
        User = get_user_model()
        self.assertEqual(self.client.get("/admin/orgs/organization/").status_code, 302)
        User.objects.create_user("donor@example.com", "donor@example.com", "pw-123456789")
        self.client.login(username="donor@example.com", password="pw-123456789")
        r = self.client.get("/admin/orgs/organization/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/admin/login/", r["Location"])

    def test_admin_edit_locks_changed_field(self):
        User = get_user_model()
        User.objects.create_superuser("admin", "admin@example.com", "pw-123456789")
        self.client.login(username="admin", password="pw-123456789")
        org = make_org(name="原名")
        r = self.client.get(f"/admin/orgs/organization/{org.pk}/change/")
        self.assertEqual(r.status_code, 200)
        data = {
            "ubn": org.ubn, "name": "新名", "status": "active", "org_type": "", "representative": "",
            "registered_address": "", "contact_address": "", "phone": "", "website": "", "city": "", "purposes": "",
            "source_links": "[]", "locked_fields": "[]",
        }
        for prefix in ("aliases", "categories", "annual_records", "financials", "documents", "donations", "projects", "penalties",
                       "donor_list_urls"):
            data.update({f"{prefix}-TOTAL_FORMS": "0", f"{prefix}-INITIAL_FORMS": "0"})
        # locked_fields 欄位原值也是 []，沒被改動 → 由 save_model 自動補上被改的欄位
        r = self.client.post(f"/admin/orgs/organization/{org.pk}/change/", data)
        self.assertEqual(r.status_code, 302, r.content[:2000])
        org.refresh_from_db()
        self.assertEqual(org.name, "新名")
        self.assertEqual(org.locked_fields, ["name"])


class SettingsTests(SimpleTestCase):
    def test_database_url_switches_to_postgres(self):
        code = (
            "import importlib, json, npofile.settings as s;"
            "print(json.dumps([s.DATABASES['default']['ENGINE'], s.DATABASES['default']['NAME']]))"
        )
        env = {**os.environ, "DATABASE_URL": "postgres://u:p@db.example.com:5432/npofile",
               "DJANGO_DEBUG": "false", "DJANGO_SECRET_KEY": "x", "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, encoding="utf-8",
                             cwd=Path(__file__).resolve().parents[2], check=True).stdout
        self.assertEqual(json.loads(out), ["django.db.backends.postgresql", "npofile"])

    def test_production_requires_secret_key(self):
        env = {k: v for k, v in os.environ.items() if k != "DJANGO_SECRET_KEY"}
        env.update({"DJANGO_DEBUG": "false", "DJANGO_SECRET_KEY": "", "PYTHONIOENCODING": "utf-8"})
        r = subprocess.run([sys.executable, "-c", "import npofile.settings"], env=env, capture_output=True,
                           encoding="utf-8", errors="replace", cwd=Path(__file__).resolve().parents[2])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY", r.stderr)


class OrgListRaisedOrderingTests(TestCase):
    """LK-20：首頁預設依近 5 年公開募款排序（勸募申報＋群眾集資，同一年度不重複）；沒有的依揭露指數、名稱。"""

    def setUp(self):
        self.this_year = period.since_roc_year() + period.YEARS - 1
        y = self.this_year
        self.big = make_org("10000001", name="甲")
        self.small = make_org("10000002", name="乙")
        self.old_only = make_org("10000003", name="丙")
        self.none_high = make_org("10000004", name="丁", website="https://d.tw")
        self.crowd = make_org("10000005", name="戊")
        AnnualFundraising.objects.create(organization=self.big, year=y, raised=500)
        AnnualFundraising.objects.create(organization=self.big, year=y - 1, raised=300)
        AnnualFundraising.objects.create(organization=self.small, year=y, raised=100)
        # 早於近 5 年的不算
        AnnualFundraising.objects.create(organization=self.old_only, year=period.since_roc_year() - 1, raised=9999)
        # 有裁罰也不能讓金額被放大
        Penalty.objects.create(organization=self.big, decided_on=date.today(), content="a")
        Penalty.objects.create(organization=self.big, decided_on=date.today(), content="b")
        # 群眾集資：今年勸募還沒申報（0）→ 用集資補上；去年勸募已申報 → 去年的集資不重複算
        AnnualFundraising.objects.create(organization=self.crowd, year=y, raised=0)
        AnnualFundraising.objects.create(organization=self.crowd, year=y - 1, raised=40)
        Project.objects.create(organization=self.crowd, name="今年集資", channel="crowdfunding", raised=600, start_date=date(y + 1911, 3, 1))
        Project.objects.create(organization=self.crowd, name="去年集資", channel="crowdfunding", raised=70, start_date=date(y + 1910, 3, 1))
        Project.objects.create(organization=self.crowd, name="定期定額", channel="crowdfunding", raised=None, monthly_raised=999, start_date=date(y + 1911, 5, 1))
        scoring.recompute()

    def test_public_raised_rule(self):
        b = scoring.public_raised(list(self.crowd.annual_records.all()), list(self.crowd.projects.all()))
        self.assertEqual(b, {"total": 640, "permit": 40, "crowdfunding": 670, "crowdfunding_counted": 600})

    def test_default_ordering_is_public_raised_5y(self):
        r = self.client.get("/api/orgs").json()["results"]
        self.assertEqual([o["ubn"] for o in r[:3]], ["10000001", "10000005", "10000002"])
        self.assertEqual([o["public_raised_5y"] for o in r[:3]], [800, 640, 100])
        rest = r[3:]
        self.assertTrue(all(o["public_raised_5y"] == 0 for o in rest))
        levels = [o["disclosure_level"] for o in rest]
        self.assertEqual(levels, sorted(levels, reverse=True))

    def test_detail_has_breakdown(self):
        d = self.client.get("/api/orgs/10000005").json()
        self.assertEqual(d["public_raised"]["total"], 640)

    def test_stored_total_follows_new_data(self):
        AnnualFundraising.objects.filter(organization=self.crowd, year=self.this_year).update(raised=900)
        scoring.recompute(Organization.objects.filter(pk=self.crowd.pk))
        self.crowd.refresh_from_db()
        self.assertEqual(self.crowd.public_raised_5y, 940)  # 今年勸募申報後，今年的集資就不再加

    def test_score_ordering_still_available(self):
        for ordering in ("level", "score"):  # score 是舊網址
            r = self.client.get(f"/api/orgs?ordering={ordering}").json()["results"]
            levels = [o["disclosure_level"] for o in r]
            self.assertEqual(levels, sorted(levels, reverse=True))


class DonationTrendTests(TestCase):
    """LK-33：組織頁近 5 年受捐款趨勢——勸募、集資、補助各自逐年加總，不相加。"""

    def setUp(self):
        from orgs.models import Grant

        self.since = period.since_roc_year()
        self.this_year = self.since + period.YEARS - 1
        y = self.this_year
        self.org = make_org("10000011", name="趨勢協會")
        AnnualFundraising.objects.create(organization=self.org, year=y - 1, raised=300)
        AnnualFundraising.objects.create(organization=self.org, year=y - 3, raised=100)
        AnnualFundraising.objects.create(organization=self.org, year=self.since - 1, raised=9999)  # 早於近 5 年
        Project.objects.create(organization=self.org, name="去年集資", channel="crowdfunding", raised=70,
                               start_date=date(y + 1910, 3, 1))
        Project.objects.create(organization=self.org, name="定期定額", channel="crowdfunding", raised=None,
                               monthly_raised=999, start_date=date(y + 1910, 5, 1))
        Project.objects.create(organization=self.org, name="勸募活動", channel="permit", raised=5000,
                               start_date=date(y + 1910, 1, 1))
        common = dict(organization=self.org, year=y - 1, agency="衛福部", recipient="趨勢協會", purpose="服務",
                      approved_on=date(y + 1910, 6, 1), amount=200)
        Grant.objects.create(source_name="甲表", external_id="g1", **common)
        Grant.objects.create(source_name="乙表", external_id="g1", **common)  # 別的部會表重複列 → 只算一次
        Grant.objects.create(source_name="甲表", external_id="g2", **{**common, "year": y - 2, "amount": 50})

    def trend(self):
        return self.client.get("/api/orgs/10000011").json()["donation_trend"]

    def test_yearly_sums_by_kind(self):
        rows = {r["year"]: r for r in self.trend()}
        y = self.this_year
        self.assertEqual(rows[y - 1], {"year": y - 1, "permit": 300, "crowdfunding": 70, "grants": 200})
        self.assertEqual(rows[y - 2], {"year": y - 2, "permit": 0, "crowdfunding": 0, "grants": 50})
        self.assertEqual(rows[y - 3]["permit"], 100)
        self.assertEqual(rows[self.since], {"year": self.since, "permit": 0, "crowdfunding": 0, "grants": 0})

    def test_empty_current_year_is_dropped(self):
        years = [r["year"] for r in self.trend()]
        self.assertEqual(years, list(range(self.since, self.this_year)))

    def test_current_year_kept_when_it_has_money(self):
        AnnualFundraising.objects.create(organization=self.org, year=self.this_year, raised=1)
        self.assertEqual(self.trend()[-1]["year"], self.this_year)

    def test_totals_match_public_raised(self):
        d = self.client.get("/api/orgs/10000011").json()
        t = d["donation_trend"]
        self.assertEqual(sum(r["permit"] for r in t), d["public_raised"]["permit"])
        self.assertEqual(sum(r["crowdfunding"] for r in t), d["public_raised"]["crowdfunding"])
        self.assertEqual(sum(r["grants"] for r in t), sum(g["amount"] for g in d["grants"]))


class HasDataOrderingTests(TestCase):
    """LK-46：有資料的組織排前面，只有基本資料的照樣搜得到；level 篩揭露層級。"""

    def setUp(self):
        y = period.since_roc_year()
        self.bare = make_org("20000001", name="甲協會", website="https://a.tw")  # 只有基本資料，層級可能比較高
        self.penalty = make_org("20000002", name="乙協會")
        self.grant = make_org("20000003", name="丙協會")
        self.old = make_org("20000004", name="丁協會")
        Penalty.objects.create(organization=self.penalty, decided_on=date(2001, 1, 1), content="很久以前也算")
        Grant.objects.create(organization=self.grant, external_id="g1", year=y, agency="衛福部", recipient="丙協會", amount=1000)
        AnnualFundraising.objects.create(organization=self.old, year=y - 1, raised=500)  # 早於近 5 年不算
        scoring.recompute()

    def test_has_data_flag(self):
        flags = dict(Organization.objects.values_list("ubn", "has_data"))
        self.assertEqual(flags, {"20000001": False, "20000002": True, "20000003": True, "20000004": False})

    def test_every_ordering_puts_data_first(self):
        for ordering in ("raised", "level", "name"):
            ubns = [o["ubn"] for o in self.client.get(f"/api/orgs?ordering={ordering}").json()["results"]]
            self.assertEqual(set(ubns[:2]), {"20000002", "20000003"}, ordering)
            self.assertEqual(len(ubns), 4)

    def test_bare_org_still_searchable(self):
        r = self.client.get("/api/orgs?q=20000001").json()
        self.assertEqual([o["ubn"] for o in r["results"]], ["20000001"])

    def test_flag_follows_new_data(self):
        Penalty.objects.create(organization=self.bare, decided_on=date.today(), content="新裁罰")
        scoring.recompute(Organization.objects.filter(pk=self.bare.pk))
        self.bare.refresh_from_db()
        self.assertTrue(self.bare.has_data)

    def test_level_filter(self):
        Organization.objects.filter(pk=self.grant.pk).update(disclosure_level=4)
        r = self.client.get("/api/orgs?level=4").json()
        self.assertEqual([o["ubn"] for o in r["results"]], ["20000003"])
        self.assertEqual(self.client.get("/api/stats").json()["diamond"], 1)

    def test_sitemap_lists_only_orgs_with_data(self):
        """LK-79：sitemap 只列有資料的組織，統編排序、附更新時間。
        LK-305：揭露層級 0、只有補助的丙協會是薄頁，不列；只有裁罰的乙協會照列。"""
        rows = self.client.get("/api/sitemap/orgs").json()["results"]
        self.assertEqual([r["ubn"] for r in rows], ["20000002"])
        self.assertTrue(all(r["updated_at"] for r in rows))

    def test_indexable_matches_sitemap(self):
        """LK-305：組織頁的 indexable 跟網站地圖同一套口徑；只有基本資料的甲協會不是薄頁，維持收錄。"""
        self.grant.refresh_from_db()
        self.assertEqual(self.grant.disclosure_level, 0)
        got = {ubn: self.client.get(f"/api/orgs/{ubn}").json()["indexable"] for ubn in ("20000001", "20000002", "20000003", "20000004")}
        self.assertEqual(got, {"20000001": True, "20000002": True, "20000003": False, "20000004": True})

    def test_level_above_zero_is_indexable(self):
        """LK-305：只有補助、但揭露層級到銅級以上的照樣收錄。"""
        Organization.objects.filter(pk=self.grant.pk).update(disclosure_level=1)
        rows = self.client.get("/api/sitemap/orgs").json()["results"]
        self.assertEqual([r["ubn"] for r in rows], ["20000002", "20000003"])
        self.assertTrue(self.client.get("/api/orgs/20000003").json()["indexable"])

    def test_recent_fundraising_is_indexable(self):
        """LK-305：層級 0 但有近 5 年年度勸募的照樣收錄。"""
        AnnualFundraising.objects.create(organization=self.grant, year=period.since_roc_year(), raised=800)
        self.assertTrue(self.client.get("/api/orgs/20000003").json()["indexable"])


class TaiVariantSearchTests(TestCase):
    """搜尋把「台」「臺」當同一個字（LK-136）：打哪一種寫法，兩種寫法的名稱都找得到，混寫的也是。"""

    def setUp(self):
        self.client = APIClient()
        make_org("10000001", name="台灣兒童暨家庭扶助基金會")
        make_org("10000002", name="臺灣世界展望會")
        make_org("10000003", name="臺北市台灣同鄉會")
        make_org("10000004", name="中華民國紅十字會")

    def ubns(self, q):
        return sorted(o["ubn"] for o in self.client.get("/api/orgs", {"q": q}).json()["results"])

    def test_either_form_finds_both(self):
        self.assertEqual(self.ubns("臺灣兒童暨家庭"), ["10000001"])
        self.assertEqual(self.ubns("台灣世界"), ["10000002"])
        self.assertEqual(self.ubns("台灣"), ["10000001", "10000002", "10000003"])
        self.assertEqual(self.ubns("臺灣"), ["10000001", "10000002", "10000003"])

    def test_mixed_forms(self):
        self.assertEqual(self.ubns("台北市臺灣"), ["10000003"])
        self.assertEqual(self.ubns("臺北市台灣同鄉會"), ["10000003"])

    def test_other_search_unchanged(self):
        self.assertEqual(self.ubns("紅十字"), ["10000004"])
        self.assertEqual(self.ubns("10000002"), ["10000002"])
        self.assertEqual(self.ubns("台南"), [])
