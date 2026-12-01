"""清冊網址（LK-111）：後台維護、爬蟲只看啟用的網址、同一份檔官網收過的不重複、前台不出現。"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from npofile_crawler import annual_donors
from npofile_crawler.items import Item
from npofile_crawler.sources import SOURCES
from rest_framework.test import APIClient

from crawling.ingest import run_source
from crawling.models import CrawlerSource
from orgs import period
from orgs.models import AnnualDonorList, Donation, DonorListUrl, Organization

GIVER = "80917638"
TAKER = "00000022"
FILE = "https://www.giver.example.org/files/113pay.pdf"


def pay_list(url=FILE):
    raw = [annual_donors.RawRow("財團法人範例兒童福利基金會", 500000), annual_donors.RawRow("王小明 獎學金", 20000)]
    y = period.today().year - 1911 - 1
    return Item("annual_list", GIVER, {
        "year": y, "direction": "pay", "title": f"{y}年支付獎助、捐贈名單清冊", "url": url,
        "found_on": "https://www.giver.example.org/about/credit", "format": "pdf", "scanned": False,
        **annual_donors.summarize("pay", raw),
    }, source_url=url, external_id=url[-20:])


class DonorListUrlTests(TestCase):
    def setUp(self):
        self.giver = Organization.objects.create(ubn=GIVER, name="財團法人範例銀行公益慈善基金會")
        self.taker = Organization.objects.create(ubn=TAKER, name="財團法人範例兒童福利基金會")

    def test_crawler_gets_active_urls_only(self):
        DonorListUrl.objects.create(organization=self.giver, url="https://www.giver.example.org/about/credit")
        DonorListUrl.objects.create(organization=self.giver, url="https://old.example.org/list", active=False)
        source = CrawlerSource.objects.get(key="donor_list_urls")
        seen = {}

        def fake_fetch(client, limit=None, since_roc=None, list_urls=(), have=()):
            seen["urls"] = list(list_urls)
            return iter(())

        original = SOURCES["donor_list_urls"]
        SOURCES["donor_list_urls"] = original.__class__(**{**original.__dict__, "fetch": fake_fetch})
        try:
            run_source(source, client=object())
        finally:
            SOURCES["donor_list_urls"] = original
        self.assertEqual(seen["urls"], [(GIVER, "https://www.giver.example.org/about/credit")])

    def test_same_file_from_orgsite_and_list_url_not_doubled(self):
        """W1：富邦這類官網爬蟲已收過的檔，清冊網址又收一次（同一個檔案網址）→ 同一份清冊、捐款不重複。"""
        run_source(CrawlerSource.objects.get(key="orgsite"), items=[pay_list()])
        run_source(CrawlerSource.objects.get(key="donor_list_urls"), items=[pay_list()])
        self.assertEqual(AnnualDonorList.objects.count(), 1)
        counted = Donation.objects.filter(period.donation_q(), organization=self.taker)
        self.assertEqual(list(counted.values_list("amount", flat=True)), [500000])
        self.assertFalse(Donation.objects.filter(donor_name__contains="王小明").exists())  # 個人受獎助者不留

    def test_admin_org_page_saves_with_list_urls_inline(self):
        """W2：後台組織編輯頁多了「清冊網址」，照常存檔；新增的網址存得進去。"""
        admin = get_user_model().objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(admin)
        url = reverse("admin:orgs_organization_change", args=[self.giver.pk])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "清冊網址")
        form = page.context["adminform"].form
        data = {k: v for k, v in form.initial.items() if v is not None and not isinstance(v, (list, dict))}
        for formset in page.context["inline_admin_formsets"]:
            fs = formset.formset
            prefix = fs.prefix
            data.update({f"{prefix}-TOTAL_FORMS": "0", f"{prefix}-INITIAL_FORMS": "0"})
            if fs.model is DonorListUrl:
                data.update({f"{prefix}-TOTAL_FORMS": "1", f"{prefix}-0-url": "https://www.giver.example.org/about/credit",
                             f"{prefix}-0-note": "每年一份", f"{prefix}-0-active": "on"})
        data["source_links"] = "[]"
        data["locked_fields"] = "[]"
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302, getattr(resp, "context", None) and resp.context["errors"])
        self.assertEqual(list(DonorListUrl.objects.values_list("url", "note")),
                         [("https://www.giver.example.org/about/credit", "每年一份")])

    def test_list_urls_never_in_public_api(self):
        DonorListUrl.objects.create(organization=self.giver, url="https://www.giver.example.org/about/credit")
        resp = APIClient().get(f"/api/orgs/{GIVER}")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("about/credit", resp.content.decode())
