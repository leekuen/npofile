from django.contrib import admin

from .models import Politician


@admin.register(Politician)
class PoliticianAdmin(admin.ModelAdmin):
    """政治人物名冊（LK-227）：資料由 sync_politicians 每週同步，後台只能隱藏（當事人要求等情況），不能新增或改名冊欄位。"""

    list_display = ("name", "role", "area", "party", "term", "in_office", "hidden")
    list_filter = ("role", "in_office", "hidden", "term")
    search_fields = ("name", "area", "party")
    readonly_fields = ("name", "role", "area", "party", "term", "source_url", "in_office", "first_seen", "last_seen")
    fields = (*readonly_fields, "hidden", "hidden_note")

    def has_add_permission(self, request):
        return False
