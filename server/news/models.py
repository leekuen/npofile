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
