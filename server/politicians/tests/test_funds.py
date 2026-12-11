"""政治獻金賸餘捐贈公益團體（LK-226）：假的目錄與 zip 注入（fixture），不連網。"""

from datetime import date
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from npofile_crawler import political_funds as pf

from orgs.models import Organization
from politicians import funds
from politicians.models import FundDataset, FundGift, Politician

DS = pf.Dataset("178264", "113年立法委員選舉第2次賸餘政治獻金會計報告書",
                (pf.DOWNLOAD_PREFIX + "ElectionArea=a", pf.DOWNLOAD_PREFIX + "ElectionArea=b"), "2026-08-07 16:37:29")


def gift(declarant="王小明", recipient="財團法人賑災基金會", ubn="14545566", amount=100000, day=date(2025, 8, 1),
         election="113年立法委員選舉", area="臺北市", occurrence=1):
    return pf.Gift(DS.id, DS.name, declarant, election, area, "第2次賸餘", day, recipient, ubn, amount, "捐贈", occurrence)


def politician(name, role=Politician.Role.LEGISLATOR, area="臺北市第1選舉區", in_office=True, term="11",
               standing=Politician.Standing.CURRENT):
    return Politician.objects.create(name=name, role=role, area=area, term=term, party="某黨", standing=standing,
                                     source_url="https://www.ly.gov.tw/", in_office=in_office, last_seen=timezone.now())


def org(ubn, name):
    return Organization.objects.create(ubn=ubn, name=name)


class StoreTest(TestCase):
    def setUp(self):
        self.relief = org("14545566", "財團法人賑災基金會")
        self.angel = org("26418924", "財團法人高雄市私立小天使家園")
        self.wang = politician("王小明")

    def test_matches_org_by_ubn_then_name_and_keeps_unmatched(self):
        stats = funds.store(DS, [
            gift(),
            gift(recipient="高雄市私立小天使家園", ubn=""),  # 沒統編：用名稱（去掉法人字樣）對
            gift(recipient="台北市中山清溪協會", ubn=""),  # 對不到也照存
        ], 2)
        self.assertEqual((stats["gifts"], stats["created"], stats["org_matched"]), (3, 3, 2))
        self.assertEqual(FundGift.objects.get(recipient_ubn="14545566").organization, self.relief)
        self.assertEqual(FundGift.objects.get(recipient_name="高雄市私立小天使家園").organization, self.angel)
        self.assertIsNone(FundGift.objects.get(recipient_name="台北市中山清溪協會").organization)
        self.assertEqual(FundDataset.objects.get(dataset_id=DS.id).gift_count, 3)

    def test_no_personal_fields_in_database(self):
        names = {f.name for f in FundGift._meta.get_fields()}
        self.assertFalse({"address", "phone", "id_number", "identity", "personal_id"} & names)
        # 爬蟲回傳的 Gift 也沒有這些欄位，存進去的統編只有 8 碼
        funds.store(DS, [gift()], 1)
        self.assertTrue(all(len(u) in (0, 8) for u in FundGift.objects.values_list("recipient_ubn", flat=True)))

    def test_rerun_is_idempotent_keeps_hidden_and_drops_removed_rows(self):
        funds.store(DS, [gift(), gift(occurrence=2), gift(recipient="某某協會", ubn="")], 1)
        FundGift.objects.filter(occurrence=2).update(hidden=True)
        stats = funds.store(DS, [gift(), gift(occurrence=2)], 1)
        self.assertEqual((stats["created"], stats["updated"], stats["removed"]), (0, 2, 1))
        self.assertTrue(FundGift.objects.get(occurrence=2).hidden)

    def test_politician_in_roster_and_stub_for_others(self):
        politician("王小明", area="高雄市第2選舉區")  # 同名、別的縣市
        funds.store(DS, [
            gift(),
            gift(declarant="陳落選", area="新北市"),
            gift(declarant="林總統", election="113年總統、副總統選舉", area=""),
        ], 1)
        self.assertEqual(FundGift.objects.get(declarant="王小明").politician, self.wang)
        stub = FundGift.objects.get(declarant="陳落選").politician
        self.assertEqual((stub.role, stub.area, stub.term, stub.in_office, stub.from_funds, stub.title),
                         ("legislator", "新北市", "113", False, True, "113年立委參選人"))
        pres = FundGift.objects.get(declarant="林總統").politician
        self.assertEqual((pres.role, pres.area, pres.title), ("other", "全國", "113年總統參選人"))
        # 再跑一次不會重建空殼
        funds.store(DS, [gift(declarant="陳落選", area="新北市")], 1)
        self.assertEqual(Politician.objects.filter(name="陳落選").count(), 1)

    def test_councilor_matches_latest_roster_by_county(self):
        p = politician("張議員", role=Politician.Role.COUNCILOR, area="臺中市", term="115")
        funds.store(DS, [gift(declarant="張議員", election="111年直轄市議員選舉", area="台中市")], 1)
        self.assertEqual(FundGift.objects.get().politician, p)

    def test_relink_moves_to_roster_when_person_appears(self):
        funds.store(DS, [gift(declarant="陳新人", area="新北市", recipient="臺北市新生命關懷協會", ubn="")], 1)
        self.assertTrue(FundGift.objects.get().politician.from_funds)
        real = politician("陳新人", area="新北市第3選舉區")
        o = org("12345678", "社團法人臺北市新生命關懷協會")
        stats = funds.relink()
        g = FundGift.objects.get()
        self.assertEqual((g.politician, g.organization, stats["changed"]), (real, o, 1))

    def test_lk231_same_election_then_latest_row_of_same_person(self):
        S = Politician.Standing
        former = politician("林四", role=Politician.Role.COUNCILOR, area="臺中市", term="111", standing=S.FORMER)
        current = politician("林四", role=Politician.Role.COUNCILOR, area="臺中市", term="115")
        loser = politician("張落選", area="新北市第3選舉區", standing=S.CANDIDATE)  # 113 年立委落選人（第 11 屆）
        ex = politician("陳前委", area="高雄市第2選舉區", term="10", standing=S.FORMER)
        town = politician("鄭鎮長", role=Politician.Role.TOWNSHIP, area="苗栗縣後龍鎮", term="111", standing=S.FORMER)
        funds.store(DS, [
            gift(declarant="林四", election="111年臺中市議員選舉", area="臺中市"),
            gift(declarant="張落選", area="新北市"),
            gift(declarant="陳前委", election="109年立法委員選舉", area="高雄市"),
            gift(declarant="鄭鎮長", election="111年苗栗縣後龍鎮鎮長選舉", area="苗栗縣"),
        ], 1)
        linked = {g.declarant: g.politician for g in FundGift.objects.all()}
        self.assertEqual(linked, {"林四": current, "張落選": loser, "陳前委": ex, "鄭鎮長": town})
        self.assertFalse(Politician.objects.filter(from_funds=True).exists())
        self.assertNotEqual(linked["林四"], former)

    def test_lk231_relink_moves_old_other_stub_to_township_roster(self):
        stub = Politician.objects.create(name="鄭鎮長", role="other", area="苗栗縣", term="111", source_url="https://x/",
                                         in_office=False, last_seen=timezone.now(), from_funds=True, label="參選人")
        FundGift.objects.create(declarant="鄭鎮長", election="111年苗栗縣後龍鎮鎮長選舉", area="苗栗縣", report="1",
                                gift_date=date(2023, 1, 1), recipient_name="某協會", amount=1000, politician=stub,
                                dataset_id="1", fetched_at=timezone.now())
        town = politician("鄭鎮長", role=Politician.Role.TOWNSHIP, area="苗栗縣後龍鎮", term="115")
        self.assertEqual(funds.relink()["changed"], 1)
        self.assertEqual(FundGift.objects.get().politician, town)

    def test_lk231_same_name_two_counties_without_county_makes_stub(self):
        politician("王同名", role=Politician.Role.TOWNSHIP, area="苗栗縣後龍鎮", term="111")
        politician("王同名", role=Politician.Role.TOWNSHIP, area="雲林縣古坑鄉", term="111")
        funds.store(DS, [gift(declarant="王同名", election="111年鄉(鎮、市)長選舉", area="")], 1)
        self.assertTrue(FundGift.objects.get().politician.from_funds)

    def test_stub_gets_party_and_won_or_ran_from_candidate_list(self):
        class Lookup:
            def __init__(self):
                self.calls = []

            def find(self, name, election, area=""):
                self.calls.append(name)
                return {"陳落選": pf.Candidate("陳落選", "新北市第3選舉區", "乙黨", False),
                        "李當選": pf.Candidate("李當選", "彰化縣", "甲黨", True)}.get(name)

        lookup = Lookup()
        people = funds.PoliticianIndex(lookup)
        funds.store(DS, [gift(declarant="陳落選", area="新北市"),
                         gift(declarant="李當選", election="111年彰化縣縣長選舉", area="彰化縣"),
                         gift(declarant="查無人", area="新北市"),
                         gift()], 1, people=people)
        lost = Politician.objects.get(name="陳落選")
        self.assertEqual((lost.party, lost.title, lost.source_url), ("乙黨", "113年立委參選人", pf.CEC_PAGE))
        self.assertEqual(Politician.objects.get(name="李當選").title, "111年彰化縣長當選人")
        nobody = Politician.objects.get(name="查無人")
        self.assertEqual((nobody.party, nobody.title), ("", "113年立委參選人"))  # 對不到就不寫黨籍、不寫當選與否
        self.assertNotIn("王小明", lookup.calls)  # 名冊上的人不查
        self.assertEqual(people.candidates, 2)
        # relink 再查一次也不會重查已補過的
        lookup.calls.clear()
        self.assertEqual(funds.relink(lookup)["candidates"], 0)
        self.assertNotIn("陳落選", lookup.calls)

    def test_pending_only_new_or_updated(self):
        other = pf.Dataset("1", "x賸餘政治獻金會計報告書", (), "2025-01-01")
        funds.store(DS, [], 0)
        self.assertEqual(funds.pending([DS, other]), [other])
        changed = pf.Dataset(DS.id, DS.name, DS.urls, "2027-01-01 00:00:00")
        self.assertEqual(funds.pending([changed]), [changed])


class ApiTest(TestCase):
    def setUp(self):
        self.relief = org("14545566", "財團法人賑災基金會")
        self.wang = politician("王小明")
        funds.store(DS, [gift(), gift(declarant="陳落選", area="新北市", day=date(2025, 9, 1)),
                         gift(recipient="某某協會", ubn="", amount=3000, day=date(2025, 3, 1))], 1)

    def test_politician_page_shows_fund_gifts_and_stub(self):
        listing = self.client.get("/api/politicians").json()["results"]
        self.assertEqual({(r["name"], r["fund_count"], r["news_count"]) for r in listing},
                         {("王小明", 2, 0), ("陳落選", 1, 0)})
        # LK-253：賸餘捐出總額＝沒下架的賸餘捐贈加總
        self.assertEqual({r["name"]: r["fund_total"] for r in listing}, {"王小明": 103000, "陳落選": 100000})
        self.assertEqual([r["name"] for r in listing], ["王小明", "陳落選"])  # 金額多的在前
        data = self.client.get(f"/api/politicians/{self.wang.pk}").json()
        self.assertEqual(data["news_gifts"], [])
        rows = data["fund_gifts"]
        self.assertEqual([r["recipient_name"] for r in rows], ["財團法人賑災基金會", "某某協會"])
        self.assertEqual(rows[0]["recipient_org_ubn"], "14545566")
        self.assertIsNone(rows[1]["recipient_org_ubn"])
        self.assertEqual(rows[0]["source"], pf.SOURCE_LABEL)
        self.assertEqual(rows[0]["dataset_url"], "https://data.gov.tw/dataset/178264")
        # 不在名冊上的申報人也有頁面（條件確認第 3 條）
        stub = Politician.objects.get(name="陳落選")
        page = self.client.get(f"/api/politicians/{stub.pk}").json()
        self.assertEqual((page["title"], page["in_office"], len(page["fund_gifts"])), ("113年立委參選人", False, 1))
        self.assertIn({"id": stub.pk}, self.client.get("/api/sitemap/politicians").json()["results"])

    def test_hidden_gift_and_politician(self):
        FundGift.objects.filter(declarant="陳落選").update(hidden=True)
        stub = Politician.objects.get(name="陳落選")
        self.assertEqual(self.client.get(f"/api/politicians/{stub.pk}").status_code, 404)
        Politician.objects.filter(pk=self.wang.pk).update(hidden=True)
        self.assertEqual(self.client.get(f"/api/politicians/{self.wang.pk}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/orgs/{self.relief.ubn}").json()["fund_gifts"], [])

    def test_org_page_lists_but_does_not_change_donation_totals(self):
        before_q = Organization.objects.filter(pk=self.relief.pk)
        data = self.client.get(f"/api/orgs/{self.relief.ubn}").json()
        rows = data["fund_gifts"]
        self.assertEqual([(r["declarant"], r["title"], r["amount"]) for r in rows],
                         [("陳落選", "113年立委參選人", 100000), ("王小明", "立委", 100000)])
        self.assertEqual(rows[1]["politician_id"], self.wang.pk)
        self.assertEqual(rows[1]["party"], self.wang.party)  # LK-230
        self.assertEqual(rows[0]["source"], pf.SOURCE_LABEL)
        # 捐款金額、趨勢圖、捐款人排行不含政治獻金捐贈：把紀錄刪掉前後一樣
        keys = ("public_raised", "donation_trend", "donations", "corporate_donors", "individual_donations", "donor_summary")
        with_funds = {k: data[k] for k in keys}
        FundGift.objects.all().delete()
        without = self.client.get(f"/api/orgs/{self.relief.ubn}").json()
        self.assertEqual(with_funds, {k: without[k] for k in keys})
        self.assertTrue(before_q.exists())


class CommandTest(TestCase):
    def test_sync_only_hits_catalog_urls(self):
        org("14545566", "財團法人賑災基金會")
        client = mock.MagicMock()
        client.__enter__.return_value = client
        with mock.patch("politicians.management.commands.sync_political_funds.PoliteClient", return_value=client), \
             mock.patch.object(pf, "fetch_catalog", return_value=([DS], {})) as cat, \
             mock.patch.object(pf, "download_gifts", return_value=([gift()], {"zips": 2})) as dl:
            out = StringIO()
            call_command("sync_political_funds", stdout=out)
            self.assertEqual(cat.call_count, 1)
            self.assertEqual([c.args[1] for c in dl.call_args_list], [DS])
            # 第二次：目錄的更新時間沒變，不再下載
            call_command("sync_political_funds", stdout=StringIO())
            self.assertEqual(dl.call_count, 1)
        self.assertEqual(FundGift.objects.count(), 1)
        self.assertIn("公益捐贈 1 筆", out.getvalue())

    def test_dry_run_writes_nothing(self):
        client = mock.MagicMock()
        client.__enter__.return_value = client
        with mock.patch("politicians.management.commands.sync_political_funds.PoliteClient", return_value=client), \
             mock.patch.object(pf, "fetch_catalog", return_value=([DS], {})), \
             mock.patch.object(pf, "download_gifts", return_value=([gift()], {"zips": 2})):
            call_command("sync_political_funds", "--dry-run", stdout=StringIO())
        self.assertFalse(FundGift.objects.exists())
        self.assertFalse(FundDataset.objects.exists())
