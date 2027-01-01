"""付費的企業捐款名單（LK-354）：一個領域一份、只含企業與法人、不列個人捐款人。名稱都是虛構的。"""

import csv
import io

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase
from npofile_crawler.corporate_gifts import INS_SOURCE_NAME, MOPS_SOURCE_NAME

from orgs import donor_rules, funder_export
from orgs.models import Donation, Donor, OrgCategory, Project

from .test_peer_funders import PeerFunderTests, roc_now


class SellableNameTests(SimpleTestCase):
    def test_company_and_legal_person(self):
        for name in ("大方股份有限公司", "財團法人好心基金會", "社團法人測試協會", "財團法人測試社會福利基金會", "測試商業銀行", "測試人壽", "測試證券"):
            self.assertTrue(donor_rules.is_sellable_name(name), name)

    def test_excluded(self):
        for name in (
            "陳測試律師事務所", "王測試診所", "大明商行", "測試工作室", "測試企業社", "某某扶輪社", "測試宮",
            "王大明", "測試公司王大明", "",
            "測試公司泰山區福利會愛心社", "測試股份有限公司職工福利委員會", "測試公司員工愛心會", "測試銀行工會",
        ):
            self.assertFalse(donor_rules.is_sellable_name(name), name)

    def test_person_written_next_to_company(self):
        """清冊把人名跟公司寫在同一格的，整筆不收（名字都是假的）。"""
        for name in (
            "測試有限公司王大明李小華陳小美", "王大明李小華陳小美測試工程有限公司", "王大明李小華陳小美林大同有限公司",
            "測試股份有限公司、王測試美", "王測試、測試股份有限公司", "王測試美(測試有限公司)", "測試有限公司(王小美)", "測試有限公司(小美)",
            "測試公司王", "測試股份有限公司小美", "王大明Amy Wang 測試有限公司", "Amy Wang-測試有限公司", "財團法人測試學校Amy Wang",
            "王大明歐吉公司", "測試有限公司王大明測試講堂測試國中",
        ):
            self.assertFalse(donor_rules.is_sellable_name(name), name)

    def test_unit_or_number_after_company_is_kept(self):
        for name in (
            "測試銀行信義分行", "測試股份有限公司台北廠", "測試股份有限公司和春分公司", "測試(股)公司", "金測試實業(股)公司", "測試（股）公司",
            "測試有限公司 12345678", "測試有限公司(統編:12345678)", "測試商業銀行受託公益信託測試慈善基金專戶",
            "財團法人測試醫院", "社團法人測試協會-測試據點", "測試股份 有限公司", "香港商測試(香港)有限公司台灣分公司",
        ):
            self.assertTrue(donor_rules.is_sellable_name(name), name)


class FunderExportTests(PeerFunderTests):
    """沿用同類資助者的情境資料，把同議題的組織改成名稱看得出在服務兒童。"""

    def setUp(self):
        super().setUp()
        for i, o in enumerate([self.me, *self.peers]):
            o.name = f"測試兒童協會{i}"
            o.save(update_fields=["name"])
            OrgCategory.objects.create(organization=o, code="target.children", source=OrgCategory.Source.INFERRED)
        cache.clear()

    def names(self, key="children"):
        return [f["name"] for f in funder_export.funders_for(key)]

    def parse(self):
        rows = funder_export.rows_for("children")
        return list(csv.reader(io.StringIO(funder_export.to_csv(rows).decode("utf-8-sig"))))

    def test_only_companies_and_legal_persons(self):
        table = self.parse()
        self.assertEqual(tuple(table[0]), funder_export.HEADERS)
        names = [r[0] for r in table[1:]]
        for name in ("大方股份有限公司", "財團法人好心基金會", "台灣電力股份有限公司", "只捐本會有限公司"):
            self.assertIn(name, names)
        for name in ("某某扶輪社", "王大明", "不想出現股份有限公司", "社會及家庭署", "職業安全衛生署"):
            self.assertNotIn(name, names)

    def test_columns(self):
        Donor.objects.filter(pk=self.big.pk).update(ubn="01234567", representative="王測試")
        big = self.parse()[1]  # 捐過 4 個組織，排第一
        self.assertEqual(big[:2], ["大方股份有限公司", '="01234567"'])  # 前導零不掉
        self.assertEqual(big[3:6], ["4", "是", "500"])  # 100、300、500、700、9999
        self.assertTrue(big[6].endswith(f"/donors/{self.big.pk}"))
        self.assertNotIn("王測試", ",".join(big))
        fdn = next(r for r in self.parse()[1:] if r[0] == "財團法人好心基金會")
        self.assertEqual(fdn[3:5], ["2", "否"])

    def from_source(self, source, donor, org, amount, url="https://example.org/x"):
        d = self.give(donor, org, amount, year=roc_now())
        Donation.objects.filter(pk=d.pk).update(source_name=source, source_url=url)

    def test_copyrighted_sources_are_left_out(self):
        """公開資訊觀測站、保險業公開資訊觀測站的紀錄不進付費名單，其他企業的數字也不含它們。"""
        only = self.donor("只在觀測站股份有限公司", Donor.Kind.COMPANY)
        ins = self.donor("測試人壽保險股份有限公司", Donor.Kind.COMPANY)
        told = self.donor("自己提供股份有限公司", Donor.Kind.COMPANY)
        self.from_source(MOPS_SOURCE_NAME, only, self.peers[0], 1000)
        self.from_source(INS_SOURCE_NAME, ins, self.peers[0], 1000)
        self.from_source("當事方提供", told, self.peers[0], 1000, "https://mops.twse.com.tw/mops/#/web/t05st02")
        self.from_source(MOPS_SOURCE_NAME, self.big, self.peers[4], 900000)
        rows = {r[0]: r for r in self.parse()[1:]}
        for d in (only, ins, told):
            self.assertNotIn(d.name, rows)
        self.assertEqual(rows["大方股份有限公司"][3:6], ["4", "是", "500"])

    def test_what_counts_as_the_field(self):
        """登記用途、只有 1 個活動名稱沾到的不算；組織名稱、2 個活動名稱、管理員指定的才算。"""
        def org_with_donor(name, donor, source, projects=()):
            o = self.org(name)
            OrgCategory.objects.create(organization=o, code="environment", source=source)
            for p in projects:
                Project.objects.create(organization=o, name=p, channel="permit", period_year=roc_now())
            self.give(self.donor(donor, Donor.Kind.COMPANY), o, 100, year=roc_now())

        src = OrgCategory.Source
        org_with_donor("測試慈善會", "只登記用途有限公司", src.OFFICIAL)
        org_with_donor("測試一會", "一個活動有限公司", src.INFERRED, ["守護環境計畫", "冬令送暖"])
        org_with_donor("測試二會", "兩個活動有限公司", src.OFFICIAL, ["守護環境計畫", "環境清潔日"])
        org_with_donor("測試環境協會", "名稱有寫有限公司", src.OFFICIAL)
        org_with_donor("測試三會", "管理員指定有限公司", src.ADMIN)
        self.assertEqual(set(self.names("environment")), {"兩個活動有限公司", "名稱有寫有限公司", "管理員指定有限公司"})

    def test_overview_api(self):
        got = self.client.get("/api/funder-list").json()
        self.assertEqual([x["key"] for x in got["lists"]], [x.key for x in funder_export.LISTS])
        funders = funder_export.funders_for("children")
        self.assertEqual(got["lists"][0], {
            "key": "children", "label": "兒童少年", "total": len(funders), "recent": sum(f["recent"] for f in funders),
        })
        self.assertEqual(got["lists"][-1]["total"], 0)
        self.assertEqual(got["sample"], {"label": "兒童少年", "funders": funders[:3]})

    def test_formula_cells_are_quoted(self):
        text = funder_export.to_csv([["=1+1公司", "", "企業", 1, "是", "", "x"]]).decode("utf-8-sig")
        self.assertIn("'=1+1公司", text)

    def test_admin_download(self):
        self.client.force_login(get_user_model().objects.create_superuser("boss", "b@x.org", "pw"))
        self.assertContains(self.client.get("/admin/orgs/organization/"), "/admin/orgs/organization/funder-lists/")
        page = self.client.get("/admin/orgs/organization/funder-lists/")
        self.assertContains(page, "/admin/orgs/organization/funder-lists/children.csv")
        self.assertNotContains(page, "funder-lists/environment.csv")  # 沒有資料的不給下載
        res = self.client.get("/admin/orgs/organization/funder-lists/children.csv")
        self.assertEqual(res["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("funders-children-", res["Content-Disposition"])
        self.assertIn("大方股份有限公司", res.content.decode("utf-8-sig"))
        self.assertEqual(self.client.get("/admin/orgs/organization/funder-lists/nope.csv").status_code, 404)

    def test_unlock_fields_action_still_works(self):
        boss = get_user_model().objects.create_superuser("boss2", "b2@x.org", "pw")
        self.me.locked_fields = ["phone"]
        self.me.save(update_fields=["locked_fields"])
        self.client.force_login(boss)
        self.client.post("/admin/orgs/organization/", {"action": "unlock_fields", "_selected_action": [self.me.pk]})
        self.me.refresh_from_db()
        self.assertEqual(self.me.locked_fields, [])

    def test_admin_download_needs_change_permission(self):
        viewer = get_user_model().objects.create_user("viewer", "v@x.org", "pw", is_staff=True)
        viewer.user_permissions.add(*viewer.user_permissions.model.objects.filter(codename="view_organization"))
        self.client.force_login(viewer)
        for url in ("funder-lists/", "funder-lists/children.csv"):
            self.assertEqual(self.client.get(f"/admin/orgs/organization/{url}").status_code, 403)
        self.assertNotContains(self.client.get("/admin/orgs/organization/"), "funder-lists/")


# 只借 PeerFunderTests 的資料，不重跑它自己的測試
del PeerFunderTests
for _name in [n for n in dir(FunderExportTests.__base__) if n.startswith("test_")]:
    if _name not in FunderExportTests.__dict__:
        setattr(FunderExportTests, _name, None)
