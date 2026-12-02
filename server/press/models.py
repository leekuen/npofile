from django.db import models
from django.utils import timezone

BODY_HELP = (
    "空一行就是新的一段；「## 」開頭的一行是小標；「- 」開頭的一行是條列；直接貼 https:// 開頭的網址會變成連結。"
    "不收 HTML，貼進來的標籤會照字面顯示。"
)


class PressReleaseQuerySet(models.QuerySet):
    def published(self):
        """前台、API、RSS、sitemap 只看這些：狀態是已發布、發布時間已到。"""
        return self.filter(status=PressRelease.Status.PUBLISHED, published_at__lte=timezone.now())


class PressRelease(models.Model):
    """網站自己發的新聞稿（LK-189）：管理員在後台寫，按發布後出現在 /press、RSS、sitemap；草稿只在後台。"""

    class Status(models.TextChoices):
        DRAFT = "draft", "草稿"
        PUBLISHED = "published", "已發布"

    title = models.CharField("標題", max_length=120)
    slug = models.SlugField(
        "網址代稱", max_length=80, unique=True, blank=True,
        help_text="網址最後一段，只能用英文小寫、數字與 -，例 2026-year-end-giving；空白會自動用發布日期。發布後別改，舊網址會失效。",
    )
    summary = models.CharField("摘要", max_length=300, help_text="一兩句，列表、RSS 與搜尋結果顯示這段")
    body = models.TextField("內文", help_text=BODY_HELP)
    status = models.CharField("狀態", max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    published_at = models.DateTimeField(
        "發布時間", null=True, blank=True, help_text="改成已發布時沒填會自動填現在；改回草稿前台就看不到"
    )
    created_at = models.DateTimeField("建立時間", auto_now_add=True)
    updated_at = models.DateTimeField("最後修改", auto_now=True)

    objects = PressReleaseQuerySet.as_manager()

    class Meta:
        verbose_name = "新聞稿"
        verbose_name_plural = "新聞稿"
        ordering = ["-published_at", "-id"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if self.status == self.Status.PUBLISHED and self.published_at is None:
            self.published_at = timezone.now()
        if not self.slug:
            self.slug = self._auto_slug()
        super().save(*args, **kwargs)

    def _auto_slug(self) -> str:
        base = timezone.localdate(self.published_at or timezone.now()).isoformat()
        slug, n = base, 2
        while PressRelease.objects.filter(slug=slug).exclude(pk=self.pk).exists():
            slug, n = f"{base}-{n}", n + 1
        return slug

    @property
    def is_public(self) -> bool:
        return self.status == self.Status.PUBLISHED and self.published_at is not None and self.published_at <= timezone.now()


class PressKit(models.Model):
    """新聞室的媒體素材文字（LK-189）：只有一筆。空白時前台用預設簡介、聯絡改連回報表單。"""

    about = models.TextField(
        "標準簡介", blank=True, help_text="「關於 NPOFile」一段，記者可以整段複製；空白用網站預設的那段"
    )
    contact = models.TextField(
        "媒體聯絡方式", blank=True,
        help_text="會公開在新聞室與每篇新聞稿底下（例：聯絡人、信箱）。空白就請記者用資料說明頁的回報表單。",
    )
    updated_at = models.DateTimeField("最後修改", auto_now=True)

    class Meta:
        verbose_name = "新聞室設定"
        verbose_name_plural = "新聞室設定"

    def __str__(self):
        return "新聞室設定"

    @classmethod
    def load(cls) -> "PressKit":
        obj = cls.objects.order_by("pk").first()
        return obj or cls()
