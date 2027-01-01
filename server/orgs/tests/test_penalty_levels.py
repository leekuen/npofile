"""受裁罰紀錄分級（LK-57）：規則、管理員指定、站上各處的筆數口徑。"""

from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from orgs import home, penalty_levels, scoring
from orgs.models import Organization, Penalty

LATE_FEE = "加徵滯納金：勞工退休金條例第19條第1項；雇主未按時繳納勞工退休金致加徵滯納金。"
OVERTIME = "勞基法第32條第2項、勞基法第36條第1項；延長工作時間超過法令規定；每7日中未排定有2日休息作為例假及休息日"
WORK_RULES = "勞動基準法第70條；未依規定訂立工作規則報主管機關核備"
INSURANCE = "勞工職業災害保險及保護法第17條；投保薪資金額以多報少或以少報多。"
ENROLL = "勞工職業災害保險及保護法第12條；未為所屬勞工辦理投保、退保手續。"
OLD_PENSION = "勞工退休金條例第13條第1項；未依規定提撥勞工退休準備金。"  # 非員工權益法條、也非手續類：照金額
REVOKED = "本部依法廢止衛部救字第1131363485號及衛部救字第1131364406號勸募許可函，受處分人應於處分書發文日起停止勸募。"
CRIMINAL = "受處分人之代表人涉嫌將大量善款轉入私人帳戶，犯詐欺取財、公益侵占及洗錢等罪嫌重大，經法院裁定羈押禁見在案。"
LATE_FILING = "本部函予以警告…仍未就「勸募團體應於勸募活動期滿之翌日起三十日內…公開徵信，並報主管機關備查」予以回應並改善"
KEEP_RAISING = "本部以函予以制止，要求全面收回募款箱，惟受處分人仍於店家擺放募款箱持續募款"


class RuleTests(SimpleTestCase):
    def level(self, category, content="", reason="", fine="", law=""):
        return penalty_levels.classify(category, content, reason, fine, law)

    def test_labor(self):
        self.assertEqual(self.level("labor", LATE_FEE, fine="加徵滯納金新臺幣 14,352 元")[0], "minor")  # 滯納金不看金額
        self.assertEqual(self.level("labor", OVERTIME, fine="罰鍰新臺幣 20,000 元")[0], "general")
        self.assertEqual(self.level("labor", OVERTIME, fine="罰鍰新臺幣 5,000 元")[0], "general")  # 員工權益不看金額
        self.assertEqual(self.level("labor", WORK_RULES, fine="罰鍰新臺幣 5,000 元")[0], "minor")
        self.assertEqual(self.level("labor", OLD_PENSION, fine="罰鍰新臺幣 19,999 元")[0], "minor")
        self.assertEqual(self.level("labor", OLD_PENSION, fine="罰鍰新臺幣 20,000 元")[0], "general")  # 2 萬元以上
        self.assertEqual(self.level("labor", OLD_PENSION, fine="")[0], "general")  # 金額看不出來：預設一般
        self.assertEqual(self.level("labor", "性別平等工作法第13條第2項；未採取立即有效之糾正及補救措施",
                                    fine="罰鍰新臺幣 10,000 元")[0], "general")

    def test_labor_procedural_is_minor(self):
        """LK-132：只有職保第 12／17 條（加保退保、投保薪資申報）→ 輕微，不看金額；和員工權益一起被罰 → 一般。"""
        twenty = "罰鍰新臺幣 20,000 元"
        self.assertEqual(self.level("labor", ENROLL, fine=twenty)[0], "minor")
        self.assertEqual(self.level("labor", INSURANCE, fine=twenty)[0], "minor")
        self.assertEqual(self.level("labor", INSURANCE, fine="")[0], "minor")
        self.assertEqual(self.level("labor", "勞工職業災害保險及保護法第12條、勞工職業災害保險及保護法第17條；未為所屬勞工辦理投保、退保手續；投保薪資金額以多報少",
                                    fine="罰鍰新臺幣 40,000 元")[0], "minor")
        self.assertEqual(self.level("labor", "勞工職業災害保險及保護法第12條、勞動基準法第24條；未為所屬勞工辦理投保、退保手續；延長工作時間未依規定加給工資",
                                    fine="罰鍰新臺幣 40,000 元")[0], "general")
        # 同一部法的其他條文不算手續類：第 15 條（規避、拒絕查對名冊）照金額
        self.assertEqual(self.level("labor", "勞工職業災害保險及保護法第15條第4項；規避、妨礙或拒絕保險人查對勞工名冊",
                                    fine="罰鍰新臺幣 50,000 元")[0], "general")

    def test_environment(self):
        self.assertEqual(self.level("environment", fine="罰鍰新臺幣 99,999 元")[0], "minor")
        self.assertEqual(self.level("environment", fine="罰鍰新臺幣 100,000 元")[0], "general")
        self.assertEqual(self.level("environment", fine="")[0], "general")

    def test_fundraising(self):
        self.assertEqual(self.level("fundraising", "處新臺幣2萬元罰鍰", LATE_FILING), ("general", ""))
        self.assertEqual(self.level("fundraising", REVOKED, CRIMINAL), ("major", "涉及刑事案件、勸募許可被廢止"))
        self.assertEqual(self.level("fundraising", "處新臺幣4萬元罰鍰", KEEP_RAISING), ("major", "被制止後仍持續募款"))
        self.assertEqual(self.level("fundraising", "處新臺幣2萬元罰鍰", "受處分人未函復勸募所得財物返還情形"),
                         ("major", "許可被廢止後沒有回報善款返還"))
        # 理由提到「之前被廢止」，這一筆本身是續募被罰：不寫「許可被廢止」
        self.assertEqual(self.level("fundraising", "處新臺幣4萬元罰鍰", "本部已廢止勸募許可…仍於網路上持續募款，業經函制止在案")[1],
                         "被制止後仍持續募款")

    def test_procurement(self):
        content = "停權 3年（113/06/06～116/06/05）：政府採購法第 101 條第 1 項第 4 款 以虛偽不實之文件投標"
        self.assertEqual(self.level("procurement", content), ("major", "政府採購停權 3 年（至 2027-06-05）"))
        self.assertEqual(self.level("procurement", "停權"), ("major", "政府採購停權"))

    def test_subsidy_stop(self):
        """LK-67：停止補助一律重大，說明寫事由與停補到哪天。"""
        content = "停止補助：薪資未全額給付；停止補助期間 115/01/01～116/12/31"
        self.assertEqual(self.level("subsidy_stop", content), ("major", "薪資未全額給付，被停止政府補助（至 2027-12-31）"))
        self.assertEqual(self.level("subsidy_stop", "停止補助：薪資回捐"), ("major", "薪資回捐，被停止政府補助"))
        self.assertEqual(self.level("subsidy_stop", ""), ("major", "被停止政府補助"))

    def test_long_term_care(self):
        """LK-350：只看條號；事由照抄的條文（含「身心虐待」）不寫進說明。"""
        text = "長照人員違反第44條規定(遺棄、身心虐待、歧視、傷害)"
        level, note = self.level("long_term_care", text, law="長期照顧服務法第44條")
        self.assertEqual((level, note), ("major", "沒有妥善照顧或保護服務對象（長期照顧服務法第 44 條）"))
        self.assertEqual(self.level("long_term_care", "未經許可遷移", law="長期照顧服務法第23條"), ("general", ""))
        self.assertEqual(self.level("long_term_care", text, law="長期照顧服務法第23條"), ("general", ""))

    def test_preschool(self):
        """LK-349：不當對待幼兒 → 重大；收費、師生比、停止招生 → 一般。"""
        self.assertEqual(self.level("preschool", "教保服務機構有教保服務人員對幼兒不當對待行為。"), ("major", "園所人員不當對待幼兒"))
        for text in ("幼兒園收費超過備查數額及項目。", "停止招生：2022/11/10～2023/01/31。教保服務機構違反衛生保健強制規定。"):
            self.assertEqual(self.level("preschool", text), ("general", ""))

    def test_child_welfare(self):
        """LK-172：第 107 條、第 108 條第 2 項、處分寫到停辦 → 重大；評鑑丙丁等未改善（法定說明含「停辦」字樣）、未立案 → 一般。"""
        law = "兒童及少年福利與權益保障法第{}（違反{}）"
        abuse = law.format("107條第1項", "第83條第1款：虐待或妨害兒少身心健康")
        self.assertEqual(self.level("child_welfare", "托育人員不當對待", law=abuse),
                         ("major", "虐待或妨害兒少身心健康（兒少權益法第 107 條）"))
        revoke = law.format("108條第2項", "第83條第5款：違反法令或捐助章程")
        self.assertEqual(self.level("child_welfare", "經處罰仍不改善", law=revoke), ("major", "兒少福利機構被廢止設立許可"))
        evaluation = law.format("108條第1項", "第84條第3項：經評鑑丙等或丁等，拒不遵從停辦或停辦屆滿未改")
        self.assertEqual(self.level("child_welfare", "機構評鑑複評未通過且未能聘足專業人力", law=evaluation), ("general", ""))
        # 摘要是「無」時 content 用法定說明，說明裡的「停辦」也不算
        self.assertEqual(self.level("child_welfare", "經評鑑丙等或丁等，拒不遵從停辦或停辦屆滿未改", law=evaluation),
                         ("general", ""))
        self.assertEqual(self.level("child_welfare", "命其停辦一年", law=evaluation), ("major", "兒少福利機構被命令停辦"))
        unregistered = law.format("105條第1項", "第82條第1項前段：未立案辦理兒少福利機構")
        self.assertEqual(self.level("child_welfare", "未經設立許可收托", law=unregistered), ("general", ""))
        self.assertEqual(self.level("child_welfare", "受傷", law="兒童及少年福利與權益保障法第97條"), ("general", ""))

    def test_unknown_category_is_general(self):
        self.assertEqual(self.level("newsource", "什麼都有"), ("general", ""))

    def test_amount(self):
        self.assertEqual(penalty_levels.amount("罰鍰新臺幣 20,000 元"), 20000)
        self.assertEqual(penalty_levels.amount("罰鍰：8萬元（該協會及其代表人各4萬元）"), 80000)
        self.assertIsNone(penalty_levels.amount("無罰鍰金額"))

    def test_labor_law(self):
        self.assertEqual(penalty_levels.labor_law(LATE_FEE), "勞工退休金條例第19條第1項")
        self.assertEqual(penalty_levels.labor_law("沒有分號"), "")


class Base(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.org = Organization.objects.create(ubn="10000001", name="甲協會", disclosure_level=2)

    def pen(self, days_ago=10, org=None, **kw):
        kw.setdefault("content", "處新臺幣2萬元罰鍰")
        decided = None if days_ago is None else self.today - timedelta(days=days_ago)
        return Penalty.objects.create(organization=org or self.org, decided_on=decided, **kw)

    def labor_fee(self, **kw):
        return self.pen(category=Penalty.Category.LABOR, content=LATE_FEE, fine_text="加徵滯納金新臺幣 913 元", **kw)


class SaveAndReclassifyTests(Base):
    def test_save_classifies_and_backfills_law(self):
        p = self.labor_fee()
        self.assertEqual((p.level, p.law), ("minor", "勞工退休金條例第19條第1項"))
        major = self.pen(content=REVOKED, reason=CRIMINAL)
        self.assertEqual((major.level, major.level_note), ("major", "涉及刑事案件、勸募許可被廢止"))

    def test_admin_level_survives_reclassify(self):
        p = self.labor_fee()
        Penalty.objects.filter(pk=p.pk).update(level="major", level_source="admin")
        other = self.labor_fee()
        Penalty.objects.filter(pk=other.pk).update(level="general", law="")  # 規則改了、還沒重算的樣子
        out = StringIO()
        call_command("reclassify_penalties", stdout=out)
        self.assertIn("改了 1 筆", out.getvalue())
        p.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((p.level, p.level_source), ("major", "admin"))
        self.assertEqual((other.level, other.law), ("minor", "勞工退休金條例第19條第1項"))

    def test_admin_level_kept_on_save(self):
        p = self.labor_fee()
        p.level, p.level_source = "general", "admin"
        p.save()
        p.refresh_from_db()
        self.assertEqual(p.level, "general")
        p.level_source = "rule"  # 改回規則：存檔就重算
        p.save()
        p.refresh_from_db()
        self.assertEqual(p.level, "minor")


class AdminTests(Base):
    def test_editing_level_marks_admin(self):
        p = self.labor_fee()
        user = get_user_model().objects.create_superuser("admin", "a@example.com", "pw")
        c = self.client
        c.force_login(user)
        url = f"/admin/orgs/penalty/{p.pk}/change/"
        form = c.get(url).context["adminform"].form
        data = {k: ("" if v is None else v) for k, v in form.initial.items()}
        data.update(organization=self.org.pk, decided_on=p.decided_on.isoformat(), level="general")
        r = c.post(url, data)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["adminform"].form.errors)
        p.refresh_from_db()
        self.assertEqual((p.level, p.level_source), ("general", "admin"))
        self.assertEqual(c.get("/admin/orgs/penalty/?level__exact=general").status_code, 200)


class ShownTests(Base):
    """直接顯示＝任何時期的重大＋近 5 年的一般；輕微與更早（或沒日期）的一般不算進任何數字。"""

    def setUp(self):
        super().setUp()
        self.old_major = self.pen(days_ago=365 * 8, content=REVOKED)
        self.recent_general = self.pen(days_ago=30)
        self.old_general = self.pen(days_ago=365 * 6)
        self.undated_general = self.pen(days_ago=None)
        self.minor = self.labor_fee(days_ago=5)

    def test_detail(self):
        r = APIClient().get(f"/api/orgs/{self.org.ubn}").json()
        self.assertEqual((r["penalty_count_5y"], r["penalty_major_count"]), (2, 1))
        shown = {p["id"]: p["shown"] for p in r["penalties"]}
        self.assertEqual(shown, {
            self.old_major.id: True, self.recent_general.id: True,
            self.old_general.id: False, self.undated_general.id: False, self.minor.id: False,
        })
        self.assertEqual(len(r["penalties"]), 5)  # 不刪、不藏，只改呈現
        major = next(p for p in r["penalties"] if p["level"] == "major")
        self.assertEqual(major["level_note"], "勸募許可被廢止")

    def test_list_only_minor_has_no_badge(self):
        only_minor = Organization.objects.create(ubn="10000002", name="乙協會", disclosure_level=2)
        self.labor_fee(org=only_minor)
        rows = {o["ubn"]: o for o in APIClient().get("/api/orgs", {"q": "協會"}).json()["results"]}
        self.assertEqual((rows["10000002"]["penalty_count_5y"], rows["10000002"]["penalty_major_count"]), (0, 0))
        self.assertEqual((rows["10000001"]["penalty_count_5y"], rows["10000001"]["penalty_major_count"]), (2, 1))

    def test_latest_penalties_skip_minor(self):
        rows = home.latest_penalties()
        self.assertEqual([r["level"] for r in rows], ["general", "major"])
        self.assertEqual(rows[1]["kind"], "勸募許可被廢止")

    def test_stats_count_only_shown(self):
        only_minor = Organization.objects.create(ubn="10000002", name="乙協會", disclosure_level=2)
        self.labor_fee(org=only_minor)
        self.assertEqual(APIClient().get("/api/stats").json()["penalized_5y"], 1)

    def test_disclosure_level_untouched(self):
        """W7：裁罰不影響揭露層級，分級後也一樣"""
        scoring.recompute(Organization.objects.filter(pk=self.org.pk))
        with_penalties = Organization.objects.get(pk=self.org.pk).disclosure_level
        Penalty.objects.all().delete()
        scoring.recompute(Organization.objects.filter(pk=self.org.pk))
        self.assertEqual(with_penalties, Organization.objects.get(pk=self.org.pk).disclosure_level)


class FiveYearBoundaryTests(Base):
    def test_boundary_uses_same_start_as_site(self):
        start = scoring.five_years_ago()
        on_edge = Penalty.objects.create(organization=self.org, decided_on=start, content="處新臺幣2萬元罰鍰")
        before = Penalty.objects.create(organization=self.org, decided_on=start - timedelta(days=1), content="處新臺幣2萬元罰鍰")
        ids = set(Penalty.objects.filter(scoring.penalty_shown_q()).values_list("id", flat=True))
        self.assertIn(on_edge.id, ids)
        self.assertNotIn(before.id, ids)


class GuideCacheTests(Base):
    def test_admin_level_change_refreshes_picks_cache_key(self):
        """推薦結果快取的 key：管理員改等級不動筆數與 id，key 也要變（不然推薦最多 6 小時後才更新）"""
        p = self.labor_fee()
        before = home._data_stamp()
        Penalty.objects.filter(pk=p.pk).update(level="major", level_source="admin")
        self.assertNotEqual(before, home._data_stamp())
