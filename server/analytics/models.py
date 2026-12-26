from django.db import models


class PageView(models.Model):
    """前台的一次瀏覽（LK-94）。

    刻意不存 IP、不存完整瀏覽器資訊、不設 cookie：`visitor` 是「當天的鹽＋IP＋瀏覽器」的雜湊，
    鹽每天換，同一個人跨天對不起來、也反推不回 IP。只拿來算「當天不重複訪客」。
    """

    class Kind(models.TextChoices):
        HOME = "home", "首頁"
        ORG = "org", "組織頁"
        DONOR = "donor", "捐款人頁"
        CATEGORY = "category", "分類"
        SEARCH = "search", "搜尋／列表"
        OTHER = "other", "其他"

    class Device(models.TextChoices):
        MOBILE = "mobile", "手機"
        TABLET = "tablet", "平板"
        DESKTOP = "desktop", "電腦"

    created_at = models.DateTimeField("時間", auto_now_add=True, db_index=True)
    path = models.CharField("頁面", max_length=300)
    kind = models.CharField("頁面種類", max_length=10, choices=Kind.choices, default=Kind.OTHER)
    org_ubn = models.CharField("組織統編", max_length=8, blank=True, db_index=True)
    referrer_host = models.CharField("來源網站", max_length=200, blank=True)
    device = models.CharField("裝置", max_length=10, choices=Device.choices, default=Device.DESKTOP)
    visitor = models.CharField("當天訪客代號", max_length=16)
    # LK-134：Cloudflare 依 IP 推的國家（2 碼）與城市；IP 本身不存。沒有標頭或未知就留白。
    country = models.CharField("國家", max_length=2, blank=True, db_index=True)
    city = models.CharField("城市", max_length=80, blank=True)
    # LK-180：落地網址的 utm_source（只在訪客這一趟的第一頁記），算「徽章帶來」；沒帶或格式不對就留白
    utm_source = models.CharField("utm 來源", max_length=40, blank=True)

    class Meta:
        verbose_name = "瀏覽紀錄"
        verbose_name_plural = "流量統計"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.path}"


class SearchQuery(models.Model):
    """前台的一次關鍵字搜尋（LK-182）：拿來看大家搜什麼、哪些搜不到。

    同 PageView 不存 IP、不設 cookie，`visitor` 沿用當天雜湊。同一位訪客同一天同一關鍵字只記一次
    （翻頁、換篩選、重新整理都不重複），結果筆數是當天第一次搜的那一次。只有管理員在後台流量統計頁看得到。
    """

    created_at = models.DateTimeField("時間", auto_now_add=True, db_index=True)
    day = models.DateField("日期")
    query = models.CharField("關鍵字", max_length=100)
    result_count = models.PositiveIntegerField("結果筆數")
    # LK-252：完全符合的是 0 筆、改列「相近結果」（你可能在找裡明確的幾筆）；這時 result_count 是相近結果的筆數
    approximate = models.BooleanField("相近結果", default=False)
    # LK-252：搜的當下有沒有縣市、領域、層級這類篩選條件（零結果可能是被條件濾掉）
    filtered = models.BooleanField("有篩選條件", default=False)
    device = models.CharField("裝置", max_length=10, choices=PageView.Device.choices, default=PageView.Device.DESKTOP)
    visitor = models.CharField("當天訪客代號", max_length=16)

    class Meta:
        verbose_name = "搜尋紀錄"
        verbose_name_plural = "搜尋紀錄"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["day", "visitor", "query"], name="uniq_search_per_visitor_day"),
        ]

    def __str__(self):
        return f"{self.day} {self.query}（{self.result_count}）"


class SearchTermReview(models.Model):
    """每週 AI 判讀一個「搜不到的字」的結果（LK-316）。一個字（比對寫法）一筆，判過就不再判；只有管理員在後台看得到。"""

    class Status(models.TextChoices):
        PENDING = "pending", "等你看"
        AUTO = "auto", "已自動生效"
        APPROVED = "approved", "已同意"
        REJECTED = "rejected", "已退回"
        UNDONE = "undone", "已撤回"
        NOT_FOUND = "not_found", "查不到"
        NOT_ORG = "not_org", "不是組織"
        FAILED = "failed", "失敗"

    class Relation(models.TextChoices):
        NAME = "name", "組織本名"
        ABBREVIATION = "abbreviation", "簡稱"
        OWN_BRAND = "own_brand", "自有品牌或計畫"
        MENTIONED = "mentioned", "合作或只是提到"
        NOT_ORG = "not_org", "不是組織"
        PERSON = "person", "人名"
        NOT_FOUND = "not_found", "查不到"

    key = models.CharField("比對寫法", max_length=100, unique=True)
    query = models.CharField("關鍵字", max_length=100)
    searches = models.PositiveIntegerField("搜尋次數", default=0)
    status = models.CharField("狀態", max_length=10, choices=Status.choices, db_index=True)
    organization = models.ForeignKey("orgs.Organization", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+", verbose_name="組織")
    # 名冊裡沒有這個組織時，記下查到的名稱
    org_name = models.CharField("查到的名稱", max_length=200, blank=True)
    relation = models.CharField("關係", max_length=12, choices=Relation.choices, blank=True)
    reason = models.CharField("理由", max_length=500, blank=True)
    evidence_url = models.CharField("出處網址", max_length=500, blank=True)
    quote = models.CharField("原文", max_length=500, blank=True)
    checks = models.JSONField("各項檢查", default=list, blank=True)
    checks_ok = models.BooleanField("檢查全部通過", default=False)
    alias = models.ForeignKey("orgs.OrgAlias", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                              verbose_name="建立的別名")
    attempts = models.PositiveSmallIntegerField("判讀次數", default=0)
    error = models.CharField("失敗原因", max_length=300, blank=True)
    usage = models.JSONField("用量", default=dict, blank=True)
    judged_at = models.DateTimeField("判讀時間")
    decided_at = models.DateTimeField("管理員處理時間", null=True, blank=True)

    class Meta:
        verbose_name = "搜不到的字判讀"
        verbose_name_plural = "搜不到的字判讀"
        ordering = ["-judged_at", "-id"]

    def __str__(self):
        return f"{self.query}（{self.get_status_display()}）"


class CspReport(models.Model):
    """瀏覽器回報的 CSP 違規（LK-202），拿來判斷 Report-Only 能不能改成正式擋（LK-153 驗收第 3 條）。

    只存「哪條規則、被擋的來源網域、哪一頁」，同一天同一組合只留一列、累加次數；
    不存 IP、瀏覽器資訊、完整網址（被擋的網址只留 scheme＋網域，頁面只留路徑，查詢參數都不存）。
    """

    day = models.DateField("日期", db_index=True)
    directive = models.CharField("違反的規則", max_length=40)
    blocked = models.CharField("被擋的來源", max_length=200)
    page = models.CharField("頁面", max_length=200)
    count = models.PositiveIntegerField("次數", default=1)
    last_seen = models.DateTimeField("最後一次", auto_now=True)

    class Meta:
        verbose_name = "CSP 違規回報"
        verbose_name_plural = "CSP 違規回報"
        ordering = ["-day", "-count"]
        constraints = [
            models.UniqueConstraint(fields=["day", "directive", "blocked", "page"], name="uniq_csp_report_per_day"),
        ]

    def __str__(self):
        return f"{self.day} {self.directive} {self.blocked}（{self.count}）"


class ActionEvent(models.Model):
    """前台的一次「關鍵動作」（LK-207）：換分頁、去官網捐款、其他外連、分享推薦小卡、搜尋結果點擊、零結果時點「你可能在找」（LK-252）、點同議題資助者解鎖（LK-255）、分享視窗的按鈕（LK-263）。

    同 PageView 不存 IP、不設 cookie，`visitor` 沿用當天雜湊（可跟同一天的瀏覽、搜尋對起來算漏斗）。
    外連只存目標網域、不存完整網址。只有管理員在後台流量統計頁看得到。
    """

    class Kind(models.TextChoices):
        TAB = "tab", "切換分頁"
        DONATE = "donate", "去官網捐款"
        OUTBOUND = "outbound", "其他外連"
        SHARE = "share", "分享推薦小卡"
        SEARCH_CLICK = "search_click", "搜尋結果點擊"
        RESCUE_CLICK = "rescue_click", "點了「你可能在找」"
        UNLOCK_CLICK = "unlock_click", "點同議題資助者解鎖"
        PAGE_SHARE = "page_share", "分享按鈕"

    created_at = models.DateTimeField("時間", auto_now_add=True, db_index=True)
    day = models.DateField("日期", db_index=True)
    kind = models.CharField("動作", max_length=12, choices=Kind.choices)
    org_ubn = models.CharField("組織統編", max_length=8, blank=True)
    # 分頁代號／目標網域／分享方式／搜尋關鍵字／分享按鈕「管道 頁面路徑」（LK-263）（依動作而定）
    detail = models.CharField("細節", max_length=200, blank=True)
    rank = models.PositiveIntegerField("第幾筆", null=True, blank=True)
    device = models.CharField("裝置", max_length=10, choices=PageView.Device.choices, default=PageView.Device.DESKTOP)
    visitor = models.CharField("當天訪客代號", max_length=16)

    class Meta:
        verbose_name = "關鍵動作"
        verbose_name_plural = "關鍵動作"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["day", "kind"], name="action_day_kind")]

    def __str__(self):
        return f"{self.day} {self.get_kind_display()} {self.org_ubn} {self.detail}"
