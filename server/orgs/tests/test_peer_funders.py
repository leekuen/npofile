"""組織頁「同議題組織的資助者」（LK-120）：同議題怎麼定、誰算資助者、家數與中位數、個人與匿名不出現。"""

from datetime import date

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from orgs import peer_funders, period
from orgs.categorize import categorize
from orgs.models import Donation, Donor, Grant, OrgCategory, Organization, Project


def roc_now():
    return period.today().year - 1911


class PeerFunderTests(TestCase):
    def setUp(self):
        cache.clear()
        # 這裡測口徑，用本站管理員看完整版；公開版只列前 3 名的規則在 test_peer_funders_lock（LK-255）
        self.api = APIClient()
        self.api.force_authenticate(get_user_model().objects.create_user("staff", "s@x.org", is_staff=True))
        self.n = 0
        y = roc_now()
        # 小類「家庭支持」：本組織 me＋5 家有資助紀錄的其他組織＋1 家沒有紀錄的
        self.me = self.org("本會", "welfare", "welfare.family")
        self.peers = [self.org(f"同議題{i}", "welfare", "welfare.family") for i in range(5)]
        self.org("沒紀錄協會", "welfare", "welfare.family")
        self.big = self.donor("大方股份有限公司", Donor.Kind.COMPANY)
        self.fdn = self.donor("財團法人好心基金會", Donor.Kind.GROUP)
        self.club = self.donor("某某扶輪社", Donor.Kind.GROUP)
        self.power = self.donor("台灣電力股份有限公司", Donor.Kind.COMPANY)
        self.person = self.donor("王大明", Donor.Kind.INDIVIDUAL)
        self.hidden = self.donor("不想出現股份有限公司", Donor.Kind.COMPANY, hidden=True)
        # 大方：三家（金額 100、300、500、700 → 中位數 400），也捐過本會
        self.give(self.big, self.peers[0], 100, year=y)
        self.give(self.big, self.peers[0], 300, year=y - 1)
        self.give(self.big, self.peers[1], 500, year=y - 1)
        self.give(self.big, self.peers[2], 700, year=y - 4)
        self.give(self.big, self.me, 9999, year=y)
        # 好心基金會：兩家，都是 4 年前（近 3 年沒有）
        self.give(self.fdn, self.peers[0], 50, year=y - 4)
        self.give(self.fdn, self.peers[1], 60, year=y - 4)
        # 扶輪社：兩家，今年有 → 同樣兩家時排在好心基金會前面
        self.give(self.club, self.peers[3], 10, on=date(y + 1911, 2, 1))
        self.give(self.club, self.peers[4], 20, on=date(y + 1911, 3, 1))
        # 台電：一家；金額讀不出數字的不算進中位數
        self.give(self.power, self.peers[4], 0, year=y, amount_note="物資一批")
        # 不該出現的：個人、匿名、被隱藏的、沒連到捐款人的、標重複的、只捐本會的
        self.give(self.person, self.peers[0], 500000, year=y)
        self.give(self.big, self.peers[3], 88888, year=y, is_anonymous=True)
        self.give(self.hidden, self.peers[0], 77777, year=y)
        Donation.objects.create(organization=self.peers[0], donor_name="陳小美", amount=66666, year=y)
        self.give(self.big, self.peers[4], 55555, year=y, duplicate=True)
        only_me = self.donor("只捐本會有限公司", Donor.Kind.COMPANY)
        self.give(only_me, self.me, 123, year=y)
        # 政府補助：社家署三家、職安署兩種寫法算同一個
        for i, peer in enumerate(self.peers[:3]):
            self.grant(peer, "社會及家庭署", 1000 * (i + 1), y)
        self.grant(self.me, "社會及家庭署", 5000, y)
        self.grant(self.peers[0], "職安署", 200, y - 1)
        self.grant(self.peers[1], "職業安全衛生署", 400, y - 1)

    def org(self, name, *codes):
        self.n += 1
        o = Organization.objects.create(ubn=f"{self.n:08d}", name=name)
        for c in codes:
            OrgCategory.objects.create(organization=o, code=c, source=OrgCategory.Source.INFERRED)
        return o

    def donor(self, name, kind, **kw):
        return Donor.objects.create(name=name, kind=kind, **kw)

    def give(self, donor, org, amount, year=None, on=None, **kw):
        return Donation.objects.create(
            organization=org, donor=donor, donor_name=donor.name, amount=amount, year=year, donated_on=on,
            source_name="財團法人年度清冊（接受）", source_url="https://example.org/list.pdf", **kw,
        )

    def grant(self, org, agency, amount, year, source="衛生福利部 對民間團體及個人補(捐)助經費彙總表", **kw):
        self.n += 1
        defaults = {"recipient": org.name, "purpose": f"計畫{self.n}"}
        return Grant.objects.create(
            organization=org, external_id=f"g{self.n}", year=year, agency=agency, amount=amount, source_name=source,
            source_url="https://example.org/grants", **{**defaults, **kw},
        )

    def get(self, org=None):
        r = self.api.get(f"/api/orgs/{(org or self.me).ubn}/peer-funders")
        self.assertEqual(r.status_code, 200)
        return r.json()["peer_funders"]

    def groups(self, org=None):
        return {g["key"]: g["funders"] for g in self.get(org)["groups"]}

    def test_field_and_groups(self):
        data = self.get()
        self.assertEqual(data["field"], {"code": "welfare.family", "label": "家庭支持", "level": 2, "parent_label": "社會福利"})
        self.assertEqual(data["peer_org_count"], 5)  # 不含本會、不含沒有紀錄的
        self.assertEqual(data["recent_since_roc_year"], roc_now() - 2)
        self.assertEqual([g["key"] for g in data["groups"]], ["private", "government"])
        self.assertEqual([g["label"] for g in data["groups"]], ["企業與基金會", "政府補助"])

    def test_private_funders_counts_order_and_median(self):
        rows = self.groups()["private"]
        # 家數多的在前；同樣兩家，近 3 年有的（扶輪社）排在沒有的（好心基金會）前面
        self.assertEqual([r["name"] for r in rows], ["大方股份有限公司", "某某扶輪社", "財團法人好心基金會", "台灣電力股份有限公司"])
        big, club, fdn, power = rows
        self.assertEqual((big["org_count"], big["record_count"], big["median_amount"]), (3, 4, 400))
        self.assertTrue(big["recent"] and big["funded_self"])
        self.assertEqual(big["donor_id"], self.big.pk)
        self.assertEqual((big["type"], big["type_label"]), ("company", "企業"))
        self.assertEqual((club["type_label"], club["recent"], club["funded_self"]), ("團體", True, False))
        self.assertEqual((fdn["type_label"], fdn["org_count"], fdn["recent"], fdn["median_amount"]), ("基金會", 2, False, 55))
        self.assertEqual((power["type_label"], power["org_count"], power["median_amount"]), ("國營事業", 1, None))

    def test_government_group_is_separate_and_aliases_merge(self):
        rows = self.groups()["government"]
        self.assertEqual([(r["name"], r["org_count"], r["median_amount"]) for r in rows],
                         [("社會及家庭署", 3, 2000), ("職業安全衛生署", 2, 300)])
        self.assertTrue(rows[0]["funded_self"])
        self.assertFalse(rows[1]["funded_self"])
        self.assertTrue(all(r["type"] == "government" and r["donor_id"] is None for r in rows))

    def test_individual_anonymous_hidden_never_appear(self):
        body = self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders").content.decode()
        for name in ("王大明", "陳小美", "不想出現", "只捐本會"):
            self.assertNotIn(name, body)
        keys = [f["key"] for g in self.get()["groups"] for f in g["funders"]]
        for key in keys:
            r = self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders/records", {"funder": key})
            self.assertEqual(r.status_code, 200)
            text = r.content.decode()
            for bad in ("王大明", "陳小美", "不想出現", "500000", "88888", "77777", "66666", "55555"):
                self.assertNotIn(bad, text)
        # 個人、被隱藏的捐款人就算直接拿 key 來問也沒有
        for donor in (self.person, self.hidden):
            r = self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders/records", {"funder": f"d{donor.pk}"})
            self.assertEqual(r.status_code, 404)

    def test_masked_name_is_dropped(self):
        masked = self.donor("華○工業有限公司", Donor.Kind.COMPANY)
        self.give(masked, self.peers[0], 1, year=roc_now())
        self.assertNotIn("華○", self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders").content.decode())

    # 名稱被遮住的各種寫法（LK-322；都是虛構的）。寫法的完整清單在爬蟲套件的 test_donors
    MASKED = (
        "甲OO乙股份有限公司", "OO投資有限公司", "中華民國OOOO測試協會", "OOOOOO", "測□試□局", "測0人壽保險股份有限公司",
        "測試工業股份有限公O 12345678",
    )

    def test_masked_names_leave_no_trace(self):
        """LK-322：加進遮住的名稱前後，整份名單（家數、排序、金額）一模一樣；拿編號直接問逐筆明細也沒有。"""
        before = self.get()
        masked = [self.donor(name, Donor.Kind.COMPANY) for name in self.MASKED]
        for donor in masked:
            for peer in self.peers:  # 資助最多家、金額最高：沒擋掉的話一定排第一
                self.give(donor, peer, 9_000_000, year=roc_now())
        cache.clear()  # 資料摘要會快取 5 分鐘，這裡要看到剛加的捐款
        self.assertEqual(self.get(), before)
        for donor in masked:
            r = self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders/records", {"funder": f"d{donor.pk}"})
            self.assertEqual(r.status_code, 404, donor.name)

    def test_org_whose_donors_are_all_masked_is_not_counted(self):
        """捐款人名稱全被遮住的組織，不算「有資助紀錄的其他組織」（LK-322）。"""
        alone = self.org("名稱全被遮住的協會", "welfare", "welfare.family")
        for name in self.MASKED:
            self.give(self.donor(name, Donor.Kind.COMPANY), alone, 1000, year=roc_now())
        self.assertEqual(self.get()["peer_org_count"], 5)

    def test_real_names_with_o_x_or_zero_are_listed(self):
        """名稱裡本來就有 O、X、0 的真名稱照列（LK-322；都是虛構的）。"""
        names = {
            "TOMO測試股份有限公司", "測試O.K.商店有限公司", "甲商行X乙餐廳有限公司", "三六0度測試有限公司",
            "測試工業股份有限公司O 12345678",
        }
        for name in names:
            self.give(self.donor(name, Donor.Kind.COMPANY), self.peers[0], 1000, year=roc_now())
        self.assertLessEqual(names, {f["name"] for f in self.groups()["private"]})

    # 替別人收捐款的店家（LK-325；都是虛構的）。寫法的完整清單在爬蟲套件的 test_donors
    COLLECTED = (
        "測試藥局 募款箱零錢捐", "測試食品股份有限公司暨全體消費群", "測試商行之善士", "測試講堂有限公司代收捐款",
    )

    def test_collected_money_leaves_no_trace(self):
        """LK-325：錢是客人出的，不是同類組織的捐款人；整份名單跟沒有這些捐款時一模一樣，直接問明細也沒有。"""
        before = self.get()
        collected = [self.donor(name, Donor.Kind.COMPANY) for name in self.COLLECTED]
        for donor in collected:
            for peer in self.peers:  # 資助最多家、金額最高：沒擋掉的話一定排第一
                self.give(donor, peer, 9_000_000, year=roc_now())
        cache.clear()  # 資料摘要會快取 5 分鐘，這裡要看到剛加的捐款
        self.assertEqual(self.get(), before)
        for donor in collected:
            r = self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders/records", {"funder": f"d{donor.pk}"})
            self.assertEqual(r.status_code, 404, donor.name)

    def test_same_company_in_its_own_name_is_listed(self):
        """同一家公司用自己名字捐的照列，只有代收的那一位不列；執業人員與員工一起捐的也照列（LK-325）。"""
        names = {"測試食品股份有限公司", "測試診所", "測試會計師事務所", "測試股份有限公司全體員工", "測試高中員生消費合作社"}
        for name in (*names, "測試食品股份有限公司暨全體消費群"):
            self.give(self.donor(name, Donor.Kind.COMPANY), self.peers[0], 1000, year=roc_now())
        listed = {f["name"] for f in self.groups()["private"]}
        self.assertLessEqual(names, listed)
        self.assertNotIn("測試食品股份有限公司暨全體消費群", listed)

    # 政府機關（LK-328；都是虛構的）。寫法的完整清單在爬蟲套件的 test_donors
    AGENCIES = {
        "測試市政府水利局": Donor.Kind.GROUP, "測試部測試署測試分署": Donor.Kind.GROUP, "測試縣議會": Donor.Kind.GROUP,
        "測試市測試區公所": Donor.Kind.GROUP, "測試市測試地政事務所": Donor.Kind.COMPANY,  # 名稱有「事務所」，分類判成公司
    }

    def test_agencies_leave_no_trace(self):
        """LK-328：政府機關不算捐款人，整份名單跟沒有這些捐款時一模一樣，直接問明細也沒有。「政府補助」那一組照列機關。"""
        before = self.get()
        agencies = [self.donor(name, kind) for name, kind in self.AGENCIES.items()]
        for donor in agencies:
            for peer in self.peers:  # 資助最多家、金額最高：沒擋掉的話一定排第一
                self.give(donor, peer, 9_000_000, year=roc_now())
        cache.clear()  # 資料摘要會快取 5 分鐘，這裡要看到剛加的捐款
        self.assertEqual(self.get(), before)
        self.assertIn("社會及家庭署", {f["name"] for f in self.groups()["government"]})
        for donor in agencies:
            r = self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders/records", {"funder": f"d{donor.pk}"})
            self.assertEqual(r.status_code, 404, donor.name)

    def test_names_that_only_end_like_agencies_are_listed(self):
        """名稱結尾剛好是「局、部、事務所」的店家與團體照列（LK-328）。"""
        names = {"測試書局", "測試郵局", "測試藥局", "測試俱樂部", "測試小吃部", "測試供銷部", "測試地政士事務所"}
        for name in names:
            self.give(self.donor(name, Donor.Kind.GROUP), self.peers[0], 1000, year=roc_now())
        self.assertLessEqual(names, {f["name"] for f in self.groups()["private"]})

    def test_records_list_orgs_years_amounts_sources(self):
        y = roc_now()
        r = self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders/records", {"funder": f"d{self.big.pk}"}).json()
        self.assertEqual(r["name"], "大方股份有限公司")
        self.assertEqual([(o["name"], o["total"]) for o in r["orgs"]], [("同議題2", 700), ("同議題1", 500), ("同議題0", 400)])
        first = r["orgs"][2]["records"]
        self.assertEqual([(x["year"], x["amount"]) for x in first], [(y, 100), (y - 1, 300)])
        self.assertEqual(first[0]["source_name"], "財團法人年度清冊（接受）")
        self.assertEqual(first[0]["source_url"], "https://example.org/list.pdf")
        self.assertNotIn("本會", [o["name"] for o in r["orgs"]])  # 本會自己的紀錄在分頁上面，這裡不重列
        gov = self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders/records", {"funder": "g:職業安全衛生署"}).json()
        self.assertEqual(sorted(o["name"] for o in gov["orgs"]), ["同議題0", "同議題1"])
        self.assertEqual(self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders/records", {"funder": "g:不存在"}).status_code, 404)
        self.assertEqual(self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders/records").status_code, 404)

    def test_amount_note_shown_as_is_and_not_summed(self):
        r = self.api.get(f"/api/orgs/{self.me.ubn}/peer-funders/records", {"funder": f"d{self.power.pk}"}).json()
        self.assertEqual(r["orgs"][0]["total"], 0)
        self.assertEqual(r["orgs"][0]["records"][0]["amount_note"], "物資一批")

    def test_cross_source_duplicate_grant_counted_once(self):
        y = roc_now()
        same = {"recipient": "同議題3", "purpose": "同一個計畫", "approved_on": date(y + 1911, 5, 1)}
        self.grant(self.peers[3], "勞動力發展署", 900, y, source="勞動部勞動力發展署", **same)
        self.grant(self.peers[3], "勞動力發展署", 900, y, source="就業安定基金", **same)
        row = next(r for r in self.groups()["government"] if r["name"] == "勞動力發展署")
        self.assertEqual((row["org_count"], row["record_count"]), (1, 1))

    def test_old_and_future_years(self):
        y = roc_now()
        old = self.donor("很久以前股份有限公司", Donor.Kind.COMPANY)
        self.give(old, self.peers[0], 1, year=y - 5)  # 超過近 5 年：不算
        typo = self.donor("打錯年份股份有限公司", Donor.Kind.COMPANY)
        self.give(typo, self.peers[0], 1, year=y + 3)  # 清冊打錯的未來年度：照列，但不當「近 3 年有」
        rows = {r["name"]: r for r in self.groups()["private"]}
        self.assertNotIn("很久以前股份有限公司", rows)
        self.assertFalse(rows["打錯年份股份有限公司"]["recent"])

    def test_falls_back_to_top_field_when_sub_has_under_five(self):
        # 小類「長期照顧」只有 2 家有紀錄 → 退到大類「社會福利」（家庭支持那 5 家也算進來）
        mine = self.org("長照本會", "welfare", "welfare.longterm")
        for i in range(2):
            self.give(self.big, self.org(f"長照{i}", "welfare", "welfare.longterm"), 10, year=roc_now())
        cache.clear()
        data = self.get(mine)
        self.assertEqual(data["field"], {"code": "welfare", "label": "社會福利", "level": 1, "parent_label": None})
        self.assertEqual(data["peer_org_count"], 8)  # 5＋2＋「本會」（對長照本會來說是別人）

    def test_hidden_when_under_three_or_uncategorized(self):
        lonely = self.org("動保本會", "animal", "animal.stray")
        for i in range(2):
            self.give(self.big, self.org(f"動保{i}", "animal"), 10, year=roc_now())
        cache.clear()
        self.assertIsNone(self.get(lonely))
        self.assertIsNone(self.get(self.org("沒分類協會")))
        self.assertIsNone(self.get(self.org("只有服務對象協會", "target.children")))
        self.assertEqual(self.api.get("/api/orgs/99999999/peer-funders").status_code, 404)
        self.assertEqual(self.api.get(f"/api/orgs/{lonely.ubn}/peer-funders/records", {"funder": f"d{self.big.pk}"}).status_code, 404)

    def test_excluded_category_does_not_count(self):
        OrgCategory.objects.filter(organization=self.peers[0], code="welfare.family").update(excluded=True)
        cache.clear()
        # 小類剩 4 家 → 不足 5 家，退到大類；被拿掉小類的那家還有大類「社會福利」，所以大類仍是 5 家
        data = self.get()
        self.assertEqual(data["field"]["code"], "welfare")
        self.assertEqual(data["peer_org_count"], 5)
        self.assertEqual(peer_funders._peer_count(peer_funders.field_data("welfare.family"), self.me.pk), 4)
        # 大類也被拿掉的那家就不算了
        OrgCategory.objects.filter(organization=self.peers[0], code="welfare").update(excluded=True)
        cache.clear()
        self.assertEqual(self.get()["peer_org_count"], 4)

    def test_reclassifying_refreshes_the_cached_field(self):
        """LK-336：分類規則改了、重新分類拿掉幾個組織之後，舊的快取不會再拿出來用，不必升 CACHE_VERSION。"""
        cache.clear()
        wrong = self.org("測試寵物安養協會", "welfare", "welfare.longterm")  # 舊規則留下的分類
        care = [self.org(f"測試{i}老人養護中心", "welfare", "welfare.longterm") for i in range(5)]
        pets = self.donor("測試寵物用品有限公司", Donor.Kind.COMPANY)
        self.give(pets, wrong, 100, year=roc_now())
        for o in care:
            self.give(self.big, o, 100, year=roc_now())
        key = f"d{pets.pk}"
        self.assertIn(key, peer_funders.field_data("welfare.longterm")["funders"])
        categorize()
        cache.delete(f"peer_funders:stamp:{peer_funders.CACHE_VERSION}")  # 摘要每 5 分鐘重看一次；這裡直接讓它過期
        data = peer_funders.field_data("welfare.longterm")
        self.assertNotIn(key, data["funders"])
        self.assertEqual(set(data["orgs"]), {o.pk for o in care})

    def test_cached_field_is_reused_and_refreshes_when_data_changes(self):
        self.get()
        with CaptureQueriesContext(connection) as ctx:
            self.get()
        # 第二次只讀快取與這個組織的分類，不再掃捐款與補助
        sql = " ".join(q["sql"] for q in ctx.captured_queries)
        self.assertNotIn("orgs_donation", sql)
        self.assertNotIn("orgs_grant", sql)
        new = self.donor("新來的股份有限公司", Donor.Kind.COMPANY)
        self.give(new, self.peers[0], 1, year=roc_now())
        cache.delete(f"peer_funders:stamp:{peer_funders.CACHE_VERSION}")  # 摘要每 5 分鐘重看一次；這裡直接讓它過期
        self.assertIn("新來的股份有限公司", [r["name"] for r in self.groups()["private"]])

    def test_warm_command_builds_every_field(self):
        call_command("warm_peer_funders")
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(peer_funders.warm(), 0)
        self.assertNotIn("orgs_donation", " ".join(q["sql"] for q in ctx.captured_queries))

    def test_org_detail_response_unchanged(self):
        # 這一段另外一支 API，不塞進組織資料那一支（W1、W2）
        self.assertNotIn("peer_funders", self.api.get(f"/api/orgs/{self.me.ubn}").json())


class WhoIsPeerTests(TestCase):
    """LK-328：拿哪一類來比、誰算同類，看組織實際在做什麼，不是活動名稱沾到一個字就算。
    分類照真的流程產生（組織名稱、登記的勸募用途、活動名稱）；組織與捐款人都是虛構的。"""

    WELFARE = "社會福利事業/社會慈善事業"
    OTHERS = ("服務計畫一", "服務計畫二", "服務計畫三")  # 看不出領域的活動名稱

    def setUp(self):
        cache.clear()
        self.api = APIClient()
        self.api.force_authenticate(get_user_model().objects.create_user("staff", "s@x.org", is_staff=True))
        self.n = 0
        # 名稱就寫著在做什麼的三群。家數故意不同，才看得出領域是照什麼挑的
        self.book, self.kind, self.pious = (self.donor(n) for n in ("愛書股份有限公司", "熱心股份有限公司", "信眾股份有限公司"))
        self.presses = self.many("出版協會", 6, self.book)
        self.charities = self.many("慈善會", 7, self.kind)
        self.temples = self.many("宮", 8, self.pious)

    def donor(self, name):
        return Donor.objects.create(name=name, kind=Donor.Kind.COMPANY)

    def many(self, kind, count, donor):
        return [self.org(f"測試{c}{kind}", donor=donor) for c in "甲乙丙丁戊己庚辛"[:count]]

    def org(self, name, projects=(), purposes="", donor=None, agency=""):
        self.n += 1
        org = Organization.objects.create(ubn=f"{self.n:08d}", name=name, purposes=purposes)
        for project in projects:
            self.project(org, project)
        if donor:
            Donation.objects.create(organization=org, donor=donor, donor_name=donor.name, amount=100, year=roc_now(),
                                    source_name="清冊", source_url="https://example.org/a.pdf")
        if agency:
            Grant.objects.create(organization=org, external_id=f"g{self.n}", year=roc_now(), agency=agency, amount=10,
                                 recipient=name, purpose="補助計畫", source_name="補助表", source_url="https://example.org/g")
        return org

    def project(self, org, name):
        Project.objects.create(organization=org, name=name, start_date=date(period.today().year, 1, 1))

    def ready(self):
        """照正式站的順序：先分類，再算名單。"""
        categorize()
        cache.clear()

    def page(self, org):
        return self.api.get(f"/api/orgs/{org.ubn}/peer-funders").json()["peer_funders"]

    def field(self, org):
        return self.page(org)["field"]["code"]

    def rows(self, org):
        return {f["name"]: f for g in self.page(org)["groups"] for f in g["funders"]}

    def test_one_project_out_of_many_does_not_pick_the_field(self):
        """14 個活動裡只有 1 個名稱有「出版」：不跟出版類比，看登記用途。"""
        me = self.org("測試基金會", ["有聲書出版計畫", *(f"服務計畫{i}" for i in range(13))], self.WELFARE)
        self.ready()
        self.assertTrue(me.categories.filter(code="culture.literature").exists())  # 分類標籤照舊，只是不拿來比
        self.assertEqual(self.field(me), "welfare")
        self.assertEqual(set(self.rows(me)), {"熱心股份有限公司"})

    def test_the_only_project_is_not_enough(self):
        me = self.org("測試基金會", ["詩集出版計畫"], self.WELFARE)
        self.ready()
        self.assertEqual(self.field(me), "welfare")

    def test_most_projects_pick_the_field(self):
        most = self.org("測試基金會", ["詩集出版計畫", "小說出版計畫", self.OTHERS[0]], self.WELFARE)
        half = self.org("測試協進會", ["詩集出版計畫", "小說出版計畫", *self.OTHERS[:2]], self.WELFARE)
        self.ready()
        self.assertEqual(self.field(most), "culture.literature")
        self.assertEqual(self.field(half), "welfare")  # 剛好一半不算過半

    def test_name_or_admin_choice_picks_the_field(self):
        named = self.org("測試出版基金會", self.OTHERS, self.WELFARE)
        chosen = self.org("測試基金會", self.OTHERS, self.WELFARE)
        OrgCategory.objects.create(organization=chosen, code="culture.literature", source=OrgCategory.Source.ADMIN)
        self.ready()
        self.assertEqual(self.field(named), "culture.literature")
        self.assertEqual(self.field(chosen), "culture.literature")

    def test_org_touched_once_is_not_a_peer(self):
        """只有 1 個活動沾到「出版」的，不當出版類的同類：捐款人、補助機關、家數都不算它的。2 個以上就算。"""
        only_once = self.donor("只捐沾到一次的股份有限公司")
        self.org("測試基金會", ["有聲書出版計畫", *self.OTHERS], self.WELFARE, only_once, "只補助沾到一次的署")
        twice = self.donor("捐常常在做的股份有限公司")
        self.org("測試協進會", ["詩集出版計畫", "小說出版計畫", *self.OTHERS], self.WELFARE, twice, "補助常常在做的署")
        self.ready()
        press = self.presses[0]
        self.assertEqual(self.field(press), "culture.literature")
        self.assertEqual(self.page(press)["peer_org_count"], 6)  # 另外 5 家出版協會，加上常常在做的那家
        self.assertEqual(set(self.rows(press)), {"愛書股份有限公司", "捐常常在做的股份有限公司", "補助常常在做的署"})
        for key, status in ((f"d{only_once.pk}", 404), ("g:只補助沾到一次的署", 404), (f"d{twice.pk}", 200)):
            r = self.api.get(f"/api/orgs/{press.ubn}/peer-funders/records", {"funder": key})
            self.assertEqual(r.status_code, status, key)

    def test_org_that_is_no_peer_still_sees_who_funded_it(self):
        """自己不夠格當同類，頁面上「也資助過本會」照樣要標出來。沒有登記用途，只剩推測的大類可以比。"""
        me = self.org("測試基金會", ["詩集出版計畫"], donor=self.book, agency="測試補助署")
        self.org("測試壬出版協會", donor=self.book, agency="測試補助署")
        self.ready()
        page = self.page(me)
        self.assertEqual((page["field"]["code"], page["peer_org_count"]), ("culture", 7))
        rows = self.rows(me)
        self.assertEqual((rows["愛書股份有限公司"]["org_count"], rows["愛書股份有限公司"]["funded_self"]), (7, True))
        self.assertEqual((rows["測試補助署"]["org_count"], rows["測試補助署"]["funded_self"]), (1, True))

    def test_falls_back_to_the_parent_of_the_original_sub(self):
        """登記了動物保護與社會福利、只有 1 個活動寫著流浪犬貓：退到動物保護，不是家數比較多的社會福利。"""
        self.many("動物之友會", 3, self.donor("愛動物股份有限公司"))
        me = self.org("測試基金會", ["流浪犬貓絕育計畫", *self.OTHERS], f"動物保護事業、{self.WELFARE}")
        self.ready()
        self.assertEqual(self.field(me), "animal")

    def test_registered_charity_with_religious_background_is_not_compared_with_temples(self):
        """有宗教背景、登記用途是社會福利的，跟社會福利比；沒有登記公益用途的宮廟、修會照舊跟宗教比。
        管理員在後台指定是宗教的，照管理員的。"""
        self.many("社區發展協會", 5, self.donor("鄰里股份有限公司"))
        home = self.org("天主教測試之家", purposes=self.WELFARE)
        community = self.org("測試基督教社區發展協會", purposes=self.WELFARE)
        convent = self.org("天主教測試修女會")
        chosen = self.org("測試聖母院", purposes=self.WELFARE)
        OrgCategory.objects.create(organization=chosen, code="other.religion", source=OrgCategory.Source.ADMIN)
        self.ready()
        self.assertEqual(self.field(home), "welfare")
        self.assertEqual(self.field(community), "welfare")  # 也不能改掉到「社區」
        self.assertEqual(self.field(convent), "other.religion")
        self.assertEqual(self.field(chosen), "other.religion")
        self.assertEqual(self.field(self.temples[0]), "other.religion")

    def test_registered_charity_does_not_drop_into_a_non_civic_field(self):
        """登記用途是社會福利、小類的根據不夠的，退到社會福利；不因為名稱是校友會，就改跟社區發展協會比。
        本來就跟體育團體比的體育會照舊，有沒有登記公益用途都一樣。"""
        self.many("社區發展協會", 5, self.donor("鄰里股份有限公司"))
        self.many("體育會", 5, self.donor("健將股份有限公司"))
        alumni = self.org("測試高中校友會", ["心理健康講座計畫"], self.WELFARE)
        sports = self.org("測試聽障體育會", self.OTHERS, self.WELFARE)
        self.ready()
        self.assertTrue(alumni.categories.filter(code="other.community").exists())
        self.assertEqual(self.field(alumni), "welfare")
        self.assertEqual(self.field(sports), "other.sports")

    def test_new_project_refreshes_the_cached_field(self):
        """誰算同類看活動名稱：活動增加了，名單要跟著重算，不能等捐款有變才更新。"""
        me = self.org("測試基金會", ["詩集出版計畫", *self.OTHERS], self.WELFARE, self.donor("新同類的股份有限公司"))
        self.ready()
        self.assertNotIn("新同類的股份有限公司", self.rows(self.presses[0]))
        self.project(me, "小說出版計畫")
        cache.delete(f"peer_funders:stamp:{peer_funders.CACHE_VERSION}")  # 摘要每 5 分鐘重看一次；這裡直接讓它過期
        self.assertIn("新同類的股份有限公司", self.rows(self.presses[0]))
