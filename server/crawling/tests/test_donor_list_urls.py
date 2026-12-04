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

        def fake_fetch(client, limit=None, since_roc=None, list_urls=(), have=(), have_ubns=None):
            seen["urls"] = list(list_urls)
            return iter(())

        original = SOURCES["donor_list_urls"]
        SOURCES["donor_list_urls"] = original.__class__(**{**original.__dict__, "fetch": fake_fetch})
        try:
            run_source(source, client=object())
        finally:
            SOURCES["donor_list_urls"] = original
        self.assertEqual(seen["urls"], [(GIVER, "https://www.giver.example.org/about/credit", "")])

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


class SiteReaderTests(TestCase):
    """LK-124：清冊網址的站別讀法。"""

    def setUp(self):
        self.giver = Organization.objects.create(ubn=GIVER, name="財團法人範例銀行公益慈善基金會")
        self.taker = Organization.objects.create(ubn=TAKER, name="財團法人範例兒童福利基金會")
        self.sibling = Organization.objects.create(ubn="00000033", name="財團法人範例志工基金會")

    def test_reader_choices_match_crawler(self):
        from npofile_crawler import donor_list_sites

        from orgs.models import READER_CHOICES
        self.assertEqual([k for k, _ in READER_CHOICES], list(donor_list_sites.READERS))

    def test_crawler_gets_reader(self):
        DonorListUrl.objects.create(organization=self.giver, url="https://www.giver.example.org/about/credit",
                                    reader="cathay")
        seen = {}

        def fake_fetch(client, limit=None, since_roc=None, list_urls=(), have=(), have_ubns=None):
            seen["urls"] = list(list_urls)
            return iter(())

        original = SOURCES["donor_list_urls"]
        SOURCES["donor_list_urls"] = original.__class__(**{**original.__dict__, "fetch": fake_fetch})
        try:
            run_source(CrawlerSource.objects.get(key="donor_list_urls"), client=object())
        finally:
            SOURCES["donor_list_urls"] = original
        self.assertEqual(seen["urls"], [(GIVER, "https://www.giver.example.org/about/credit", "cathay")])

    def test_site_reader_takes_file_away_from_sibling_org(self):
        """W2：玉山志工與玉山文教共用一頁，官網爬蟲把文教的清冊記在志工名下；站別讀法讀到同一份檔記回文教，
        志工名下那一份拿掉，受捐組織的捐款不會變兩倍。"""
        wrong = pay_list()
        wrong.ubn = self.sibling.ubn
        run_source(CrawlerSource.objects.get(key="orgsite"), items=[wrong])
        self.assertEqual(Donation.objects.filter(organization=self.taker).count(), 1)
        right = pay_list()
        right.data["reader"] = "esun"
        run_source(CrawlerSource.objects.get(key="donor_list_urls"), items=[right])
        self.assertEqual(list(AnnualDonorList.objects.values_list("organization__ubn", flat=True)), [GIVER])
        counted = Donation.objects.filter(period.donation_q(), organization=self.taker)
        self.assertEqual(list(counted.values_list("donor_name", "amount")), [(self.giver.name, 500000)])

    def test_file_already_fetched_under_sibling_is_moved_by_site_reader(self):
        """LK-124 修正（正式站玉山文教 0 份）：清冊網址先用通用讀法把文教的檔記在志工名下（同來源收過），
        文教設了站別讀法後，這份檔不算收過、重新讀並改記文教；志工名下不留、受捐組織的捐款不變兩倍；再跑一次不重複。"""
        from npofile_crawler import orgsite

        source = CrawlerSource.objects.get(key="donor_list_urls")
        wrong = pay_list()
        wrong.ubn = self.sibling.ubn
        wrong.external_id = orgsite.url_id(FILE)
        run_source(source, items=[wrong])  # 12-01：通用讀法記在志工名下
        self.assertEqual(list(AnnualDonorList.objects.values_list("organization__ubn", flat=True)), [self.sibling.ubn])
        DonorListUrl.objects.create(organization=self.giver, url="https://www.giver.example.org/about/credit", reader="esun")
        seen = []

        def fake_fetch(client, limit=None, since_roc=None, list_urls=(), have=(), have_ubns=None):
            seen.append(have_ubns)
            for ubn, _url, reader in list_urls:
                uid = orgsite.url_id(FILE)
                if uid in have and ubn in (have_ubns or {}).get(uid, ()):
                    continue
                item = pay_list()
                item.ubn, item.external_id = ubn, uid
                item.data["reader"] = reader
                yield item

        original = SOURCES["donor_list_urls"]
        SOURCES["donor_list_urls"] = original.__class__(**{**original.__dict__, "fetch": fake_fetch})
        try:
            run_source(source, client=object())
            run_source(source, client=object())  # 再跑一次：已在文教名下，不再讀
        finally:
            SOURCES["donor_list_urls"] = original
        self.assertEqual(seen[0], {orgsite.url_id(FILE): {self.sibling.ubn}})
        self.assertEqual(seen[1], {orgsite.url_id(FILE): {self.sibling.ubn, GIVER}})
        self.assertEqual(list(AnnualDonorList.objects.values_list("organization__ubn", flat=True)), [GIVER])
        counted = Donation.objects.filter(period.donation_q(), organization=self.taker)
        self.assertEqual(list(counted.values_list("donor_name", "amount")), [(self.giver.name, 500000)])

    def test_file_read_before_reader_was_set_is_read_again(self):
        """LK-111 正式站聯徵中心 0 筆：同一個組織的檔先用通用讀法收過（0 筆），之後設了站別讀法，
        這份檔不算收過、用新讀法重讀一次；讀過之後再跑就不再下載。"""
        from npofile_crawler import orgsite

        source = CrawlerSource.objects.get(key="donor_list_urls")
        uid = orgsite.url_id(FILE)
        first = pay_list()
        first.external_id = uid
        run_source(source, items=[first])  # 通用讀法收過（payload 沒有 reader）
        DonorListUrl.objects.create(organization=self.giver, url="https://www.giver.example.org/about/credit", reader="jcic")
        seen = []

        def fake_fetch(client, limit=None, since_roc=None, list_urls=(), have=(), have_ubns=None):
            seen.append(uid in set(have))
            for ubn, _url, reader in list_urls:
                if uid in have:
                    continue
                item = pay_list()
                item.ubn, item.external_id = ubn, uid
                item.data["reader"] = reader
                yield item

        original = SOURCES["donor_list_urls"]
        SOURCES["donor_list_urls"] = original.__class__(**{**original.__dict__, "fetch": fake_fetch})
        try:
            run_source(source, client=object())
            run_source(source, client=object())
        finally:
            SOURCES["donor_list_urls"] = original
        self.assertEqual(seen, [False, True])
        self.assertEqual(AnnualDonorList.objects.count(), 1)

    def test_generic_reader_leaves_sibling_org_alone(self):
        """沒有站別讀法（通用讀法）時照 LK-111：不動別的組織名下的清冊。"""
        wrong = pay_list()
        wrong.ubn = self.sibling.ubn
        run_source(CrawlerSource.objects.get(key="orgsite"), items=[wrong])
        run_source(CrawlerSource.objects.get(key="donor_list_urls"), items=[pay_list()])
        self.assertEqual(AnnualDonorList.objects.count(), 2)

    def test_admin_add_then_change_reader(self):
        """W3：後台組織編輯頁的「清冊網址」新增一列（選讀法）、再修改一次讀法，照常存檔。"""
        admin = get_user_model().objects.create_superuser("admin", "a@example.org", "pw")
        self.client.force_login(admin)
        url = reverse("admin:orgs_organization_change", args=[self.giver.pk])

        def post(rows, initial):
            page = self.client.get(url)
            form = page.context["adminform"].form
            data = {k: v for k, v in form.initial.items() if v is not None and not isinstance(v, (list, dict))}
            for formset in page.context["inline_admin_formsets"]:
                fs = formset.formset
                data.update({f"{fs.prefix}-TOTAL_FORMS": "0", f"{fs.prefix}-INITIAL_FORMS": "0"})
                if fs.model is DonorListUrl:
                    data.update({f"{fs.prefix}-TOTAL_FORMS": str(len(rows)), f"{fs.prefix}-INITIAL_FORMS": str(initial)})
                    for i, row in enumerate(rows):
                        data.update({f"{fs.prefix}-{i}-{k}": v for k, v in row.items()})
            data["source_links"] = "[]"
            data["locked_fields"] = "[]"
            resp = self.client.post(url, data)
            self.assertEqual(resp.status_code, 302, getattr(resp, "context", None) and resp.context["errors"])

        post([{"url": "https://fund.example.org/About/public.aspx", "reader": "cathay", "note": "", "active": "on"}], 0)
        row = DonorListUrl.objects.get()
        self.assertEqual(row.reader, "cathay")
        post([{"id": str(row.pk), "organization": str(self.giver.pk), "url": row.url, "reader": "",
               "note": "改回通用", "active": "on"}], 1)
        self.assertEqual(list(DonorListUrl.objects.values_list("reader", "note")), [("", "改回通用")])
