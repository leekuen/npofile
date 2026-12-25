from datetime import date

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from orgs import period, taxonomy
from orgs.categorize import categorize
from orgs.models import AnnualFundraising, Donation, Donor, OrgCategory, Organization, Penalty, Project


def codes(name, purposes="", projects=None):
    return set(taxonomy.classify(name, purposes, projects))


class RuleTests(SimpleTestCase):
    def test_official_purposes(self):
        result = taxonomy.classify("某某協會", "動物保護事業、教育事業、其他經主管機關認定之事業")
        self.assertEqual(result, {"animal": "official", "education": "official"})

    def test_two_level_and_targets(self):
        self.assertTrue({"culture", "culture.ethnic", "target.indigenous"} <= codes("南投縣泰雅族原住民文化發展協會"))
        self.assertTrue({"education", "target.indigenous"} <= codes("桃園市原住民社會教育發展協會"))
        self.assertTrue({"animal", "animal.stray"} <= codes("台南市苦心流浪動物協會"))
        self.assertTrue({"welfare", "welfare.longterm"} <= codes("屏東縣長期照顧關懷協會"))
        self.assertIn("other.religion", codes("樹林區樹德宮"))
        self.assertIn("other.sports", codes("彰化縣陳氏太極拳協會"))

    def test_sub_always_brings_parent(self):
        for name in ("宜蘭縣海洋保護協會", "台北市合唱團", "中華民國罕見疾病基金會"):
            got = codes(name)
            for c in got:
                if c in taxonomy.PARENT:
                    self.assertIn(taxonomy.PARENT[c], got, (name, c))

    def test_traps(self):
        self.assertNotIn("animal.shelter", codes("臺中市少年收容中心"))  # 收容不帶動物字樣 → 不是動物收容
        self.assertNotIn("welfare.emergency", codes("社團法人台灣動物救援協會"))  # 動物救援不是急難救助
        self.assertNotIn("other.sports", codes("高雄市地球公民協會"))  # 「地球」不是球類
        self.assertNotIn("rights.civic", codes("臺中市新田橋頭土地公民俗協會"))  # 土地公＋民俗，不是公民
        self.assertNotIn("rights.civic", codes("民主進步黨桃園縣八德市黨部"))
        self.assertNotIn("other.religion", codes("故宮之友協會"))
        self.assertNotIn("environment.ocean", codes("宜蘭縣潛水協會"))
        self.assertIn("other.trade", codes("瑋懋營造有限公司勞工退休準備金監督委員會"))

    def test_rotary_club_is_not_family_support(self):
        """LK-139：扶輪社名稱裡的「家扶輪」不是家扶；真正的家扶照舊算家庭支持。"""
        for name in ("社團法人新北市綠家扶輪社", "台北客家扶輪社", "嘉義市嘉義皇家扶輪社", "台北大航海家扶輪社"):
            self.assertNotIn("welfare.family", codes(name), name)
        self.assertIn("welfare.family", codes("高雄市蓮慈家扶協會"))
        self.assertIn("welfare.family", codes("連江縣育幼家扶協會"))
        self.assertIn("welfare.family", codes("財團法人台灣兒童暨家庭扶助基金會"))

    def test_research_only_academic(self):
        """LK-21：「研究」單獨出現不算學術研究；醫療、命理類的研究會不算教育。"""
        self.assertIn("education.research", codes("財團法人梅貽琦先生紀念學術基金會"))
        self.assertIn("education.research", codes("財團法人環境資源研究中心"))
        self.assertNotIn("education", codes("財團法人台灣癌症臨床研究發展基金會"))
        self.assertIn("health", codes("財團法人台灣癌症臨床研究發展基金會"))
        self.assertNotIn("education", codes("台灣紫微斗數哲理研究學會"))
        self.assertNotIn("education.research", codes("社團法人國際咖啡研究學會"))

    def test_bare_peili_is_not_employment(self):
        """LK-285：「培力」單獨出現不算就業與培力；跟就業有關的寫法照算。"""
        self.assertNotIn("welfare.employment", codes("財團法人環境權保障基金會", "教育事業、環境保護事業", ["113年度常年經費及環權培力"]))
        self.assertNotIn("welfare", codes("財團法人環境權保障基金會", "教育事業、環境保護事業", ["113年度常年經費及環權培力"]))
        for project in ("志工培力計畫", "115年度親愛音樂藝術培力計劃", "長期入校陪伴與教師專業培力計畫", "公民培力", "中華兩岸美學職能交流"):
            self.assertNotIn("welfare.employment", codes("某某協會", projects=[project]), project)
        for project in ("身障者就業培力計畫", "逆境青少年自立培力服務計畫", "庇護工場營運", "職業重建服務"):
            self.assertIn("welfare.employment", codes("某某協會", projects=[project]), project)

    def test_disadvantaged_groups_are_not_ethnic_culture(self):
        """LK-328：「弱勢族群」「障礙族群」講的是服務對象，不是族群文化；「弱勢族群」算社會福利。"""
        for project in ("弱勢族群關懷計畫", "無力殮葬、弱勢族群善款勸募"):
            got = codes("某某協會", projects=[project])
            self.assertIn("welfare", got, project)
            self.assertFalse({"culture", "culture.ethnic"} & got, project)
        for project in ("隱性障礙族群家長志工培訓計畫", "特殊族群口腔照護計畫"):
            self.assertNotIn("culture.ethnic", codes("某某協會", projects=[project]), project)
        for name in ("測試縣原住民族群發展協會", "測試族群平等協會", "測試客家協會"):
            self.assertIn("culture.ethnic", codes(name), name)

    def test_broad_care_words_are_not_longterm(self):
        """LK-336：「照顧服務」「安養」「養護」太廣，講的是別種照顧時不算長期照顧，改留在它真正的類別。"""
        for name, stays in (
            ("測試市私立測試兒童課後照顧服務中心", {"education.tutoring", "target.children"}),
            ("測試市兒童課後照顧暨幼兒延長照顧服務協會", {"education.tutoring", "target.children"}),  # 「延長照顧」不是長照
            ("測試市嬰幼兒照顧服務協會", {"welfare", "target.children"}),
            ("測試縣社區婦幼照顧服務協會", {"welfare"}),
            ("測試縣月子照顧服務員協會", {"welfare"}),
            ("測試市產後月嫂照顧服務員協會", {"welfare"}),
            ("測試產後護理之家", {"health"}),
            ("測試外籍移工生活照顧服務協會", {"welfare", "target.immigrants"}),
            ("測試縣社區學習照顧服務協會", {"welfare"}),
            ("測試第二專長照顧就業技能協會", {"welfare.employment"}),  # 「專長」＋「照顧」
            ("測試皮膚養護教育協會", {"education"}),
            ("測試平安養生環保協會", {"environment"}),  # 「平安」＋「養生」
        ):
            got = codes(name)
            self.assertNotIn("welfare.longterm", got, name)
            self.assertLessEqual(stays, got, name)
        self.assertEqual(codes("測試美髮養護協會"), set())
        for name in ("測試市私立測試兒童課後照顧服務中心", "測試產後護理之家", "測試皮膚養護教育協會", "測試平安養生環保協會"):
            self.assertNotIn("welfare", codes(name), name)
        self.assertNotIn("target.elderly", codes("測試平安養生環保協會"))
        for project in ("115年脆弱家庭兒童課後照顧服務", "115年籌募失依兒童、少年照顧服務經費", "115年癌友家庭照顧服務計畫", "115年弱勢家庭支持照顧服務計畫"):
            got = codes("某某協會", projects=[project])
            self.assertNotIn("welfare.longterm", got, project)

    def test_animal_care_is_not_longterm(self):
        """LK-336：動物的安養、長照是動物保護，不是長期照顧，也不是服務長者。"""
        for name in ("測試寵物安養協會", "測試關懷流浪動物長照協會", "測試吉娃娃長期照顧協會", "測試同伴動物居家養護協會"):
            got = codes(name)
            self.assertIn("animal", got, name)
            self.assertFalse({"welfare", "welfare.longterm", "target.elderly"} & got, name)
        for project in ("115年無主老狗救助暨長照計畫", "115年中途犬貓安養照護專案"):
            self.assertFalse({"welfare.longterm", "target.elderly"} & codes("某某協會", projects=[project]), project)
        # 活動名稱沒寫動物，但組織名稱看得出是動物團體
        self.assertFalse({"welfare.longterm", "target.elderly"} & codes("測試流浪貓協會", projects=["安養中心修繕計畫"]))
        self.assertNotIn("welfare.longterm", codes("測試關懷生命協會", projects=["日常養護救援活動"]))

    def test_real_longterm_care_stays(self):
        """LK-336：真的長照不能被誤刪；身心障礙者的照顧也算（使用者 2026-12-26 決定）。"""
        for name in (
            "測試市私立測試老人養護中心", "測試市私立測試老人養護所", "測試安養院", "測試市照顧服務員協會", "測試病患照顧服務協會",
            "測試護理之家", "測試市日間照顧協會", "測試縣私立測試居家長照機構", "測試老人長期照顧中心（養護型）",
            "測試老人長期照顧暨婦幼緊急安置協會", "測試平安安養中心", "測試市私立測試身心障礙養護院", "測試植物人養護協會",
            "測試市政府委託測試基金會經營管理測試身障社區長照機構（日間照顧）",
        ):
            self.assertLessEqual({"welfare", "welfare.longterm"}, codes(name), name)
        for project in ("115年早療暨長照服務營運費用", "115年心智障礙者照顧服務計畫", "115年孤貧長者照顧服務", "115年近貧居家照顧服務補助"):
            self.assertIn("welfare.longterm", codes("某某協會", projects=[project]), project)
        # 同一個組織，一個活動不算、另一個真的是長照
        self.assertIn("welfare.longterm", codes("某某協會", projects=["兒童課後照顧服務", "老人養護中心新建計畫"]))
        self.assertIn("target.elderly", codes("測試安養院"))

    def test_project_names_are_used(self):
        self.assertIn("target.children", codes("某某協會", projects=["115年偏鄉兒童課輔計畫"]))

    def test_org_kind_buckets_use_org_name_only(self):
        got = codes("財團法人台灣世界展望會", projects=["115年 兒童資助計畫暨社區發展", "115年 運動會"])
        self.assertFalse({c for c in got if c.startswith("other")})

    def test_unknown_name_gets_nothing(self):
        self.assertEqual(codes("中華民國擊劍協會") & {c for c in taxonomy.LABELS if not c.startswith("other")}, set())


class CategorizeTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn="12345678", name="南投縣泰雅族原住民文化發展協會", purposes="文化事業")

    def test_sources_and_rerun(self):
        categorize()
        rows = dict(OrgCategory.objects.values_list("code", "source"))
        self.assertEqual(rows["culture"], "official")
        self.assertEqual(rows["culture.ethnic"], "inferred")
        self.assertEqual(rows["target.indigenous"], "inferred")
        n = OrgCategory.objects.count()
        categorize()
        self.assertEqual(OrgCategory.objects.count(), n)

    def test_admin_choices_survive(self):
        categorize()
        OrgCategory.objects.filter(code="target.indigenous").update(excluded=True, source="admin")
        OrgCategory.objects.create(organization=self.org, code="target.children", source="admin")
        call_command("classify_orgs")
        self.assertTrue(OrgCategory.objects.get(code="target.indigenous").excluded)
        self.assertTrue(OrgCategory.objects.filter(code="target.children").exists())

    def test_stale_auto_rows_removed(self):
        categorize()
        self.org.name = "南投縣某某協會"
        self.org.purposes = ""
        self.org.save()
        categorize()
        self.assertFalse(OrgCategory.objects.exists())

    def test_old_projects_not_used(self):
        org = Organization.objects.create(ubn="22222222", name="某某協會")
        Project.objects.create(organization=org, name="舊的兒童計畫", start_date=date(2015, 1, 1))
        categorize(Organization.objects.filter(pk=org.pk))
        self.assertFalse(org.categories.exists())


class CategoryApiTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.a = Organization.objects.create(ubn="11111111", name="南投縣泰雅族原住民文化發展協會", city="南投縣")
        self.b = Organization.objects.create(ubn="22222222", name="桃園市原住民社會教育發展協會", city="桃園市")
        self.c = Organization.objects.create(ubn="33333333", name="台南市苦心流浪動物協會", city="臺南市")
        categorize()
        since = period.since_roc_year()
        AnnualFundraising.objects.create(organization=self.a, year=since, raised=1000, target=2000)
        AnnualFundraising.objects.create(organization=self.a, year=since - 1, raised=99999, target=1)  # 近 5 年外
        Penalty.objects.create(organization=self.a, decided_on=date.today(), content="近期")
        self.company = Donor.objects.create(name="範例股份有限公司", kind=Donor.Kind.COMPANY)
        p = Project.objects.create(organization=self.a, name="文化計畫", start_date=date(since + 1911, 3, 1))
        Donation.objects.create(organization=self.a, project=p, donor=self.company, donor_name=self.company.name, amount=500)
        p2 = Project.objects.create(organization=self.c, name="救援計畫", start_date=date(since + 1911, 3, 1))
        Donation.objects.create(organization=self.c, project=p2, donor=self.company, donor_name=self.company.name, amount=200)

    def test_filters_combine(self):
        get = lambda q: [o["ubn"] for o in self.api.get(f"/api/orgs?{q}").json()["results"]]  # noqa: E731
        self.assertEqual(get("sub=culture.ethnic&target=target.indigenous"), ["11111111"])
        self.assertEqual(get("field=education&target=target.indigenous"), ["22222222"])
        self.assertEqual(sorted(get("target=target.indigenous")), ["11111111", "22222222"])
        self.assertEqual(get("field=animal&city=臺南市"), ["33333333"])
        self.assertEqual(len(get("field=nope")), 3)  # 不認得的代號忽略

    def test_list_and_detail_tags(self):
        row = next(o for o in self.api.get("/api/orgs").json()["results"] if o["ubn"] == "11111111")
        self.assertEqual([t["label"] for t in row["tags"]][:2], ["族群文化", "原住民"])
        cats = self.api.get("/api/orgs/11111111").json()["categories"]
        self.assertEqual(cats["fields"][0]["code"], "culture")
        self.assertEqual(cats["fields"][0]["subs"][0]["code"], "culture.ethnic")
        self.assertEqual(cats["targets"][0]["label"], "原住民")

    def test_excluded_hidden_everywhere(self):
        OrgCategory.objects.filter(organization=self.c, code="animal").update(excluded=True, source="admin")
        OrgCategory.objects.filter(organization=self.c, code="animal.stray").update(excluded=True, source="admin")
        self.assertEqual(self.api.get("/api/orgs?field=animal").json()["count"], 0)
        self.assertEqual(self.api.get("/api/orgs/33333333").json()["categories"]["fields"], [])
        tree = self.api.get("/api/taxonomy").json()
        self.assertEqual(next(f for f in tree["fields"] if f["code"] == "animal")["count"], 0)

    def test_taxonomy_counts(self):
        tree = self.api.get("/api/taxonomy").json()
        culture = next(f for f in tree["fields"] if f["code"] == "culture")
        self.assertEqual(culture["count"], 1)
        self.assertEqual(next(s for s in culture["subs"] if s["code"] == "culture.ethnic")["count"], 1)
        self.assertEqual(next(t for t in tree["targets"] if t["code"] == "target.indigenous")["count"], 2)

    def test_category_overview(self):
        r = self.api.get("/api/categories/culture.ethnic").json()
        self.assertEqual((r["label"], r["parent"]["code"], r["org_count"]), ("族群文化", "culture", 1))
        self.assertEqual(r["raised_5y"], 1000)  # 近 5 年外那筆不算
        self.assertEqual(r["penalized_5y"], 1)
        self.assertEqual(r["top_raised"][0]["ubn"], "11111111")
        self.assertEqual(r["top_donors"][0]["total"], 500)
        self.assertEqual(r["penalties"][0]["org_ubn"], "11111111")
        self.assertEqual(self.api.get("/api/categories/nope").status_code, 404)
        self.assertEqual(self.api.get("/api/categories/target.indigenous").json()["org_count"], 2)

    def test_donor_field_breakdown(self):
        r = self.api.get(f"/api/donors/{self.company.pk}").json()
        rows = {f["code"]: f["total"] for f in r["fields_breakdown"]}
        self.assertEqual(rows, {"culture": 500, "animal": 200})

    def test_admin_adds_sub_with_parent(self):
        get_user_model().objects.create_superuser("admin", "admin@example.com", "pw-123456789")
        client = self.client
        client.login(username="admin", password="pw-123456789")
        org = self.b
        existing = list(org.categories.order_by("code"))
        data = {
            "ubn": org.ubn, "name": org.name, "status": "active", "org_type": "", "representative": "",
            "registered_address": "", "contact_address": "", "phone": "", "website": "", "city": org.city,
            "purposes": "", "source_links": "[]", "locked_fields": "[]",
            "categories-TOTAL_FORMS": str(len(existing) + 1), "categories-INITIAL_FORMS": str(len(existing)),
        }
        for i, c in enumerate(existing):
            data.update({f"categories-{i}-id": str(c.pk), f"categories-{i}-organization": str(org.pk),
                         f"categories-{i}-code": c.code})
        data.update({f"categories-{len(existing)}-code": "environment.forest",
                     f"categories-{len(existing)}-organization": str(org.pk)})
        for prefix in ("aliases", "annual_records", "financials", "documents", "donations", "projects", "penalties", "donor_list_urls"):
            data.update({f"{prefix}-TOTAL_FORMS": "0", f"{prefix}-INITIAL_FORMS": "0"})
        r = client.post(f"/admin/orgs/organization/{org.pk}/change/", data)
        self.assertEqual(r.status_code, 302, r.content[:3000])
        rows = dict(org.categories.values_list("code", "source"))
        self.assertEqual(rows["environment.forest"], "admin")
        self.assertEqual(rows["environment"], "admin")
        call_command("classify_orgs")
        self.assertIn("environment.forest", set(org.categories.values_list("code", flat=True)))
