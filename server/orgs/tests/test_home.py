from datetime import date, timedelta

from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from news.models import NewsArticle
from orgs import home, period
from orgs.categorize import categorize
from orgs.models import (
    AnnualFundraising,
    Donation,
    Donor,
    FinancialYear,
    Organization,
    OrgLogo,
    OrgMission,
    Penalty,
    Project,
    RegistryEntry,
)


class PenaltyKindTests(SimpleTestCase):
    def kind(self, reason, content=""):
        return home.penalty_kind(Penalty(reason=reason, content=content))

    def test_kinds(self):
        self.assertEqual(self.kind("仍未就「勸募團體應於勸募活動期滿之翌日起三十日內…公開徵信」"), "沒有按時公開收支與成果")
        self.assertEqual(self.kind("確認該會於店家仍擺放募款箱持續募款"), "超過許可期間仍在募款")
        self.assertEqual(self.kind("勸募團體收受勸募所得財物，應開立收據。惟受處分人以募款箱募款未開立收據"), "沒有開立收據")
        self.assertEqual(self.kind("公開徵信內容之資料不實，顯為情節重大"), "公開的資料不實")
        self.assertEqual(self.kind("代表人涉嫌將大量善款轉入私人帳戶"), "")  # 歸不進去就不寫


class Base(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.since = period.since_roc_year()

    def org(self, ubn, name, purposes="", city="臺北市", level=2):
        return Organization.objects.create(ubn=ubn, name=name, purposes=purposes, city=city, disclosure_level=level)

    def live(self, org, name, days=5, **kw):
        return Project.objects.create(
            organization=org, name=name, external_id=kw.pop("external_id", f"{org.ubn}-{name}"),
            start_date=self.today - timedelta(days=30), end_date=self.today + timedelta(days=days), target=100_000, **kw)


class DiscoverTests(Base):
    def test_ending_campaigns(self):
        a = self.org("10000001", "甲協會", level=1)
        soon = self.live(a, "快截止", days=2)
        self.live(a, "今天截止", days=0)
        self.live(a, "還很久", days=30)
        self.live(a, "集資", days=1, channel=Project.Channel.CROWDFUNDING)
        Project.objects.create(organization=a, name="還沒開始", start_date=self.today + timedelta(days=1),
                               end_date=self.today + timedelta(days=3), target=1)
        Project.objects.create(organization=a, name="沒有預募", start_date=self.today, end_date=self.today + timedelta(days=3))
        rows = home.ending_campaigns()
        self.assertEqual([r["name"] for r in rows], ["今天截止", "快截止"])
        self.assertEqual(rows[1]["days_left"], 2)
        a.refresh_from_db()  # 揭露層級在存專案時會自動重算
        self.assertEqual((rows[1]["project_id"], rows[1]["org_level"]), (soon.external_id, a.disclosure_level))

    def test_latest_penalties(self):
        a = self.org("10000001", "甲協會")
        Penalty.objects.create(organization=a, decided_on=date(2024, 1, 1), reason="未開立收據", fine_text="罰鍰：4萬元")
        Penalty.objects.create(organization=a, decided_on=date(2026, 1, 1), reason="逾許可勸募活動期間", fine_text="罰鍰：2萬元")
        rows = home.latest_penalties()
        self.assertEqual([(r["decided_on"], r["kind"]) for r in rows],
                         [(date(2026, 1, 1), "超過許可期間仍在募款"), (date(2024, 1, 1), "沒有開立收據")])

    def test_company_gifts(self):
        a = self.org("10000001", "甲基金會")
        b = self.org("10000002", "乙基金會")
        p_a = self.live(a, "計畫甲")
        p_b = self.live(b, "計畫乙")
        recent = self.today - timedelta(days=10)

        def give(org, project, name, amount, days_ago=10, kind=Donor.Kind.COMPANY, hidden=False):
            donor = Donor.objects.create(name=name, kind=kind, hidden=hidden)
            Donation.objects.create(organization=org, project=project, donor=donor, donor_name=name, amount=amount,
                                    donated_on=self.today - timedelta(days=days_ago))

        give(a, p_a, "大公司股份有限公司", 500_000, days_ago=5)
        give(a, p_a, "第二家股份有限公司", 300_000, days_ago=4)  # 同一個受捐組織只列最近一筆
        give(b, p_b, "小公司股份有限公司", 99_999, days_ago=1)  # 未滿 10 萬
        give(b, p_b, "米O國際股份有限公司", 200_000, days_ago=2)  # 名字被遮
        for name in ("甲OO乙股份有限公司", "OO投資有限公司", "******公司", "測試工業股份有限公O 12345678"):
            give(b, p_b, name, 200_000, days_ago=1)  # 連續遮字、開頭遮、整串遮（LK-322；虛構）
        give(b, p_b, "隱藏股份有限公司", 200_000, days_ago=3, hidden=True)
        give(b, p_b, "某某基金會", 900_000, days_ago=1, kind=Donor.Kind.GROUP)  # 不是企業
        give(b, p_b, "乙的金主股份有限公司", 150_000, days_ago=9)
        c = self.org("10000003", "丙基金會")
        give(c, self.live(c, "計畫丙"), "測試O.K.股份有限公司", 150_000, days_ago=8)  # 名稱裡本來就有 O：照列
        rows = home.recent_company_gifts()
        self.assertEqual([(r["donor_name"], r["org_name"]) for r in rows],
                         [("第二家股份有限公司", "甲基金會"), ("測試O.K.股份有限公司", "丙基金會"),
                          ("乙的金主股份有限公司", "乙基金會")])
        self.assertLess(recent, self.today)

    def test_api(self):
        r = APIClient().get("/api/home/discover").json()
        self.assertEqual(set(r), {"ending", "penalties", "gifts"})


class PickBase(Base):
    def setUp(self):
        super().setUp()
        AnnualFundraising.objects.all().delete()

    def raised(self, org, amount=1000):
        AnnualFundraising.objects.create(organization=org, year=self.since, raised=amount, target=1)

    def picks(self, **params):
        return home.field_picks(params)


class PicksTests(PickBase):
    def test_rules_and_order(self):
        by_name = self.org("10000001", "台南市流浪動物協會", level=2)  # 名稱看得出是動保
        official = self.org("10000002", "某某基金會", purposes="動物保護事業", level=2)  # 官方勸募用途
        penalized = self.org("10000003", "高雄市流浪貓協會", level=2)
        no_record = self.org("10000004", "台北市流浪狗協會", level=2)  # 近 5 年沒有公益勸募紀錄
        by_project = self.org("10000005", "某某協會", level=2)  # 只有活動名稱看得出動保
        for o in (by_name, official, penalized, by_project):
            self.raised(o)
        Project.objects.create(organization=by_project, name="流浪動物救援計畫", start_date=date(self.since + 1911, 2, 1))
        Penalty.objects.create(organization=penalized, decided_on=self.today - timedelta(days=30), reason="侵占善款")  # 重大
        categorize()
        r = self.picks(field="animal")
        self.assertEqual(r["label"], "動物保護")
        self.assertEqual([o["ubn"] for o in r["orgs"]], [by_name.ubn, official.ubn])
        self.assertNotIn(no_record.ubn, [o["ubn"] for o in r["orgs"]])

    def test_only_major_excluded(self):
        """LK-84：只排除重大（不分年份）；近 5 年的一般、輕微照樣推薦"""
        general = self.org("10000001", "台南市流浪動物協會")
        old_major = self.org("10000002", "台北市流浪動物協會")
        for o in (general, old_major):
            self.raised(o)
        Penalty.objects.create(organization=general, decided_on=self.today - timedelta(days=30), reason="逾期未報")
        Penalty.objects.create(organization=old_major, decided_on=self.today - timedelta(days=365 * 10), reason="侵占善款")
        self.assertEqual(general.penalties.get().level, Penalty.Level.GENERAL)
        categorize()
        self.assertEqual([o["ubn"] for o in self.picks(field="animal")["orgs"]], [general.ubn])

    def test_campaign_must_match_field(self):
        org = self.org("10000001", "台南市流浪動物協會")
        self.raised(org)
        self.live(org, "長者送餐計畫", days=3, category="社會福利事業/社會慈善事業")
        categorize()
        # 跟領域無關的進行中募款：卡片照樣寫「募款中」（LK-52），但有相關的就換成相關的那一筆
        self.assertEqual(self.picks(field="animal")["orgs"][0]["campaign"]["name"], "長者送餐計畫")
        p = self.live(org, "浪浪醫療計畫", days=20, category="動物保護事業")
        self.assertEqual(self.picks(field="animal")["orgs"][0]["campaign"]["project_id"], p.external_id)

    def test_other_filters_apply(self):
        tn = self.org("10000001", "台南市流浪動物協會", city="臺南市")
        tp = self.org("10000002", "台北市流浪動物協會", city="臺北市")
        self.raised(tn)
        self.raised(tp)
        categorize()
        self.assertEqual([o["ubn"] for o in self.picks(field="animal", city="臺南市")["orgs"]], [tn.ubn])

    def test_none_and_empty(self):
        self.assertIsNone(self.picks())
        self.assertIsNone(self.picks(field="other"))
        self.assertIsNone(self.picks(field="nope"))
        r = self.picks(target="target.elderly")
        self.assertEqual((r["label"], r["orgs"]), ("長者", []))

    def test_api(self):
        self.assertEqual(APIClient().get("/api/home/picks").json(), {"picks": None})
        self.assertEqual(APIClient().get("/api/home/picks", {"target": "target.elderly"}).json()["picks"]["orgs"], [])

    def test_project_anchor_in_org_detail(self):
        org = self.org("10000001", "甲協會")
        self.live(org, "計畫", external_id="555")
        projects = APIClient().get(f"/api/orgs/{org.ubn}").json()["projects"]
        self.assertEqual(projects[0]["external_id"], "555")


class PickCardTests(PickBase):
    """推薦卡的四行資料（LK-52）。"""

    def test_purpose_hidden_penalties_and_sources(self):
        """更早的一般、日期不明、輕微的裁罰（LK-57）：照樣推薦，卡片也不寫筆數"""
        org = self.org("10000001", "台南市流浪動物協會")
        self.raised(org, 5000)
        Project.objects.create(organization=org, name="舊的結紮計畫", external_id="old", start_date=date(2020, 1, 1))
        Project.objects.create(organization=org, name="最近的送養計畫", external_id="new", start_date=self.today - timedelta(days=400))
        Project.objects.create(organization=org, name="集資", external_id="cf", channel=Project.Channel.CROWDFUNDING,
                               start_date=self.today - timedelta(days=10))
        Penalty.objects.create(organization=org, decided_on=self.today - timedelta(days=365 * 7))
        Penalty.objects.create(organization=org, decided_on=None)
        Penalty.objects.create(organization=org, category=Penalty.Category.ENVIRONMENT, fine_text="罰鍰新臺幣 1,200 元",
                               decided_on=self.today - timedelta(days=3))
        categorize()
        r = self.picks(field="animal")
        card = r["orgs"][0]
        self.assertIsNone(card["campaign"])
        self.assertEqual((card["latest_project"]["project_id"], card["latest_project"]["name"]), ("new", "最近的送養計畫"))
        self.assertNotIn("older_penalties", card)
        self.assertEqual(card["raised_5y"], 5000)
        self.assertEqual(r["penalty_sources"], ["衛福部", "環境部", "勞動部", "工程會"])

    def test_live_campaign_wins(self):
        org = self.org("10000001", "台南市流浪動物協會")
        self.raised(org)
        self.live(org, "浪浪醫療計畫", category="動物保護事業")
        categorize()
        card = self.picks(field="animal")["orgs"][0]
        self.assertEqual(card["campaign"]["name"], "浪浪醫療計畫")
        self.assertIsNone(card["latest_project"])

    def test_no_project_at_all(self):
        org = self.org("10000001", "某某基金會", purposes="動物保護事業")
        self.raised(org)
        categorize()
        card = self.picks(field="animal")["orgs"][0]
        self.assertIsNone(card["campaign"])
        self.assertIsNone(card["latest_project"])
        self.assertIsNone(card["mission"])

    def test_mission(self):
        """理念（LK-54、LK-97）：只放 Claude 整理過的；名冊原文、只取第一句的都不放"""
        reg = self.org("10000001", "台南市流浪動物協會")
        site = self.org("10000002", "台北市流浪動物協會")
        for o in (reg, site):
            self.raised(o)
        RegistryEntry.objects.create(organization=reg, source_name="教育部", external_id="1", authority="教育部",
                                     registry_name=reg.name, purpose="照顧流浪動物。推廣領養。")
        OrgMission.objects.create(organization=reg, text="官網寫的", summary="官網那一句")
        OrgMission.objects.create(organization=site, text="我們幫浪浪找家。", summary="幫浪浪找家",
                                  summary_method=OrgMission.Method.CLAUDE)
        categorize()
        cards = {c["ubn"]: c for c in self.picks(field="animal")["orgs"]}
        self.assertIsNone(cards[reg.ubn]["mission"])
        self.assertEqual(cards[site.ubn]["mission"], {"summary": "幫浪浪找家", "summarized_by_site": True})

    def test_logo_url(self):
        """推薦卡頭像（LK-78）：有顯示中的 Logo 才給網址，下架的不給"""
        shown = self.org("10000001", "台南市流浪動物協會")
        hidden = self.org("10000002", "台北市流浪動物協會")
        for o in (shown, hidden):
            self.raised(o)
        OrgLogo.objects.create(organization=shown, sha256="a" * 64, width=64, height=64)
        OrgLogo.objects.create(organization=hidden, sha256="b" * 64, width=64, height=64, status=OrgLogo.Status.HIDDEN)
        categorize()
        cards = {c["ubn"]: c for c in self.picks(field="animal")["orgs"]}
        self.assertIn(shown.ubn, cards[shown.ubn]["logo_url"])
        self.assertIsNone(cards[hidden.ubn]["logo_url"])


    def news(self, org, title, days_ago=1, **kw):
        return NewsArticle.objects.create(organization=org, title=title, media="中央社", matched_name=org.name,
                                          published_at=timezone.now() - timedelta(days=days_ago),
                                          url=kw.pop("url", f"https://example.com/{org.ubn}/{title}"), **kw)

    def test_spending_line(self):
        """經費（LK-53 的一行）：同一年財報優先；沒有就 None（前台退回近 5 年實募）"""
        fin = self.org("10000001", "台南市流浪動物協會")
        camp = self.org("10000002", "台北市流浪動物協會")
        none = self.org("10000003", "高雄市流浪動物協會")
        for o in (fin, camp, none):
            self.raised(o)
        FinancialYear.objects.create(organization=fin, year=self.since + 1, total_expenses=1000,
                                     program_expenses=780, admin_expenses=150, fundraising_expenses=70)
        Project.objects.create(organization=fin, name="同年活動", start_date=date(self.since + 1 + 1911, 3, 1),
                               expense_total=100, expense_service=50, expense_necessary=50)
        Project.objects.create(organization=camp, name="活動", start_date=date(self.since + 2 + 1911, 3, 1),
                               expense_total=100, expense_service=98, expense_necessary=2)
        FinancialYear.objects.create(organization=camp, year=self.since - 1, total_expenses=100, program_expenses=10)  # 5 年前
        categorize()
        cards = {c["ubn"]: c for c in self.picks(field="animal")["orgs"]}
        self.assertEqual(cards[fin.ubn]["spending"], f"每 100 元：服務 78／行政 15／募款 7（{self.since + 1} 年財報）")
        self.assertEqual(cards[camp.ubn]["spending"], f"勸募所得每 100 元：服務 98／募款 2（{self.since + 2} 年勸募活動）")
        self.assertIsNone(cards[none.ubn]["spending"])
        self.assertEqual(cards[none.ubn]["raised_5y"], 1000)

    def test_news(self):
        """近期新聞（LK-55）：最近一則；隱藏的、90 天前的不算"""
        a = self.org("10000001", "台南市流浪動物協會")
        b = self.org("10000002", "台北市流浪動物協會")
        for o in (a, b):
            self.raised(o)
        self.news(a, "舊一點的", days_ago=5)
        self.news(a, "最新的", days_ago=1)
        self.news(a, "被隱藏的", days_ago=0, hidden=True)
        self.news(b, "太舊了", days_ago=120)
        categorize()
        cards = {c["ubn"]: c for c in self.picks(field="animal")["orgs"]}
        self.assertEqual(set(cards[a.ubn]["news"]), {"title", "media", "published_at", "url"})
        self.assertEqual((cards[a.ubn]["news"]["title"], cards[a.ubn]["news"]["media"]), ("最新的", "中央社"))
        self.assertIsNone(cards[b.ubn]["news"])

    def test_no_n_plus_one(self):
        """經費、新聞是三家一起拿的：每張表只查一次，不是一家一次"""
        for i in range(3):
            o = self.org(f"1000000{i}", f"第{i}流浪動物協會")
            self.raised(o)
            FinancialYear.objects.create(organization=o, year=self.since + 1, total_expenses=100, program_expenses=90)
            Project.objects.create(organization=o, name="活動", start_date=date(self.since + 1 + 1911, 3, 1),
                                   expense_total=10, expense_service=9)
            self.news(o, f"新聞{i}")
        categorize()
        with CaptureQueriesContext(connection) as ctx:
            cards = self.picks(field="animal")["orgs"]
        self.assertEqual(len(cards), 3)
        self.assertTrue(all(c["spending"] and c["news"] for c in cards))
        sqls = [q["sql"] for q in ctx.captured_queries]
        self.assertEqual(sum('FROM "orgs_financialyear"' in q for q in sqls), 1)
        self.assertEqual(sum('FROM "news_newsarticle"' in q for q in sqls), 1)
        self.assertEqual(sum('"orgs_project"."expense_total" > 0' in q for q in sqls), 1)


class GuideTests(PickBase):
    """首頁引導模式（LK-51）：所有公益大類一次回，0 個的大類另列，結果快取。"""

    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()

    def test_fields_and_empty(self):
        animal = self.org("10000001", "台南市流浪動物協會")
        edu = self.org("10000002", "某某文教基金會")
        for o in (animal, edu):
            self.raised(o)
        for i in range(4):
            o = self.org(f"2000000{i}", f"第{i}流浪貓協會")
            self.raised(o)
        categorize()
        r = home.guide()
        codes = [f["code"] for f in r["fields"]]
        self.assertIn("animal", codes)
        self.assertIn("education", codes)
        self.assertNotIn("other", codes + [e["code"] for e in r["empty"]])
        animal_row = next(f for f in r["fields"] if f["code"] == "animal")
        self.assertEqual((animal_row["label"], len(animal_row["orgs"]), animal_row["count"]), ("動物保護", 3, 5))
        animal_subs = next(f for f in home.taxonomy.FIELDS if f.code == "animal").subs
        self.assertEqual(animal_row["subs"], [s.label for s in animal_subs[:4]])  # 領域方塊那一行（LK-78）
        self.assertIn({"code": "international", "label": "國際援助"}, r["empty"])
        self.assertEqual(len(r["fields"]) + len(r["empty"]), 8)  # 非公益類不列

    def test_topics_and_targets(self):
        """領域頁「看得出主題的組織裡…；常服務…」（LK-141）：小類、服務對象依組織數多到少，0 個與管理員拿掉的不算。"""
        from orgs.models import OrgCategory

        orgs = [self.org(f"3000000{i}", f"第{i}動物協會") for i in range(4)]
        for o in orgs:
            self.raised(o)
            OrgCategory.objects.get_or_create(organization=o, code="animal", defaults={"source": "admin"})
        for o in orgs[:3]:
            OrgCategory.objects.get_or_create(organization=o, code="animal.stray", defaults={"source": "admin"})
        OrgCategory.objects.get_or_create(organization=orgs[0], code="animal.wildlife", defaults={"source": "admin"})
        for o in orgs[:2]:
            OrgCategory.objects.get_or_create(organization=o, code="target.children", defaults={"source": "admin"})
        OrgCategory.objects.create(organization=orgs[3], code="target.elderly", source="admin", excluded=True)
        other = self.org("30000009", "某某文教基金會")  # 別的領域的服務對象不算進動物
        OrgCategory.objects.create(organization=other, code="target.elderly", source="admin")
        row = next(f for f in home.guide()["fields"] if f["code"] == "animal")
        self.assertEqual(row["topics"], [{"label": "流浪動物救援", "count": 3}, {"label": "野生動物保育", "count": 1}])
        self.assertEqual(row["targets"], [{"label": "兒童少年", "count": 2}])
        from unittest import mock

        with mock.patch.object(home, "TARGET_MIN_SHARE", 0.6):  # 2/4＝50% 不到 60% 就不列
            self.assertEqual(home._field_targets("animal", 4), [])

    def test_cached_until_data_changes(self):
        org = self.org("10000001", "台南市流浪動物協會", level=2)
        self.raised(org)
        categorize()
        home.guide()
        with self.assertNumQueries(9):  # 只剩算資料摘要那八支（LK-131 加 Logo）＋讀資料庫快取一支（LK-56）
            home.guide()
        Penalty.objects.create(organization=org, decided_on=self.today - timedelta(days=3), reason="侵占善款")  # 新的重大 → 不再推薦
        self.assertNotIn("animal", [f["code"] for f in home.guide()["fields"]])

    def test_admin_downgrade_major_refreshes(self):
        """管理員把近 5 年的重大改成一般（LK-57）：顯示中的筆數不變，推薦也要跟著更新（LK-84）"""
        org = self.org("10000001", "台南市流浪動物協會", level=2)
        self.raised(org)
        p = Penalty.objects.create(organization=org, decided_on=self.today - timedelta(days=3), reason="侵占善款")
        categorize()
        self.assertNotIn("animal", [f["code"] for f in home.guide()["fields"]])
        Penalty.objects.filter(pk=p.pk).update(level=Penalty.Level.GENERAL, level_source="admin")
        self.assertIn("animal", [f["code"] for f in home.guide()["fields"]])

    def test_warm_builds_every_combo_once(self):
        """排程先算好每種勾選組合（LK-56）：之後前台任何組合都不用重算；資料變了才再算。"""
        from unittest import mock

        from django.core.management import call_command

        org = self.org("10000001", "台南市流浪動物協會")
        self.raised(org)
        categorize()
        self.assertEqual(home.care_combos(), [(), ("spending",), ("mission",), ("spending", "mission")])
        self.assertEqual(home.warm_guide(), (4, 4))
        self.assertEqual(home.warm_guide(), (0, 4))  # 快取還在：不重算
        with mock.patch.object(home, "_build_guide", side_effect=AssertionError("不該重算")):
            for q in ("", "care=spending", "care=mission", "care=mission,spending", "care=bogus"):
                APIClient().get(f"/api/home/guide?{q}")
        Penalty.objects.create(organization=org, decided_on=self.today - timedelta(days=3))
        out = __import__("io").StringIO()
        call_command("warm_home_cache", stdout=out)
        self.assertIn("4 種組合，重算 4 種", out.getvalue())
        out = __import__("io").StringIO()
        call_command("warm_home_cache", stdout=out)
        self.assertEqual(out.getvalue(), "")  # 沒重算就不寫紀錄

    def test_mission_change_invalidates(self):
        org = self.org("10000001", "台南市流浪動物協會")
        self.raised(org)
        categorize()
        self.assertIsNone(home.guide()["fields"][0]["orgs"][0]["mission"])
        OrgMission.objects.create(organization=org, text="幫浪浪找家。", summary="幫浪浪找家",
                                  summary_method=OrgMission.Method.CLAUDE)  # 管理員核准
        self.assertEqual(home.guide()["fields"][0]["orgs"][0]["mission"]["summary"], "幫浪浪找家")

    def test_spending_and_news_change_invalidates(self):
        org = self.org("10000001", "台南市流浪動物協會")
        self.raised(org)
        categorize()
        card = lambda: home.guide()["fields"][0]["orgs"][0]  # noqa: E731
        self.assertEqual((card()["spending"], card()["news"]), (None, None))
        fy = FinancialYear.objects.create(organization=org, year=self.since + 1, total_expenses=100, program_expenses=90)
        self.assertIn("服務 90", card()["spending"])
        FinancialYear.objects.filter(pk=fy.pk).update(program_expenses=80, updated_at=timezone.now() + timedelta(seconds=1))
        self.assertIn("服務 80", card()["spending"])
        a = NewsArticle.objects.create(organization=org, title="新聞", media="中央社", matched_name=org.name,
                                       published_at=timezone.now(), url="https://example.com/1")
        self.assertEqual(card()["news"]["title"], "新聞")
        NewsArticle.objects.filter(pk=a.pk).update(hidden=True)  # 管理員隱藏
        self.assertIsNone(card()["news"])

    def test_recompute_invalidates(self):
        a = self.org("10000001", "台南市流浪動物協會", level=1)
        b = self.org("10000002", "台北市流浪動物協會", level=1)
        for o in (a, b):
            self.raised(o)
        categorize()
        Organization.objects.filter(pk=b.pk).update(disclosure_level=3)  # 像 recompute_scores 用 bulk_update 改層級
        first = [o["ubn"] for o in next(f for f in home.guide()["fields"] if f["code"] == "animal")["orgs"]]
        self.assertEqual(first[0], b.ubn)
        Organization.objects.filter(pk=a.pk).update(disclosure_level=4)
        again = [o["ubn"] for o in next(f for f in home.guide()["fields"] if f["code"] == "animal")["orgs"]]
        self.assertEqual(again[0], a.ubn)

    def test_thumbs_prefer_logo(self):
        """領域方塊小頭像（LK-131）：有 Logo 的先放、不夠再用推薦卡補；推薦卡本身的順序不變"""
        orgs = [self.org(f"1000000{i}", f"第{i}流浪動物協會", level=4 - i) for i in range(4)]
        for o in orgs:
            self.raised(o)
        OrgLogo.objects.create(organization=orgs[3], sha256="a" * 64, width=64, height=64)  # 推薦順序最後一個才有 Logo
        OrgLogo.objects.create(organization=orgs[2], sha256="b" * 64, width=64, height=64, status=OrgLogo.Status.HIDDEN)
        categorize()
        row = next(f for f in home.guide()["fields"] if f["code"] == "animal")
        self.assertEqual([o["ubn"] for o in row["orgs"]], [o.ubn for o in orgs[:3]])  # 推薦卡照舊
        self.assertEqual([t["ubn"] for t in row["thumbs"]], [orgs[3].ubn, orgs[0].ubn, orgs[1].ubn])
        self.assertIn(orgs[3].ubn, row["thumbs"][0]["logo_url"])
        self.assertIsNone(row["thumbs"][1]["logo_url"])

    def test_logo_change_invalidates(self):
        """新抓到 Logo、管理員下架 Logo（LK-131）：首頁方塊與推薦卡的頭像跟著換，不等快取過期"""
        org = self.org("10000001", "台南市流浪動物協會")
        self.raised(org)
        categorize()
        thumb = lambda: next(f for f in home.guide()["fields"] if f["code"] == "animal")["thumbs"][0]["logo_url"]  # noqa: E731
        self.assertIsNone(thumb())
        lg = OrgLogo.objects.create(organization=org, sha256="a" * 64, width=64, height=64)
        self.assertIn(org.ubn, thumb())
        OrgLogo.objects.filter(pk=lg.pk).update(status=OrgLogo.Status.HIDDEN)  # 批次下架不動 updated_at
        self.assertIsNone(thumb())

    def test_api(self):
        r = APIClient().get("/api/home/guide").json()
        self.assertEqual(set(r), {"penalty_sources", "fields", "empty", "cares", "picked"})

class CareTests(PickBase):
    """引導模式「我在意的事」（LK-56）：勾了只改排序、不篩掉；沒勾跟 LK-51 一樣；快取最多 4 種組合。"""

    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()

    def fin(self, org):
        FinancialYear.objects.create(organization=org, year=self.since + 1, total_expenses=100, program_expenses=80,
                                     admin_expenses=20, method=FinancialYear.Method.OFFICIAL)

    def mission(self, org):
        OrgMission.objects.create(organization=org, text="幫浪浪找家。", summary="幫浪浪找家", summary_method=OrgMission.Method.CLAUDE)

    def animal(self, **params):
        return [o["ubn"] for o in next(f for f in home.guide(params)["fields"] if f["code"] == "animal")["orgs"]]

    def four(self):
        orgs = [self.org(f"1000000{i}", f"第{i}流浪動物協會", level=4 - i) for i in range(4)]  # 層級 4,3,2,1
        for o in orgs:
            self.raised(o)
        return orgs

    def test_parse_cares(self):
        self.assertEqual(home.parse_cares({"care": "mission,spending,mission,nope, "}), ("spending", "mission"))
        self.assertEqual(home.parse_cares({"care": ""}), ())
        self.assertEqual(home.parse_cares({}), ())

    def test_no_care_same_as_before(self):
        a, b, c, d = self.four()
        self.fin(d)
        categorize()
        self.assertEqual(self.animal(), [a.ubn, b.ubn, c.ubn])
        self.assertEqual(self.animal(care="nope"), [a.ubn, b.ubn, c.ubn])
        self.assertEqual(home.guide({})["picked"], [])

    def test_spending_moves_up_without_filtering(self):
        a, b, c, d = self.four()
        self.fin(d)  # 層級最低，但有經費去向
        categorize()
        self.assertEqual(self.animal(care="spending"), [d.ubn, a.ubn, b.ubn])  # 其他照原本順序補滿，不篩掉
        card = next(f for f in home.guide({"care": "spending"})["fields"] if f["code"] == "animal")["orgs"][0]
        self.assertEqual(card["spending"], "每 100 元：服務 80／行政 20（%d 年決算）" % (self.since + 1))

    def test_more_matches_first_then_original_order(self):
        a, b, c, d = self.four()
        self.fin(c)
        self.mission(c)  # 兩項都符合
        self.mission(d)  # 一項
        self.fin(b)  # 一項，層級比 d 高
        categorize()
        self.assertEqual(self.animal(care="spending,mission"), [c.ubn, b.ubn, d.ubn])
        self.assertEqual(self.animal(care="mission"), [c.ubn, d.ubn, a.ubn])

    def test_name_related_before_official_when_tied(self):
        official = self.org("10000001", "某某基金會", purposes="動物保護事業", level=4)
        named = self.org("10000002", "台南市流浪動物協會", level=1)
        for o in (official, named):
            self.raised(o)
            self.mission(o)
        categorize()
        self.assertEqual(self.animal(care="mission"), [named.ubn, official.ubn])

    def test_penalty_still_excluded(self):
        a, b, c, d = self.four()
        self.fin(d)
        Penalty.objects.create(organization=d, decided_on=self.today - timedelta(days=30), reason="侵占善款")
        categorize()
        self.assertNotIn(d.ubn, self.animal(care="spending"))

    def test_cache_key_per_combination(self):
        a, b, c, d = self.four()
        categorize()
        home.guide({"care": "mission,spending"})
        with self.assertNumQueries(9):  # 寫法不同、組合一樣 → 同一份快取，只剩算資料摘要那八支＋讀快取一支
            r = home.guide({"care": "spending,mission,spending"})
        self.assertEqual(r["picked"], ["spending", "mission"])
        self.assertEqual(r["cares"], [{"key": "spending", "label": "有經費去向資料"}, {"key": "mission", "label": "有理念介紹"}])

    def test_api(self):
        a, b, c, d = self.four()
        self.mission(d)
        categorize()
        r = APIClient().get("/api/home/guide", {"care": "mission"}).json()
        animal = next(f for f in r["fields"] if f["code"] == "animal")
        self.assertEqual(animal["orgs"][0]["ubn"], d.ubn)



class PoolTests(PickBase):
    """引導模式「再推薦三個」（LK-80）：同一套候選與順序往下翻三個，翻到底繞回第 1 輪。"""

    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()

    def seven(self):
        orgs = [self.org(f"1000000{i}", f"第{i}流浪動物協會", level=7 - i) for i in range(7)]
        for o in orgs:
            self.raised(o)
        categorize()
        return [o.ubn for o in orgs]

    def ubns(self, **params):
        return [o["ubn"] for o in home.pool({"pick": "animal", **params})["orgs"]]

    def test_rounds_follow_guide_order_and_wrap(self):
        u = self.seven()
        guide = next(f for f in home.guide()["fields"] if f["code"] == "animal")
        self.assertEqual(self.ubns(), [o["ubn"] for o in guide["orgs"]])  # 第 1 輪＝引導模式那三張
        self.assertEqual(self.ubns(round=1), u[3:6])
        self.assertEqual(self.ubns(round=2), u[6:7])
        r = home.pool({"pick": "animal", "round": "3"})
        self.assertEqual((r["round"], r["rounds"], r["total"], [o["ubn"] for o in r["orgs"]]), (0, 3, 7, u[:3]))

    def test_bad_round_and_pick(self):
        u = self.seven()
        for bad in ("-2", "abc", ""):
            self.assertEqual(self.ubns(round=bad), u[:3])
        self.assertIsNone(home.pool({"pick": "nope"}))
        self.assertIsNone(home.pool({"pick": "other"}))
        self.assertIsNone(home.pool({}))

    def test_care_changes_order(self):
        u = self.seven()
        last = Organization.objects.get(ubn=u[6])
        OrgMission.objects.create(organization=last, text="幫浪浪找家。", summary="幫浪浪找家",
                                  summary_method=OrgMission.Method.CLAUDE)
        self.assertEqual(self.ubns(care="mission")[0], u[6])
        self.assertEqual(self.ubns(care="mission", round=1), u[2:5])

    def test_penalty_excluded(self):
        u = self.seven()
        Penalty.objects.create(organization=Organization.objects.get(ubn=u[4]), decided_on=self.today - timedelta(days=30),
                               reason="侵占善款")
        self.assertEqual(self.ubns(round=1), [u[3], u[5], u[6]])
        self.assertEqual(home.pool({"pick": "animal"})["total"], 6)

    def test_api(self):
        u = self.seven()
        r = APIClient().get("/api/home/guide/pool", {"pick": "animal", "round": 1}).json()["pool"]
        self.assertEqual((r["code"], r["round"], r["rounds"], [o["ubn"] for o in r["orgs"]]), ("animal", 1, 3, u[3:6]))
        self.assertIsNone(APIClient().get("/api/home/guide/pool", {"pick": "x"}).json()["pool"])


class ListCardsTests(PickBase):
    """捐款指南文章裡指定名單的資料卡（LK-259）。"""

    def test_order_skip_unknown_and_major_penalty(self):
        a = self.org("10000001", "甲基金會", level=4)
        b = self.org("10000002", "乙協會", level=1)
        self.raised(a, 5000)
        self.live(b, "冬季送暖")
        Penalty.objects.create(organization=b, level=Penalty.Level.MAJOR, level_source=Penalty.LevelSource.ADMIN,
                               decided_on=self.today)
        r = home.list_cards({"ubn": "10000002, 99999999,10000001,10000002,abc", "field": "welfare"})
        self.assertEqual([o["ubn"] for o in r["orgs"]], ["10000002", "10000001"])  # 照順序、去重、查不到與格式錯的跳過
        self.assertEqual([o["major_penalty"] for o in r["orgs"]], [True, False])
        self.assertEqual(r["orgs"][0]["campaign"]["name"], "冬季送暖")
        self.assertEqual(r["orgs"][1]["raised_5y"], 5000)

    def test_limit_and_empty(self):
        ubns = ",".join(f"2{i:07d}" for i in range(home.LIST_CARDS_MAX + 5))
        self.assertEqual(len(home.parse_ubns(ubns)), home.LIST_CARDS_MAX)
        self.assertEqual(home.list_cards({})["orgs"], [])

    def test_api(self):
        self.org("10000001", "甲基金會")
        r = APIClient().get("/api/orgs-cards", {"ubn": "10000001", "field": "nope"}).json()
        self.assertEqual([o["ubn"] for o in r["orgs"]], ["10000001"])
        self.assertIn("penalty_sources", r)
