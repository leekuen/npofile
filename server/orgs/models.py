import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from npofile_crawler import donor_list_sites
from npofile_crawler import donors as donor_names

from .fields import HttpURLField
from .name_key import NameKey

ubn_validator = RegexValidator(r"^\d{8}$", "統一編號必須是 8 碼數字")

# 爬蟲可以覆蓋、管理員手動改過就鎖住的基本欄位
CRAWLABLE_FIELDS = (
    "name",
    "org_type",
    "representative",
    "registered_address",
    "contact_address",
    "phone",
    "website",
    "city",
    "purposes",
    "status",
)


class Organization(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "營運中"
        CANCELLED = "cancelled", "已註銷"
        REVOKED = "revoked", "已撤銷"
        CLOSED = "closed", "擅自歇業"

    ubn = models.CharField("統一編號", max_length=8, unique=True, validators=[ubn_validator])
    name = models.CharField("名稱", max_length=200, db_index=True)
    # 搜尋比對用（LK-204）：去空白、標點，全形英數轉半形、轉大寫、台換臺；資料庫自己算，bulk_create 也不會漏（orgs/name_key.py）
    name_key = models.GeneratedField(
        expression=NameKey("name"), output_field=models.CharField(max_length=200), db_persist=True, db_index=True
    )
    org_type = models.CharField("團體類型", max_length=50, blank=True)
    representative = models.CharField("負責人", max_length=100, blank=True)
    registered_address = models.CharField("登記地址", max_length=300, blank=True)
    contact_address = models.CharField("聯絡地址", max_length=300, blank=True)
    phone = models.CharField("電話", max_length=50, blank=True)
    website = HttpURLField("官網", max_length=500, blank=True)
    # 捐款頁（LK-268）：只由後台填、爬蟲不碰；有填時前台「去官網捐款」連這裡，沒填退回官網
    donate_url = HttpURLField("捐款頁", max_length=500, blank=True, help_text="有填時「去官網捐款」按鈕連到這裡；沒填就連官網。")
    city = models.CharField("所在縣市", max_length=10, blank=True, db_index=True)
    purposes = models.CharField("勸募用途", max_length=300, blank=True)
    status = models.CharField("營運狀態", max_length=10, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    source_links = models.JSONField("基本資料來源", default=list, blank=True)
    locked_fields = models.JSONField(
        "手動鎖定欄位", default=list, blank=True, help_text="管理員手動改過的欄位，爬蟲不會覆蓋。"
    )
    # 揭露層級 0～4（口徑見 tickets/LK-35；取代 LK-03 的 0～100 揭露指數），只由 orgs/scoring.py 算
    disclosure_level = models.PositiveSmallIntegerField("揭露層級", default=0, db_index=True, editable=False)
    # 近 5 年公開募款（勸募申報＋群眾集資，同一年度不重複算；口徑見 tickets/LK-20），跟揭露層級一起重算
    public_raised_5y = models.BigIntegerField("近 5 年公開募款", default=0, db_index=True, editable=False)
    # 組織頁上有沒有任一種紀錄（口徑見 scoring.has_data_q / tickets/LK-46）；列表排序用，有資料的排前面
    has_data = models.BooleanField("有資料", default=False, db_index=True, editable=False)
    # 政策性捐助（LK-144）：銀行依政策固定捐給信用保證基金這類受贈單位的錢，不是一般公益捐款。
    # 捐款企業排行預設不算、企業頁另列；組織頁照常列出捐款人。名單起點見 orgs/policy_funding.py
    policy_funding = models.BooleanField(
        "政策性捐助受贈單位", default=False, db_index=True,
        help_text="勾選後，捐給這個組織的錢在「捐款企業」排行預設不算（可切換納入），企業頁另外標「政策性捐助」。例：信用保證基金。",
    )
    # Wikidata 項目編號（LK-238）：只給組織頁 JSON-LD 的 sameAs。由 sync_wikidata 每週寫入
    # （Wikidata P7729 統編相同＋orgs/data/wikidata_manual.csv 人工確認的），後台不能改
    wikidata_qid = models.CharField("Wikidata 項目", max_length=20, blank=True, editable=False)
    created_at = models.DateTimeField("建立時間", auto_now_add=True)
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "組織"
        verbose_name_plural = "組織"
        ordering = ["-has_data", "-disclosure_level", "-public_raised_5y", "name"]

    def __str__(self):
        return f"{self.name}（{self.ubn}）"


class SourceMixin(models.Model):
    source_name = models.CharField("來源名稱", max_length=100, blank=True)
    source_url = HttpURLField("來源網址", max_length=500, blank=True)

    class Meta:
        abstract = True


class AnnualFundraising(SourceMixin):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="annual_records", verbose_name="組織")
    year = models.PositiveSmallIntegerField("年度（民國）")
    raised = models.BigIntegerField("實募金額", default=0)
    target = models.BigIntegerField("預募金額", default=0)

    class Meta:
        verbose_name = "年度募款紀錄"
        verbose_name_plural = "年度募款紀錄"
        ordering = ["-year"]
        constraints = [models.UniqueConstraint(fields=["organization", "year", "source_name"], name="uniq_annual_per_source")]

    def __str__(self):
        return f"{self.year} 年"


class Donor(models.Model):
    """清冊上的捐款人（企業、團體、大額個人）。小額個人與匿名不建捐款人，只進專案的清冊摘要。"""

    class Kind(models.TextChoices):
        COMPANY = "company", "企業"
        GROUP = "group", "團體"
        INDIVIDUAL = "individual", "個人"

    PUBLIC_KINDS = (Kind.COMPANY, Kind.GROUP)

    name = models.CharField("名稱", max_length=200, unique=True)
    # 判斷是不是同一位用的寫法（npofile_crawler.donors.identity_key）：台／臺、空白、(股) 不同也算同一位（LK-16）
    name_key = models.CharField("比對用名稱", max_length=200, unique=True, editable=False)
    # 名稱被遮住、認不出是誰（npofile_crawler.donors.is_masked；LK-332）：排行與搜尋是資料庫查詢，不能逐筆跑程式判斷，所以存起來。
    # 存檔與匯入時寫入，每天的 recompute_scores 再核對一次。db_default：換版時舊程式可能還在匯入，它不知道這一欄
    name_masked = models.BooleanField("名稱被遮", default=False, db_default=False, editable=False)
    kind = models.CharField("類型", max_length=12, choices=Kind.choices, db_index=True)
    kind_manual = models.BooleanField(
        "類型由管理員指定", default=False, help_text="管理員改過類型就會勾起；重新分類時不會改掉。"
    )
    hidden = models.BooleanField(
        "隱藏", default=False, help_text="勾選後前台一律不出現（排行、明細、搜尋），金額併入匿名摘要。用於當事人要求等情況。"
    )
    ubn = models.CharField("統一編號", max_length=8, blank=True, db_index=True)
    registered_name = models.CharField("登記名稱", max_length=200, blank=True)
    representative = models.CharField("代表人", max_length=100, blank=True)
    capital = models.BigIntegerField("實收資本額", null=True, blank=True)
    address = models.CharField("登記地址", max_length=300, blank=True)
    registry_checked_at = models.DateTimeField("查過商工登記", null=True, blank=True)

    class Meta:
        verbose_name = "捐款人"
        verbose_name_plural = "捐款人"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.name = donor_names.normalize(self.name)[:200]
        self.name_key = donor_names.identity_key(self.name)[:200]
        self.name_masked = donor_names.is_masked(self.name)
        if kwargs.get("update_fields") and "name" in kwargs["update_fields"]:
            kwargs["update_fields"] = {*kwargs["update_fields"], "name_key", "name_masked"}
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        key = donor_names.identity_key(self.name or "")
        same = Donor.objects.filter(name_key=key).exclude(pk=self.pk).first()
        if same:
            raise ValidationError({"name": f"跟另一位捐款人「{same.name}」（編號 {same.pk}）是同一位，請改用那一筆或換個名稱。"})

    @property
    def is_public(self) -> bool:
        """有沒有捐款人頁（近 5 年有捐款的前提下）：名稱能寫出來，而且不是政府機關（LK-335）。"""
        return self.name_is_public and not donor_names.is_agency(self.name)

    @property
    def name_is_public(self) -> bool:
        """名稱能不能對外寫出來。政府機關可以，只是沒有捐款人頁。"""
        from . import donor_rules  # donor_rules 會 import 這個模組，放這裡避免循環

        return (self.kind in self.PUBLIC_KINDS and not self.hidden and not self.name_masked
                and not donor_rules.names_a_person(self.name)
                and not donor_rules.has_account_number(self.name))


class DonorMergeCandidate(models.Model):
    """同一家公司被拆成兩筆捐款人時的合併候選（LK-144）：指令列出、管理員在後台確認才合，不自動合。

    合併後被併掉的那筆捐款人刪除，這一列留著：舊網址 /donors/<source_old_id> 靠它轉到保留的那筆。
    """

    class Status(models.TextChoices):
        PENDING = "pending", "待確認"
        MERGED = "merged", "已合併"
        REJECTED = "rejected", "不合併"

    source = models.ForeignKey(
        Donor, on_delete=models.SET_NULL, null=True, blank=True, related_name="merge_as_source", verbose_name="要併掉的捐款人"
    )
    source_old_id = models.PositiveIntegerField("要併掉的捐款人編號", db_index=True)
    source_name = models.CharField("要併掉的捐款人名稱", max_length=200)
    target = models.ForeignKey(Donor, on_delete=models.CASCADE, related_name="merge_as_target", verbose_name="保留的捐款人")
    rule = models.CharField("為什麼列為候選", max_length=100)
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    decided_at = models.DateTimeField("確認時間", null=True, blank=True)
    created_at = models.DateTimeField("列出時間", auto_now_add=True)

    class Meta:
        verbose_name = "捐款人合併候選"
        verbose_name_plural = "捐款人合併候選"
        ordering = ["status", "-created_at"]
        constraints = [models.UniqueConstraint(fields=["source_old_id", "target"], name="uniq_donor_merge_pair")]

    def __str__(self):
        return f"{self.source_name} → {self.target}"


class DonorAlias(models.Model):
    """合併掉的捐款人名稱（LK-357）：之後匯入同一個名稱，直接歸到保留的那一位，不再長出一位新的。
    合併時就記下來；`DedupeSwitch` 打開之後匯入才會查。"""

    name = models.CharField("併掉的名稱", max_length=200)
    name_key = models.CharField("比對用名稱", max_length=200, unique=True, editable=False)
    donor = models.ForeignKey(Donor, on_delete=models.CASCADE, related_name="aliases", verbose_name="保留的捐款人")
    created_at = models.DateTimeField("建立時間", auto_now_add=True)

    class Meta:
        verbose_name = "捐款人別名"
        verbose_name_plural = "捐款人別名"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} → {self.donor}"


class DedupeSwitch(models.Model):
    """跨來源判重與別名的開關（LK-357），只有一列；沒有這一列就是關。
    放資料庫不放環境變數：打開、合併、標記要在同一個交易裡一起生效。只由 `apply_dedupe` 指令改。"""

    enabled = models.BooleanField("已打開", default=False)
    changed_at = models.DateTimeField("最後改動", auto_now=True)

    class Meta:
        verbose_name = "跨來源判重開關"
        verbose_name_plural = "跨來源判重開關"

    @classmethod
    def is_on(cls) -> bool:
        return cls.objects.filter(pk=1, enabled=True).exists()


class DuplicateReview(models.Model):
    """跨來源判重的每一對（LK-357）：哪幾筆跟哪幾筆是同一筆、為什麼、誰決定的。

    內容每次重算都會更新；`verdict`（人的決定）只有管理員與 `apply_dedupe` 會改，重算不動。
    清冊重讀時捐款會刪掉重建、編號會變，所以用 `key`（來源、公司、日期、金額算出來的）認是不是同一對。
    """

    class Level(models.TextChoices):
        SURE = "sure", "確定"
        REVIEW = "review", "要人看"

    class Verdict(models.TextChoices):
        NONE = "", "還沒決定"
        DUPLICATE = "dup", "是同一筆，只算一次"
        DIFFERENT = "diff", "不是同一筆，兩筆都算"
        HOLD = "hold", "先不標，等核對來源"

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="duplicate_reviews", verbose_name="受贈組織"
    )
    key = models.CharField("識別碼", max_length=40, editable=False)
    level = models.CharField("程式判斷", max_length=8, choices=Level.choices, db_index=True)
    rule = models.CharField("為什麼", max_length=100)
    donor_name = models.CharField("捐款人", max_length=200)
    amount = models.BigIntegerField("標了會少算")
    marked_ids = models.JSONField("多出來的捐款編號", default=list)
    kept_ids = models.JSONField("留下的捐款編號", default=list)
    marked_text = models.TextField("多出來的")
    kept_text = models.TextField("留下的")
    verdict = models.CharField("決定", max_length=8, choices=Verdict.choices, default=Verdict.NONE, blank=True, db_index=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="誰決定的"
    )
    decided_at = models.DateTimeField("決定時間", null=True, blank=True)
    applied = models.BooleanField("目前已標成重複", default=False, db_index=True)
    active = models.BooleanField("目前還有這一對", default=True, db_index=True)
    updated_at = models.DateTimeField("最後重算", auto_now=True)

    class Meta:
        verbose_name = "重複捐款核對"
        verbose_name_plural = "重複捐款核對"
        ordering = ["-amount", "id"]
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="uniq_duplicate_review")]

    def __str__(self):
        return f"{self.donor_name} → {self.organization}（{self.amount:,} 元）"


class Donation(SourceMixin):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="donations", verbose_name="組織")
    donor = models.ForeignKey(Donor, on_delete=models.CASCADE, null=True, blank=True, related_name="donations", verbose_name="捐款人")
    project = models.ForeignKey(
        "Project", on_delete=models.CASCADE, null=True, blank=True, related_name="donations", verbose_name="專案"
    )
    donor_name = models.CharField("捐款人名稱", max_length=200, blank=True)
    is_anonymous = models.BooleanField("匿名", default=False)
    amount = models.BigIntegerField("金額")
    donated_on = models.DateField("捐款日期", null=True, blank=True)
    receipt_no = models.CharField("收據編號", max_length=50, blank=True)
    purpose = models.CharField("捐贈用途", max_length=200, blank=True)
    # 財團法人年度捐贈名單清冊（LK-48）：只有年度、沒有日期；「近 5 年」看這個年度
    year = models.PositiveSmallIntegerField("年度（民國）", null=True, blank=True, db_index=True)
    annual_list = models.ForeignKey(
        "AnnualDonorList", on_delete=models.CASCADE, null=True, blank=True, related_name="donations", verbose_name="年度清冊"
    )
    # 企業依法公開的捐贈（LK-49：重大訊息、保險業捐贈情形表）：同一筆＝同捐款者、同受捐組織、同日期、同金額，
    # 兩個來源都列到時只留先收到的；金額寫成範圍（「20–30 萬元」）的 amount 存 0、原文放 amount_note，不算進加總
    external_id = models.CharField("來源編號", max_length=60, blank=True, db_index=True)
    amount_note = models.CharField("金額原文", max_length=100, blank=True, help_text="金額讀不出確定數字時的原文；有填就不算進加總。")
    # 組織每月公開徵信（LK-118 世界展望會）：只有月份，donated_on 存該月最後一天，畫面顯示月份
    month_only = models.BooleanField("日期只到月份", default=False, help_text="徵信只公開月份：日期是該月最後一天，前台只顯示年月。")
    duplicate = models.BooleanField(
        "重複（不計）", default=False, editable=False, db_index=True,
        help_text="同一年、同一對捐款者與受捐組織、同金額已經在別份清冊算過（衛福部清冊＞接受清冊＞支付清冊），這筆不算（LK-48）。"
                  "人決定不計入的也標在這裡（LK-357，原因見「捐款更正」）。",
    )

    class Meta:
        verbose_name = "捐款紀錄"
        verbose_name_plural = "捐款紀錄"
        ordering = ["-donated_on", "-amount"]

    def __str__(self):
        # 後台用：照存的名字顯示（對外的名稱走 public_donor_name）
        name = self.donor.name if self.donor_id else self.donor_name
        return f"{'匿名' if self.is_anonymous else name.strip() or '匿名'} {self.amount}"

    @property
    def public_donor_name(self) -> str:
        """前台與 API 一律走這裡：匿名、被隱藏、或沒填名字就是「匿名」；個人只寫「個人」，不寫姓名（LK-281）；
        企業與團體的名稱被清冊遮住的寫「名稱被遮住」，不寫原文（LK-332）。"""
        if self.is_anonymous or (self.donor_id and self.donor.hidden):
            return "匿名"
        from . import donor_rules

        name = (self.donor.name if self.donor_id else self.donor_name).strip()
        if not name or donor_rules.has_account_number(name):  # 帶銀行帳號的整個名稱不寫（LK-286）
            return "匿名"
        if self.donor_id and self.donor.name_is_public:
            return name
        if self.donor_id and self.donor.name_masked and self.donor.kind in Donor.PUBLIC_KINDS and not donor_rules.names_a_person(name):
            return "名稱被遮住"
        return "個人"


class DonationCorrection(models.Model):
    """單筆捐款的更正（LK-357）：人看過來源之後，決定不計入、或改到實際捐款人名下。規則在 `orgs.corrections`。

    重讀來源會把捐款紀錄寫回原樣、清冊重讀還會換編號，所以用來源、組織、原本的捐款人、日期、金額認是哪一筆。
    改回時不刪，標成停用，留著誰、何時、為什麼。"""

    class Action(models.TextChoices):
        EXCLUDE = "exclude", "不計入總額"
        DONOR = "donor", "改到實際捐款人名下"

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="donation_corrections", verbose_name="受贈組織")
    from_donor = models.ForeignKey(
        Donor, on_delete=models.CASCADE, related_name="corrections_from", verbose_name="來源原本對到的捐款人")
    to_donor = models.ForeignKey(
        Donor, on_delete=models.CASCADE, null=True, blank=True, related_name="corrections_to", verbose_name="實際捐款人")
    subsidiaries = models.ManyToManyField(
        Donor, blank=True, related_name="+", verbose_name="記在哪幾家子公司名下",
        help_text="公告的公司是母公司、錢記在子公司名下時才填；母公司沒有別的捐款時，企業頁會寫明並連到這幾家。終止捐贈這類留空。")
    donated_on = models.DateField("捐款日期")
    amount = models.BigIntegerField("金額")
    source_name = models.CharField("來源", max_length=200)
    action = models.CharField("怎麼處理", max_length=8, choices=Action.choices)
    reason = models.TextField("為什麼")
    evidence_url = models.URLField("依據網址", max_length=1000, blank=True)
    active = models.BooleanField("目前套用中", default=True, db_index=True)
    decided_at = models.DateTimeField("決定時間", null=True, blank=True)

    class Meta:
        verbose_name = "捐款更正"
        verbose_name_plural = "捐款更正"
        ordering = ["-donated_on", "id"]
        constraints = [models.UniqueConstraint(
            fields=["organization", "from_donor", "donated_on", "amount", "source_name"], name="uniq_donation_correction")]

    def __str__(self):
        return f"{self.from_donor} → {self.organization} {self.donated_on} {self.amount:,} 元（{self.get_action_display()}）"


class DisasterDonation(SourceMixin):
    """政府賑災專戶公開徵信裡的法人捐款（LK-113）：受款方是政府專戶、不是組織。
    只在企業頁列一段「災害捐款」：不掛到組織、不併進捐款總額、排名與年度趨勢（口徑見 tickets/LK-113）。
    個人、匿名、名字遮蔽的在爬蟲端就丟掉，這裡只有法人。"""

    donor = models.ForeignKey(Donor, on_delete=models.CASCADE, related_name="disaster_donations", verbose_name="捐款人")
    donor_name = models.CharField("清冊上的名稱", max_length=200)
    campaign = models.CharField("災害／捐款用途", max_length=100, help_text="清冊上的捐贈用途或工作表名稱，例「土耳其震災專案」。")
    recipient = models.CharField("受款專戶", max_length=100, help_text="照原文寫專戶名稱，例「衛生福利部賑災專戶」。")
    amount = models.BigIntegerField("金額")
    donated_on = models.DateField("捐款日期", null=True, blank=True)
    external_id = models.CharField("來源編號", max_length=60)

    class Meta:
        verbose_name = "災害捐款（政府專戶）"
        verbose_name_plural = "災害捐款（政府專戶）"
        ordering = ["-donated_on", "-amount"]
        constraints = [models.UniqueConstraint(fields=["source_name", "external_id"], name="uniq_disaster_source_id")]

    def __str__(self):
        return f"{self.donor_name} {self.campaign} {self.amount}"


class Project(SourceMixin):
    class Channel(models.TextChoices):
        PERMIT = "permit", "勸募活動"
        CROWDFUNDING = "crowdfunding", "群眾集資"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="projects", verbose_name="組織")
    external_id = models.CharField("來源編號", max_length=50, blank=True)
    name = models.CharField("專案名稱", max_length=300)
    category = models.CharField("服務主題／類別", max_length=100, blank=True)
    start_date = models.DateField("開始日期", null=True, blank=True)
    end_date = models.DateField("結束日期", null=True, blank=True)
    target = models.BigIntegerField("預募金額", null=True, blank=True)
    raised = models.BigIntegerField("實募金額", null=True, blank=True)
    permit_no = models.CharField("許可文號", max_length=100, blank=True)
    # LK-170：地方政府（社會局）核准的勸募，衛福部系統裡沒有；空白＝衛福部
    authority = models.CharField("核准機關", max_length=50, blank=True, help_text="空白＝衛生福利部；地方核准的寫社會局名稱")
    region = models.CharField("活動地區", max_length=100, blank=True)
    result_filed_on = models.DateField("成果備查日期", null=True, blank=True)
    closed_filed_on = models.DateField("結案備查日期", null=True, blank=True)
    # 活動頁的備查狀態（LK-43）：期限是法定期限（成果＝期滿後 30 日，結案＝使用計畫執行完竣後 30 日）；
    # 已備查＝活動頁有公開徵信網址或下載檔；逾期＝活動頁標「逾期備查」（不論後來有沒有補交）。沒抓過活動頁是空值
    result_due_on = models.DateField("成果備查期限", null=True, blank=True)
    result_done = models.BooleanField("成果已備查", null=True, blank=True)
    result_late = models.BooleanField("成果逾期備查", default=False)
    closed_due_on = models.DateField("結案備查期限", null=True, blank=True)
    closed_done = models.BooleanField("結案已備查", null=True, blank=True)
    closed_late = models.BooleanField("結案逾期備查", default=False)
    description = models.TextField("成果／說明", blank=True)
    channel = models.CharField(
        "募款管道", max_length=20, choices=Channel.choices, default=Channel.PERMIT,
        help_text="群眾集資專案（例：挖貝）不算進揭露指數，見 LK-15。",
    )
    monthly_raised = models.BigIntegerField("每月定期定額", null=True, blank=True)
    backers = models.PositiveIntegerField("參與人次", null=True, blank=True)
    # LK-53：衛福部活動頁「財物所得用途」，結案備查後才有；口徑見 tickets/LK-53〈數字口徑〉
    expense_total = models.BigIntegerField("勸募所得總支出", null=True, blank=True)
    expense_service = models.BigIntegerField(
        "用在勸募用途的支出", null=True, blank=True, help_text="各類事業支出＋重大災害支出"
    )
    expense_necessary = models.BigIntegerField(
        "勸募活動必要支出", null=True, blank=True, help_text="公益勸募條例第 17 條：辦勸募活動的成本"
    )
    expense_lines = models.JSONField("支出明細（各類事業）", default=dict, blank=True)
    period_year = models.PositiveSmallIntegerField(
        "年度（民國）", null=True, blank=True, db_index=True, editable=False,
        help_text="依開始日期，沒有就看名稱開頭的年度、再沒有看成果備查日期；用來判斷是否在近 5 年內。",
    )

    class Meta:
        verbose_name = "捐款專案"
        verbose_name_plural = "捐款專案"
        ordering = ["-start_date", "-id"]

    def __str__(self):
        return self.name

    def compute_period_year(self) -> int | None:
        if self.start_date:
            return self.start_date.year - 1911
        m = re.match(r"^\s*(\d{2,3})\s*年", self.name or "")
        if m:
            return int(m.group(1))
        if self.result_filed_on:
            return self.result_filed_on.year - 1911
        return None

    def save(self, *args, **kwargs):
        self.period_year = self.compute_period_year()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "period_year"}
        super().save(*args, **kwargs)


class DonorListSummary(models.Model):
    """一份捐贈人清冊的摘要：小額個人與匿名只留數字，不存姓名。"""

    project = models.OneToOneField(Project, on_delete=models.CASCADE, related_name="donor_summary", verbose_name="專案")
    total_rows = models.PositiveIntegerField("清冊總筆數", default=0)
    total_amount = models.BigIntegerField("清冊總金額", default=0)
    small_individual_count = models.PositiveIntegerField("小額個人人數", default=0)
    small_individual_amount = models.BigIntegerField("小額個人金額", default=0)
    anonymous_rows = models.PositiveIntegerField("匿名筆數", default=0)
    anonymous_amount = models.BigIntegerField("匿名金額", default=0)
    threshold = models.BigIntegerField("個人顯示門檻", default=0)
    source_name = models.CharField("來源名稱", max_length=100, blank=True)
    source_url = HttpURLField("來源網址", max_length=500, blank=True)
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "捐贈人清冊摘要"
        verbose_name_plural = "捐贈人清冊摘要"

    def __str__(self):
        return f"{self.project} 清冊摘要"


class AnnualDonorList(models.Model):
    """財團法人在官網公開的年度捐贈名單清冊（LK-48，《財團法人法》第 25 條第 3 項第 2 款）。

    接受清冊：列上的是捐給這個組織的；支付清冊：列上的是這個組織捐出去的，受捐者對得上站上組織才記成對方的捐款。
    小額個人與匿名只留數字；掃描檔只記下來、不解析。"""

    class Direction(models.TextChoices):
        RECEIVE = "receive", "接受"
        PAY = "pay", "支付"

    SOURCE_LABELS = {"receive": "財團法人年度清冊（接受）", "pay": "財團法人年度清冊（支付）"}

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="annual_donor_lists", verbose_name="組織")
    year = models.PositiveSmallIntegerField("年度（民國）", db_index=True)
    direction = models.CharField("接受／支付", max_length=10, choices=Direction.choices)
    title = models.CharField("標題", max_length=200)
    url = HttpURLField("檔案網址", max_length=1000)
    found_on = HttpURLField("在哪一頁找到", max_length=1000, blank=True)
    file_format = models.CharField("格式", max_length=10, blank=True)
    scanned = models.BooleanField("掃描檔（尚未讀取）", default=False)
    total_rows = models.PositiveIntegerField("清冊總筆數", default=0)
    total_amount = models.BigIntegerField("清冊總金額", default=0)
    kept_rows = models.PositiveIntegerField("存成捐款的筆數", default=0)
    small_individual_count = models.PositiveIntegerField("小額個人人數", default=0)
    small_individual_amount = models.BigIntegerField("小額個人金額", default=0)
    anonymous_rows = models.PositiveIntegerField("匿名筆數", default=0)
    anonymous_amount = models.BigIntegerField("匿名金額", default=0)
    # 政府機關與政府基金不算捐款人（站上「政府補助」分頁另外收），只記數字
    government_rows = models.PositiveIntegerField("政府機關筆數", default=0)
    government_amount = models.BigIntegerField("政府機關金額", default=0)
    threshold = models.BigIntegerField("個人顯示門檻", default=0)
    unmatched = models.JSONField(
        "對不上組織的受捐者", default=list, blank=True, help_text="支付清冊上名稱對不上站上組織的團體／企業（只在後台看）。"
    )
    review_note = models.CharField(
        "需要人工檢查", max_length=300, blank=True,
        help_text="解析結果不合理（例：單筆金額超過上限）時整份不入帳，這裡寫原因（LK-282）。",
    )
    source_name = models.CharField("來源名稱", max_length=100, blank=True)
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "年度捐贈名單清冊"
        verbose_name_plural = "年度捐贈名單清冊"
        ordering = ["-year", "direction"]
        constraints = [models.UniqueConstraint(fields=["organization", "url"], name="uniq_annual_donor_list_url")]

    def __str__(self):
        return f"{self.year} {self.get_direction_display()} {self.title}"

    @property
    def source_label(self) -> str:
        return self.SOURCE_LABELS[self.direction]


# 清冊網址的站別讀法（LK-124）：爬蟲 npofile_crawler/donor_list_sites.py 的 READERS
READER_CHOICES = [(key, r.label) for key, r in donor_list_sites.READERS.items()]


class DonorListUrl(models.Model):
    """清冊網址（LK-111）：管理員確認過的年度捐贈名單清冊所在頁（或檔案），爬蟲定期回去看有沒有新年度的檔。
    只在後台出現；讀出來的清冊與捐款跟官網找到的一樣（AnnualDonorList）。"""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="donor_list_urls", verbose_name="組織")
    url = HttpURLField("網址", max_length=1000, help_text="清冊所在的網頁（列出各年度清冊的那一頁）或清冊檔案")
    note = models.CharField("備註", max_length=300, blank=True)
    reader = models.CharField(
        "讀法", max_length=30, blank=True, choices=READER_CHOICES,
        help_text="通用讀法找不到清冊或看不出接受／支付的網站，選該站的專屬讀法（LK-124）；空白＝通用讀法",
    )
    active = models.BooleanField("啟用", default=True, help_text="取消勾選：爬蟲不再去看這個網址（已讀進的清冊保留）")
    created_at = models.DateTimeField("建立時間", auto_now_add=True)
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "清冊網址"
        verbose_name_plural = "清冊網址"
        ordering = ["organization_id", "url"]
        constraints = [models.UniqueConstraint(fields=["organization", "url"], name="uniq_donor_list_url")]

    def __str__(self):
        return self.url


class Grant(SourceMixin):
    """政府對民間團體的補(捐)助（LK-19）：各機關依規定每季公開的核定案件，一行一筆。
    金額是「含累積金額」的核定金額；同一案件下一季的表金額變了就更新同一筆（以 external_id 認）。"""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="grants", verbose_name="組織")
    external_id = models.CharField("來源編號", max_length=40, db_index=True)
    year = models.PositiveSmallIntegerField("年度（民國）", db_index=True)
    quarter = models.PositiveSmallIntegerField("資料截至第幾季", default=4)
    agency = models.CharField("補助機關", max_length=100)
    county = models.CharField("所屬縣市", max_length=20, blank=True)
    recipient = models.CharField("表上的受補助對象", max_length=300)
    facility = models.CharField(
        "附設單位", max_length=200, blank=True, help_text="表上寫「某某基金會附設某某中心」時，補助算給基金會，這裡記附設單位名稱。"
    )
    purpose = models.CharField("補助事項或用途", max_length=500)
    approved_on = models.DateField("核准日期", null=True, blank=True)
    amount = models.BigIntegerField("核定金額（含累積）")

    class Meta:
        verbose_name = "政府補助"
        verbose_name_plural = "政府補助"
        ordering = ["-year", "-amount", "id"]
        constraints = [models.UniqueConstraint(fields=["source_name", "external_id"], name="uniq_grant_source_id")]

    def __str__(self):
        return f"{self.year} {self.agency} {self.purpose}"


class Penalty(SourceMixin):
    class Category(models.TextChoices):
        # 前台依這個分開標示（LK-36）；加新類別：這裡加一項、前台 PENALTY_CATEGORY 加標籤（改 choices 不動資料表）
        FUNDRAISING = "fundraising", "公益勸募"
        LABOR = "labor", "勞動法令"
        ENVIRONMENT = "environment", "環境保護"
        PROCUREMENT = "procurement", "政府採購停權"
        SUBSIDY_STOP = "subsidy_stop", "社福補助停止"  # LK-67
        CHILD_WELFARE = "child_welfare", "兒少權益"  # LK-172
        LONG_TERM_CARE = "long_term_care", "長期照顧"  # LK-350
        PRESCHOOL = "preschool", "教保服務"  # LK-349

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="penalties", verbose_name="組織")
    external_id = models.CharField("來源編號", max_length=50, blank=True)
    decided_on = models.DateField("處分日期", null=True, blank=True)
    authority = models.CharField("處分機關", max_length=200, blank=True)
    document_no = models.CharField("文號", max_length=200, blank=True)
    content = models.TextField("處分內容")
    fine_text = models.CharField("罰鍰", max_length=300, blank=True)
    reason = models.TextField("處分理由", blank=True)
    category = models.CharField("類別", max_length=20, choices=Category.choices, default=Category.FUNDRAISING,
                                db_index=True)
    law = models.CharField("違反法條", max_length=300, blank=True, help_text="例：廢棄物清理法第27條第11款")

    class Level(models.TextChoices):
        # LK-57：規則在 orgs/penalty_levels.py；組織頁直接顯示＝任何時期的重大＋近 5 年的一般（scoring.penalty_shown_q）
        MAJOR = "major", "重大"
        GENERAL = "general", "一般"
        MINOR = "minor", "輕微"

    class LevelSource(models.TextChoices):
        RULE = "rule", "依規則自動判斷"
        ADMIN = "admin", "管理員指定"

    level = models.CharField("等級", max_length=10, choices=Level.choices, default=Level.GENERAL, db_index=True)
    level_source = models.CharField(
        "等級來源", max_length=10, choices=LevelSource.choices, default=LevelSource.RULE,
        help_text="管理員指定的等級，重新分級時不會被改回；改回「依規則自動判斷」存檔就會重算。",
    )
    level_note = models.CharField("狀況說明", max_length=200, blank=True, help_text="重大紀錄的白話說明，由規則產生。")

    class Meta:
        verbose_name = "受裁罰紀錄"
        verbose_name_plural = "受裁罰紀錄"
        ordering = ["-decided_on"]

    def __str__(self):
        return f"{self.decided_on or '日期不明'} {self.content[:20]}"

    def apply_level_rules(self) -> None:
        """依 orgs/penalty_levels.py 算等級與狀況說明；勞動類順便把處分內容裡的法條回填到 law。管理員指定的等級不動。"""
        from . import penalty_levels

        if self.category == self.Category.LABOR and not self.law:
            self.law = penalty_levels.labor_law(self.content)
        level, note = penalty_levels.classify(self.category, self.content, self.reason, self.fine_text, self.law)
        if self.level_source != self.LevelSource.ADMIN:
            self.level = level
        self.level_note = note if self.level == self.Level.MAJOR else ""

    def save(self, *args, **kwargs):
        self.apply_level_rules()
        if (fields := kwargs.get("update_fields")) is not None:
            kwargs["update_fields"] = {*fields, "law", "level", "level_note"}
        super().save(*args, **kwargs)


class OrgCategory(models.Model):
    """組織的分類（代號見 orgs/taxonomy.py）。管理員拿掉的保留成 excluded，自動分類不會再加回來。"""

    class Source(models.TextChoices):
        OFFICIAL = "official", "官方（勸募用途）"
        INFERRED = "inferred", "依名稱推測"
        ADMIN = "admin", "管理員指定"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="categories", verbose_name="組織")
    code = models.CharField("分類代號", max_length=40, db_index=True)
    source = models.CharField("來源", max_length=10, choices=Source.choices)
    excluded = models.BooleanField("管理員拿掉", default=False, help_text="勾選＝這個分類不適用，自動分類不會再加回來。")

    class Meta:
        verbose_name = "組織分類"
        verbose_name_plural = "組織分類"
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_org_category")]

    def __str__(self):
        from .taxonomy import LABELS

        return LABELS.get(self.code, self.code)


class OrgDocument(models.Model):
    """組織官網上公開的報告檔（LK-17）：財務報告、年報、工作／成果報告。只收近 5 年，年度看 period.annual_q。"""

    class Kind(models.TextChoices):
        FINANCIAL = "financial", "財務報告"
        ANNUAL = "annual", "年報"
        WORK = "work", "工作／成果報告"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="documents", verbose_name="組織")
    year = models.PositiveSmallIntegerField("年度（民國）", db_index=True)
    kind = models.CharField("種類", max_length=10, choices=Kind.choices)
    title = models.CharField("標題", max_length=200)
    url = HttpURLField("檔案網址", max_length=1000)
    found_on = HttpURLField("在哪一頁找到", max_length=1000, blank=True)
    source_name = models.CharField("來源名稱", max_length=100, blank=True)
    # 財報與工作報告的合訂本（LK-122）：種類是財務報告，揭露層級的「年報或工作／成果報告」也算它
    also_report = models.BooleanField("也是年報／工作報告（合訂本）", default=False)
    # 讀數字用的檔案網址（LK-218）：網址不是 .pdf 結尾、但確認過是 PDF 的下載網址（＝檔案網址），
    # 或網頁形式的報告頁裡找到的 PDF。空白＝照檔案網址判斷（.pdf／雲端檔案才讀）
    file_url = HttpURLField("讀數字用的檔案網址", max_length=1000, blank=True)
    # 每月報告的系列（LK-287）：同一年、同一系列的月報在組織頁收合成一行（例：一起夢想「支持一起夢想運作」）。
    # 空白＝一般報告，照原樣一筆一行；月份給收合後由新到舊排（標題字串排會把 10 月排在 2 月前）
    series = models.CharField("每月報告系列", max_length=100, blank=True)
    month = models.PositiveSmallIntegerField("月份", null=True, blank=True)
    created_at = models.DateTimeField("收錄時間", auto_now_add=True)

    class Meta:
        verbose_name = "報告文件"
        verbose_name_plural = "報告文件"
        ordering = ["-year", "kind", "title"]
        constraints = [models.UniqueConstraint(fields=["organization", "url"], name="uniq_org_document_url")]

    def __str__(self):
        return f"{self.year} {self.title}"


class FinancialYear(models.Model):
    """一個組織一個會計年度的財務摘要（LK-17），欄位參照 Candid 的 Financials：收入、支出、資產負債。

    金額都是新臺幣元；報告沒列的留空（不是 0）。管理員在後台改過就勾 locked，爬蟲不再覆蓋。"""

    class Method(models.TextChoices):
        AI = "ai", "AI 讀取報告"
        MANUAL = "manual", "管理員輸入"
        # LK-25：政府網站公開的決算（衛福部社家署）、讀報告 PDF 文字、掃描檔影像辨識
        OFFICIAL = "official", "政府公開決算"
        TEXT = "text", "讀取報告文字"
        OCR = "ocr", "影像辨識（可能有誤）"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="financials", verbose_name="組織")
    year = models.PositiveSmallIntegerField("年度（民國）", db_index=True)
    # 收入
    total_revenue = models.BigIntegerField("總收入", null=True, blank=True)
    contributions = models.BigIntegerField("捐款收入", null=True, blank=True)
    government_grants = models.BigIntegerField("政府補助", null=True, blank=True)
    program_service_revenue = models.BigIntegerField("業務／服務收入", null=True, blank=True)
    investment_income = models.BigIntegerField("利息與投資收入", null=True, blank=True)
    other_revenue = models.BigIntegerField("其他收入", null=True, blank=True)
    # 支出
    total_expenses = models.BigIntegerField("總支出", null=True, blank=True)
    program_expenses = models.BigIntegerField("業務／服務支出", null=True, blank=True)
    admin_expenses = models.BigIntegerField("行政管理支出", null=True, blank=True)
    fundraising_expenses = models.BigIntegerField("募款支出", null=True, blank=True)
    # 按費用性質分類（LK-215）：報表只分人事、辦公、活動業務，沒有分業務／行政／募款時，「每 100 元」照這個畫
    personnel_expenses = models.BigIntegerField("人事費", null=True, blank=True)
    office_expenses = models.BigIntegerField("辦公（行政）費", null=True, blank=True)
    activity_expenses = models.BigIntegerField("會議、活動與業務費", null=True, blank=True)
    # 餘絀與資產負債
    surplus = models.BigIntegerField("本期餘絀", null=True, blank=True)
    total_assets = models.BigIntegerField("年底資產總額", null=True, blank=True)
    total_liabilities = models.BigIntegerField("年底負債總額", null=True, blank=True)
    net_assets = models.BigIntegerField("年底淨資產", null=True, blank=True)
    audited = models.BooleanField("經會計師查核", null=True, blank=True)
    document_url = HttpURLField("數字出自哪份報告", max_length=1000, blank=True)
    document_title = models.CharField("報告標題", max_length=200, blank=True)
    method = models.CharField("怎麼來的", max_length=10, choices=Method.choices, default=Method.MANUAL)
    notes = models.CharField("備註", max_length=300, blank=True)
    locked = models.BooleanField("管理員改過（爬蟲不覆蓋）", default=False)
    source_name = models.CharField("來源名稱", max_length=100, blank=True)
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "年度財務"
        verbose_name_plural = "年度財務"
        ordering = ["-year"]
        constraints = [models.UniqueConstraint(fields=["organization", "year"], name="uniq_financial_year")]

    def __str__(self):
        return f"{self.year} 年度財務"

    @property
    def program_expense_ratio(self) -> int | None:
        """業務支出占比（%）：業務支出 ÷ 總支出，口徑見 tickets/LK-17〈數字口徑〉。"""
        if not self.total_expenses or self.program_expenses is None:
            return None
        return round(self.program_expenses * 100 / self.total_expenses)


class CourtRegistration(models.Model):
    """司法院法人登記公告（LK-31）：法院公告的設立、變更、解散、清算登記，一個公告一筆（法院＋登記案號）。

    對不到組織的也存（organization 空白、前台不顯示），後台可手動指定；指定過的重新比對不會改掉。
    董事、監察人等人名一律不存；營運狀態欄位不受這裡影響（財政部名冊說了算），解散只另外標示。"""

    class CaseType(models.TextChoices):
        SETUP = "setup", "設立登記"
        CHANGE = "change", "變更登記"
        DISSOLUTION = "dissolution", "解散登記"
        LIQUIDATOR = "liquidator", "清算人任免或變更登記"
        LIQUIDATION_END = "liquidation_end", "清算終結登記"

    class Category(models.TextChoices):
        ASSOCIATION = "association", "社團"
        FOUNDATION = "foundation", "財團"

    # 最新一筆是這兩種 → 組織頁頁首標示「已向法院辦理解散」
    DISSOLVED_TYPES = (CaseType.DISSOLUTION, CaseType.LIQUIDATION_END)

    organization = models.ForeignKey(
        Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name="court_registrations",
        verbose_name="組織",
    )
    org_manual = models.BooleanField(
        "組織由管理員指定", default=False, help_text="管理員指定（或清掉）過組織就會勾起；重新比對時不會改掉。"
    )
    court = models.CharField("法院", max_length=50, db_index=True)
    case_no = models.CharField("登記案號", max_length=80)
    reg_no = models.CharField("登記號數", max_length=30, blank=True)
    category = models.CharField("類別", max_length=12, choices=Category.choices, blank=True)
    name = models.CharField("公告上的法人名稱", max_length=200, db_index=True)
    case_type = models.CharField("案由", max_length=20, choices=CaseType.choices, db_index=True)
    posted_on = models.DateField("公告日期", null=True, blank=True, db_index=True)
    registered_on = models.DateField("登記日期", null=True, blank=True)
    property_total = models.BigIntegerField("財產總額", null=True, blank=True)
    change_items = models.JSONField("變更事項", default=list, blank=True, help_text="只存類別（例：董監事、主事務所），不存原文。")
    detail_fetched = models.BooleanField("已讀過公告內頁", default=False)
    source_name = models.CharField("來源名稱", max_length=100, blank=True)
    source_url = HttpURLField("公告網址", max_length=500, blank=True)
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "法院登記公告"
        verbose_name_plural = "法院登記公告"
        ordering = ["-posted_on", "-id"]
        constraints = [models.UniqueConstraint(fields=["court", "case_no"], name="uniq_court_registration")]

    def __str__(self):
        return f"{self.posted_on or '日期不明'} {self.court} {self.name} {self.get_case_type_display()}"


class CareEvaluation(models.Model):
    """兒少安置及教養機構評鑑結果（LK-174）：主管機關依兒少權益法第 84 條定期評鑑、公布的等第，一個年度一家一筆（年度＋機構名稱）。

    只當參考資訊顯示在組織頁：丙、丁等不是裁罰、不進揭露指數（不寫進 Penalty，scoring 不讀這張表）。
    名單沒有統編：機構名稱或「某某附設」的某某跟組織名稱完全相同才自動對到；附設機構對到母法人。
    對不到的也存（organization 空白、前台不顯示），後台可手動指定；指定過的重新匯入不會改掉。"""

    class Grade(models.TextChoices):
        EXCELLENT = "優", "優等"
        A = "甲", "甲等"
        B = "乙", "乙等"
        C = "丙", "丙等"
        D = "丁", "丁等"

    organization = models.ForeignKey(
        Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name="care_evaluations",
        verbose_name="組織",
    )
    org_manual = models.BooleanField(
        "組織由管理員指定", default=False, help_text="管理員指定（或清掉）過組織就會勾起；重新匯入不會改掉。"
    )
    year = models.PositiveSmallIntegerField("評鑑年度（民國）", db_index=True)
    seq = models.PositiveSmallIntegerField("來源上的序號")
    name = models.CharField("機構名稱", max_length=200, db_index=True)
    grade = models.CharField("等第", max_length=1, choices=Grade.choices)
    recheck = models.BooleanField("有複評", null=True, blank=True, help_text="來源沒寫是空白。")
    recheck_passed = models.BooleanField("複評通過", null=True, blank=True)
    note = models.CharField("等第說明", max_length=100, blank=True, help_text="來源等第後面括號裡的說明，例：106年臺北市自行辦理。")
    city = models.CharField("所在縣市", max_length=10, blank=True)
    authority = models.CharField("主管機關", max_length=50, blank=True)
    source_name = models.CharField("來源名稱", max_length=100, blank=True)
    source_url = HttpURLField("公告網址", max_length=500, blank=True)
    file_url = HttpURLField("結果檔案網址", max_length=500, blank=True)
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "兒少安置機構評鑑"
        verbose_name_plural = "兒少安置機構評鑑"
        ordering = ["-year", "seq"]
        constraints = [models.UniqueConstraint(fields=["year", "name"], name="uniq_care_evaluation")]

    def __str__(self):
        return f"{self.year} 年度 {self.name} {self.grade}"


class RegistryEntry(SourceMixin):
    """主管機關名冊上的一家（LK-32 教育部主管的教育財團法人；LK-191 內政部的寺廟、宗教基金會、全國性人民團體）。

    寺廟名冊有統編的用統編對；其餘名冊沒有統編：名稱跟組織名稱完全相同且唯一才自動連起來，對不上的照樣存（organization 留空、前台不顯示），
    管理員在後台指定組織後勾 org_manual，之後重新匯入不再改它對到哪個組織。
    名冊上的董事長、執行長、理事長、負責人、聯絡人姓名與聯絡方式、地址都不存。"""

    organization = models.ForeignKey(
        Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name="registry_entries",
        verbose_name="對應組織",
    )
    org_manual = models.BooleanField(
        "組織由管理員指定", default=False, help_text="管理員改過對應組織就會勾起；重新匯入不會改掉。"
    )
    external_id = models.CharField("來源編號", max_length=50)
    authority = models.CharField("主管機關", max_length=50)
    registry_name = models.CharField("名冊上的名稱", max_length=200, db_index=True)
    permit_no = models.CharField("設立許可文號", max_length=100, blank=True)
    founded_on = models.DateField("設立日期", null=True, blank=True)
    permitted_assets = models.BigIntegerField("許可設立財產總額", null=True, blank=True)
    registered_assets = models.BigIntegerField("最新登記財產總額", null=True, blank=True)
    purpose = models.TextField("成立宗旨", blank=True)
    main_business = models.TextField("主要業務", blank=True)
    service_targets = models.CharField("服務對象", max_length=300, blank=True)
    business_category = models.CharField("主要業務類別", max_length=300, blank=True)
    status = models.CharField("名冊狀態", max_length=20, blank=True)
    religion = models.CharField("教別", max_length=30, blank=True, help_text="寺廟名冊（LK-191）。")
    registration = models.CharField("登記別", max_length=20, blank=True, help_text="寺廟名冊：正式登記／補辦登記（LK-191）。")
    group_type = models.CharField("團體類別", max_length=50, blank=True,
                                  help_text="地方人民團體名冊：社會服務及慈善團體、宗親會、社區發展協會…（LK-240）。")
    county = models.CharField("名冊縣市", max_length=10, blank=True,
                              help_text="地方名冊、寺廟名冊上的縣市；只拿來核對，前台不另外顯示（LK-240）。")
    registry_ubn = models.CharField("名冊上的統編", max_length=8, blank=True,
                                    help_text="寺廟名冊有些列有統編；給政治人物受贈方新增組織時核對用（LK-240）。")
    data_date = models.DateField("名冊資料日期", null=True, blank=True, help_text="資料集最近更新日。")
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "主管機關名冊"
        verbose_name_plural = "主管機關名冊"
        ordering = ["authority", "registry_name"]
        constraints = [models.UniqueConstraint(fields=["source_name", "external_id"], name="uniq_registry_source_id")]

    def __str__(self):
        return f"{self.authority} {self.registry_name}"


class OrgMission(models.Model):
    """組織理念（LK-54）：從組織官網抓到、管理員核准後的成立宗旨與一句話介紹。一個組織一筆。

    前台顯示的優先順序在 orgs/mission.py：管理員改過的 > 教育部等主管機關名冊的宗旨 > 這裡的官網宗旨。
    管理員在後台改過就勾 locked，之後官網重抓、核准都不覆蓋。"""

    class Method(models.TextChoices):
        CLAUDE = "claude", "Claude 摘要"
        FIRST_SENTENCE = "first_sentence", "取原文第一句"
        MANUAL = "manual", "管理員填寫"

    class Origin(models.TextChoices):
        """原文從哪來（LK-65）；同一個組織，前面的有了就不被後面的蓋掉：名冊 > 會員頁 > 官網 > 一起夢想機構頁。"""
        REGISTRY = "registry", "主管機關名冊"
        TWNPOS = "twnpos", "台灣公益資訊中心會員頁"
        WEBSITE = "website", "組織官網"
        FIVE_TEN = "five_ten", "台灣一起夢想公益協會機構頁"  # LK-270

    organization = models.OneToOneField(
        Organization, on_delete=models.CASCADE, related_name="mission", verbose_name="組織"
    )
    text = models.TextField("宗旨原文")
    summary = models.CharField("一句話介紹", max_length=80, help_text="40 字內；顯示在組織名稱下方與推薦卡。")
    intro = models.TextField("幾行介紹", blank=True, help_text="一行一句（最多 3 行）：想達成什麼、做哪些事、幫助誰。顯示在組織頁頂端。")
    origin = models.CharField("原文出處", max_length=20, choices=Origin.choices, default=Origin.WEBSITE)
    summary_method = models.CharField("摘要方式", max_length=20, choices=Method.choices, default=Method.FIRST_SENTENCE)
    source_name = models.CharField("來源", max_length=100, blank=True)
    source_url = HttpURLField("原文網址", max_length=1000, blank=True)
    fetched_on = models.DateField("抓取日", null=True, blank=True)
    locked = models.BooleanField("管理員改過", default=False, help_text="勾起後官網重抓不會覆蓋。")
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "組織理念（官網）"
        verbose_name_plural = "組織理念（官網）"
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.organization_id} {self.summary}"


class AgencyReport(models.Model):
    """一起夢想代募款的微型社福，每月的款項使用報告（LK-271）：一個組織一個月一份，金額是組織自己填報的。
    這些錢已經算在一起夢想自己的勸募實募裡，所以不進「近 5 年公開募款」、不進任何全站加總。
    讀不出來的欄位留空（不是 0）；2021 年只有連結。隱藏的月份任何公開出口與層級判斷都不算，統一用 visible()。"""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="agency_reports", verbose_name="組織")
    year = models.PositiveSmallIntegerField("西元年")
    month = models.PositiveSmallIntegerField("月份")
    raised = models.BigIntegerField("本月捐款", null=True, blank=True)
    topped_up = models.BigIntegerField("一起夢想填補", null=True, blank=True, help_text="募不足時一起夢想補上的錢，不算捐款；2025 年 4 月起才有。")
    spent = models.BigIntegerField("本月支出", null=True, blank=True, help_text="捐款＋填補－支出要等於本月餘款才存；2025 年 4 月起才有。")
    balance = models.BigIntegerField("本月餘款", null=True, blank=True)
    total_balance = models.BigIntegerField("累計餘款", null=True, blank=True)
    url = HttpURLField("報告網址", max_length=500)
    source_name = models.CharField("來源", max_length=100, blank=True)
    hidden = models.BooleanField("隱藏", default=False, help_text="勾起來前台不顯示這個月、合計也不算；重新抓取不會取消隱藏。")
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "一起夢想月報"
        verbose_name_plural = "一起夢想月報"
        ordering = ["-year", "-month"]
        constraints = [models.UniqueConstraint(fields=["organization", "year", "month"], name="uniq_agency_report_month")]

    def __str__(self):
        return f"{self.organization_id} {self.year}-{self.month:02d}"

    @classmethod
    def visible(cls):
        return cls.objects.filter(hidden=False)


class OrgAlias(models.Model):
    """組織別名（LK-142）：大家習慣的簡稱（家扶、世展、TFT）。搜尋同時比對別名，別名完全相同的排最前面；
    搜尋結果卡在名稱下方顯示「又稱：家扶」。來源與抽取規則見 orgs/aliases.py。"""

    class Source(models.TextChoices):
        CURATED = "curated", "整理清單"
        MISSION = "mission", "官網理念自稱"
        ADMIN = "admin", "管理員新增"
        FORMER_NAME = "former_name", "申請時的名稱（政府名冊改名前，LK-224）"
        SEARCH_AI = "search_ai", "每週 AI 判讀搜不到的字（LK-316）"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="aliases", verbose_name="組織")
    name = models.CharField("別名", max_length=50)
    name_key = models.GeneratedField(
        expression=NameKey("name"), output_field=models.CharField(max_length=50), db_persist=True, db_index=True
    )
    source = models.CharField("來源", max_length=20, choices=Source.choices, default=Source.ADMIN)
    source_url = HttpURLField("出處網址", max_length=500, blank=True)

    class Meta:
        verbose_name = "別名"
        verbose_name_plural = "別名"
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="orgalias_org_name_uniq")]

    def __str__(self):
        return self.name


class OrgLogo(models.Model):
    """組織標誌（LK-68）：從組織官網首頁抓、縮成最長邊 256px 的小圖存在資料庫（不留原圖）。一個組織一筆。

    用途是讓人認出是哪個組織；權利屬於該組織，前台一律標註並附「申請移除或更正」。
    管理員換過圖（manual）的，官網重抓不覆蓋；「不再抓取」的不顯示、也不再抓（組織申請移除時用）。"""

    class Status(models.TextChoices):
        SHOWN = "shown", "顯示"
        HIDDEN = "hidden", "下架（不顯示；官網重抓照樣更新圖，但不會自己恢復顯示）"
        BLOCKED = "blocked", "不再抓取（不顯示，也不再到官網抓；組織申請移除時用）"

    class Method(models.TextChoices):
        LOGO_IMG = "logo_img", "首頁標成 logo 的圖"
        APPLE_TOUCH_ICON = "apple_touch_icon", "apple-touch-icon"
        OG_IMAGE = "og_image", "og:image（方形標誌）"
        FAVICON = "favicon", "favicon（64px 以上）"
        MANUAL = "manual", "管理員上傳"

    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="logo", verbose_name="組織")
    image = models.BinaryField("縮圖", blank=True, default=b"", editable=False)
    sha256 = models.CharField("縮圖雜湊", max_length=64, blank=True, editable=False)
    width = models.PositiveSmallIntegerField("寬", default=0, editable=False)
    height = models.PositiveSmallIntegerField("高", default=0, editable=False)
    content_type = models.CharField("格式", max_length=30, default="image/webp", editable=False)
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.SHOWN, db_index=True)
    method = models.CharField("怎麼找到的", max_length=20, choices=Method.choices, blank=True)
    manual = models.BooleanField("管理員換過圖", default=False, help_text="勾起後官網重抓不會覆蓋。")
    image_url = HttpURLField("原始圖片網址", max_length=1000, blank=True)
    page_url = HttpURLField("在哪一頁找到", max_length=1000, blank=True)
    fetched_on = models.DateField("抓取日", null=True, blank=True)
    note = models.CharField("備註", max_length=300, blank=True, help_text="例：哪一天誰申請移除、為什麼下架。")
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "組織標誌"
        verbose_name_plural = "組織標誌"
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.organization_id} {self.get_status_display()}"

    @property
    def visible(self) -> bool:
        return self.status == self.Status.SHOWN and bool(self.sha256)



class OrgMedia(models.Model):
    """組織自己上傳的標誌與活動照片（LK-70）。只有該組織已核准的管理者（LK-193）與管理員能上傳、刪除。

    圖一律在伺服器重新編碼成 WebP（依 EXIF 轉正後丟掉 EXIF，GPS 定位、機型、時間都不留），原檔不存。
    上傳時必勾兩個授權聲明；勾選人、時間、IP 只有管理員在後台看得到，任何 API 都不回傳。"""

    class Kind(models.TextChoices):
        LOGO = "logo", "標誌"
        PHOTO = "photo", "活動照片"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="media", verbose_name="組織")
    kind = models.CharField("種類", max_length=10, choices=Kind.choices)
    image = models.BinaryField("圖（WebP）", editable=False)
    sha256 = models.CharField("圖雜湊", max_length=64, editable=False)
    width = models.PositiveSmallIntegerField("寬", default=0, editable=False)
    height = models.PositiveSmallIntegerField("高", default=0, editable=False)
    caption = models.CharField("說明", max_length=100, blank=True)
    photographer = models.CharField("攝影者", max_length=50, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="上傳（勾選聲明）的帳號"
    )
    consent_rights = models.BooleanField("聲明：本單位有權授權本站使用", default=False, editable=False)
    consent_people = models.BooleanField("聲明：可辨識的人已同意公開（未成年人已取得法定代理人同意）", default=False, editable=False)
    consent_at = models.DateTimeField("勾選聲明時間", editable=False)
    consent_ip = models.GenericIPAddressField("勾選聲明的 IP", null=True, blank=True, editable=False)
    created_at = models.DateTimeField("上傳時間", auto_now_add=True)

    class Meta:
        verbose_name = "組織上傳的圖"
        verbose_name_plural = "組織上傳的圖"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization"], condition=models.Q(kind="logo"), name="uniq_org_media_logo"),
        ]

    def __str__(self):
        return f"{self.organization_id} {self.get_kind_display()} #{self.pk}"


class DonationCode(SourceMixin):
    """電子發票捐贈碼（LK-32）：用清單上的統編對組織（讀的時候才對，財政部名冊之後才出現的組織也對得到）；
    統編不在組織名冊的照樣存、前台不顯示。"""

    code = models.CharField("捐贈碼", max_length=10)
    ubn = models.CharField("清單上的統編", max_length=8, blank=True, db_index=True)
    registered_name = models.CharField("清單上的名稱", max_length=200)
    short_name = models.CharField("簡稱", max_length=100, blank=True)
    county = models.CharField("縣市", max_length=10, blank=True)
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "發票捐贈碼"
        verbose_name_plural = "發票捐贈碼"
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["source_name", "code"], name="uniq_donation_code_source")]

    def __str__(self):
        return f"{self.code} {self.registered_name}"


class CompanyESG(models.Model):
    """上市櫃公司向主管機關申報的 ESG 彙總資料（LK-39）：一家公司一個報告年度一筆，內容照公司申報原值、不改寫。

    對捐款人：捐款人有統編只用統編對；沒有統編才用公司全名的比對寫法（identity_key）對。
    管理員解除對應會勾 link_blocked，之後重抓（含新的報告年度）都不再自動接回。"""

    class Market(models.TextChoices):
        LISTED = "listed", "上市"
        OTC = "otc", "上櫃"

    market = models.CharField("市場", max_length=8, choices=Market.choices)
    code = models.CharField("公司代號", max_length=10)
    name = models.CharField("公司全名", max_length=200)
    short_name = models.CharField("簡稱", max_length=100, blank=True)
    ubn = models.CharField("統一編號", max_length=8, blank=True, db_index=True)
    website = HttpURLField("公司網站", max_length=300, blank=True)
    report_year = models.PositiveSmallIntegerField("報告年度（民國）")
    published_on = models.DateField("出表日期", null=True, blank=True)
    donor = models.ForeignKey(
        Donor, on_delete=models.SET_NULL, null=True, blank=True, related_name="esg_reports", verbose_name="對應的捐款人"
    )
    link_blocked = models.BooleanField(
        "管理員解除對應", default=False, help_text="勾起來就不會自動對到捐款人（重抓、新年度都一樣）。"
    )
    scope1 = models.DecimalField("範疇一排放量（噸 CO2e）", max_digits=20, decimal_places=4, null=True, blank=True)
    scope1_verified = models.CharField("範疇一取得驗證", max_length=20, blank=True)
    scope2 = models.DecimalField("範疇二排放量（噸 CO2e）", max_digits=20, decimal_places=4, null=True, blank=True)
    scope2_verified = models.CharField("範疇二取得驗證", max_length=20, blank=True)
    scope3 = models.DecimalField("範疇三排放量（噸 CO2e）", max_digits=20, decimal_places=4, null=True, blank=True)
    scope3_verified = models.CharField("範疇三取得驗證", max_length=20, blank=True)
    renewable_ratio = models.DecimalField("再生能源使用率（%）", max_digits=9, decimal_places=4, null=True, blank=True)
    female_manager_ratio = models.DecimalField("女性主管占比（%）", max_digits=9, decimal_places=4, null=True, blank=True)
    salary_median = models.PositiveIntegerField("非主管全時員工薪資中位數（仟元/人）", null=True, blank=True)
    climate_governance = models.TextField("董事會與管理階層的氣候監督", blank=True)
    climate_strategy = models.TextField("氣候風險與機會對業務、策略的影響", blank=True)
    climate_actions = models.TextField("極端氣候事件與轉型行動", blank=True)
    transition_plan = models.TextField("氣候轉型計畫", blank=True)
    climate_targets = models.TextField("氣候目標與進度", blank=True)
    source_name = models.CharField("來源名稱", max_length=100, blank=True)
    source_url = HttpURLField("來源網址", max_length=500, blank=True)
    fetched_at = models.DateTimeField("抓取時間", auto_now=True)

    class Meta:
        verbose_name = "上市櫃公司 ESG"
        verbose_name_plural = "上市櫃公司 ESG"
        ordering = ["market", "code", "-report_year"]
        constraints = [
            models.UniqueConstraint(fields=["market", "code", "report_year"], name="uniq_company_esg_year"),
        ]

    def __str__(self):
        return f"{self.short_name or self.name}（{self.get_market_display()} {self.code}）{self.report_year} 年度"


class OrgProgram(models.Model):
    """服務計畫（LK-59）：從組織官網整理出、管理員核准後的「這個組織長期在做的服務」。

    官網重抓核准後，沒鎖的整批換新；管理員改過（locked）或隱藏的留著不動。"""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="programs", verbose_name="組織")
    name = models.CharField("計畫名稱", max_length=60)
    description = models.CharField("做什麼", max_length=300, blank=True)
    audience = models.CharField("服務對象", max_length=60, blank=True)
    region = models.CharField("服務地區", max_length=40, blank=True)
    source_name = models.CharField("來源", max_length=100, blank=True)
    source_url = HttpURLField("原頁網址", max_length=1000, blank=True)
    fetched_on = models.DateField("抓取日", null=True, blank=True)
    position = models.PositiveSmallIntegerField("排序", default=0, help_text="小的排前面。")
    hidden = models.BooleanField("隱藏", default=False, help_text="勾起來前台不顯示。")
    locked = models.BooleanField("管理員改過", default=False, help_text="勾起後官網重抓不會覆蓋或刪除。")
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "服務計畫（官網）"
        verbose_name_plural = "服務計畫（官網）"
        ordering = ["organization", "position", "id"]

    def __str__(self):
        return f"{self.organization_id} {self.name}"


class OrgMetric(models.Model):
    """成果數字（LK-59）：組織官網自己公布、已經做到的成果（例：註冊使用者 5,570,000+），核准後顯示。

    同一個指標不同時間各存一筆，前台同名兩年以上畫小折線。value 是讀出的數字（排序、畫線用），
    畫面上照官網原寫法顯示 value_text。quote 是原文那一句，爬蟲確認過真的出現在原頁上。"""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="metrics", verbose_name="組織")
    label = models.CharField("指標", max_length=40, help_text="這個數字在算什麼，例：註冊使用者。")
    value = models.FloatField("數值")
    value_text = models.CharField("原文寫法", max_length=30, help_text="例：5,570,000+")
    unit = models.CharField("單位", max_length=20, blank=True)
    as_of = models.CharField("數據時間", max_length=7, blank=True, help_text="西元 YYYY 或 YYYY-MM；看不出來留空。")
    quote = models.CharField("原文", max_length=200, blank=True)
    source_name = models.CharField("來源", max_length=100, blank=True)
    source_url = HttpURLField("原頁網址", max_length=1000, blank=True)
    fetched_on = models.DateField("抓取日", null=True, blank=True)
    position = models.PositiveSmallIntegerField("排序", default=0, help_text="小的排前面；前台最多顯示 8 個指標。")
    hidden = models.BooleanField("隱藏", default=False, help_text="勾起來前台不顯示。")
    locked = models.BooleanField("管理員改過", default=False, help_text="勾起後官網重抓不會覆蓋。")
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "成果數字（官網）"
        verbose_name_plural = "成果數字（官網）"
        ordering = ["organization", "position", "label", "as_of"]
        constraints = [models.UniqueConstraint(fields=["organization", "label", "as_of"], name="uniq_org_metric_label_as_of")]

    def __str__(self):
        return f"{self.organization_id} {self.label} {self.value_text}"


class OrgPartner(models.Model):
    """企業與基金會夥伴（LK-115）：組織自己在官網夥伴／感謝頁或年報裡寫出的支持單位，由 Claude 整理、程式把關後直接公開
    （照 LK-61，前台標示「AI 從組織公開資料整理」）。

    只收對得到名冊（站上組織、上市櫃公司、站上既有企業／團體捐款人、商工登記）的法人；個人一律不建。
    沒有金額的只是「夥伴」，不算捐款金額與筆數；有金額、有年度的另建一筆捐款（Donation），
    跟別的來源同一筆（同組織、同捐款者、同年、同金額）就不另建，donation 指向那一筆、same_as_other 打勾。
    同一個來源（網頁或報告）重抓時，沒鎖、沒隱藏的整批換新。"""

    class Relation(models.TextChoices):
        SPONSOR = "sponsor", "贊助"
        DONOR = "donor", "捐贈"
        PARTNER = "partner", "合作"

    class SourceKind(models.TextChoices):
        PAGE = "page", "官網網頁"
        DOCUMENT = "document", "年報／成果報告"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="partners", verbose_name="組織")
    donor = models.ForeignKey(Donor, on_delete=models.SET_NULL, null=True, blank=True, related_name="partnerships",
                              verbose_name="捐款人（企業／團體）")
    name = models.CharField("原文名稱", max_length=200, help_text="組織原文的寫法，例：台積電。")
    display_name = models.CharField("名冊名稱", max_length=200, help_text="對到的名冊上的名稱，例：台灣積體電路製造股份有限公司。")
    kind = models.CharField("類型", max_length=12, choices=[c for c in Donor.Kind.choices if c[0] != Donor.Kind.INDIVIDUAL])
    ubn = models.CharField("統一編號", max_length=8, blank=True, db_index=True)
    matched_via = models.CharField("對到哪一份名冊", max_length=40, blank=True)
    relation = models.CharField("關係", max_length=10, choices=Relation.choices, default=Relation.PARTNER)
    year = models.PositiveSmallIntegerField("年度（民國）", null=True, blank=True)
    amount = models.BigIntegerField("金額", null=True, blank=True, help_text="原文有寫、而且那一句對得上才有。")
    amount_text = models.CharField("金額原文", max_length=60, blank=True)
    donation = models.ForeignKey(Donation, on_delete=models.SET_NULL, null=True, blank=True, related_name="partner_rows",
                                 verbose_name="算進的捐款", help_text="有金額、有年度才算進捐款；沒有金額的是夥伴，不算捐款金額與筆數。")
    same_as_other = models.BooleanField("跟別的來源同一筆", default=False,
                                        help_text="同組織、同捐款者、同年、同金額的捐款別的來源已經收過，這筆不另算。")
    source_kind = models.CharField("出處種類", max_length=10, choices=SourceKind.choices, default=SourceKind.PAGE)
    source_title = models.CharField("出處標題", max_length=200, blank=True)
    source_name = models.CharField("來源", max_length=100, blank=True)
    source_url = HttpURLField("出處網址", max_length=1000, blank=True)
    fetched_on = models.DateField("抓取日", null=True, blank=True)
    hidden = models.BooleanField("下架", default=False, help_text="勾起來前台不顯示。")
    locked = models.BooleanField("管理員改過", default=False, help_text="勾起後重抓不會覆蓋或刪除。")
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "企業與基金會夥伴（AI 整理）"
        verbose_name_plural = "企業與基金會夥伴（AI 整理）"
        ordering = ["organization", "-year", "display_name", "id"]

    def __str__(self):
        return f"{self.organization_id} {self.display_name}"


class ControlYuanCase(models.Model):
    """監察院案件（LK-173）：監察院就兒少安置機構發生的事件糾正主管機關、或調查報告寫到這間機構。

    主詞是監察院、對象是主管機關（被糾正機關），組織是事件發生地——**不是裁罰**：不進 Penalty、不影響揭露層級與裁罰分級。
    爬蟲找到的候選一律先進審核佇列（爬蟲資料 kind=cy_case），管理員確認機構是事件發生地、挑好事件類別、核准後才建這一筆。
    案由與案文原文不存（常有人名、姓氏），只存結構化欄位；原文看 PDF 連結。"""

    class CaseType(models.TextChoices):
        CORRECTION = "correction", "糾正"
        INVESTIGATION = "investigation", "調查"
        IMPEACHMENT = "impeachment", "彈劾"

    class EventCategory(models.TextChoices):
        SEXUAL = "sexual", "性侵／性騷擾"
        ABUSE = "abuse", "不當管教／虐待"
        UNREPORTED = "unreported", "未依法通報"
        SUPERVISION = "supervision", "督導不周"
        OTHER = "other", "其他"

    class Mention(models.TextChoices):
        SUMMARY = "summary", "案由"
        BODY = "body", "只在案文"

    class Status(models.TextChoices):
        PUBLISHED = "published", "已上架"
        HIDDEN = "hidden", "已下架"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="control_yuan_cases",
                                     verbose_name="對到的組織")
    case_no = models.CharField("案號", max_length=40, help_text="例：114社正0010、111社調0002。")
    case_type = models.CharField("案件類型", max_length=15, choices=CaseType.choices)
    decided_on = models.DateField("審議日期", null=True, blank=True)
    respondent = models.CharField("被糾正機關", max_length=200, blank=True,
                                  help_text="糾正案文「壹、被糾正機關」寫的機關；調查報告、彈劾案沒有這一項。")
    event_category = models.CharField("事件類別", max_length=15, choices=EventCategory.choices)
    facility_name = models.CharField("案文裡的機構名稱", max_length=200, blank=True)
    mention = models.CharField("提及位置", max_length=10, choices=Mention.choices, default=Mention.SUMMARY,
                               help_text="「只在案文」的前台標「調查報告提及」。")
    pdf_url = HttpURLField("原文 PDF", max_length=500, blank=True)
    page_url = HttpURLField("監察院網頁", max_length=500, blank=True)
    status = models.CharField("審核狀態", max_length=10, choices=Status.choices, default=Status.PUBLISHED, db_index=True,
                              help_text="核准後是「已上架」；改成「已下架」前台就不顯示（不用刪）。")
    source_name = models.CharField("來源名稱", max_length=100, blank=True)
    reviewed_at = models.DateTimeField("核准時間", null=True, blank=True)
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "監察院案件"
        verbose_name_plural = "監察院案件"
        ordering = ["-decided_on", "-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "case_no"], name="uniq_control_yuan_case")]

    def __str__(self):
        return f"{self.case_no} {self.get_case_type_display()}（{self.organization_id}）"
