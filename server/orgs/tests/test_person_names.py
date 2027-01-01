"""LK-281、LK-324、LK-330、LK-356：個人捐款人的姓名任何地方都不對外輸出；資料照存。名稱都是虛構的。"""

import json
import re
from unittest import mock

from django.core.cache import cache
from django.db.models import Q
from django.test import TestCase
from npofile_crawler.donors import identity_key
from rest_framework.test import APIClient

from news import gifts as news_gifts
from news.models import NewsGift
from orgs import donor_rules, home, peer_funders, period
from orgs.models import Donation, Donor, DonorListSummary, Organization, OrgCategory, OrgPartner, Project
from politicians.models import Politician

PERSON = "王大明"
MIXED = "範例貿易股份有限公司+馮大國先生"  # 被分成企業，但名稱夾著個人
SLASH = "吳大區/大來食品行"
MANUAL = "手動輸入的陳小華"  # 管理員手動輸入、沒連到捐款人
FOUNDATION = "財團法人蔡大清先生教育基金會"  # 名稱帶「先生」的基金會，照列
COMPANY = "正常股份有限公司"
SECRETS = (PERSON, "馮大國", "吳大區", MANUAL)

# LK-324：能把公司與姓名隔開的符號。這裡另外寫一份、不引用 donor_rules 的常數，規則漏掉哪個測試才會紅
SIGNS = ("_", "~", "•", "‧", "·", "・", ".", "/", "+", "&", "-", "—", "–", "─", ",", ":", "、", ";", "|")
CARRIES_PERSON = (
    # 空白、括號
    "範例股份有限公司 王測試", "範例股份有限公司(王測試)", "範例股份有限公司 (王測試)", "王測試(範例商行)", "王測試 範例商行",
    # 直接接在公司、部門、班級、職稱後面
    "範例股份有限公司王測試", "範例醫院護理部王測試", "範例國小三年甲班王測試", "範例國小六丁王測試", "範例公司負責人王測試",
    "範例宮信徒王測試", "範例企業社暨王測試",
    # 後面接稱呼
    "範例法律事務所王測試律師", "範例獅子會 王測試獅友", "範例股份有限公司王測試董事長", "範例獅子會會長王測試暨全體獅友",
    "範例寺王測試闔家",
    # 遮過的、罕用字、多人連寫
    "範例股份有限公司-王○試", "範例股份有限公司 王O試", "範例商行(王*試)", "範例商行-王㛢試", "範例商行-王測試陳範例",
    "王測試陳範例",
)
REAL_NAMES = (
    # 分店、部門、地名、班級
    "範例藥局-林口店", "範例眼鏡-高雄復興分公司", "範例股份有限公司高雄分公司", "範例股份有限公司金門分公司",
    "範例股份有限公司 管理委員會", "範例股份有限公司董事會", "範例國小高年級", "範例高中高一乙班", "範例中學_國一乙",
    "範例商行(金門店)", "範例食品有限公司 全家超商",
    # 公司名稱本身的括號、空白、符號
    "陳範例(股)公司", "林範例實業(有)公司", "陳範例 有限公司", "範例購物_香港商測試科技股份有限公司", "範例~光明冷藏食品工業有限公司",
    "森•琉璃範例學堂", "財團法人範例‧顏文教基金會", "A.B.範例股份有限公司", "範例牙醫,測試診所",
    # 宮廟神明、店名、三個字的品牌（人名還是品牌由分類決定）
    "範例宮/關聖帝君", "文範廟/關聖帝君", "範例宮 關聖帝君", "林範例工作室", "王測試診所", "花測試",
)

# LK-330：整串就是一個人的姓名，只因為帶了這些字而被分成團體
WHOLE_PERSONS = (
    "顏○堂", "顏*禪", "顏 O 堂", "黄●禪",  # 遮過的，結尾是「堂、禪」
    "王宮測", "陳寺試", "林禪測", "王 宮測", "王宮○", "王林宮測",  # 「宮、寺、禪」在中間
    "王測宮", "陳試寺", "王 測宮", "王林測宮", "王林測禪",  # 在結尾
    "宮測", "宮測試", "宮○測", "宮 測試", "宮○測試",  # 姓宮
    "王測局", "陳試部", "王 測局", "顏○局",  # 「局、部」在結尾
    "顏國中", "顏中學", "高中測",
    "宮本測試", "宮崎測試子", "寺井測", "二宮測試", "小寺測試", "南宮測", "南宮測試",  # 日本姓名、複姓
    "釋測試", "釋○試", "釋測試法師",  # 單獨的法號
)
# LK-356：整串姓名的其他寫法——宮廟地名常用的姓、少見的姓、名字是校名或團體名稱用的字、單名「堂」
WHOLE_PERSONS_MORE = (
    "高宮測", "方禪試", "馬寺測", "金 宮測", "岳宮測", "祝禪試", "岳測禪", "陳廟測", "岳廟試",
    "林高中", "金國中", "陳大學", "王小學", "李高工", "張學會", "陳堂", "岳堂", "張簡測堂", "阮氏宮", "阮氏測宮",
)
# LK-356：好幾個人的姓名連寫，被分成團體。都帶一個讓分類當成團體的字
PEOPLE_RUNS = (
    "王測試李範例陳示範林樣本測禪", "測禪範例王測試李範例陳示範範例佛測試佛", "王測試李範例禪範測",
    "王測試禪範子", "王測試李範例陳示範林樣本張測村", "王測村李範例陳示範林樣本張測試",
)
# LK-356：夾在宮廟名稱裡、而且不是單純接在後面的
TEMPLE_CARRIES_PERSON = (
    "範例宮張陳測試", "範例寺 張陳測試", "範例宮福德祠(王測試還願添香油)", "王測試代範例宮捐款",
)
# 碰巧有兩三段像姓名的真組織
NOT_PEOPLE_RUNS = (
    "中華全人健康關懷測試協會", "王測試李範例基金會", "祭祀公業王測試李範例陳示範", "範例市永康區永康國民小學", "王測試李範例獎學金",
    "陳範例測試宮", "萬範鄉萬測村忠烈祠", "範例宮王母娘娘", "範例宮天上聖母", "範例宮土地公還願", "範例宮金龍太子", "範例宮林陳太子", "範例宮林陳元帥", "代天宮", "代天府捐款箱",
    "範例禪院", "圓石禪飲", "範例教會", "範例學會", "範例大學", "範例高中", "清河堂", "陳氏佛堂", "陳林書堂", "廟口黑輪", "大廟口", "武廟口",
)
# 帶一樣的字、但不是人名，照列
NOT_WHOLE_PERSONS = (
    # 單位、店家
    "書局", "郵局", "水利局", "小吃部", "俱樂部", "供銷部", "範例書局", "範例郵局", "範例水利局", "範例小吃部", "範例俱樂部", "範例供銷部",
    "陳書局", "林藥局", "王分局", "林務局", "林業部", "陳餐部", "範例局", "範例部", "文測部", "管理部", "衛生局",
    # 宮廟、佛堂、食堂；「姓＋宮廟常用字」跟登記的宮廟分不開
    "範例宮", "範例寺", "範例堂", "龍測宮", "金測寺", "王爺宮", "李府宮", "林聖宮", "顏福宮", "顏氏佛堂", "顏家祠堂", "顏測食堂", "王林藥局",
    "顏○宮", "辛○宮", "王爺廟", "關廟店", "關廟區", "白宮店",
    "宮廟", "宮主", "宮古島", "宮本眼科", "宮測店", "宮測餐館", "小寺廟", "南宮廟",
    # 學校
    "範例國中", "範例中學", "高中", "高中部", "高中生", "高中四丁", "國中三乙",
    # 法號不是單獨的（使用者 2026-12-25 決定照列）、其他「釋」開頭的
    "範例寺釋測試", "範例寺 釋測試法師", "釋測試法師基金會", "釋測股份有限公司", "釋迦", "釋迦佛", "釋迦牟尼佛",
)


class PersonNameRuleTests(TestCase):
    def test_names_that_carry_a_person(self):
        for name in (
            MIXED, SLASH, "亞聯扶輪社陳大政先生", "02月29日 亞聯扶輪社陳大政先生 漂白水2箱", "林小美小姐",
            "張大華夫婦", "大明股份有限公司/王小明", "王小明&大明企業社",
            "大明企業社/王小明/王大華(24089)", "王小明(大明銀行000/0000)",
        ):
            self.assertTrue(donor_rules.names_a_person(name), name)

    def test_organization_names_are_left_alone(self):
        for name in (
            FOUNDATION, COMPANY, "阿和師薑母鴨(南港店)、關聖商行", "旺矽科技股份有限公司-P/C營運中心",
            "鍾慶貿易股份有限公司 魔法小餅藍(莓餡餅/南瓜派)各包5", "台北元貞宮", "關埔國小201、204、208班",
            "王道銀行(大明分行)", "台灣第一文創股份有限公司/鄭合興本舖",
        ):
            self.assertFalse(donor_rules.names_a_person(name), name)

    def test_every_sign_before_or_after_a_person(self):
        for sign in SIGNS:
            for name in (f"範例股份有限公司{sign}王測試", f"範例股份有限公司 {sign} 王測試", f"王測試{sign}範例工作室",
                         f"範例股份有限公司{sign}王○試"):
                self.assertTrue(donor_rules.names_a_person(name), name)

    def test_every_sign_inside_a_real_name(self):
        for sign in SIGNS:
            for name in (f"範例藥局{sign}林口店", f"森{sign}琉璃範例學堂", f"範例購物{sign}香港商測試科技股份有限公司",
                         f"範例股份有限公司{sign}高雄分公司"):
                self.assertFalse(donor_rules.names_a_person(name), name)

    def test_ways_to_carry_a_person(self):
        for name in CARRIES_PERSON:
            self.assertTrue(donor_rules.names_a_person(name), name)

    def test_real_names_are_left_alone(self):
        for name in REAL_NAMES:
            self.assertFalse(donor_rules.names_a_person(name), name)

    def test_whole_name_is_a_person(self):
        for name in WHOLE_PERSONS:
            self.assertTrue(donor_rules.names_a_person(name), name)
            self.assertTrue(re.search(donor_rules.WHOLE_PERSON, name), name)
            self.assertTrue(re.search(donor_rules.MAYBE_WHOLE, name), name)  # 便宜的篩選不能漏

    def test_whole_name_is_a_person_in_other_ways(self):
        for name in WHOLE_PERSONS_MORE:
            self.assertTrue(donor_rules.names_a_person(name), name)
            self.assertTrue(re.search(donor_rules.MAYBE_WHOLE_MORE, name), name)

    def test_units_temples_and_shops_with_the_same_words_are_left_alone(self):
        for name in NOT_WHOLE_PERSONS:
            self.assertFalse(donor_rules.names_a_person(name), name)

    def test_several_people_written_together(self):
        for name in PEOPLE_RUNS:
            self.assertTrue(donor_rules.names_a_person(name), name)
            self.assertTrue(re.search(donor_rules.MAYBE_RUN, name), name)  # 便宜的篩選不能漏
            self.assertTrue(re.search(donor_rules.MAYBE_NEW, name), name)

    def test_person_inside_a_temple_name(self):
        for name in TEMPLE_CARRIES_PERSON:
            self.assertTrue(donor_rules.names_a_person(name), name)
            self.assertTrue(re.search(donor_rules.MAYBE_AT_TEMPLE, name), name)

    def test_organizations_that_look_like_several_people_are_left_alone(self):
        for name in NOT_PEOPLE_RUNS:
            self.assertFalse(donor_rules.names_a_person(name), name)

    def test_cheap_filter_never_drops_a_person(self):
        """MAYBE_PERSON 只能篩掉不會中的：四個字以上、規則認得的，它都要放得過。"""
        for name in (*CARRIES_PERSON, *(f"範例股份有限公司{sign}王測試" for sign in SIGNS), MIXED, SLASH, "林小美小姐"):
            self.assertTrue(re.search(donor_rules.PERSON_IN_NAME, name), name)
            self.assertTrue(re.search(donor_rules.MAYBE_PERSON, name), name)

    def test_database_agrees_with_python(self):
        """同一條式子，資料庫查出來的要跟 names_a_person 一樣（帶銀行帳號的只有 hidden_name_q 算）。"""
        account = "不具名捐贈(大明銀行000/0000000000000000)"
        names = {*CARRIES_PERSON, *REAL_NAMES, *WHOLE_PERSONS, *WHOLE_PERSONS_MORE, *NOT_WHOLE_PERSONS, *PEOPLE_RUNS, *TEMPLE_CARRIES_PERSON, *NOT_PEOPLE_RUNS, MIXED, SLASH, FOUNDATION, COMPANY, account,
                 *(f"範例股份有限公司{sign}王測試" for sign in SIGNS), *(f"範例藥局{sign}林口店" for sign in SIGNS)}
        for name in sorted(names):
            Donor.objects.get_or_create(name_key=identity_key(name), defaults={"name": name, "kind": Donor.Kind.COMPANY})
        stored = set(Donor.objects.values_list("name", flat=True))
        people = {n for n in stored if donor_rules.names_a_person(n)}
        found = Donor.objects.filter(donor_rules.person_name_q("name")).values_list("name", flat=True)
        self.assertEqual(set(found), people)
        self.assertGreater(len(people), len(CARRIES_PERSON) + 25)  # 空白不同的寫法是同一位（name_key），不會每個都進來
        shown = Donor.objects.exclude(donor_rules.hidden_name_q("name")).values_list("name", flat=True)
        self.assertEqual(set(shown), stored - people - {account})
        # 「顏○宮」這種分不出是人還是宮廟的，不當個人，但名稱被遮所以也不公開（LK-332）
        self.assertEqual({d.name for d in Donor.objects.all() if d.is_public}, set(shown.filter(name_masked=False)))


class AccountNumberRuleTests(TestCase):
    def test_names_with_account_numbers(self):
        for name in ("不具名捐贈(大明銀行000/0000000000000000)", "不具名捐贈(大明銀行000/000000000000)", "大明商行 帳號:00000000"):
            self.assertTrue(donor_rules.has_account_number(name), name)

    def test_tax_ids_and_dates_are_not_accounts(self):
        for name in ("大明營造有限公司/24681765", "中國信託商業銀行股份有限公司111/10/02", "2023/12/3124305684大明工作室有限公司"):
            self.assertFalse(donor_rules.has_account_number(name), name)


class PersonNamesNeverPublicTests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = APIClient()
        self.year = period.today().year - 1911
        self.on = period.today().replace(month=1, day=1)
        self.org = self.make_org("11111111", "甲社會福利基金會")
        self.peers = [self.make_org(f"2222222{i}", f"乙{i}社會福利基金會") for i in range(6)]
        self.project = Project.objects.create(organization=self.org, name="募款", start_date=self.on)
        DonorListSummary.objects.create(
            project=self.project, total_rows=20, total_amount=5_000_000, small_individual_count=3,
            small_individual_amount=3_600, anonymous_rows=1, anonymous_amount=500, threshold=100_000,
        )
        self.donors = {
            name: Donor.objects.create(name=name, kind=kind)
            for name, kind in (
                (PERSON, Donor.Kind.INDIVIDUAL), (MIXED, Donor.Kind.COMPANY), (SLASH, Donor.Kind.COMPANY),
                (FOUNDATION, Donor.Kind.GROUP), (COMPANY, Donor.Kind.COMPANY),
            )
        }
        for org in (self.org, *self.peers):
            for i, donor in enumerate(self.donors.values()):
                Donation.objects.create(
                    organization=org, donor=donor, donor_name=donor.name, amount=1_000_000 - i * 1000,
                    donated_on=self.on, project=self.project if org == self.org else None,
                )
        Donation.objects.create(organization=self.org, donor_name=MANUAL, amount=700, donated_on=self.on)
        # 同一位在同一個活動的第二筆：人次不重複算
        Donation.objects.create(
            organization=self.org, donor=self.donors[PERSON], donor_name=PERSON, amount=100, donated_on=self.on,
            project=self.project,
        )

    def make_org(self, ubn, name):
        org = Organization.objects.create(ubn=ubn, name=name)
        OrgCategory.objects.create(organization=org, code="welfare", source=OrgCategory.Source.INFERRED)
        return org

    def body(self, url) -> str:
        r = self.api.get(url)
        self.assertEqual(r.status_code, 200, url)
        return json.dumps(r.json(), ensure_ascii=False)

    def assert_no_person(self, text, where):
        for secret in SECRETS:
            self.assertNotIn(secret, text, where)

    def test_every_public_response_leaves_people_out(self):
        ubn = self.org.ubn
        company = self.donors[COMPANY].pk
        for url in (
            f"/api/orgs/{ubn}", f"/api/orgs/{ubn}/peer-funders", f"/api/orgs/{ubn}/share", "/api/donors",
            f"/api/donors/{company}", "/api/sitemap/donors", "/api/home/discover", "/api/categories/welfare",
            f"/api/v1/orgs/{ubn}", f"/api/v1/orgs/{ubn}/donors", "/api/v1/donors",
        ):
            self.assert_no_person(self.body(url), url)

    def test_account_numbers_are_never_public(self):
        number = "9876543210123456"
        name = f"不具名捐贈(大明銀行000/{number})"
        donor = Donor.objects.create(name=name, kind=Donor.Kind.COMPANY)
        for org in (self.org, *self.peers):
            Donation.objects.create(organization=org, donor=donor, donor_name=name, amount=2_000_000, donated_on=self.on)
        ubn = self.org.ubn
        for url in (
            f"/api/orgs/{ubn}", f"/api/orgs/{ubn}/peer-funders", f"/api/orgs/{ubn}/share", "/api/donors",
            "/api/donors?q=大明銀行", "/api/sitemap/donors", "/api/home/discover", "/api/categories/welfare",
            f"/api/v1/orgs/{ubn}", f"/api/v1/orgs/{ubn}/donors", "/api/v1/donors",
        ):
            self.assertNotIn(number, self.body(url), url)
        self.assertEqual(self.api.get(f"/api/donors/{donor.pk}").status_code, 404)
        # 組織頁明細那一列照留：寫匿名、金額在、沒有連結
        row = next(d for d in self.api.get(f"/api/orgs/{ubn}").json()["donations"] if d["amount"] == 2_000_000)
        self.assertEqual((row["donor_name"], row["donor_id"], row["donor_kind"]), ("匿名", None, None))

    def test_organizations_still_listed(self):
        r = self.api.get(f"/api/orgs/{self.org.ubn}").json()
        self.assertEqual({d["name"] for d in r["corporate_donors"]}, {COMPANY, FOUNDATION})
        self.assertEqual({d["donor_name"] for d in r["donations"]}, {COMPANY, FOUNDATION})
        self.assertIn(FOUNDATION, self.body("/api/donors"))
        self.assertIn(COMPANY, self.body(f"/api/orgs/{self.org.ubn}/peer-funders"))

    def test_individuals_become_count_and_amount_and_list_total_is_unchanged(self):
        r = self.api.get(f"/api/orgs/{self.org.ubn}").json()
        self.assertNotIn("individual_donors", r)
        # 小額 3 人次＋個人、兩個夾個人名的、手動輸入的各 1 人次（王大明兩筆算一次）
        self.assertEqual(r["individual_donations"], {"count": 3 + 4, "amount": 3_600 + 1_000_000 + 999_000 + 998_000 + 700 + 100})
        self.assertEqual((r["donor_summary"]["total_rows"], r["donor_summary"]["total_amount"]), (20, 5_000_000))

    def test_org_without_individuals_has_null(self):
        org = self.make_org("99999999", "丙協會")
        self.assertIsNone(self.api.get(f"/api/orgs/{org.ubn}").json()["individual_donations"])

    def test_no_donor_page_for_people(self):
        for name in (PERSON, MIXED, SLASH):
            pk = self.donors[name].pk
            for url in (f"/api/donors/{pk}", f"/api/donors/{pk}/exists", f"/api/v1/donors/{pk}"):
                self.assertEqual(self.api.get(url).status_code, 404, url)
        ids = {row["id"] for row in self.api.get("/api/sitemap/donors").json()["results"]}
        self.assertEqual(ids, {self.donors[COMPANY].pk, self.donors[FOUNDATION].pk})

    def test_search_by_name_finds_nothing(self):
        for q in (PERSON, "馮大國", "吳大區", MANUAL):
            self.assertEqual(self.api.get("/api/donors", {"q": q}).json()["count"], 0, q)
            self.assertEqual(self.api.get("/api/orgs", {"q": q}).json()["count"], 0, q)

    def test_home_gifts_partners_and_news(self):
        for name in (MIXED, SLASH):
            OrgPartner.objects.create(
                organization=self.org, donor=self.donors[name], name=name, display_name=name, kind=Donor.Kind.COMPANY,
                source_url="https://example.org/p",
            )
            NewsGift.objects.create(
                organization=self.org, recipient_name=self.org.name, donor_name=name, donor=self.donors[name],
                url="https://example.org/n", published_at=period.timezone.now(),
            )
        self.assert_no_person(json.dumps(home.recent_company_gifts(), ensure_ascii=False, default=str), "首頁")
        self.assertIsNone(donor_rules.org_partners(self.org))
        self.assertEqual(news_gifts.for_org(self.org), [])

    def test_every_way_to_carry_a_person_is_hidden_everywhere(self):
        """LK-324：各種寫法逐一打公開網址；金額與人次改算進個人捐款，加起來不變。"""
        names = ["範例股份有限公司_王測試", "範例工作室~王測試", "範例商行•王測試", "範例診所.王測試", "範例行號-王測試", "範例藥局,王測試",
                 "範例書店:王測試", "範例食堂、王測試", "範例工廠/王測試", "範例影業 王測試", "範例出版(王測試)", "範例營造公司王測試",
                 "範例事務所王測試律師"]
        self.assert_hidden_everywhere(names, Donor.Kind.COMPANY, ("王測試", "範例"))

    def test_every_whole_name_is_hidden_everywhere(self):
        """LK-330：整串就是姓名、被分成團體的，也逐一打公開網址。"""
        names = ["顏○堂", "王宮測", "王測宮", "王林測禪", "宮測試", "王測局", "陳試部", "顏國中", "高中測", "宮本測試", "南宮測", "釋測試", "釋測試法師"]
        self.assert_hidden_everywhere(names, Donor.Kind.GROUP, names)

    def test_people_written_together_are_hidden_everywhere(self):
        """LK-356：姓名連寫、夾在宮廟名稱裡、少見的姓，逐一打公開網址。"""
        names = [*PEOPLE_RUNS, *TEMPLE_CARRIES_PERSON, *WHOLE_PERSONS_MORE[:3], "岳宮測", "陳廟測", "林高中", "張簡測堂"]
        self.assert_hidden_everywhere(names, Donor.Kind.GROUP, names)

    def test_units_and_temples_are_still_public_everywhere(self):
        """LK-330：帶一樣的字的真單位、宮廟照常有頁面、搜得到、列在明細。"""
        names = ["範例書局", "範例郵局", "範例水利局", "範例小吃部", "範例俱樂部", "範例供銷部", "龍測宮", "範例寺釋測試",
                 "中華全人健康關懷測試協會", "王測試李範例基金會", "範例宮天上聖母", "陳範例測試宮", "圓石禪飲", "清河堂"]
        for name in names:
            donor = Donor.objects.create(name=name, kind=Donor.Kind.GROUP)
            Donation.objects.create(organization=self.org, donor=donor, donor_name=name, amount=50, donated_on=self.on)
            self.assertEqual(self.api.get(f"/api/donors/{donor.pk}").status_code, 200, name)
            self.assertEqual(self.api.get("/api/donors", {"q": name}).json()["count"], 1, name)
        shown = {d["donor_name"] for d in self.api.get(f"/api/orgs/{self.org.ubn}").json()["donations"]}
        self.assertLessEqual(set(names), shown)

    def assert_hidden_everywhere(self, names, kind, words):
        ubn, before = self.org.ubn, self.api.get(f"/api/orgs/{self.org.ubn}").json()
        pks = []
        for name in names:
            donor = Donor.objects.create(name=name, kind=kind)
            pks.append(donor.pk)
            for org in (self.org, *self.peers):
                Donation.objects.create(organization=org, donor=donor, donor_name=name, amount=2_000_000,
                                        donated_on=self.on, project=self.project if org == self.org else None)
        cache.clear()
        for url in (
            f"/api/orgs/{ubn}", f"/api/orgs/{ubn}/peer-funders", f"/api/orgs/{ubn}/share", "/api/donors", "/api/donors?policy=1",
            "/api/sitemap/donors", "/api/home/discover", "/api/categories/welfare", f"/api/v1/orgs/{ubn}",
            f"/api/v1/orgs/{ubn}/donors", "/api/v1/donors", f"/api/donors/{self.donors[COMPANY].pk}",
        ):
            text = self.body(url)
            for word in words:
                self.assertNotIn(word, text, url)
        for pk in pks:
            for url in (f"/api/donors/{pk}", f"/api/donors/{pk}/exists", f"/api/v1/donors/{pk}"):
                self.assertEqual(self.api.get(url).status_code, 404, url)
        for q in (*words, *names):
            self.assertEqual(self.api.get("/api/donors", {"q": q}).json()["count"], 0, q)
        after = self.api.get(f"/api/orgs/{ubn}").json()
        self.assertEqual(after["donations"], before["donations"])
        self.assertEqual(after["individual_donations"]["count"], before["individual_donations"]["count"] + len(names))
        self.assertEqual(after["individual_donations"]["amount"], before["individual_donations"]["amount"] + 2_000_000 * len(names))
        self.assertEqual(after["donor_summary"], before["donor_summary"])

    def test_funder_list_cached_under_the_old_rule_is_not_reused(self):
        """規則改了要升 CACHE_VERSION：上線前算好、還留著姓名的名單，不能再拿出來用。"""
        names = {"範例股份有限公司-王測試": Donor.Kind.COMPANY, "王測宮": Donor.Kind.GROUP}
        for name, kind in names.items():
            donor = Donor.objects.create(name=name, kind=kind)
            for org in self.peers:
                Donation.objects.create(organization=org, donor=donor, donor_name=name, amount=2_000_000, donated_on=self.on)
        url = f"/api/orgs/{self.org.ubn}/peer-funders"
        for version in ("v4", "v5", "v6"):  # v5 是 LK-324、v6 是 LK-325：先上線的那版也可能留著姓名
            with (mock.patch.object(peer_funders, "CACHE_VERSION", version),
                  mock.patch.object(donor_rules, "hidden_name_q", lambda field: Q(pk__in=[]))):
                old = self.body(url)  # 上線前的樣子
            for name in names:
                self.assertIn(name, old)
                self.assertNotIn(name, self.body(url))

    def test_rows_without_a_donor_are_not_dropped(self):
        """沒連到捐款人的列（donor 是空的）：匿名捐款、夥伴、新聞照列，只有名稱夾著個人的拿掉。"""
        Donation.objects.create(organization=self.org, amount=123_456, donated_on=self.on, is_anonymous=True)
        rows = self.api.get(f"/api/orgs/{self.org.ubn}").json()["donations"]
        self.assertIn(("匿名", 123_456), {(r["donor_name"], r["amount"]) for r in rows})
        for i, name in enumerate(("範例股份有限公司", "範例股份有限公司-王測試", "王測宮")):
            OrgPartner.objects.create(organization=self.org, name=name, display_name=name, kind=Donor.Kind.COMPANY,
                                      source_url=f"https://example.org/p{i}")
            NewsGift.objects.create(organization=self.org, recipient_name=self.org.name, donor_name=name,
                                    donor_org=self.peers[0], url=f"https://example.org/n{i}", published_at=period.timezone.now())
        self.assertEqual([p.name for p in donor_rules.visible_partners(self.org.partners.all())], ["範例股份有限公司"])
        self.assertEqual([g.donor_name for g in news_gifts._visible()], ["範例股份有限公司"])
        self.assert_no_person(json.dumps(news_gifts.for_org(self.org), ensure_ascii=False, default=str), "新聞")

    def test_politicians_in_news_are_still_listed(self):
        politician = Politician.objects.create(name="王測試", role=Politician.Role.COUNCILOR, area="範例市第1選舉區", term="115",
                                               last_seen=self.on)
        NewsGift.objects.create(organization=self.org, recipient_name=self.org.name, donor_name="範例縣長王測試",
                                politician=politician, url="https://example.org/n", published_at=period.timezone.now())
        NewsGift.objects.create(organization=self.org, recipient_name=self.org.name, donor_name="王測局",  # 整串就是姓名的也照列
                                politician=politician, url="https://example.org/n2", published_at=period.timezone.now())
        self.assertEqual(news_gifts._visible().count(), 2)

    def test_data_is_kept(self):
        self.assertEqual(Donor.objects.get(pk=self.donors[PERSON].pk).name, PERSON)
        d = Donation.objects.get(donor_name=MANUAL)
        self.assertIn(MANUAL, str(d))  # 後台看得到
        self.assertEqual(d.public_donor_name, "個人")
