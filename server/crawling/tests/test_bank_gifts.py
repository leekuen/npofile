"""LK-112：銀行官網捐贈揭露 → 企業捐贈紀錄；揭露頁清單只在後台。"""

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from npofile_crawler import bank_gifts, corporate_gifts
from npofile_crawler.items import Item

from crawling import bank_targets
from crawling.ingest import run_source
from crawling.models import BankDisclosurePage, CrawlerSource, CrawlRecord
from orgs import period
from orgs.models import Donation, Organization

ORG = "00000112"
BANK = "範例商業銀行股份有限公司"


def bank_item(amount=1_000_000, start=None, end=None, ext="b1", amount_text="", recipient="財團法人範例公益基金會", ubn=ORG):
    end = end or period.today() - timedelta(days=10)
    start = start or date(end.year, 1, 1)
    return Item("gift", ubn, {
        "recipient": recipient, "party": False, "donor_name": BANK, "company_code": "", "company_short": "",
        "subsidiary": "", "donor_ubn": "", "donated_on": end, "amount": amount, "amount_text": amount_text,
        "purpose": f"期間：{start.year} 年（頁面沒有逐筆日期，日期記為期間最後一天）", "relation": "", "subject": "",
        "category": "", "note": "", "period_start": start, "period_end": end, "period_label": f"{start.year} 年",
        "donation_key": ext,
    }, source_url="https://bank.example/donations", external_id=ext)


class BankGiftTests(TestCase):
    def setUp(self):
        self.src = CrawlerSource.objects.get(key="bank_donations")
        self.org = Organization.objects.create(ubn=ORG, name="財團法人範例公益基金會")

    def counted(self):
        return Donation.objects.filter(period.donation_q(), organization=self.org)

    def test_period_gift_becomes_company_donation_with_period_note(self):
        run = run_source(self.src, items=[bank_item()])
        self.assertEqual(run.applied, 1)
        d = self.counted().get()
        self.assertEqual((d.amount, d.donor.name, d.donor.kind), (1_000_000, BANK, "company"))
        self.assertTrue(d.purpose.startswith("期間："))
        self.assertEqual(d.source_name, bank_gifts.SOURCE_NAME)

    def test_cumulative_update_replaces_not_duplicates(self):
        today = period.today()
        run_source(self.src, items=[bank_item(1_000_000, end=today - timedelta(days=40))])
        run_source(self.src, items=[bank_item(1_500_000, end=today - timedelta(days=5))])
        d = self.counted().get()
        self.assertEqual((d.amount, d.donated_on), (1_500_000, today - timedelta(days=5)))

    def test_in_kind_amount_blank_item_in_note(self):
        run_source(self.src, items=[bank_item(None, amount_text="61件辦公傢俱")])
        d = self.counted().get()
        self.assertEqual((d.amount, d.amount_note), (0, "61件辦公傢俱"))

    def test_same_gift_from_mops_in_period_counts_once(self):
        on = period.today() - timedelta(days=20)
        mops = Item("gift", ORG, {
            "recipient": "財團法人範例公益基金會", "party": False, "donor_name": BANK, "company_code": "", "company_short": "",
            "subsidiary": BANK, "donor_ubn": "", "donated_on": on, "amount": 1_000_000, "amount_text": "", "purpose": "",
            "relation": "關係人", "subject": "", "category": "", "note": "",
        }, source_url=corporate_gifts.MOPS_PAGE, external_id="m1")
        run_source(CrawlerSource.objects.get(key="mops_donations"), items=[mops])
        run_source(self.src, items=[bank_item(1_000_000, end=on + timedelta(days=5))])
        self.assertEqual(self.counted().count(), 1)
        self.assertIn("已經從", CrawlRecord.objects.get(source=self.src).review_note)

    def test_unmatched_goes_to_review_queue(self):
        run = run_source(self.src, items=[bank_item(recipient="某某球隊", ubn="", ext="b9")])
        self.assertEqual((run.applied, run.pending), (0, 1))
        self.assertFalse(Donation.objects.exists())


class BankPagesTests(TestCase):
    def test_seeded_list_and_enabled_pages(self):
        self.assertGreaterEqual(BankDisclosurePage.objects.count(), 38)
        enabled = {p["parser"] for p in bank_targets.pages()}
        self.assertTrue({"sc", "feib", "dbs"} <= enabled)
        self.assertNotIn("exim", enabled)  # 公股補捐助格式改由 LK-109 收（使用者 2026-12-01）
        self.assertNotIn("ctbc", enabled)  # 列表頁有機器人驗證：不收（使用者 2026-12-01）
        self.assertNotIn("cathay", enabled)  # 防火牆擋爬蟲識別：不啟用

    def test_admin_only(self):
        url = "/admin/crawling/bankdisclosurepage/"
        self.assertEqual(self.client.get(url).status_code, 302)  # 沒登入：導去登入頁
        staff = get_user_model().objects.create_superuser("admin112", "a@example.com", "pw-112-test")
        self.client.force_login(staff)
        self.assertContains(self.client.get(url), "渣打國際商業銀行")

    def test_run_note_counts(self):
        stats = bank_gifts.Stats(fetched_banks=2, rows=7, dropped_political=1, skipped=["某銀行：機器人驗證頁"])
        note = bank_targets.run_note({"bank_stats": stats})
        self.assertIn("讀了 2 家、收 7 筆", note)
        self.assertIn("政黨／參選人 1 筆", note)
        self.assertIn("機器人驗證頁", note)
