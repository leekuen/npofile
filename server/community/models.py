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


class Follow(models.Model):
    """捐款人關注的組織（LK-187）：只有本人與管理員看得到；不公開關注人數，組織也看不到誰關注。"""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="follows", verbose_name="捐款人")
    organization = models.ForeignKey("orgs.Organization", on_delete=models.CASCADE, related_name="+", verbose_name="組織")
    created_at = models.DateTimeField("關注時間", auto_now_add=True)
    last_notified_at = models.DateTimeField("最後通知時間", null=True, blank=True)

    class Meta:
        verbose_name = "關注"
        verbose_name_plural = "關注"
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "organization"], name="uniq_follow_user_org")]

    def __str__(self):
        return f"{self.user_id} → {self.organization_id}"


class FollowSetting(models.Model):
    """一個人的關注通知頻率（LK-187）：每週彙整（預設）／每日／不寄。重大裁罰在每週、每日都當天寄。"""

    class Frequency(models.TextChoices):
        WEEKLY = "weekly", "每週一封"
        DAILY = "daily", "每天一封"
        OFF = "off", "不寄信"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="follow_setting")
    frequency = models.CharField("寄信頻率", max_length=10, choices=Frequency.choices, default=Frequency.WEEKLY)

    class Meta:
        verbose_name = "關注通知設定"
        verbose_name_plural = "關注通知設定"

    def __str__(self):
        return self.get_frequency_display()


class WatchEvent(models.Model):
    """被關注的組織出現的一筆新資料（LK-187）：每天排程比對新進的裁罰、清冊、報告、勸募許可後寫進來。
    只記站上本來就公開的資料；同一組織同一筆（kind＋key）只記一次。"""

    class Kind(models.TextChoices):
        PENALTY = "penalty", "新裁罰"
        ANNUAL_LIST = "annual_list", "新年度捐贈清冊"
        DOCUMENT = "document", "新財報／年報"
        PERMIT = "permit", "新勸募許可"

    organization = models.ForeignKey("orgs.Organization", on_delete=models.CASCADE, related_name="+", verbose_name="組織")
    kind = models.CharField("種類", max_length=20, choices=Kind.choices)
    key = models.CharField("來源識別", max_length=100)
    title = models.CharField("標題", max_length=300)
    major = models.BooleanField("重大裁罰", default=False)
    created_at = models.DateTimeField("發現時間", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "關注通知事件"
        verbose_name_plural = "關注通知事件"
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "kind", "key"], name="uniq_watch_event")]

    def __str__(self):
        return self.title


class WatchDelivery(models.Model):
    """哪一筆事件已經寄給誰（LK-187）：排程重跑不會重寄。"""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    event = models.ForeignKey(WatchEvent, on_delete=models.CASCADE, related_name="deliveries")
    sent_at = models.DateTimeField("寄出時間", auto_now_add=True)

    class Meta:
        verbose_name = "關注通知寄送紀錄"
        verbose_name_plural = "關注通知寄送紀錄"
        constraints = [models.UniqueConstraint(fields=["user", "event"], name="uniq_watch_delivery")]


class WatchCursor(models.Model):
    """比對到哪一筆了（LK-187）：每種資料記上次看到的最大 id，下次只看比它新的。第一次跑只記下現況、不補發舊資料。"""

    name = models.CharField(max_length=30, unique=True)
    last_id = models.BigIntegerField(default=0)

    def __str__(self):
        return f"{self.name}: {self.last_id}"


class OrgClaim(models.Model):
    """組織認領（LK-193）：某個登入帳號申請當某個組織頁的管理者。

    只存申請人姓名、要驗證的信箱、狀態與時間（不存電話、職稱、IP）；驗證碼只存雜湊。
    權限判斷只看 community/claims.py 的 can_manage。撤回＝刪掉這筆。
    """

    class Method(models.TextChoices):
        DOMAIN = "domain", "官網網域信箱（驗證碼）"
        MANUAL = "manual", "管理員人工核准"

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
