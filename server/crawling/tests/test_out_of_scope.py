"""LK-64：對不上組織、對象不在收錄範圍的裁罰與企業捐贈自動退回；資料留著，之後站上有同名組織時重新比對拿回來。"""

from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from crawling import ingest, out_of_scope
from crawling.ingest import rematch_pending, run_source
from crawling.models import CrawlerSource, CrawlRecord
from orgs.models import Organization

from .test_corporate_gifts import mops
from .test_rematch_pending import penalty


class CategoryTests(SimpleTestCase):
    def test_out_of_scope_categories(self):
        cases = {
            "屏東縣滿州鄉長樂社區發展協會": "社區發展協會（財政部名冊沒有統編）",
            "花蓮縣玉里鎮高寮社區發展恊會": "社區發展協會（財政部名冊沒有統編）",
            "社團法人南投縣竹山鎮富州社區發展協會": "社區發展協會（財政部名冊沒有統編）",
            "國立臺灣大學": "公立學校",
            "臺北市士林區天母國民小學": "公立學校",
            "新竹縣立北埔國民中學": "公立學校",
            "國立屏東科技大學401專戶": "公立學校",
            "臺東縣政府": "政府機關與專戶",
            "衛生福利部賑災專戶": "政府機關與專戶",
            "本公司擬透過體育署專戶捐贈台鋼雄鷹棒球隊股份有限公司 台鋼雄鷹棒球隊": "政府機關與專戶",
            "國軍退除役官兵輔導委員會高雄榮譽國民之家": "政府機關與專戶",
            "澎湖區漁會": "農會、漁會與合作社",
            "高雄市旗山區農會": "農會、漁會與合作社",
            "台鋼雄鷹棒球隊股份有限公司": "公司行號",
            "113年第11屆立法委員擬參選人陳超明先生": "參選人",
        }
        for name, label in cases.items():
            with self.subTest(name=name):
                self.assertEqual(out_of_scope.category(name), label)

    def test_in_scope_or_unclear_are_kept(self):
        for name in (
            "財團法人世新大學", "中信學校財團法人中信金融管理學院", "臺南市私立瀛海高級中學", "嘉義市私立嘉華高級中學",
            "新北市政府委託新北市婦幼發展協會辦理泰山幼獅公共托育中心(托嬰中心)",
            "有限責任臺灣伯拉罕共生照顧勞動合作社", "財團法人新光人壽慈善基金會", "台灣幼兒棒球聯盟協會",
            "中華民國產物保險商業同業公會", "東森慈善基金會", "國泰人壽保險股份有限公司企業工會",
            "兆豐金融控股股份有限公司與子公司工會", "", "N/A",
        ):
            with self.subTest(name=name):
                self.assertIsNone(out_of_scope.category(name))


class RejectTests(TestCase):
    def setUp(self):
        self.mol = CrawlerSource.objects.get(key="mol_labor")
        self.mops = CrawlerSource.objects.get(key="mops_donations")
        ingest._org_matchers.clear()

    def rec(self, ext):
        return CrawlRecord.objects.get(external_id=ext)

    def test_new_records_rejected_on_arrival(self):
        run = run_source(self.mol, items=[penalty("屏東縣滿州鄉長樂社區發展協會", "p1"), penalty("社團法人某某協會", "p2")])
        self.assertEqual(run.pending, 1)
        self.assertEqual(self.rec("p1").status, CrawlRecord.Status.REJECTED)
        self.assertEqual(self.rec("p1").review_note, "自動退回（非收錄）：社區發展協會（財政部名冊沒有統編）")
        self.assertEqual(self.rec("p2").status, CrawlRecord.Status.PENDING)
        run_source(self.mops, items=[mops("", recipient="國立臺灣大學", ext="m1")])
        self.assertEqual(self.rec("m1").review_note, "自動退回（非收錄）：公立學校")

    def test_command_handles_existing_and_leaves_admin_choices(self):
        run_source(self.mol, items=[penalty("臺東縣大武鄉尚武社區發展協會", "p1")])
        # 模擬 LK-64 上線前就在清單裡的
        CrawlRecord.objects.filter(external_id="p1").update(status=CrawlRecord.Status.PENDING, review_note="")
        run_source(self.mol, items=[penalty("花蓮縣萬榮鄉萬榮社區發展協會", "p2")])
        org = Organization.objects.create(ubn="99999999", name="財團法人別的基金會")
        CrawlRecord.objects.filter(external_id="p2").update(status=CrawlRecord.Status.PENDING, review_note="", organization=org)
        out = StringIO()
        call_command("reject_out_of_scope", "--dry-run", stdout=out)
        self.assertIn("共會退回 1 筆", out.getvalue())
        self.assertEqual(self.rec("p1").status, CrawlRecord.Status.PENDING)
        call_command("reject_out_of_scope", stdout=StringIO())
        self.assertEqual(self.rec("p1").status, CrawlRecord.Status.REJECTED)
        self.assertEqual(self.rec("p2").status, CrawlRecord.Status.PENDING)  # 管理員指定了組織的不動

    def test_rematch_brings_back_when_org_appears_but_not_manual_rejects(self):
        run_source(self.mol, items=[penalty("屏東縣滿州鄉長樂社區發展協會", "p1"), penalty("社團法人手動退回協會", "p2")])
        CrawlRecord.objects.filter(external_id="p2").update(status=CrawlRecord.Status.REJECTED, review_note="管理員退回")
        Organization.objects.create(ubn="12345678", name="屏東縣滿州鄉長樂社區發展協會")
        Organization.objects.create(ubn="87654321", name="社團法人手動退回協會")
        self.assertEqual(rematch_pending()["penalty"], (1, 1))
        rec = self.rec("p1")
        self.assertEqual((rec.status, rec.ubn, rec.review_note), (CrawlRecord.Status.AUTO, "12345678", ""))
        self.assertEqual(self.rec("p2").status, CrawlRecord.Status.REJECTED)
