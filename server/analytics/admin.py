from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.views.decorators.http import require_POST

from orgs.name_key import name_key
from orgs.name_search import digits_of
from orgs.models import OrgAlias, Organization

from . import stats
from .models import CspReport, PageView


def add_alias(query: str, ubn: str, source_url: str) -> tuple[int, str]:
    """建一筆「管理員新增」的別名；回（訊息等級, 要給管理員看的話）。不能建時什麼都不寫。"""
    name, ubn = query.strip(), digits_of(ubn)
    org = Organization.objects.filter(ubn=ubn).first() if len(ubn) == 8 else None
    if not org:
        return messages.ERROR, f"沒有新增：查無這個統編的組織（{ubn or '請輸入 8 碼統編'}）。"
    if not name_key(name):
        return messages.ERROR, "沒有新增：這個關鍵字拿掉空白與標點後沒有字。"
    if OrgAlias.objects.filter(organization=org, name_key=name_key(name)).exists():
        return messages.ERROR, f"沒有新增：{org.name}已經有別名「{name}」。"
    alias = OrgAlias(organization=org, name=name, source=OrgAlias.Source.ADMIN, source_url=source_url.strip())
    try:
        alias.full_clean()
    except ValidationError as e:
        return messages.ERROR, "沒有新增：" + " ".join(e.messages)
    alias.save()
    return messages.SUCCESS, f"已把「{name}」設為{org.name}（{org.ubn}）的別名。"


@admin.register(PageView)
class PageViewAdmin(admin.ModelAdmin):
    """後台「網站流量」：清單頁直接換成統計頁（LK-94）。只能看，不能新增、修改、刪除。"""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        add_alias = path(
            "add-alias/",
            self.admin_site.admin_view(require_POST(self.add_alias_view)),
            name="analytics_pageview_add_alias",
        )
        return [add_alias, *super().get_urls()]

    def add_alias_view(self, request):
        """〈搜不到的字〉的「設為別名」（LK-298）：把關鍵字建成某組織的別名，做完回到原本那一區。"""
        if not (self.has_view_permission(request) and request.user.has_perm("orgs.add_orgalias")):
            raise PermissionDenied
        level, text = add_alias(
            request.POST.get("query", ""), request.POST.get("ubn", ""), request.POST.get("source_url", "")
        )
        messages.add_message(request, level, text)
        days = request.POST.get("days", "")
        days = days if days.isdigit() and int(days) in stats.PERIODS else "30"
        return HttpResponseRedirect(f"{reverse('admin:analytics_pageview_changelist')}?days={days}#zero-searches")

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
            "can_add_alias": request.user.has_perm("orgs.add_orgalias"),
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
