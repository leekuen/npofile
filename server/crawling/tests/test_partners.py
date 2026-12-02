"""年報與官網的企業夥伴（LK-115）：直接公開並標示 AI 整理、沒有金額的不算捐款、同一筆只算一次、
個人不產生紀錄、管理員改過或下架的不覆蓋、排程不跟理念與成果重疊。不連網、不叫 Claude。"""

from datetime import date
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings
from npofile_crawler import partners
from npofile_crawler.items import Item

from crawling import partner_targets
from crawling.ingest import run_source
from crawling.models import CrawlerSource, CrawlRecord, OrgPartnerCheck
from orgs.models import CompanyESG, Donation, Donor, Organization, OrgDocument, OrgPartner

UBN = "72818419"
SITE = "https://npo.example.org/"
PAGE = SITE + "partners"
REPORT = SITE + "files/113-annual.pdf"
THIS_YEAR = date.today().year


def partner(name="台積電", matched="台灣積體電路製造股份有限公司", ubn="22099131", kind="company", relation="partner",
            year=None, amount=None, amount_text="", via="上市櫃公司簡稱"):
    return {"name": name, "matched_name": matched, "matched_kind": kind, "matched_ubn": ubn, "matched_via": via,
            "relation": relation, "year": year, "amount": amount, "amount_text": amount_text}


def item(rows, url=PAGE, kind="page", unmatched=(), text_hash="h1", title=""):
    return Item("partner", UBN, {"partners": rows, "unmatched": list(unmatched), "source_kind": kind, "title": title,
                                 "text_hash": text_hash, "model": "claude-opus-5-5"},
                source_url=url, external_id=partners.url_id(url))


class PartnerIngestTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite_partners")
        self.org = Organization.objects.create(ubn=UBN, name="財團法人均一平台教育基金會", website=SITE, has_data=True)

    def api(self):
        return self.client.get(f"/api/orgs/{UBN}").json()

    def test_published_directly_with_ai_label(self):
        self.assertTrue(self.source.auto_approve)
        run = run_source(self.source, items=[item([partner()])])
        self.assertEqual((run.created, run.applied, run.pending), (1, 1, 0))
        got = self.api()["partners"]
        self.assertEqual(got["label"], "AI 從組織公開資料整理")
        p = got["partners"][0]
        self.assertEqual((p["name"], p["original_names"], p["kind_label"], p["relations"]),
                         ("台灣積體電路製造股份有限公司", ["台積電"], "企業", ["合作"]))
        self.assertEqual(p["sources"], [{"url": PAGE, "kind": "page", "title": ""}])

    def test_partner_without_amount_is_not_a_donation(self):
        before = self.api()
        run_source(self.source, items=[item([partner()])])
        self.assertEqual(Donation.objects.count(), 0)
        after = self.api()
        self.assertEqual(after["donations"], before["donations"])
        self.assertEqual(after["corporate_donors"], before["corporate_donors"])
        self.assertIsNone(after["partners"]["partners"][0]["donor_id"])  # 沒有捐款就沒有捐款人頁，不給連結
        self.assertEqual(self.client.get("/api/donors?q=台積").json()["results"], [])

    def test_amount_with_year_counts_once(self):
        row = partner(name="台積電文教基金會", matched="財團法人台積電文教基金會", ubn="11111111", kind="group",
                      relation="donor", year=THIS_YEAR, amount=5_000_000, amount_text="500 萬元", via="站上組織")
        Organization.objects.create(ubn="11111111", name="財團法人台積電文教基金會")
        run_source(self.source, items=[item([row])])
        # 年報也寫了同一筆：不另算
        run_source(self.source, items=[item([row], url=REPORT, kind="document", title="113 年年報")])
        self.assertEqual(Donation.objects.count(), 1)
        d = Donation.objects.get()
        self.assertEqual((d.amount, d.year, d.donor.kind), (5_000_000, THIS_YEAR - 1911, "group"))
        p = self.api()["partners"]["partners"][0]
        self.assertEqual(p["org_ubn"], "11111111")
        self.assertEqual(p["donor_id"], d.donor_id)
        self.assertEqual(len(p["sources"]), 2)
        self.assertEqual([a["same_as_other"] for a in p["amounts"]], [False, True])
        self.assertEqual(self.api()["corporate_donors"][0]["total"], 5_000_000)

    def test_same_donation_from_other_source_not_counted_again(self):
        donor = Donor.objects.create(name="台灣積體電路製造股份有限公司", kind="company", ubn="22099131")
        Donation.objects.create(organization=self.org, donor=donor, amount=1_000_000, donated_on=date(THIS_YEAR, 3, 1),
                                source_name="企業捐贈公告", external_id="x")
        run_source(self.source, items=[item([partner(year=THIS_YEAR, amount=1_000_000, amount_text="100 萬元")])])
        self.assertEqual(Donation.objects.count(), 1)
        p = OrgPartner.objects.get()
        self.assertTrue(p.same_as_other)
        self.assertEqual(p.donation.source_name, "企業捐贈公告")
        self.assertEqual(p.donor_id, donor.id)  # 同統編用同一位

    def test_amount_without_year_not_counted(self):
        run_source(self.source, items=[item([partner(amount=200_000, amount_text="20 萬元")])])
        self.assertEqual(Donation.objects.count(), 0)
        self.assertFalse(self.api()["partners"]["partners"][0]["amounts"][0]["counted"])

    def test_refetch_replaces_and_removes_stale_donation(self):
        run_source(self.source, items=[item([partner(year=THIS_YEAR, amount=1_000_000, amount_text="100 萬元")])])
        self.assertEqual(Donation.objects.count(), 1)
        run_source(self.source, items=[item([partner(name="好鄰居股份有限公司", matched="好鄰居股份有限公司", ubn="22222222")],
                                            text_hash="h2")])
        self.assertEqual(list(OrgPartner.objects.values_list("display_name", flat=True)), ["好鄰居股份有限公司"])
        self.assertEqual(Donation.objects.count(), 0)

    def test_admin_edits_and_hidden_kept(self):
        run_source(self.source, items=[item([partner(), partner(name="好鄰居", matched="好鄰居股份有限公司", ubn="22222222")])])
        OrgPartner.objects.filter(ubn="22099131").update(locked=True, relation="sponsor")
        OrgPartner.objects.filter(ubn="22222222").update(hidden=True)
        run_source(self.source, items=[item([partner(), partner(name="好鄰居", matched="好鄰居股份有限公司", ubn="22222222")],
                                            text_hash="h2")])
        self.assertEqual(OrgPartner.objects.count(), 2)
        self.assertEqual(OrgPartner.objects.get(ubn="22099131").relation, "sponsor")
        names = [p["name"] for p in self.api()["partners"]["partners"]]
        self.assertEqual(names, ["台灣積體電路製造股份有限公司"])  # 下架的不出現

    def test_hidden_donor_not_shown(self):
        Donor.objects.create(name="台灣積體電路製造股份有限公司", kind="company", ubn="22099131", hidden=True)
        run_source(self.source, items=[item([partner()])])
        self.assertIsNone(self.api()["partners"])

    def test_old_years_not_shown(self):
        run_source(self.source, items=[item([partner(year=2010)])])
        self.assertIsNone(self.api()["partners"])

    def test_unmatched_names_stay_in_backend(self):
        run_source(self.source, items=[item([], unmatched=["阿土伯咖啡工作室"])])
        self.assertEqual(OrgPartner.objects.count(), 0)
        self.assertIsNone(self.api()["partners"])
        self.assertEqual(CrawlRecord.objects.get().payload["unmatched"], ["阿土伯咖啡工作室"])

    def test_donor_page_lists_supported_orgs(self):
        run_source(self.source, items=[item([partner(year=THIS_YEAR, amount=1_000_000, amount_text="100 萬元")])])
        donor = Donor.objects.get(ubn="22099131")
        got = self.client.get(f"/api/donors/{donor.id}").json()
        self.assertEqual(got["partner_orgs"][0]["ubn"], UBN)
        self.assertEqual(got["partner_orgs"][0]["label"], "AI 從組織公開資料整理")
        self.assertEqual(got["partner_orgs"][0]["years"], [THIS_YEAR - 1911])


class NoPersonTests(TestCase):
    """個人姓名：從爬蟲到資料庫都不產生任何紀錄。"""

    def test_person_names_never_stored(self):
        Organization.objects.create(ubn=UBN, name="財團法人均一平台教育基金會", website=SITE, has_data=True)
        Donor.objects.create(name="王小明", kind="individual")  # 清冊上剛好有同名的大額個人
        src = partners.Source(PAGE, "企業夥伴\n台積電\n感謝王小明先生、陳美麗女士、善心人士")
        raw = {"partners": [
            {"name": n, "relation": "捐贈", "year": "", "amount_text": "", "quote": "", "page_url": PAGE}
            for n in ("台積電", "王小明", "陳美麗", "善心人士")]}

        class Ext:
            model = "fake"

            def __call__(self, name, sources):
                return raw

        resolve = {"台積電": {"kind": "company", "ubn": "22099131", "name": "台灣積體電路製造股份有限公司", "via": "x"}}.get
        with mock.patch.object(partners, "discover_pages", return_value=[src]):
            items = list(partners.fetch(object(), partner_targets=[(UBN, "均一", SITE, [])], partner_extractor=Ext(),
                                        partner_resolver=resolve))
        run_source(CrawlerSource.objects.get(key="orgsite_partners"), items=items)
        stored = repr(list(CrawlRecord.objects.values_list("payload", flat=True))) + repr(
            list(OrgPartner.objects.values_list("name", "display_name")))
        for person in ("王小明", "陳美麗", "善心人士"):
            self.assertNotIn(person, stored)
        self.assertEqual(OrgPartner.objects.count(), 1)
        self.assertFalse(Donation.objects.exists())


class PartnerTargetTests(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="orgsite_partners")

    def test_targets_site_or_reports_and_records_check(self):
        a = Organization.objects.create(ubn="11111111", name="甲", website=SITE, has_data=True)
        b = Organization.objects.create(ubn="22222222", name="乙", has_data=True)
        Organization.objects.create(ubn="33333333", name="丙", has_data=True)  # 沒官網也沒報告
        Organization.objects.filter(ubn__in=["11111111", "22222222", "33333333"]).update(has_data=True)
        Organization.objects.create(ubn="44444444", name="丁", website=SITE)    # 沒資料
        OrgDocument.objects.create(organization=b, year=113, kind="annual", title="113 年年報", url=REPORT)
        OrgDocument.objects.create(organization=b, year=112, kind="financial", title="財報", url=SITE + "f.pdf")
        OrgDocument.objects.create(organization=a, year=113, kind="work", title="成果網頁", url=SITE + "result")
        got = {t[0]: t for t in partner_targets.targets()}
        self.assertEqual(set(got), {"11111111", "22222222"})
        self.assertEqual(got["11111111"][3], [])  # 網頁形式的成果報告不讀
        self.assertEqual(got["22222222"][2], "")
        self.assertEqual(got["22222222"][3], [partners.Doc(REPORT, "113 年年報", 113)])
        self.assertEqual(OrgPartnerCheck.objects.count(), 2)

    def test_resolver_uses_orgs_listed_companies_and_public_donors(self):
        Organization.objects.create(ubn="11111111", name="財團法人台積電文教基金會")
        CompanyESG.objects.create(market="sii", code="2330", name="台灣積體電路製造股份有限公司", short_name="台積電",
                                  ubn="22099131", report_year=113)
        Donor.objects.create(name="好鄰居股份有限公司", kind="company", ubn="22222222")
        Donor.objects.create(name="王大同", kind="individual")
        resolve = partner_targets.resolver()
        self.assertEqual(resolve("財團法人臺積電文教基金會")["ubn"], "11111111")
        self.assertEqual(resolve("台積電")["name"], "台灣積體電路製造股份有限公司")
        self.assertEqual(resolve("好鄰居(股)公司")["ubn"], "22222222")
        self.assertIsNone(resolve("王大同"))
        self.assertIsNone(resolve("沒聽過有限公司"))

    def test_seen_by_org_and_url(self):
        run_source(self.source, items=[item([partner()]), item([], url=REPORT, kind="document", text_hash="")])
        self.assertEqual(partner_targets.seen(self.source), {UBN: {PAGE: "h1", REPORT: ""}})

    @override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN="")
    def test_no_token_only_counts_skipped(self):
        Organization.objects.create(ubn=UBN, name="甲", website=SITE)
        Organization.objects.filter(ubn=UBN).update(has_data=True)  # 沒有資料時存檔會被重算成 False
        with mock.patch("npofile_crawler.partners.discover_pages") as discover:
            run = run_source(self.source, client=object())
        discover.assert_not_called()
        self.assertIn("跳過 1 家", run.note, (run.status, run.error))

    @override_settings(CLAUDE_CODE_OAUTH_TOKEN="x", FINANCIAL_EXTRACT_CLI="no-such-claude-cli")
    def test_token_without_cli_gives_no_extractor(self):
        self.assertIsNone(partner_targets.extractor())

    def test_weekly_only_and_own_slot(self):
        self.assertEqual(self.source.max_minutes, 90)
        CrawlerSource.objects.exclude(key="orgsite_partners").update(enabled=False)
        with mock.patch("crawling.management.commands.crawl.run_source") as run:
            call_command("crawl", "all")
        run.assert_not_called()
        root = Path(__file__).resolve().parents[3]
        found = [root / n for n in ("deploy/crontab", "docker/crontab") if (root / n).exists()]
        if not found:
            self.skipTest("這個環境沒有排程檔")
        for path in found:
            lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
            slot = {ln.split()[1]: ln for ln in lines if " * * 0 " in ln}
            mine = next(ln for ln in lines if "crawl orgsite_partners" in ln)
            self.assertEqual(mine.split()[:5], ["30", "13", "*", "*", "0"], str(path))
            # 理念 07:00 最多 180 分鐘（到 10:00）、成果 11:00 最多 90 分鐘（到 12:30）：13:30 不重疊
            self.assertIn("crawl orgsite_mission", slot["7"])
            self.assertIn("crawl orgsite_impact", slot["11"])
