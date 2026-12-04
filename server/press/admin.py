from django.conf import settings
from django.contrib import admin
from django.utils.html import format_html

from .models import PressKit, PressRelease


@admin.register(PressRelease)
class PressReleaseAdmin(admin.ModelAdmin):
    """新聞稿（LK-189）：先存草稿，看過再把狀態改成「已發布」；改回草稿前台就看不到。"""

    list_display = ("title", "status", "published_at", "updated_at", "public_link")
    list_filter = ("status",)
    search_fields = ("title", "summary", "body")
    date_hierarchy = "published_at"
    fields = ("title", "summary", "body", "status", "published_at", "slug", "public_link", "updated_at")
    readonly_fields = ("public_link", "updated_at")
    actions = ["publish", "unpublish"]

    @admin.display(description="前台頁面")
    def public_link(self, obj):
        if not obj.pk or not obj.is_public:
            return "（發布後才有）"
        url = f"{settings.SITE_URL.rstrip('/')}/press/{obj.slug}"
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', url, url)

    @admin.action(description="發布選取的新聞稿")
    def publish(self, request, queryset):
        n = 0
        for r in queryset.exclude(status=PressRelease.Status.PUBLISHED):
            r.status = PressRelease.Status.PUBLISHED
            r.save()
            n += 1
        self.message_user(request, f"已發布 {n} 篇")

    @admin.action(description="撤回成草稿（前台看不到）")
    def unpublish(self, request, queryset):
        n = queryset.update(status=PressRelease.Status.DRAFT)
        self.message_user(request, f"已撤回 {n} 篇")


@admin.register(PressKit)
class PressKitAdmin(admin.ModelAdmin):
    """新聞室設定只有一筆：標準簡介與媒體聯絡方式。"""

    fields = ("about", "contact", "updated_at")
    readonly_fields = ("updated_at",)

    def has_add_permission(self, request):
        return not PressKit.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
