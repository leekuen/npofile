from django.db import models

from orgs.models import Organization


class OrgSocial(models.Model):
    """組織的社群帳號（LK-69）：從官網首頁與聯絡頁上的連結讀來。公開欄位，前台「基本資料」與「做了什麼」都看得到。
    也記這個組織上次什麼時候找過近期動態（沒找到任何帳號也會有一筆），排程照最久沒找的先找。"""

    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="social", verbose_name="組織")
    facebook_url = models.URLField("Facebook 粉專", max_length=300, blank=True)
    instagram_url = models.URLField("Instagram", max_length=300, blank=True)
    youtube_url = models.URLField("YouTube 頻道", max_length=300, blank=True)
    youtube_channel_id = models.CharField(
        "YouTube 頻道 ID", max_length=40, blank=True, help_text="UC 開頭的 24 碼；前台嵌入「最新影片」要用，空白就只放連結"
    )
    locked = models.BooleanField(
        "管理員改過", default=False, help_text="勾了之後重新抓取不覆蓋上面的社群連結（在後台存檔會自動勾上）"
    )
    website = models.URLField("上次找的官網", max_length=500, blank=True)
    checked_at = models.DateTimeField("上次找的時間", null=True, blank=True, db_index=True)

    class Meta:
        verbose_name = "社群帳號"
        verbose_name_plural = "社群帳號"

    def __str__(self):
        return str(self.organization)

    @property
    def has_links(self) -> bool:
        return bool(self.facebook_url or self.instagram_url or self.youtube_url)


class OrgPost(models.Model):
    """官網文章的標題與連結（LK-69）：只存標題、日期、一句摘要（原文前 60 字）、原文網址；圖片與內文都不存（著作權、受助者肖像）。"""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="posts", verbose_name="組織")
    title = models.CharField("標題", max_length=150)
    url = models.URLField("原文連結", max_length=500)
    published_on = models.DateField("發布日期", db_index=True)
    summary = models.CharField("摘要", max_length=80, blank=True, help_text="官網列表上原文的前 60 字")
    found_on = models.URLField("在哪一頁找到", max_length=500, blank=True)
    fetched_at = models.DateTimeField("抓取時間", auto_now=True)
    hidden = models.BooleanField(
        "隱藏", default=False, help_text="組織申請移除、或不是文章的：勾了前台立即看不到，之後再抓到也不會重新出現"
    )
    hidden_note = models.CharField("隱藏原因", max_length=200, blank=True)

    class Meta:
        verbose_name = "官網文章"
        verbose_name_plural = "官網文章"
        ordering = ["-published_on", "-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "url"], name="orgpost_unique_org_url")]
        indexes = [models.Index(fields=["organization", "hidden", "-published_on"], name="orgpost_org_visible")]

    def __str__(self):
        return self.title
