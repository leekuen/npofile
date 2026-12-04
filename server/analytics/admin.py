from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse

from . import stats
from .models import CspReport, PageView


@admin.register(PageView)
class PageViewAdmin(admin.ModelAdmin):
    """後台「網站流量」：清單頁直接換成統計頁（LK-94）。只能看，不能新增、修改、刪除。"""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        try:
            days = int(request.GET.get("days", 30))
        except ValueError:
            days = 30
        if days not in stats.PERIODS:
            days = 30
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "網站流量",
            "periods": stats.PERIODS,
            "s": stats.summary(days),
            **(extra_context or {}),
        }
        return TemplateResponse(request, "admin/analytics/dashboard.html", context)


@admin.register(CspReport)
class CspReportAdmin(admin.ModelAdmin):
    """後台「CSP 違規回報」（LK-202）：看哪些來源被擋，決定 CSP 能不能從 Report-Only 改成正式。只能看。"""

    list_display = ("day", "directive", "blocked", "page", "count", "last_seen")
    list_filter = ("day", "directive")
    search_fields = ("blocked", "page")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
