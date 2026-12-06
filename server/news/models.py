from django.db import models

from orgs.models import Organization


class NewsArticle(models.Model):
    """媒體報導的標題與連結（LK-55）：依組織名稱自動比對。只存標題、媒體、日期、連結，內文與圖片不存（著作權）。"""

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="news_articles", verbose_name="組織"
    )
    title = models.CharField("標題", max_length=300)
    media = models.CharField("媒體", max_length=50)
    published_at = models.DateTimeField("發布時間", db_index=True)
    url = models.URLField("原文連結", max_length=500)
    matched_name = models.CharField("比到的名稱", max_length=200, help_text="新聞標題或前言裡出現的這段字，判斷是不是誤判用")
    fetched_at = models.DateTimeField("抓取時間", auto_now_add=True)
    hidden = models.BooleanField("隱藏", default=False, help_text="誤判或不該列的新聞：勾了前台立即看不到，之後再抓到也不會重新出現")
    hidden_note = models.CharField("隱藏原因", max_length=200, blank=True)

    class Meta:
        verbose_name = "新聞"
        verbose_name_plural = "新聞"
        ordering = ["-published_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "url"], name="news_unique_org_url")]
        indexes = [models.Index(fields=["organization", "hidden", "-published_at"], name="news_org_visible")]

    def __str__(self):
        return self.title


class NewsGiftPending(models.Model):
    """等 Claude 讀的新聞（LK-116）：fetch_news 比到組織、標題或前言又有捐贈關鍵字的，先放這裡。

    前言（RSS description）只給 extract_news_gifts 交給 Claude 讀，讀完這一列就刪；不顯示、不進後台。
    讀不到的最多試 MAX_ATTEMPTS 次，超過 PENDING_DAYS 天沒讀到也刪。
    """

    MAX_ATTEMPTS = 3
    PENDING_DAYS = 7

    url = models.URLField("原文連結", max_length=500, unique=True)
    title = models.CharField("標題", max_length=300)
    summary = models.TextField("前言", blank=True)
    media = models.CharField("媒體", max_length=50)
    published_at = models.DateTimeField("發布時間")
    attempts = models.PositiveSmallIntegerField("讀過幾次", default=0)
    created_at = models.DateTimeField("放進來的時間", auto_now_add=True)

    class Meta:
        verbose_name = "等待整理的新聞"
        verbose_name_plural = "等待整理的新聞"
        ordering = ["published_at", "id"]

    def __str__(self):
        return self.title


class NewsGift(models.Model):
    """新聞提到的捐贈（LK-116）：AI 從新聞標題與前言整理出「哪個法人捐給哪個組織、多少」。

    自成一類，不併進捐款金額（Donation）。只存事實與原文連結、媒體名稱，不存新聞內文。
    捐款方要對得到企業名冊（捐款人裡的企業、團體）或站上組織，受贈方要對得到站上組織；個人捐款不收。
    例外（LK-227）：捐款方是政治人物名冊上的人，而且新聞以公職或參選人身分寫他，對到 politician。
    """

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="news_gifts", verbose_name="受贈組織"
    )
    recipient_name = models.CharField("新聞裡的受贈方名稱", max_length=100)
    donor_name = models.CharField("新聞裡的捐款方名稱", max_length=100)
    donor = models.ForeignKey(
        "orgs.Donor", on_delete=models.CASCADE, null=True, blank=True, related_name="news_gifts",
        verbose_name="對到的企業捐款人",
    )
    donor_org = models.ForeignKey(
        Organization, on_delete=models.CASCADE, null=True, blank=True, related_name="news_gifts_given",
        verbose_name="對到的組織（捐款方）",
    )
    politician = models.ForeignKey(
        "politicians.Politician", on_delete=models.CASCADE, null=True, blank=True, related_name="news_gifts",
        verbose_name="對到的政治人物（捐款方）",
    )
    amount = models.BigIntegerField("金額（元）", null=True, blank=True)
    amount_text = models.CharField("金額原文", max_length=40, blank=True)
    goods = models.CharField("物資", max_length=60, blank=True)
    gift_date = models.DateField("捐贈日", null=True, blank=True, help_text="新聞有寫才填")
    published_at = models.DateTimeField("新聞發布時間", db_index=True)
    url = models.URLField("原文連結", max_length=500)
    media = models.CharField("媒體", max_length=50)
    created_at = models.DateTimeField("整理時間", auto_now_add=True)
    hidden = models.BooleanField("下架", default=False, help_text="讀錯或不該列的：勾了前台立即看不到，之後再讀到也不會重新出現")
    hidden_note = models.CharField("下架原因", max_length=200, blank=True)

    class Meta:
        verbose_name = "新聞提到的捐贈"
        verbose_name_plural = "新聞提到的捐贈"
        ordering = ["-published_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["url", "organization", "donor_name"], name="newsgift_unique_url_org_donor"),
            models.CheckConstraint(
                condition=models.Q(donor__isnull=False)
                | models.Q(donor_org__isnull=False)
                | models.Q(politician__isnull=False),
                name="newsgift_donor_matched",
            ),
        ]

    def __str__(self):
        return f"{self.donor_name} → {self.recipient_name}"
