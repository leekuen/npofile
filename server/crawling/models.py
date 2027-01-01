from django.conf import settings
from django.db import models


class CrawlerSource(models.Model):
    key = models.SlugField("代號", max_length=30, unique=True)
    name = models.CharField("來源名稱", max_length=100)
    url = models.URLField("來源網址", max_length=500, blank=True)
    enabled = models.BooleanField("啟用", default=True)
    auto_approve = models.BooleanField(
        "自動上架", default=True,
        help_text="勾選（預設）：抓到就直接上架；程式或 AI 讀的數字先自動對帳，對不上的才進待審核。"
        "不勾：全部先進待審核清單，管理員核准後才上架。",
    )
    max_items = models.PositiveIntegerField("每次最多抓幾筆", default=0, help_text="0 表示不限制。")
    max_minutes = models.PositiveIntegerField(
        "每次最多跑幾分鐘", default=0, help_text="0 表示不限制。到時間就停，下次接著抓（目前只有勸募活動與捐贈人清冊會接著抓）。"
    )
    description = models.TextField("說明", blank=True)
    last_run_at = models.DateTimeField("最近執行", null=True, blank=True)

    class Meta:
        verbose_name = "爬蟲來源設定"
        verbose_name_plural = "爬蟲來源設定"
        ordering = ["key"]

    def __str__(self):
        return self.name


class CrawlRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "執行中"
        SUCCESS = "success", "完成"
        FAILED = "failed", "失敗"

    source = models.ForeignKey(CrawlerSource, on_delete=models.CASCADE, related_name="runs", verbose_name="來源")
    started_at = models.DateTimeField("開始時間", auto_now_add=True)
    finished_at = models.DateTimeField("結束時間", null=True, blank=True)
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.RUNNING)
    fetched = models.PositiveIntegerField("抓到筆數", default=0)
    created = models.PositiveIntegerField("新資料筆數", default=0)
    applied = models.PositiveIntegerField("已上架筆數", default=0)
    pending = models.PositiveIntegerField("待審核筆數", default=0)
    failed = models.PositiveIntegerField("失敗筆數", default=0)
    error = models.TextField("錯誤訊息", blank=True)
    note = models.CharField("備註", max_length=300, blank=True)

    class Meta:
        verbose_name = "爬蟲執行紀錄"
        verbose_name_plural = "爬蟲執行紀錄"
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.source} {self.started_at:%Y-%m-%d %H:%M}"


class CrawlRecord(models.Model):
    class Kind(models.TextChoices):
        ORG = "org", "組織基本資料"
        ANNUAL = "annual", "年度募款"
        PROJECT = "project", "捐款專案"
        PENALTY = "penalty", "受裁罰紀錄"
        GRANT = "grant", "政府補助"
        DONOR_LIST = "donor_list", "捐贈人清冊"
        DOCUMENT = "document", "官網報告文件"
        FINANCIAL = "financial", "年度財務"
        COURT_REG = "court_reg", "法院登記公告"
        REGISTRY = "registry", "主管機關名冊"
        EINVOICE = "einvoice", "發票捐贈碼"
        ANNUAL_LIST = "annual_list", "年度捐贈名單清冊"
        GIFT = "gift", "企業捐贈公告"
        MISSION = "mission", "成立宗旨"
        IMPACT = "impact", "服務與成果"
        LOGO = "logo", "組織標誌"
        WEBSITE = "website", "組織官網"
        RELIEF = "relief", "賑災專戶捐款"
        PARTNER = "partner", "企業與基金會夥伴"
        MONTHLY_DONATIONS = "monthly_donations", "每月捐款徵信"
        CY_CASE = "cy_case", "監察院案件"  # LK-173：一律待審核，管理員挑事件類別後才上架
        CARE_EVAL = "care_eval", "兒少安置機構評鑑"
        AGENCY_REPORT = "agency_report", "一起夢想月報"  # LK-271

    class Status(models.TextChoices):
        PENDING = "pending", "待審核"
        APPROVED = "approved", "已核准"
        REJECTED = "rejected", "已退回"
        AUTO = "auto", "已自動上架"

    source = models.ForeignKey(CrawlerSource, on_delete=models.CASCADE, related_name="records", verbose_name="來源")
    run = models.ForeignKey(CrawlRun, on_delete=models.SET_NULL, null=True, blank=True, related_name="records", verbose_name="執行")
    kind = models.CharField("資料類型", max_length=20, choices=Kind.choices)
    ubn = models.CharField("統一編號", max_length=8, db_index=True)
    external_id = models.CharField("來源編號", max_length=50, blank=True)
    payload = models.JSONField("內容")
    source_url = models.URLField("來源網址", max_length=500, blank=True)
    content_hash = models.CharField(max_length=64)
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    organization = models.ForeignKey(
        "orgs.Organization", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="對應組織"
    )
    created_at = models.DateTimeField("抓取時間", auto_now_add=True)
    reviewed_at = models.DateTimeField("審核時間", null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="審核人"
    )
    review_note = models.CharField("審核備註", max_length=300, blank=True)

    class Meta:
        verbose_name = "爬蟲資料（審核佇列）"
        verbose_name_plural = "爬蟲資料（審核佇列）"
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["source", "content_hash"], name="uniq_record_content")]

    def __str__(self):
        return f"{self.get_kind_display()} {self.ubn}"


class ActivityProgress(models.Model):
    """衛福部勸募活動的抓取進度：每晚接著抓、只抓新的與有變動的（規則在 crawling/progress.py）。"""

    activity_id = models.CharField("活動編號", max_length=20, unique=True)
    name = models.CharField("活動名稱", max_length=300, blank=True)
    org_name = models.CharField("申請單位", max_length=200, db_index=True)
    ubn = models.CharField("統一編號", max_length=8, blank=True, db_index=True)
    roc_year = models.PositiveSmallIntegerField("勸募年度", db_index=True)
    end_date = models.DateField("活動結束", null=True, blank=True)
    listed_raised = models.BigIntegerField("列表上的實募金額", null=True, blank=True)
    listed_at = models.DateTimeField("最近在列表上看到", null=True, blank=True)
    checked_raised = models.BigIntegerField("上次檢查時的實募金額", null=True, blank=True)
    donors_raised = models.BigIntegerField("清冊抓到時的實募金額", null=True, blank=True)
    has_donor_link = models.BooleanField("活動頁有清冊", default=False)
    has_donor_list = models.BooleanField("清冊已寫進資料庫", default=False)
    unmatched_reason = models.CharField("對不到的原因", max_length=100, blank=True)
    checked_at = models.DateTimeField("最近檢查", null=True, blank=True)
    # 活動頁的備查狀態（LK-43）：用來決定要不要回頭再看；None＝還沒讀過
    result_due_on = models.DateField("成果備查期限", null=True, blank=True)
    result_done = models.BooleanField("成果已備查", null=True, blank=True)
    closed_due_on = models.DateField("結案備查期限", null=True, blank=True)
    closed_done = models.BooleanField("結案已備查", null=True, blank=True)

    class Meta:
        verbose_name = "勸募活動抓取進度"
        verbose_name_plural = "勸募活動抓取進度"
        ordering = ["-roc_year", "activity_id"]

    def __str__(self):
        return f"{self.activity_id} {self.name}"


class CrawlRequest(models.Model):
    """後台按「排入完整爬取」留下的請求；排程每分鐘跑一次 run_crawl_requests 把它做完（LK-26）。"""

    class Status(models.TextChoices):
        QUEUED = "queued", "排隊中"
        RUNNING = "running", "執行中"
        DONE = "done", "完成"
        FAILED = "failed", "失敗"
        CANCELED = "canceled", "已取消"

    sources = models.ManyToManyField(CrawlerSource, related_name="requests", verbose_name="來源")
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.QUEUED, db_index=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="誰按的"
    )
    requested_at = models.DateTimeField("按下時間", auto_now_add=True)
    started_at = models.DateTimeField("開始時間", null=True, blank=True)
    finished_at = models.DateTimeField("結束時間", null=True, blank=True)
    output = models.TextField("執行紀錄", blank=True)
    # 單一組織（LK-224）：申請收錄核准後排入，只跑這個統編的官網抓取與待審核重新對組織，
    # 不跑全站的清舊資料與重算，幾分鐘內結束、不延後部署
    ubn = models.CharField("只跑這個統編", max_length=8, blank=True, default="",
                           help_text="空白＝完整爬取；有填＝只對這個組織跑官網抓取與待審核重新對組織。")

    class Meta:
        verbose_name = "完整爬取請求"
        verbose_name_plural = "完整爬取請求"
        ordering = ["-requested_at"]

    def __str__(self):
        return f"單一組織抓取 #{self.pk}（{self.ubn}）" if self.ubn else f"完整爬取 #{self.pk}"


class ReportReadAttempt(models.Model):
    """讀過、不採用的報告檔（LK-218）：同一個網址之後不再花額度重讀（網址換了算新檔）。
    下載失敗、讀取出錯、名額用完不記，下次照常再試。

    沒讀出數字的，全站都不再讀。範圍或期間不合的（LK-323：據點、單一勸募、期中、預算、別的單位的報表）
    只對這個組織不採用：幾個組織共用一個官網時，同一份檔可能正好是另一個組織自己的財報。

    規則檔不准的（LK-329）程式沒有打開過，記下來是要請管理員自己看（見 ReportToRead）；規則檔每次都重看，網站改成准就會讀。
    管理員看過、沒有數字的改記成「讀過，沒讀出數字」，原因寫「人工看過」。"""

    class Result(models.TextChoices):
        EMPTY = "empty", "讀過，沒讀出數字"
        PARTIAL = "partial", "範圍或期間不合"
        ROBOTS = "robots", "規則檔不准"

    url = models.CharField("檔案網址", max_length=1000)
    ubn = models.CharField("統一編號", max_length=8, db_index=True)
    result = models.CharField("結果", max_length=10, choices=Result.choices, default=Result.EMPTY)
    note = models.CharField("原因", max_length=300, blank=True)
    tried_at = models.DateTimeField("讀取時間", auto_now=True)

    class Meta:
        verbose_name = "未採用報告"
        verbose_name_plural = "未採用報告"
        ordering = ["-tried_at"]
        constraints = [models.UniqueConstraint(fields=["url", "ubn"], name="reportread_url_ubn_uniq")]

    def __str__(self):
        return f"{self.ubn} {self.url}"


class ReportToRead(ReportReadAttempt):
    """後台〈要人工看的報告〉（LK-329）：規則檔不准程式打開、那一年還沒有數字的報告。
    列哪幾筆寫在 orgsite_targets.reports_to_read()。"""

    class Meta:
        proxy = True
        verbose_name = "要人工看的報告"
        verbose_name_plural = "要人工看的報告"


class OrgSiteWatch(models.Model):
    """組織官網有沒有換人（LK-317）：每週檢查一次的結果與管理員的決定，一個組織一筆，只有後台看得到。
    什麼情況要停止顯示與抓取寫在 site_watch.held()；判斷規則在 npofile_crawler/sitewatch.py。"""

    class Kind(models.TextChoices):
        OK = "ok", "正常"
        SUSPECT = "suspect", "疑似換人"
        REVIEW = "review", "待看"
        DNS = "dns", "網域查不到"
        UNREADABLE = "unreadable", "讀不到"

    class State(models.TextChoices):
        NONE = "none", "不用處理"
        OPEN = "open", "等你決定"
        CONFIRMED = "confirmed", "已確認換人"
        CLEARED = "cleared", "沒問題"

    organization = models.OneToOneField("orgs.Organization", on_delete=models.CASCADE, related_name="site_watch", verbose_name="組織")
    website = models.CharField("檢查的官網", max_length=500, blank=True)
    kind = models.CharField("類別", max_length=12, choices=Kind.choices, default=Kind.OK, db_index=True)
    state = models.CharField("狀態", max_length=10, choices=State.choices, default=State.NONE, db_index=True)
    reason = models.CharField("判斷原因", max_length=300, blank=True)
    title = models.CharField("頁面標題", max_length=200, blank=True)
    final_url = models.CharField("最後停在哪個網址", max_length=1000, blank=True)
    dns_misses = models.PositiveSmallIntegerField("連續幾次查不到網域", default=0)
    last_miss_at = models.DateTimeField("最近一次查不到網域", null=True, blank=True)
    found_at = models.DateTimeField("發現日期", null=True, blank=True)
    checked_at = models.DateTimeField("最近檢查", null=True, blank=True)
    decided_at = models.DateTimeField("處理時間", null=True, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+", verbose_name="處理人")
    snapshot = models.JSONField("處理前的原值", default=dict, blank=True)

    class Meta:
        verbose_name = "官網疑似換人"
        verbose_name_plural = "官網疑似換人"
        ordering = ["-found_at", "-id"]

    def __str__(self):
        return f"{self.organization_id} {self.get_kind_display()}"


class OrgSiteCheck(models.Model):
    """組織官網最近一次被爬的時間（LK-17）：每次從最久沒爬（或從沒爬過）的組織開始。"""

    ubn = models.CharField("統一編號", max_length=8, unique=True)
    website = models.URLField("官網", max_length=500, blank=True)
    checked_at = models.DateTimeField("最近爬取", db_index=True)
    # 官網無法自動讀取（LK-146）：最近一次爬的時候，存的網址與同網域首頁都讀不到。下次讀得到就清掉。
    # 前台只拿來在檢核表多一行提示句，原因與日期只在後台。
    unreadable = models.CharField(
        "官網無法自動讀取", max_length=20, blank=True,
        choices=[("blocked", "擋自動讀取（機器人驗證、拒絕、robots.txt）"), ("unreachable", "連不上")],
    )
    unreadable_at = models.DateTimeField("無法讀取的日期", null=True, blank=True)

    class Meta:
        verbose_name = "組織官網爬取進度"
        verbose_name_plural = "組織官網爬取進度"
        ordering = ["-checked_at"]

    def __str__(self):
        return f"{self.ubn} {self.checked_at:%Y-%m-%d}"


class OrgMissionCheck(models.Model):
    """組織官網成立宗旨最近一次被找的時間（LK-54）：每次從最久沒找（或從沒找過）的組織開始。"""

    ubn = models.CharField("統一編號", max_length=8, unique=True)
    website = models.URLField("官網", max_length=500, blank=True)
    checked_at = models.DateTimeField("最近爬取", db_index=True)

    class Meta:
        verbose_name = "組織官網成立宗旨爬取進度"
        verbose_name_plural = "組織官網成立宗旨爬取進度"
        ordering = ["-checked_at"]

    def __str__(self):
        return f"{self.ubn} {self.checked_at:%Y-%m-%d}"


class OrgImpactCheck(models.Model):
    """組織官網服務與成果最近一次被找的時間（LK-59）：每次從最久沒找（或從沒找過）的組織開始。"""

    ubn = models.CharField("統一編號", max_length=8, unique=True)
    website = models.URLField("官網", max_length=500, blank=True)
    checked_at = models.DateTimeField("最近爬取", db_index=True)

    class Meta:
        verbose_name = "組織官網服務與成果爬取進度"
        verbose_name_plural = "組織官網服務與成果爬取進度"
        ordering = ["-checked_at"]

    def __str__(self):
        return f"{self.ubn} {self.checked_at:%Y-%m-%d}"


class OrgLogoCheck(models.Model):
    """組織官網標誌最近一次被找的時間（LK-68）：每次從最久沒找（或從沒找過）的組織開始。"""

    ubn = models.CharField("統一編號", max_length=8, unique=True)
    website = models.URLField("官網", max_length=500, blank=True)
    checked_at = models.DateTimeField("最近找過", db_index=True)

    class Meta:
        verbose_name = "組織標誌爬取進度"
        verbose_name_plural = "組織標誌爬取進度"
        ordering = ["-checked_at"]

    def __str__(self):
        return f"{self.ubn} {self.checked_at:%Y-%m-%d}"


class BankDisclosurePage(models.Model):
    """本國銀行官網「對政黨、利害關係人及公益團體之捐贈」揭露頁清單（LK-112）。只在後台、只有管理員看得到；
    讀出的捐贈跟保險業一樣進企業捐贈紀錄（公開）。有網址、有讀法、勾了啟用的才會抓。"""

    class Status(models.TextChoices):
        FOUND = "found", "有揭露頁"
        NOT_FOUND = "not_found", "找不到"
        BLOCKED = "blocked", "被擋（機器人驗證、robots、連不上）"
        OTHER_FORMAT = "other_format", "有，但不是這種揭露（補捐助公告、年報等）"
        NONE = "none", "有，內容寫「無捐贈」"

    class Parser(models.TextChoices):
        SC = "sc", "渣打：列表頁＋每半年一頁"
        CATHAY = "cathay", "國泰世華：一頁全部年度"
        FEIB = "feib", "遠東：一頁、每年一張表"
        TAIPEISTAR = "taipeistar", "瑞興：一頁逐筆日期"
        DBS = "dbs", "星展：PDF，分政黨／利害關係人／公益團體"
        CLAUDE = "claude", "交給 Claude 讀（讀不成表格的網頁或 PDF）"

    bank = models.CharField("銀行", max_length=100, unique=True, help_text="捐款人名稱用這個（寫公司全名）。")
    ubn = models.CharField("統一編號", max_length=8, blank=True)
    website = models.URLField("官網", max_length=300, blank=True)
    status = models.CharField("查找結果", max_length=20, choices=Status.choices, default=Status.NOT_FOUND)
    url = models.URLField("揭露頁網址", max_length=500, blank=True)
    file_format = models.CharField("格式", max_length=50, blank=True, help_text="例：網頁表格、文字型 PDF、圖片")
    period = models.CharField("期間單位", max_length=50, blank=True, help_text="例：每半年、年度、每季累計")
    parser = models.CharField("讀法", max_length=20, choices=Parser.choices, blank=True)
    enabled = models.BooleanField("啟用抓取", default=False)
    note = models.TextField("備註", blank=True, help_text="查過哪些地方、為什麼找不到或被擋。")
    checked_on = models.DateField("查找日期", null=True, blank=True)

    class Meta:
        verbose_name = "銀行捐贈揭露頁"
        verbose_name_plural = "銀行捐贈揭露頁"
        ordering = ["bank"]

    def __str__(self):
        return self.bank


class OrgPartnerCheck(models.Model):
    """組織企業夥伴最近一次被找的時間（LK-115）：每次從最久沒找（或從沒找過）的組織開始。"""

    ubn = models.CharField("統一編號", max_length=8, unique=True)
    checked_at = models.DateTimeField("最近找過", db_index=True)

    class Meta:
        verbose_name = "組織企業夥伴爬取進度"
        verbose_name_plural = "組織企業夥伴爬取進度"
        ordering = ["-checked_at"]

    def __str__(self):
        return f"{self.ubn} {self.checked_at:%Y-%m-%d}"
