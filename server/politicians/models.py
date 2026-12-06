from django.db import models
from npofile_crawler import politicians as pc


class Politician(models.Model):
    """政治人物名冊（LK-227）：現任立委與最近一次地方選舉的縣市長、議員當選人。

    使用者 2026-12-06 決定：公職人員或參選人以這個身分公開的捐款可以具名（自然人不建檔的例外）。
    只存姓名、身分、選區或縣市、政黨、屆別與出處；出生年、學歷、照片不存。
    名冊每週同步（sync_politicians）：這次沒抓到的人標成不在任（in_office=False），已整理的捐款紀錄照留。
    """

    class Role(models.TextChoices):
        LEGISLATOR = "legislator", "立法委員"
        MAYOR = "mayor", "縣市長"
        COUNCILOR = "councilor", "議員"
        TOWNSHIP = "township", "鄉鎮市長"  # LK-231
        DISTRICT = "district", "原住民區長"  # LK-231 直轄市山地原住民區長
        VILLAGE = "village", "村里長"  # LK-241
        DELEGATE = "delegate", "鄉鎮市民代表"  # LK-241 含直轄市山地原住民區民代表
        # LK-226：政治獻金申報人不在名冊上、選的又不是名冊上的身分（總統、民代、村里長）
        OTHER = "other", "其他參選人"

    name = models.CharField("姓名", max_length=50, db_index=True)
    role = models.CharField("身分", max_length=12, choices=Role.choices)
    area = models.CharField("選區或縣市", max_length=50)
    party = models.CharField("政黨", max_length=50, blank=True)
    term = models.CharField("屆別", max_length=10, help_text="立委是屆別（11）；地方選舉是民國年（115）")

    class Standing(models.TextChoices):
        CURRENT = "current", "現任"
        FORMER = "former", "前任"
        CANDIDATE = "candidate", "參選人"

    # LK-231：現任＝最近一次當選；前任＝上一次地方選舉當選、上一屆立委；參選人＝最近一次沒當選
    standing = models.CharField("身分狀態", max_length=10, choices=Standing.choices, default=Standing.CURRENT)
    source_url = models.URLField("名冊出處", max_length=300)
    in_office = models.BooleanField("在名冊上", default=True, help_text="最近一次同步還抓得到；抓不到的照留，捐款紀錄不刪")
    first_seen = models.DateTimeField("第一次抓到", auto_now_add=True)
    last_seen = models.DateTimeField("最近一次抓到")
    # LK-226：政治獻金賸餘捐贈的申報人對不到名冊時建的一筆（in_office=False），讓不在名冊上的參選人也有頁面
    from_funds = models.BooleanField("由政治獻金申報建檔", default=False,
                                     help_text="名冊上沒有這個人，是政治獻金賸餘申報（LK-226）建的；area 是縣市、term 是選舉年")
    label = models.CharField("稱呼", max_length=30, blank=True,
                             help_text="由政治獻金申報建檔的人在前台的稱呼（例「立委參選人」）；名冊上的人留空、照身分算")
    hidden = models.BooleanField("隱藏", default=False, help_text="勾了之後前台不出現這個人與他的捐款紀錄（當事人要求更正等情況）")
    hidden_note = models.CharField("隱藏原因", max_length=200, blank=True)

    class Meta:
        verbose_name = "政治人物"
        verbose_name_plural = "政治人物"
        ordering = ["role", "area", "name"]
        constraints = [
            models.UniqueConstraint(fields=["role", "term", "area", "name"], name="politician_unique_role_term_area_name")
        ]

    def __str__(self):
        return f"{self.title} {self.name}"

    @property
    def election_year(self) -> str:
        """選舉的民國年：地方選舉的 term 就是年份；立委 term 是屆別，第 n 屆在民國 4n+69 年選（第 11 屆＝113 年，LK-244）。"""
        if self.role == self.Role.LEGISLATOR and self.term.isdigit() and int(self.term) < 50:
            return str(4 * int(self.term) + 69)
        return self.term

    @property
    def title(self) -> str:
        """前台用的稱呼：「立委」「臺北市長」「新竹縣長」「臺中市議員」「竹北市長」「烏來區長」；
        LK-231：前任加「前」（「前立委」「前臺中市議員」），沒當選的加「參選人」（「臺中市議員參選人」）。
        政治獻金申報建檔的人用 label（「立委參選人」）。"""
        if self.label:
            return self.label
        if self.role == self.Role.OTHER:
            return "參選人"
        if self.role == self.Role.LEGISLATOR:
            base = "立委"
        elif self.role == self.Role.MAYOR:
            base = f"{self.area}長"
        elif self.role in (self.Role.TOWNSHIP, self.Role.DISTRICT):
            county = pc.Person(self.name, self.role, self.area, "", "", "").county
            base = f"{self.area.removeprefix(county)}長"
        elif self.role == self.Role.VILLAGE:  # LK-241「松山區莊敬里長」
            p = pc.Person(self.name, self.role, self.area, "", "", "")
            base = f"{p.town}{p.place}長" if p.place else "村里長"
        elif self.role == self.Role.DELEGATE:  # LK-241「宜蘭市民代表」「烏來區民代表」
            town = pc.Person(self.name, self.role, self.area, "", "", "").place
            base = f"{town}民代表" if town else "鄉鎮市民代表"
        else:
            base = f"{self.area}議員"
        if self.standing == self.Standing.FORMER:
            return f"前{base}"
        if self.standing == self.Standing.CANDIDATE:
            # 參選人帶選舉年份分得出是哪一次（LK-242「115年臺中市議員參選人」；LK-244 立委也帶：「113年立委參選人」）
            return f"{self.election_year}年{base}參選人"
        return base


class FundDataset(models.Model):
    """處理過的 data.gov.tw 賸餘政治獻金會計報告書資料集（LK-226）：目錄的更新時間沒變就不再下載。"""

    dataset_id = models.CharField("data.gov.tw 資料集編號", max_length=20, unique=True)
    name = models.CharField("資料集名稱", max_length=200)
    updated = models.CharField("目錄的更新時間", max_length=30, blank=True)
    zip_count = models.PositiveIntegerField("zip 數", default=0)
    gift_count = models.PositiveIntegerField("公益捐贈筆數", default=0)
    processed_at = models.DateTimeField("處理時間")

    class Meta:
        verbose_name = "政治獻金資料集"
        verbose_name_plural = "政治獻金資料集"
        ordering = ["-processed_at"]

    def __str__(self):
        return f"{self.dataset_id} {self.name}"


class FundGift(models.Model):
    """政治獻金賸餘捐贈公益團體（LK-226）：擬參選人用賸餘政治獻金捐給教育、文化、公益、慈善機構或團體。

    來源：監察院登錄在 data.gov.tw 的賸餘政治獻金會計報告書（政府資料開放授權條款第 1 版）。
    只存公益捐贈科目；支出對象的身分證字號、地址、電話一律不存，支出對象是個人的列不收。
    不併進組織的捐款金額與趨勢圖。
    """

    declarant = models.CharField("申報人（擬參選人）", max_length=50, db_index=True)
    election = models.CharField("選舉名稱", max_length=100)
    area = models.CharField("選舉區域", max_length=20, blank=True, help_text="下載網址上的縣市；總統選舉是空的")
    report = models.CharField("申報序號", max_length=30)
    gift_date = models.DateField("交易日期")
    recipient_name = models.CharField("受贈方（原文）", max_length=200)
    recipient_ubn = models.CharField("受贈方統編", max_length=8, blank=True, db_index=True)
    amount = models.PositiveBigIntegerField("金額（元）")
    purpose = models.CharField("支出用途", max_length=200, blank=True)
    occurrence = models.PositiveSmallIntegerField("同資料集第幾筆相同的列", default=1)
    organization = models.ForeignKey(
        "orgs.Organization", on_delete=models.SET_NULL, null=True, blank=True, related_name="fund_gifts",
        verbose_name="對到的組織", help_text="先用統編、對不到再用名稱（去掉法人字樣後完全相同、只有一個組織叫這個名字）",
    )
    politician = models.ForeignKey(
        Politician, on_delete=models.SET_NULL, null=True, blank=True, related_name="fund_gifts",
        verbose_name="對到的政治人物",
    )
    dataset_id = models.CharField("data.gov.tw 資料集編號", max_length=20, db_index=True)
    fetched_at = models.DateTimeField("抓取時間")
    hidden = models.BooleanField("下架", default=False, help_text="勾了前台立即看不到；之後重抓也不會重新出現")
    hidden_note = models.CharField("下架原因", max_length=200, blank=True)

    class Meta:
        verbose_name = "政治獻金賸餘捐贈"
        verbose_name_plural = "政治獻金賸餘捐贈"
        ordering = ["-gift_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["dataset_id", "area", "declarant", "election", "report", "gift_date", "recipient_name", "amount",
                        "occurrence"],
                name="fundgift_unique_row",
            )
        ]

    def __str__(self):
        return f"{self.declarant} → {self.recipient_name} {self.amount:,} 元"

    @property
    def dataset_url(self) -> str:
        return f"https://data.gov.tw/dataset/{self.dataset_id}"
