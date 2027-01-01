"""LK-357：母公司代子公司發的捐贈公告算在子公司；規則改了之後重讀舊公告，不能多出一筆。名稱都是虛構的。"""

from datetime import date
from unittest import mock

from django.test import TestCase
from npofile_crawler import corporate_gifts as g
from npofile_crawler.items import Item

from crawling import ingest
from crawling.ingest import apply_records, rematch_pending_gifts, run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs import annual_lists, corrections
from orgs.models import CompanyESG, DedupeSwitch, Donation, DonationCorrection, Donor, Organization

from .test_corporate_gifts import ORG, recent

NAME = "財團法人範例慈善基金會"
BANK, BILLS = "範例銀行股份有限公司", "範例票券股份有限公司"


def notice(sub=BANK, *, old=False, amount=1_000_000, on: date | None = None, relation="關係人", ubn=ORG, subject=None):
    """一則代子公司公告。old：照以前的規則判讀（認不得子公司，算在母公司）。"""
    if subject is None:
        subject = f"代本公司之子公司{sub}公告其董事會 通過對{NAME}之捐贈案"
    on = on or recent()
    with mock.patch.object(g, "subsidiary_name", return_value="") if old else mock.patch.object(
            g, "subsidiary_name", wraps=g.subsidiary_name):
        gift = {
            "company_code": "2327", "company_short": "範例金", "market": "sii", "subsidiary": g.subsidiary_name(subject),
            "subject": subject, "spoke_on": on.strftime("%Y%m%d"), "clause": "", "fact_on": "", "purpose": "推展公益",
            "amount_text": f"新台幣{amount:,}元", "recipient": NAME, "relation": relation,
        }
    item = next(g.mops_items([gift], g.OrgMatcher([(ORG, NAME)]), on))
    return item if ubn else Item(item.kind, "", item.data, source_url=item.source_url, external_id=item.external_id)


class Base(TestCase):
    def setUp(self):
        self.source = CrawlerSource.objects.get(key="mops_donations")
        self.org = Organization.objects.create(ubn=ORG, name=NAME)
        CompanyESG.objects.create(market="listed", code="2327", name="範例金融控股股份有限公司", short_name="範例金",
                                  ubn="12345678", report_year=113)
        DedupeSwitch.objects.update_or_create(pk=1, defaults={"enabled": True})

    def read(self, *items):
        return run_source(self.source, items=list(items))

    def read_old(self, *items):
        """用以前的規則收進來：認不得子公司。"""
        with mock.patch.object(g, "subsidiary_name", return_value=""):
            return self.read(*items)

    def gifts(self):
        return sorted(Donation.objects.values_list("donor__name", "amount"))


class NewNoticeTests(Base):
    def test_new_notice_goes_to_the_subsidiary(self):
        self.read(notice())
        self.assertEqual(self.gifts(), [(BANK, 1_000_000)])
        self.read(notice())
        self.assertEqual(self.gifts(), [(BANK, 1_000_000)])

    def test_two_subsidiaries_same_day_same_amount_are_two_gifts(self):
        self.read(notice(BANK), notice(BILLS))
        self.assertEqual(self.gifts(), [(BILLS, 1_000_000), (BANK, 1_000_000)])

    def test_waiting_notice_is_read_again_when_it_is_approved(self):
        """審核清單裡、以前認不得子公司的：之後對到組織上架時，直接算在子公司。"""
        self.read_old(notice(old=True, ubn=""))
        self.assertEqual(rematch_pending_gifts(), (1, 1))
        self.assertEqual(self.gifts(), [(BANK, 1_000_000)])


class OldNoticeTests(Base):
    """規則改之前就收進來、算在母公司名下的。"""

    def setUp(self):
        super().setUp()
        self.read_old(notice(old=True))
        self.want = [("範例金融控股股份有限公司", 1_000_000)]
        self.assertEqual(self.gifts(), self.want)

    def test_reading_the_same_notice_again_changes_nothing(self):
        run = self.read(notice())
        self.assertEqual((run.created, self.gifts()), (0, self.want))

    def test_rejected_notice_does_not_come_back_for_review(self):
        self.read_old(notice(BILLS, old=True, ubn=""))
        CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING).update(status=CrawlRecord.Status.REJECTED)
        run = self.read(notice(BILLS, ubn=""))
        self.assertEqual((run.created, CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING).count()), (0, 0))

    def test_reissued_with_small_changes_is_not_counted_twice(self):
        """更正重發、內容差幾個字：不是同一份內容，但還是同一筆捐款。"""
        self.read(notice(relation="實質關係人"))
        self.assertEqual(self.gifts(), self.want)
        rec = CrawlRecord.objects.order_by("-id").first()
        self.assertIn("捐款更正", rec.review_note)

    def test_name_read_differently_by_the_old_rule(self):
        """以前把「補公告」的補字也認進公司名稱：重讀時不能多出正確名稱的那一筆。"""
        subject = f"代重要子公司{BILLS}補公告對關係人之捐贈事宜"
        with mock.patch.object(g, "subsidiary_name", return_value=f"{BILLS}補"):
            self.read(notice(subject=subject, amount=5))
        self.read(notice(subject=subject, amount=5, relation="實質關係人"))
        self.assertEqual(Donation.objects.filter(amount=5).count(), 1)

    def test_old_record_applied_again_stays_where_it_was(self):
        apply_records(list(CrawlRecord.objects.all()), CrawlRecord.Status.APPROVED)
        self.assertEqual(self.gifts(), self.want)

    def test_parents_own_gift_does_not_hide_the_subsidiarys(self):
        """母公司自己也公告同一天、同金額：那是另一筆。"""
        Donation.objects.all().delete()
        CrawlRecord.objects.all().delete()
        self.read_old(notice(old=True, subject="公告本公司董事會通過捐贈"))
        self.read(notice())
        self.assertEqual(self.gifts(), [("範例金融控股股份有限公司", 1_000_000), (BANK, 1_000_000)])

    def correct(self):
        d = Donation.objects.get(donor__name="範例金融控股股份有限公司")
        bank = Donor.objects.create(name=BANK, name_key=BANK, kind="company")
        c = DonationCorrection(organization=self.org, from_donor=d.donor, to_donor=bank, donated_on=d.donated_on, amount=d.amount,
                               source_name=d.source_name, reason="公告寫明", action=DonationCorrection.Action.DONOR)
        corrections.apply(c)
        annual_lists.mark_duplicates({self.org.pk})
        return c

    def test_corrected_gift_survives_every_kind_of_reread(self):
        c = self.correct()
        want = [(BANK, 1_000_000)]
        self.assertEqual(self.gifts(), want)
        self.read(notice())
        self.read(notice(relation="實質關係人"))
        apply_records(list(CrawlRecord.objects.all()), CrawlRecord.Status.APPROVED)
        self.assertEqual(self.gifts(), want)
        corrections.undo(c)
        self.read(notice(relation="法人董事"))
        self.assertEqual(self.gifts(), self.want)

    def test_even_if_every_record_is_read_as_new(self):
        """拿掉「收過的公告」那一層，第二層也要擋得住。"""
        with mock.patch.object(ingest, "_read_announcements", return_value=set()):
            self.read(notice())
        self.assertEqual(self.gifts(), self.want)
