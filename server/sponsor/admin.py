from django.contrib import admin

from .models import SponsorCheckout, SponsorEvent


class ModeFilter(admin.SimpleListFilter):
    """預設只列正式（live）；測試金鑰產生的紀錄要選「測試」才看得到（LK-295 條件確認）。"""

    title = "模式"
    parameter_name = "mode"

    def lookups(self, request, model_admin):
        return [("live", "正式"), ("test", "測試"), ("all", "全部")]

    def choices(self, changelist):
        value = self.value() or "live"
        for lookup, title in self.lookup_choices:
            yield {
                "selected": value == lookup,
                "query_string": changelist.get_query_string({self.parameter_name: lookup}),
                "display": title,
            }

    def queryset(self, request, queryset):
        value = self.value() or "live"
        return queryset if value == "all" else queryset.filter(mode=value)


class ReadOnlyAdmin(admin.ModelAdmin):
    """紀錄由 Portaly 通知寫入，後台只看不改；要刪個資（贊助者要求）可以刪整筆。"""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(SponsorCheckout)
class SponsorCheckoutAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "plan", "amount", "status", "subscription_status", "mode", "email", "last_paid_at"]
    list_filter = [ModeFilter, "status", "plan", "subscription_status"]
    search_fields = ["ref", "session_id", "email"]
    date_hierarchy = "created_at"


@admin.register(SponsorEvent)
class SponsorEventAdmin(ReadOnlyAdmin):
    list_display = ["received_at", "event", "session_id", "amount", "mode"]
    list_filter = [ModeFilter, "event"]
    search_fields = ["session_id"]
