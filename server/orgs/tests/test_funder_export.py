"""付費版企業捐款名單匯出（LK-354）：只含企業與法人、不列個人捐款人；同類口徑照 peer_funders。名稱都是虛構的。"""

import csv
import io

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase
from npofile_crawler.corporate_gifts import INS_SOURCE_NAME, MOPS_SOURCE_NAME

from orgs import donor_rules, funder_export
from orgs.models import Donation, Donor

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


class FunderExportTests(PeerFunderTests):
    """沿用同類資助者的情境資料。"""

    def parse(self):
        _label, rows = funder_export.rows_for(self.me)
        return list(csv.reader(io.StringIO(funder_export.to_csv(rows).decode("utf-8-sig"))))

    def test_only_companies_and_legal_persons(self):
        table = self.parse()
        self.assertEqual(tuple(table[0]), funder_export.HEADERS)
        names = [r[0] for r in table[1:]]
        self.assertIn("大方股份有限公司", names)
        self.assertIn("財團法人好心基金會", names)
        self.assertIn("台灣電力股份有限公司", names)
        for name in ("某某扶輪社", "王大明", "不想出現股份有限公司", "社會及家庭署", "職業安全衛生署"):
            self.assertNotIn(name, names)

    def test_columns(self):
        Donor.objects.filter(pk=self.big.pk).update(ubn="01234567", representative="王測試")
        big = next(r for r in self.parse()[1:] if r[0] == "大方股份有限公司")
        self.assertEqual(big[1], '="01234567"')  # 前導零不掉
        self.assertEqual(big[3:7], ["3", "是", "400", "是"])
        self.assertTrue(big[7].endswith(f"/donors/{self.big.pk}"))
        self.assertNotIn("王測試", ",".join(big))

    def from_source(self, source, donor, org, amount, url="https://example.org/x"):
        d = self.give(donor, org, amount, year=roc_now())
        Donation.objects.filter(pk=d.pk).update(source_name=source, source_url=url)

    def test_copyrighted_sources_are_left_out(self):
        """公開資訊觀測站、保險業公開資訊觀測站的紀錄不進付費名單，其他企業的數字也不含它們；網站上的免費名單不變。"""
        only = self.donor("只在觀測站股份有限公司", Donor.Kind.COMPANY)
        ins = self.donor("測試人壽保險股份有限公司", Donor.Kind.COMPANY)
        told = self.donor("自己提供股份有限公司", Donor.Kind.COMPANY)
        self.from_source(MOPS_SOURCE_NAME, only, self.peers[0], 1000)
        self.from_source(INS_SOURCE_NAME, ins, self.peers[0], 1000)
        self.from_source("當事方提供", told, self.peers[0], 1000, "https://mops.twse.com.tw/mops/#/web/t05st02")
        self.from_source(MOPS_SOURCE_NAME, self.big, self.peers[4], 900000)  # 大方本來 3 家、中位數 400
        self.from_source(INS_SOURCE_NAME, self.fdn, self.me, 5)  # 好心基金會只在觀測站上捐過本會
        cache.clear()
        rows = {r[0]: r for r in self.parse()[1:]}
        for d in (only, ins, told):
            self.assertNotIn(d.name, rows)
        self.assertEqual(rows["大方股份有限公司"][3:7], ["3", "是", "400", "是"])
        self.assertEqual(rows["財團法人好心基金會"][6], "")
        free = {f["name"]: f for f in self.groups()["private"]}
        self.assertIn(only.name, free)
        self.assertEqual(free["大方股份有限公司"]["org_count"], 4)

    def test_sample_api(self):
        self.assertEqual(self.client.get("/api/funder-list/sample").json(), {"sample": None})
        type(self.me).objects.filter(pk=self.me.pk).update(ubn=funder_export.SAMPLE_UBN)
        self.me.refresh_from_db()
        got = self.client.get("/api/funder-list/sample").json()["sample"]
        _label, rows = funder_export.rows_for(self.me)
        self.assertEqual([f["name"] for f in got["funders"]], [r[0] for r in rows[:3]])
        self.assertEqual(set(got["funders"][0]), {"donor_id", "name", "type_label", "org_count", "recent", "median_amount"})

    def test_formula_cells_are_quoted(self):
        text = funder_export.to_csv([["=1+1公司", "", "企業", 1, "是", "", "", "x"]]).decode("utf-8-sig")
        self.assertIn("'=1+1公司", text)

    def test_no_peers(self):
        self.assertIsNone(funder_export.rows_for(self.org("沒分類的會")))

    def admin_export(self, user, orgs):
        self.client.force_login(user)
        return self.client.post(
            "/admin/orgs/organization/", {"action": "export_funders", "_selected_action": [o.pk for o in orgs]},
            follow=True,
        )

    def test_admin_action(self):
        boss = get_user_model().objects.create_superuser("boss", "b@x.org", "pw")
        res = self.admin_export(boss, [self.me])
        self.assertEqual(res["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn(f"funders-{self.me.ubn}-", res["Content-Disposition"])
        self.assertContains(self.admin_export(boss, [self.me, self.peers[0]]), "一次只能匯出一個組織")
        self.assertContains(self.admin_export(boss, [self.org("沒分類的會")]), "無法產出名單")

    def test_unlock_fields_action_still_works(self):
        boss = get_user_model().objects.create_superuser("boss", "b@x.org", "pw")
        self.me.locked_fields = ["phone"]
        self.me.save(update_fields=["locked_fields"])
        self.client.force_login(boss)
        self.client.post("/admin/orgs/organization/", {"action": "unlock_fields", "_selected_action": [self.me.pk]})
        self.me.refresh_from_db()
        self.assertEqual(self.me.locked_fields, [])

    def test_admin_action_needs_change_permission(self):
        viewer = get_user_model().objects.create_user("viewer", "v@x.org", "pw", is_staff=True)
        viewer.user_permissions.add(*viewer.user_permissions.model.objects.filter(codename="view_organization"))
        res = self.admin_export(viewer, [self.me])
        self.assertNotIn("Content-Disposition", res.headers)


# 只借 PeerFunderTests 的資料，不重跑它自己的測試
del PeerFunderTests
for _name in [n for n in dir(FunderExportTests.__base__) if n.startswith("test_")]:
    setattr(FunderExportTests, _name, None)
