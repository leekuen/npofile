from django.contrib import admin
from django.utils.html import format_html

from .models import OrgPost, OrgSocial


@admin.register(OrgSocial)
class OrgSocialAdmin(admin.ModelAdmin):
    """社群帳號（LK-69）：抓錯的直接改；存檔後自動標「管理員改過」，之後重新抓取不覆蓋。清空就是不顯示。"""

    list_display = ("organization", "facebook_url", "instagram_url", "youtube_url", "locked", "checked_at")
    list_filter = ("locked",)
    search_fields = ("organization__name", "organization__ubn", "facebook_url", "instagram_url", "youtube_url")
    raw_id_fields = ("organization",)
    readonly_fields = ("website", "checked_at")
    fields = ("organization", "facebook_url", "instagram_url", "youtube_url", "youtube_channel_id", "locked",
              "website", "checked_at")

    def save_model(self, request, obj, form, change):
        if form.changed_data and "locked" not in form.changed_data:
            obj.locked = True
        super().save_model(request, obj, form, change)


@admin.register(OrgPost)
class OrgPostAdmin(admin.ModelAdmin):
    """官網文章（LK-69）：組織申請移除、或抓到的不是文章，勾「隱藏」，前台立即看不到，之後再抓到也不會重新出現。"""

    list_display = ("published_on", "organization", "title_link", "hidden")
    list_display_links = ("published_on",)
    list_editable = ("hidden",)
    list_filter = ("hidden", "published_on")
    search_fields = ("title", "organization__name", "organization__ubn", "url")
    date_hierarchy = "published_on"
    readonly_fields = ("organization", "title", "url", "published_on", "summary", "found_on", "fetched_at")
    fields = readonly_fields + ("hidden", "hidden_note")
    actions = ["hide", "unhide"]

    @admin.display(description="標題", ordering="title")
    def title_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>', obj.url, obj.title)

    @admin.action(description="隱藏選取的文章（前台不顯示）")
    def hide(self, request, queryset):
        n = queryset.update(hidden=True)
        self.message_user(request, f"已隱藏 {n} 則")

    @admin.action(description="取消隱藏")
    def unhide(self, request, queryset):
        n = queryset.update(hidden=False)
        self.message_user(request, f"已取消隱藏 {n} 則")

    def has_add_permission(self, request):
        # 文章只由 crawl_updates 從官網寫入
        return False
