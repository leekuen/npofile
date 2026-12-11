from django.conf import settings
from django.db import models


class DonorProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="donor_profile")
    display_name = models.CharField("顯示名稱", max_length=50)

    class Meta:
        verbose_name = "捐款人"
        verbose_name_plural = "捐款人"

    def __str__(self):
        return self.display_name


class GoogleAccount(models.Model):
    """捐款人的 Google 帳號（LK-163）：只存 Google 的帳號識別碼（sub）與登入當下的 Email。

    sub 任何 API 都不回傳，後台只顯示「Google 登入：是／否」；不存大頭貼、真名或 Google 的 access token。
    """

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="google_account")
    sub = models.CharField("Google 帳號識別碼", max_length=255, unique=True)
    email = models.EmailField("Google Email", max_length=254)
    created_at = models.DateTimeField("綁定時間", auto_now_add=True)

    class Meta:
        verbose_name = "Google 帳號"
        verbose_name_plural = "Google 帳號"

    def __str__(self):
        return self.email


class Comment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "審核中"
        APPROVED = "approved", "已核准"
        REJECTED = "rejected", "未通過"

    organization = models.ForeignKey("orgs.Organization", on_delete=models.CASCADE, related_name="comments", verbose_name="組織")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comments", verbose_name="作者")
    body = models.TextField("內容", max_length=1000)
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    reject_reason = models.CharField("退回原因", max_length=300, blank=True)
    created_at = models.DateTimeField("留言時間", auto_now_add=True)
    reviewed_at = models.DateTimeField("審核時間", null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="審核人"
    )

    class Meta:
        verbose_name = "留言"
        verbose_name_plural = "留言"
        ordering = ["-created_at"]

    def __str__(self):
        return self.body[:30]

    @property
    def author_name(self) -> str:
        profile = getattr(self.author, "donor_profile", None)
        return profile.display_name if profile else "管理員"


class DataReport(models.Model):
    """前台「資料有誤回報」（LK-61）：資料直接上架、沒有人工逐筆審，靠大家回報錯誤。不用登入。"""

    class Kind(models.TextChoices):
        WRONG = "wrong", "資料有錯"
        AI = "ai", "AI 摘要或讀出的數字不對"
        MISSING = "missing", "少了資料"
        REMOVE = "remove", "希望下架（例如個人資料）"
        IMAGE = "image", "圖片（標誌）有誤或希望移除"
        OTHER = "other", "其他"

    organization = models.ForeignKey(
        "orgs.Organization", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="組織"
    )
    page_url = models.CharField("在哪一頁", max_length=500, blank=True)
    kind = models.CharField("問題類型", max_length=10, choices=Kind.choices, default=Kind.WRONG)
    message = models.TextField("內容", max_length=2000)
    contact = models.CharField("聯絡方式（選填）", max_length=200, blank=True)
    created_at = models.DateTimeField("回報時間", auto_now_add=True)
    handled = models.BooleanField("處理完了", default=False, db_index=True)
    handled_note = models.CharField("處理備註", max_length=300, blank=True)

    class Meta:
        verbose_name = "資料回報"
        verbose_name_plural = "資料回報"
        ordering = ["handled", "-created_at"]

    def __str__(self):
        return self.message[:30]


class OrgSubmission(models.Model):
    """組織承辦人在工具包貼的報告網址（LK-106）：排程讀一遍，讀到的報告進審核佇列（來源「組織提供」），管理員核准才上架。"""

    class Kind(models.TextChoices):
        FINANCIAL = "financial", "財務報告"
        ANNUAL = "annual", "年報"
        WORK = "work", "工作／成果報告"

    class Status(models.TextChoices):
        QUEUED = "queued", "排隊中"
        READING = "reading", "讀取中"
        READ = "read", "已讀"
        NOTHING = "nothing", "讀了但沒找到報告"
        FAILED = "failed", "讀不到"

    organization = models.ForeignKey(
        "orgs.Organization", on_delete=models.CASCADE, related_name="+", verbose_name="組織"
    )
    url = models.URLField("網址", max_length=1000)
    kind = models.CharField("種類", max_length=10, choices=Kind.choices)
    year = models.PositiveSmallIntegerField("年度（民國）")
    note = models.CharField("補充說明", max_length=500, blank=True)
    contact = models.CharField("聯絡 Email（選填）", max_length=200, blank=True)
    created_at = models.DateTimeField("送出時間", auto_now_add=True)
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.QUEUED, db_index=True)
    read_at = models.DateTimeField("讀取時間", null=True, blank=True)
    result = models.CharField("讀取結果", max_length=500, blank=True)
    found = models.PositiveSmallIntegerField("進審核的筆數", default=0)

    class Meta:
        verbose_name = "組織提供的資料"
        verbose_name_plural = "組織提供的資料"
        ordering = ["-created_at"]

    def __str__(self):
        return f"#{self.pk} {self.url[:60]}"


class DonationSubmission(models.Model):
    """捐款方或受贈方自己提供的一筆捐贈（LK-149）：附公開佐證網址，管理員核對後按「核准並上架」才建立捐款紀錄。"""

    SOURCE_NAME = "當事方提供"

    class Role(models.TextChoices):
        DONOR = "donor", "捐款方"
        RECIPIENT = "recipient", "受贈方"

    class Form(models.TextChoices):
        CASH = "cash", "現金"
        GOODS = "goods", "物資"
        OTHER = "other", "服務或其他"

    class Status(models.TextChoices):
        PENDING = "pending", "待審核"
        APPROVED = "approved", "已上架"
        REJECTED = "rejected", "退回"

    role = models.CharField("送件身分", max_length=10, choices=Role.choices)
    donor_name = models.CharField("捐款方名稱", max_length=200)
    donor_ubn = models.CharField("捐款方統編", max_length=8, blank=True)
    recipient_name = models.CharField("受贈組織名稱", max_length=200)
    recipient_ubn = models.CharField("受贈組織統編", max_length=8, blank=True)
    year = models.PositiveSmallIntegerField("年度（民國）")
    amount = models.BigIntegerField("金額（元）", null=True, blank=True, help_text="沒填＝金額未公開")
    form = models.CharField("捐贈形式", max_length=10, choices=Form.choices, default=Form.CASH)
    evidence_url = models.URLField("佐證網址", max_length=1000)
    note = models.CharField("補充說明", max_length=1000, blank=True)
    contact = models.EmailField("聯絡 Email", max_length=200)
    created_at = models.DateTimeField("送出時間", auto_now_add=True)

    organization = models.ForeignKey(
        "orgs.Organization", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name="受贈組織（站上）", help_text="送件時統編對得到會自動帶入；沒有就由管理員指定，核准前一定要有。",
    )
    donor = models.ForeignKey(
        "orgs.Donor", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name="捐款人（站上）", help_text="留空：核准時用統編或名稱找同一位，找不到就新建企業捐款人。",
    )
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    reject_reason = models.CharField("退回原因", max_length=300, blank=True)
    reviewed_at = models.DateTimeField("審核時間", null=True, blank=True)
    donation = models.ForeignKey(
        "orgs.Donation", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="建立的捐款紀錄"
    )

    class Meta:
        verbose_name = "當事方提供的捐贈"
        verbose_name_plural = "當事方提供的捐贈"
        ordering = ["-created_at"]

    def __str__(self):
        return f"#{self.pk} {self.donor_name} → {self.recipient_name}"


class AdminLoginAttempt(models.Model):
    """後台（/admin/）每一次登入嘗試（LK-150）：拿來算失敗鎖定，也讓管理員看得到有沒有人在猜密碼。"""

    username = models.CharField("帳號", max_length=254, db_index=True)
    ip = models.CharField("IP", max_length=64, blank=True)
    success = models.BooleanField("成功", default=False)
    created_at = models.DateTimeField("時間", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "後台登入紀錄"
        verbose_name_plural = "後台登入紀錄"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.username} {'成功' if self.success else '失敗'}"


class OrgClaim(models.Model):
    """組織認領（LK-193）：某個登入帳號申請當某個組織頁的管理者。

    只存申請人姓名、要驗證的信箱、狀態與時間（不存電話、職稱、IP）；驗證碼只存雜湊。
    權限判斷只看 community/claims.py 的 can_manage。撤回＝刪掉這筆。
    """

    class Method(models.TextChoices):
        DOMAIN = "domain", "官網網域信箱（驗證碼）"
        MANUAL = "manual", "管理員人工核准"

    class Source(models.TextChoices):
        """從哪裡點進管理頁（LK-255）：只有管理員在後台看得到，拿來算「同議題資助者解鎖」帶來幾件認領。"""

        NONE = "", "（沒有標記）"
        PEER_FUNDERS = "peer-funders", "同議題資助者解鎖"
        KIT = "kit", "組織工具包"
        OTHER = "other", "其他"

    class Status(models.TextChoices):
        PENDING_CODE = "pending_code", "等輸入驗證碼"
        PENDING_REVIEW = "pending_review", "等管理員確認"
        APPROVED = "approved", "已核准"
        REJECTED = "rejected", "已退回"
        REVOKED = "revoked", "已撤銷"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="org_claims", verbose_name="帳號")
    organization = models.ForeignKey("orgs.Organization", on_delete=models.CASCADE, related_name="claims", verbose_name="組織")
    name = models.CharField("申請人姓名", max_length=30)
    email = models.EmailField("單位信箱", max_length=254)
    method = models.CharField("驗證方式", max_length=10, choices=Method.choices)
    status = models.CharField("狀態", max_length=20, choices=Status.choices, db_index=True)
    code_hash = models.CharField("驗證碼雜湊", max_length=64, blank=True, editable=False)
    code_sent_at = models.DateTimeField("驗證碼寄出時間", null=True, blank=True, editable=False)
    code_attempts = models.PositiveSmallIntegerField("驗證碼錯誤次數", default=0, editable=False)
    reason = models.CharField("退回／撤銷原因", max_length=300, blank=True, help_text="申請人看得到。")
    source = models.CharField("從哪裡來", max_length=20, choices=Source.choices, blank=True, default="", db_index=True,
                              help_text="從哪裡點進管理頁送出申請（LK-255）；只有管理員看得到。")
    created_at = models.DateTimeField("申請時間", auto_now_add=True)
    decided_at = models.DateTimeField("核准／退回／撤銷時間", null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="處理的管理員"
    )

    class Meta:
        verbose_name = "組織認領"
        verbose_name_plural = "組織認領"
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "organization"], name="uniq_org_claim_user_org")]

    def __str__(self):
        return f"{self.organization_id} {self.name}（{self.get_status_display()}）"


class OrgApplication(models.Model):
    """申請收錄（LK-221）：站上查不到的組織，由承辦人登入後送資料申請建立組織頁。

    管理員核准（LK-222）時才建立 Organization 與 OrgClaim；核准／退回會送出
    community.signals 的 org_application_approved／org_application_rejected，
    結果通知（LK-223）與上架後補抓資料（LK-224）都接這兩個訊號，不直接改審核程式。
    申請人姓名、信箱、關係只有申請人本人與管理員看得到。
    """

    SOURCE_NAME = "組織自行申請"

    class OrgType(models.TextChoices):
        FOUNDATION = "foundation", "財團法人"
        ASSOCIATION_CORP = "assoc_corp", "社團法人"
        CIVIC_GROUP = "civic", "人民團體"
        RELIGIOUS = "religious", "宗教團體"
        OTHER = "other", "其他"

    class Relation(models.TextChoices):
        STAFF = "staff", "承辦人"
        BOARD = "board", "理監事／董事"
        OTHER = "other", "其他"

    class Status(models.TextChoices):
        PENDING = "pending", "待審核"
        APPROVED = "approved", "已核准"
        REJECTED = "rejected", "退回"
        WITHDRAWN = "withdrawn", "申請人撤回"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="org_applications", verbose_name="申請帳號"
    )
    # ── 組織資料（申請人填）──
    ubn = models.CharField("統一編號", max_length=8, db_index=True)
    name = models.CharField("正式全名", max_length=100)
    org_type = models.CharField("團體類型", max_length=12, choices=OrgType.choices)
    authority = models.CharField("主管機關", max_length=100)
    registration_no = models.CharField("立案（登記）字號", max_length=100)
    founded_on = models.DateField("成立日期", null=True, blank=True)
    address = models.CharField("登記地址", max_length=300)
    city = models.CharField("所在縣市", max_length=10)
    website = models.URLField("官網", max_length=500, blank=True)
    public_contact = models.CharField("公開聯絡電話或信箱", max_length=200, blank=True)
    intro = models.CharField("組織介紹", max_length=200, blank=True)
    report_url = models.URLField("最近一年財報或年報網址", max_length=1000, blank=True)
    evidence_urls = models.JSONField("佐證網址", default=list, help_text="1～3 個公開網址")
    original = models.JSONField(
        "申請人原填資料", default=dict, blank=True, editable=False,
        help_text="送出時的組織欄位快照；管理員核准前修正欄位時，原值留在這裡對照。",
    )
    # ── 申請人 ──
    applicant_name = models.CharField("申請人姓名", max_length=30)
    applicant_email = models.EmailField("單位信箱", max_length=254)
    relation = models.CharField("跟組織的關係", max_length=10, choices=Relation.choices)
    relation_note = models.CharField("關係說明", max_length=100, blank=True)
    email_verified = models.BooleanField("信箱已驗證", default=False)
    code_hash = models.CharField("驗證碼雜湊", max_length=64, blank=True, editable=False)
    code_sent_at = models.DateTimeField("驗證碼寄出時間", null=True, blank=True, editable=False)
    code_attempts = models.PositiveSmallIntegerField("驗證碼錯誤次數", default=0, editable=False)
    # ── 審核 ──
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    reject_reason = models.CharField("退回原因", max_length=300, blank=True, help_text="申請人看得到。")
    previous_reasons = models.JSONField("之前的退回原因", default=list, blank=True, editable=False)
    organization = models.ForeignKey(
        "orgs.Organization", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name="建立／連到的組織",
    )
    created_at = models.DateTimeField("送出時間", auto_now_add=True)
    updated_at = models.DateTimeField("更新時間", auto_now=True)
    decided_at = models.DateTimeField("審核時間", null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="審核的管理員"
    )

    class Meta:
        verbose_name = "申請收錄"
        verbose_name_plural = "申請收錄"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["ubn"], condition=models.Q(status="pending"), name="uniq_pending_org_application_ubn"
            )
        ]

    def __str__(self):
        return f"#{self.pk} {self.name}（{self.ubn}）"


class SubmissionTriage(models.Model):
    """資料回報與組織提交的 AI 初判（LK-277）：Claude 先讀過、伺服器驗過，管理員按「照建議套用」才寫入。

    只有管理員在後台看得到；組織頁、公開 API、開放資料、通知信都沒有。不存回報人聯絡方式、不存個人姓名。
    一筆對到一筆 DataReport 或一筆 OrgSubmission（剛好一個）；重新初判沿用同一筆、覆蓋結果。
    """

    class Status(models.TextChoices):
        QUEUED = "queued", "排隊中"
        RUNNING = "running", "初判中"
        DONE = "done", "完成"
        FAILED = "failed", "失敗"
        APPLIED = "applied", "已套用"

    class Verdict(models.TextChoices):
        NONE = "", "（還沒有）"
        FILL = "fill", "建議補"
        SKIP = "skip", "建議不補"
        HUMAN = "human", "要人工看"

    report = models.OneToOneField(
        DataReport, on_delete=models.CASCADE, null=True, blank=True, related_name="triage", verbose_name="資料回報"
    )
    submission = models.OneToOneField(
        OrgSubmission, on_delete=models.CASCADE, null=True, blank=True, related_name="triage",
        verbose_name="組織提供的資料",
    )
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.QUEUED, db_index=True)
    # 管理員按過「請 Claude 初判」（LK-277）：送出當下自動建的是 False。排程容器只有訂閱權杖時只跑 True 的，
    # 設了 API 金鑰才連自動建的一起跑（金鑰只在排程容器，後台與前台 API 所在的 backend 看不到，見 compose.yaml）
    requested = models.BooleanField("管理員按過初判", default=False)
    verdict = models.CharField("結論", max_length=10, choices=Verdict.choices, blank=True, default="", db_index=True)
    reason = models.TextField("理由", blank=True)
    files = models.JSONField("讀到的檔", default=list, blank=True)
    figures = models.JSONField("讀出的數字", default=list, blank=True)
    actions_ok = models.JSONField("可套用的動作", default=list, blank=True)
    actions_held = models.JSONField("只列建議的動作", default=list, blank=True)
    note_draft = models.CharField("處理備註草稿", max_length=300, blank=True)
    injection_suspected = models.BooleanField("檔案裡疑似藏指令", default=False)
    model = models.CharField("模型", max_length=50, blank=True)
    queued_at = models.DateTimeField("排入時間", auto_now_add=True)
    started_at = models.DateTimeField("開始時間", null=True, blank=True, db_index=True)
    finished_at = models.DateTimeField("結束時間", null=True, blank=True)
    attempts = models.PositiveSmallIntegerField("這輪試了幾次", default=0)
    # 每次開始初判的時間（ISO 字串）：算「今天已初判 N 筆」用，重新初判也算一次（〈數字口徑〉）
    run_starts = models.JSONField("每次開始時間", default=list, blank=True)
    error = models.CharField("失敗原因", max_length=500, blank=True)
    applied_at = models.DateTimeField("套用時間", null=True, blank=True)
    applied_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="套用人"
    )
    before = models.JSONField("套用前的值", default=dict, blank=True)

    class Meta:
        verbose_name = "AI 初判"
        verbose_name_plural = "AI 初判"
        ordering = ["-queued_at"]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(report__isnull=False, submission__isnull=True)
                           | models.Q(report__isnull=True, submission__isnull=False)),
                name="triage_one_target",
            )
        ]

    def __str__(self):
        target = f"回報 #{self.report_id}" if self.report_id else f"提交 #{self.submission_id}"
        return f"{target} {self.get_status_display()}"

    @property
    def target(self):
        return self.report or self.submission

    @property
    def organization(self):
        return self.target.organization
