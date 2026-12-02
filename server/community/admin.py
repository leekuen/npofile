from django import forms
from django.contrib import admin, messages
from django.utils import timezone
from django.utils.html import format_html

from .donation_submissions import NotReady, approve
from .admin_login import LockingAdminAuthenticationForm
from .models import (
    AdminLoginAttempt,
    Comment,
    DataReport,
    DonationSubmission,
    DonorProfile,
    Follow,
    FollowSetting,
    OrgClaim,
    OrgSubmission,
    WatchEvent,
)

# 後台登入加失敗鎖定（LK-150）
admin.site.login_form = LockingAdminAuthenticationForm


class CommentStatusFilter(admin.SimpleListFilter):
    """預設只看審核中；選「全部」才看全部。"""

    title = "狀態"
    parameter_name = "review"

    def lookups(self, request, model_admin):
        return [*Comment.Status.choices, ("all", "全部")]

    def choices(self, changelist):
        for value, label in self.lookup_choices:
            yield {
                "selected": (self.value() or Comment.Status.PENDING) == value,
                "query_string": changelist.get_query_string({self.parameter_name: value}),
                "display": label,
            }

    def queryset(self, request, queryset):
        value = self.value() or Comment.Status.PENDING
        return queryset if value == "all" else queryset.filter(status=value)


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("short_body", "organization", "author_display", "status", "created_at")
    list_filter = (CommentStatusFilter,)
    search_fields = ("body", "organization__name", "organization__ubn", "author__email")
    readonly_fields = ("organization", "author", "body", "created_at", "reviewed_at", "reviewed_by")
    fields = ("organization", "author", "body", "status", "reject_reason", "created_at", "reviewed_at", "reviewed_by")
    actions = ["approve", "reject"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="內容")
    def short_body(self, obj):
        return obj.body[:40]

    @admin.display(description="作者")
    def author_display(self, obj):
        return f"{obj.author_name}（{obj.author.email}）"

    def save_model(self, request, obj, form, change):
        if "status" in form.changed_data:
            obj.reviewed_at = timezone.now()
            obj.reviewed_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description="核准（公開顯示）")
    def approve(self, request, queryset):
        n = queryset.update(status=Comment.Status.APPROVED, reviewed_at=timezone.now(), reviewed_by=request.user)
        self.message_user(request, f"已核准 {n} 則留言", messages.SUCCESS)

    @admin.action(description="退回（不公開；要附原因請進留言頁填寫）")
    def reject(self, request, queryset):
        n = queryset.update(status=Comment.Status.REJECTED, reviewed_at=timezone.now(), reviewed_by=request.user)
        self.message_user(request, f"已退回 {n} 則留言", messages.SUCCESS)


@admin.register(DonorProfile)
class DonorProfileAdmin(admin.ModelAdmin):
    list_display = ("display_name", "email", "is_google", "is_active", "date_joined")
    list_select_related = ("user__google_account",)
    search_fields = ("display_name", "user__email")
    readonly_fields = ("user", "is_google")
    actions = ["deactivate", "activate"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="Email")
    def email(self, obj):
        return obj.user.email

    @admin.display(description="Google 登入", boolean=True)
    def is_google(self, obj):
        # LK-163：只顯示是／否，Google 帳號識別碼（sub）不出現在後台
        return hasattr(obj.user, "google_account")

    @admin.display(description="啟用", boolean=True)
    def is_active(self, obj):
        return obj.user.is_active

    @admin.display(description="註冊時間")
    def date_joined(self, obj):
        return obj.user.date_joined

    @admin.action(description="停用帳號（不能再登入與留言）")
    def deactivate(self, request, queryset):
        n = 0
        for p in queryset.select_related("user"):
            p.user.is_active = False
            p.user.save(update_fields=["is_active"])
            n += 1
        self.message_user(request, f"已停用 {n} 個帳號", messages.SUCCESS)

    @admin.action(description="恢復帳號")
    def activate(self, request, queryset):
        n = 0
        for p in queryset.select_related("user"):
            p.user.is_active = True
            p.user.save(update_fields=["is_active"])
            n += 1
        self.message_user(request, f"已恢復 {n} 個帳號", messages.SUCCESS)


@admin.register(DataReport)
class DataReportAdmin(admin.ModelAdmin):
    """前台的資料有誤回報（LK-61）：看完處理掉就勾「處理完了」。"""

    list_display = ("short_message", "kind", "organization", "contact", "created_at", "handled")
    list_filter = ("handled", "kind")
    list_editable = ("handled",)
    search_fields = ("message", "contact", "organization__name", "organization__ubn", "page_url")
    readonly_fields = ("organization", "page_url", "kind", "message", "contact", "created_at")
    fields = (*readonly_fields, "handled", "handled_note")

    def has_add_permission(self, request):
        return False

    @admin.display(description="內容")
    def short_message(self, obj):
        return obj.message[:60]


@admin.register(OrgSubmission)
class OrgSubmissionAdmin(admin.ModelAdmin):
    """組織在工具包貼的報告網址（LK-106）。讀到的報告在「爬蟲資料（審核佇列）」來源「組織提供」核准；這裡只看送件與讀取結果。"""

    list_display = ("organization", "kind", "year", "short_url", "status", "found", "created_at")
    list_filter = ("status", "kind")
    search_fields = ("url", "note", "contact", "organization__name", "organization__ubn")
    readonly_fields = ("organization", "url", "kind", "year", "note", "contact", "created_at", "status", "read_at",
                       "result", "found", "review_link")
    actions = ["read_again"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="網址")
    def short_url(self, obj):
        return obj.url[:60]

    @admin.display(description="去審核")
    def review_link(self, obj):
        from crawling.org_submissions import review_path

        url = review_path(obj.organization.ubn)
        return format_html('<a href="{}">這個組織待審核的「組織提供」資料</a>', url)

    @admin.action(description="重新讀一次（排回佇列，一分鐘內讀）")
    def read_again(self, request, queryset):
        n = queryset.update(status=OrgSubmission.Status.QUEUED, result="")
        self.message_user(request, f"{n} 筆排回佇列")


class DonationSubmissionStatusFilter(admin.SimpleListFilter):
    """預設只看待審核；選「全部」才看全部。"""

    title = "狀態"
    parameter_name = "review"

    def lookups(self, request, model_admin):
        return [*DonationSubmission.Status.choices, ("all", "全部")]

    def choices(self, changelist):
        for value, label in self.lookup_choices:
            yield {
                "selected": (self.value() or DonationSubmission.Status.PENDING) == value,
                "query_string": changelist.get_query_string({self.parameter_name: value}),
                "display": label,
            }

    def queryset(self, request, queryset):
        value = self.value() or DonationSubmission.Status.PENDING
        return queryset if value == "all" else queryset.filter(status=value)


@admin.register(DonationSubmission)
class DonationSubmissionAdmin(admin.ModelAdmin):
    """捐款方或受贈方提供的捐贈（LK-149）：對照佐證網址核對雙方、年度、金額，指定站上的受贈組織後「核准並上架」。"""

    list_display = ("donor_name", "recipient_name", "year", "amount_display", "role", "organization", "status",
                    "created_at")
    list_filter = (DonationSubmissionStatusFilter, "role")
    search_fields = ("donor_name", "donor_ubn", "recipient_name", "recipient_ubn", "contact", "evidence_url")
    autocomplete_fields = ("organization", "donor")
    readonly_fields = ("role", "evidence_link", "contact", "created_at", "status", "reviewed_at", "donation")
    fieldsets = (
        ("送件內容（可修正錯字再核准）", {"fields": ("role", "donor_name", "donor_ubn", "recipient_name", "recipient_ubn",
                                              "year", "amount", "form", "evidence_link", "evidence_url", "note",
                                              "contact", "created_at")}),
        ("對到站上", {"fields": ("organization", "donor")}),
        ("審核", {"fields": ("status", "reject_reason", "reviewed_at", "donation")}),
    )
    actions = ["approve_selected", "reject_selected"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="金額")
    def amount_display(self, obj):
        return f"{obj.amount:,}" if obj.amount else "未公開"

    @admin.display(description="打開佐證")
    def evidence_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>', obj.evidence_url,
                           obj.evidence_url[:100])

    def save_model(self, request, obj, form, change):
        if "status" in form.changed_data and obj.status != DonationSubmission.Status.APPROVED:
            obj.reviewed_at = timezone.now()
        super().save_model(request, obj, form, change)
        if "status" in form.changed_data and obj.status == DonationSubmission.Status.APPROVED and not obj.donation_id:
            try:
                approve(obj)
            except NotReady as e:
                obj.status = DonationSubmission.Status.PENDING
                obj.save(update_fields=["status"])
                self.message_user(request, str(e), messages.ERROR)

    @admin.action(description="核准並上架（建立一筆捐款紀錄，出處「當事方提供」）")
    def approve_selected(self, request, queryset):
        done = 0
        for sub in queryset.select_related("organization", "donor"):
            try:
                approve(sub)
                done += 1
            except NotReady as e:
                self.message_user(request, str(e), messages.ERROR)
        if done:
            self.message_user(request, f"已上架 {done} 筆", messages.SUCCESS)

    @admin.action(description="退回（不上架；要附原因請進單筆頁填寫）")
    def reject_selected(self, request, queryset):
        n = queryset.filter(donation__isnull=True).update(
            status=DonationSubmission.Status.REJECTED, reviewed_at=timezone.now())
        self.message_user(request, f"已退回 {n} 筆", messages.SUCCESS)


@admin.register(AdminLoginAttempt)
class AdminLoginAttemptAdmin(admin.ModelAdmin):
    """後台登入紀錄（LK-150）：只能看，不能改。保留 90 天。"""

    list_display = ("created_at", "username", "success", "ip")
    list_filter = ("success",)
    search_fields = ("username", "ip")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


# ── 關注組織（LK-187）：只有管理員在後台看得到誰關注了誰；前台與 API 都不回關注人數 ──


@admin.register(Follow)
class FollowAdmin(admin.ModelAdmin):
    list_display = ("organization", "user", "created_at", "last_notified_at")
    search_fields = ("organization__name", "organization__ubn", "user__email")
    raw_id_fields = ("user", "organization")
    readonly_fields = ("created_at", "last_notified_at")


@admin.register(FollowSetting)
class FollowSettingAdmin(admin.ModelAdmin):
    list_display = ("user", "frequency")
    list_filter = ("frequency",)
    raw_id_fields = ("user",)


@admin.register(WatchEvent)
class WatchEventAdmin(admin.ModelAdmin):
    list_display = ("title", "organization", "kind", "major", "created_at")
    list_filter = ("kind", "major")
    search_fields = ("title", "organization__name", "organization__ubn")
    readonly_fields = ("organization", "kind", "key", "title", "major", "created_at")

    def has_add_permission(self, request):
        return False


class OrgClaimForm(forms.ModelForm):
    class Meta:
        model = OrgClaim
        fields = ("status", "reason")

    def clean(self):
        data = super().clean()
        if data.get("status") in (OrgClaim.Status.REJECTED, OrgClaim.Status.REVOKED) and not (data.get("reason") or "").strip():
            self.add_error("reason", "退回或撤銷要寫原因（申請人看得到）")
        return data


@admin.register(OrgClaim)
class OrgClaimAdmin(admin.ModelAdmin):
    """組織認領（LK-193）：人工核准前，先用衛福部登記電話或官網公開的聯絡方式確認申請人。
    退回、撤銷在單筆頁改狀態並寫原因；撤銷後這個帳號立即不能再管理這個組織頁。"""

    form = OrgClaimForm
    list_display = ("organization", "name", "email", "method", "status", "created_at", "decided_at")
    list_filter = ("status", "method")
    search_fields = ("name", "email", "organization__name", "organization__ubn")
    readonly_fields = ("organization", "user", "name", "email", "method", "org_contact", "created_at",
                       "decided_at", "decided_by")
    fields = ("organization", "org_contact", "user", "name", "email", "method", "created_at", "status", "reason",
              "decided_at", "decided_by")
    actions = ["approve_selected"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="組織登記的聯絡方式（確認用）")
    def org_contact(self, obj):
        org = obj.organization
        return format_html("電話：{}<br>官網：{}", org.phone or "（沒有）", org.website or "（沒有）")

    def save_model(self, request, obj, form, change):
        if "status" in form.changed_data:
            obj.decided_at = timezone.now()
            obj.decided_by = request.user
            obj.code_hash = ""
        super().save_model(request, obj, form, change)

    @admin.action(description="核准選取的認領")
    def approve_selected(self, request, queryset):
        n = queryset.exclude(status=OrgClaim.Status.APPROVED).update(
            status=OrgClaim.Status.APPROVED, reason="", code_hash="", decided_at=timezone.now(), decided_by=request.user
        )
        self.message_user(request, f"核准了 {n} 筆", messages.SUCCESS)
