from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join
from django.views.decorators.http import require_POST

from orgs.aliases import create_alias
from orgs.name_search import digits_of
from orgs.models import OrgAlias, Organization

from . import stats
from .models import CspReport, PageView, SearchTermReview
from .search_terms import service as search_terms


def add_alias(query: str, ubn: str, source_url: str) -> tuple[int, str]:
    """建一筆「管理員新增」的別名；回（訊息等級, 要給管理員看的話）。不能建時什麼都不寫。"""
    name, ubn = query.strip(), digits_of(ubn)
    org = Organization.objects.filter(ubn=ubn).first() if len(ubn) == 8 else None
    if not org:
        return messages.ERROR, f"沒有新增：查無這個統編的組織（{ubn or '請輸入 8 碼統編'}）。"
    alias, why = create_alias(org, name, OrgAlias.Source.ADMIN, source_url)
    if alias is None:
        return messages.ERROR, f"沒有新增：{why}"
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


@admin.register(SearchTermReview)
class SearchTermReviewAdmin(admin.ModelAdmin):
    """後台「搜不到的字判讀」（LK-316）：每週 AI 判讀的結果。等你看的在這裡同意或退回，已生效的可以撤回。

    判讀內容不能改；理由、原文、網址是外部來的字，一律跳脫，連結只給 http(s)。"""

    list_display = ("query", "searches", "status", "org_link", "why", "failed_checks", "judged_at")
    list_filter = ("status", "checks_ok", "relation")
    search_fields = ("query", "organization__name", "organization__ubn", "org_name")
    list_select_related = ("organization",)
    list_per_page = 50
    actions = ("approve", "reject", "undo")
    fields = ("query", "searches", "status", "org_link", "org_name", "relation", "reason", "evidence_link", "quote",
              "check_list", "alias", "error", "judged_at", "decided_at", "usage")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_approve_permission(self, request):
        return request.user.has_perm("analytics.change_searchtermreview") and request.user.has_perm("orgs.add_orgalias")

    def has_undo_permission(self, request):
        return request.user.has_perm("analytics.change_searchtermreview") and request.user.has_perm("orgs.delete_orgalias")

    @admin.display(description="組織", ordering="organization__name")
    def org_link(self, obj):
        if obj.organization is None:
            return obj.org_name or "－"
        url = reverse("admin:orgs_organization_change", args=[obj.organization_id])
        return format_html('<a href="{}">{}</a>（{}）', url, obj.organization.name, obj.organization.ubn)

    @admin.display(description="出處")
    def evidence_link(self, obj):
        if not obj.evidence_url.lower().startswith(("http://", "https://")):
            return "－"
        return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>', obj.evidence_url,
                           obj.evidence_url[:60])

    @admin.display(description="理由與出處")
    def why(self, obj):
        # 清單欄位多，不撐寬會被擠成一字一行
        return format_html('<div style="min-width:15em">{}{}<br>{}</div>',
                           f"{obj.get_relation_display()}：" if obj.relation else "", obj.reason or obj.error,
                           self.evidence_link(obj))

    @admin.display(description="沒通過的檢查")
    def failed_checks(self, obj):
        if not obj.checks:
            return "－"
        return "、".join(c["label"] for c in obj.checks if not c["ok"]) or "全部通過"

    @admin.display(description="各項檢查")
    def check_list(self, obj):
        return format_html_join("", "<div>{} {}</div>", (("✔" if c["ok"] else "✘", c["label"]) for c in obj.checks)) or "－"

    def _run(self, request, queryset, func, done: str):
        ok = 0
        for review in queryset.select_related("organization"):
            why = func(review)
            if why:
                self.message_user(request, f"「{review.query}」沒有處理：{why}", messages.WARNING)
            else:
                ok += 1
        if ok:
            self.message_user(request, f"{done} {ok} 個字。", messages.SUCCESS)

    @admin.action(description="同意並設為別名", permissions=["approve"])
    def approve(self, request, queryset):
        self._run(request, queryset, search_terms.approve, "已同意並設為別名")

    @admin.action(description="退回（不設別名，之後不再判讀）", permissions=["change"])
    def reject(self, request, queryset):
        self._run(request, queryset, search_terms.reject, "已退回")

    @admin.action(description="撤回別名（拿掉別名，之後不再自動加）", permissions=["undo"])
    def undo(self, request, queryset):
        self._run(request, queryset, search_terms.undo, "已撤回別名")
