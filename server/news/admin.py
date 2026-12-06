from django.contrib import admin
from django.utils.html import format_html

from .models import NewsArticle, NewsGift


@admin.register(NewsArticle)
class NewsArticleAdmin(admin.ModelAdmin):
    """自動比對的新聞：誤判的勾「隱藏」（列表上直接勾，或選好幾則用動作），前台立即看不到。"""

    list_display = ("published_at", "organization", "media", "title_link", "matched_name", "hidden")
    list_display_links = ("published_at",)
    list_editable = ("hidden",)
    list_filter = ("hidden", "media", "published_at")
    search_fields = ("title", "organization__name", "organization__ubn", "matched_name")
    date_hierarchy = "published_at"
    readonly_fields = ("organization", "title", "media", "published_at", "url", "matched_name", "fetched_at")
    fields = readonly_fields + ("hidden", "hidden_note")
    actions = ["hide", "unhide"]

    @admin.display(description="標題", ordering="title")
    def title_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>', obj.url, obj.title)

    @admin.action(description="隱藏選取的新聞（前台不顯示）")
    def hide(self, request, queryset):
        n = queryset.update(hidden=True)
        self.message_user(request, f"已隱藏 {n} 則")

    @admin.action(description="取消隱藏")
    def unhide(self, request, queryset):
        n = queryset.update(hidden=False)
        self.message_user(request, f"已取消隱藏 {n} 則")

    def has_add_permission(self, request):
        # 新聞只由 fetch_news 自動比對寫入
        return False


@admin.register(NewsGift)
class NewsGiftAdmin(admin.ModelAdmin):
    """新聞提到的捐贈（LK-116）：AI 整理的，讀錯可以直接改金額、物資、日期，或勾「下架」前台立即看不到。
    新增只由 extract_news_gifts 自動整理；待整理的新聞（含前言）不進後台。"""

    list_display = ("published_at", "donor_name", "organization", "amount", "goods", "media", "source_link", "hidden")
    list_display_links = ("published_at",)
    list_editable = ("hidden",)
    list_filter = ("hidden", "media", "published_at")
    search_fields = ("donor_name", "recipient_name", "organization__name", "organization__ubn", "donor__name")
    date_hierarchy = "published_at"
    raw_id_fields = ("organization", "donor", "donor_org", "politician")
    readonly_fields = ("recipient_name", "donor_name", "published_at", "url", "media", "created_at")
    fields = ("organization", "recipient_name", "donor_name", "donor", "donor_org", "politician", "amount", "amount_text",
              "goods",
              "gift_date", "published_at", "media", "url", "created_at", "hidden", "hidden_note")
    actions = ["hide", "unhide"]

    @admin.display(description="原文")
    def source_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>', obj.url, obj.media)

    @admin.action(description="下架選取的捐贈（前台不顯示）")
    def hide(self, request, queryset):
        n = queryset.update(hidden=True)
        self.message_user(request, f"已下架 {n} 筆")

    @admin.action(description="取消下架")
    def unhide(self, request, queryset):
        n = queryset.update(hidden=False)
        self.message_user(request, f"已取消下架 {n} 筆")

    def has_add_permission(self, request):
        return False
