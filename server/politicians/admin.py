from django.contrib import admin

from .models import FundDataset, FundGift, Politician


@admin.register(Politician)
class PoliticianAdmin(admin.ModelAdmin):
    """政治人物名冊（LK-227）：資料由 sync_politicians 每週同步，後台只能隱藏（當事人要求等情況），不能新增或改名冊欄位。
    LK-226：政治獻金申報人對不到名冊時建的人（from_funds）也在這裡。"""

    list_display = ("name", "role", "area", "party", "term", "in_office", "from_funds", "hidden")
    list_filter = ("role", "in_office", "from_funds", "hidden", "term")
    search_fields = ("name", "area", "party")
    readonly_fields = ("name", "role", "area", "party", "term", "source_url", "in_office", "from_funds", "label",
                       "first_seen", "last_seen")
    fields = (*readonly_fields, "hidden", "hidden_note")

    def has_add_permission(self, request):
        return False


@admin.register(FundGift)
class FundGiftAdmin(admin.ModelAdmin):
    """政治獻金賸餘捐贈（LK-226）：每月由 sync_political_funds 匯入，後台只能下架，不能新增或改申報內容。"""

    list_display = ("declarant", "election", "recipient_name", "recipient_ubn", "amount", "gift_date", "organization",
                    "politician", "hidden")
    list_filter = ("hidden", "election", ("organization", admin.EmptyFieldListFilter), "politician__from_funds")
    search_fields = ("declarant", "recipient_name", "recipient_ubn", "election", "dataset_id")
    raw_id_fields = ("organization", "politician")
    readonly_fields = ("declarant", "election", "area", "report", "gift_date", "recipient_name", "recipient_ubn",
                       "amount", "purpose", "occurrence", "organization", "politician", "dataset_id", "fetched_at")
    fields = (*readonly_fields, "hidden", "hidden_note")
    date_hierarchy = "gift_date"

    def has_add_permission(self, request):
        return False


@admin.register(FundDataset)
class FundDatasetAdmin(admin.ModelAdmin):
    """處理過的 data.gov.tw 資料集（LK-226）：只看；刪掉一筆，下次同步會重抓那個資料集。"""

    list_display = ("dataset_id", "name", "updated", "zip_count", "gift_count", "processed_at")
    search_fields = ("dataset_id", "name")
    readonly_fields = ("dataset_id", "name", "updated", "zip_count", "gift_count", "processed_at")

    def has_add_permission(self, request):
        return False
