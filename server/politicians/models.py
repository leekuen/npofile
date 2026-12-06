from django.db import models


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

    name = models.CharField("姓名", max_length=50, db_index=True)
    role = models.CharField("身分", max_length=12, choices=Role.choices)
    area = models.CharField("選區或縣市", max_length=50)
    party = models.CharField("政黨", max_length=50, blank=True)
    term = models.CharField("屆別", max_length=10, help_text="立委是屆別（11）；地方選舉是民國年（115）")
    source_url = models.URLField("名冊出處", max_length=300)
    in_office = models.BooleanField("在名冊上", default=True, help_text="最近一次同步還抓得到；抓不到的照留，捐款紀錄不刪")
    first_seen = models.DateTimeField("第一次抓到", auto_now_add=True)
    last_seen = models.DateTimeField("最近一次抓到")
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
    def title(self) -> str:
        """前台用的稱呼：「立委」「臺北市長」「新竹縣長」「臺中市議員」。"""
        if self.role == self.Role.LEGISLATOR:
            return "立委"
        if self.role == self.Role.MAYOR:
            return f"{self.area}長"
        return f"{self.area}議員"
