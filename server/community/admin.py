from django import forms
from django.contrib import admin, messages
from django.utils import timezone
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from crawling import site_watch

from . import applications
from .donation_submissions import NotReady, approve, privacy_warnings
from .admin_login import LockingAdminAuthenticationForm
from .models import (
    AdminLoginAttempt,
    Comment,
    DataReport,
    DonationSubmission,
    DonorProfile,
    OrgApplication,
    OrgClaim,
    OrgSubmission,
    SubmissionTriage,
)
from .triage import admin_panel
from .triage import apply as triage_apply
from .triage import service as triage_service

# 後台登入加失敗鎖定（LK-150）
admin.site.login_form = LockingAdminAuthenticationForm
# 後台首頁換成「等你決定」＋儀表板（LK-345）
admin.site.index_template = "admin/home.html"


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


class TriageFilter(admin.SimpleListFilter):
    """AI 初判（LK-277）：結論或狀態。"""

    title = "AI 初判"
    parameter_name = "triage"

    def lookups(self, request, model_admin):
        return [("none", "沒有初判"), *[(f"s:{v}", l) for v, l in SubmissionTriage.Status.choices
                                        if v != SubmissionTriage.Status.DONE],
                *[(f"v:{v}", f"完成：{l}") for v, l in SubmissionTriage.Verdict.choices if v]]

    def queryset(self, request, queryset):
        value = self.value()
        if value == "none":
            return queryset.filter(triage__isnull=True)
        if value and value.startswith("s:"):
            return queryset.filter(triage__status=value[2:])
        if value and value.startswith("v:"):
            return queryset.filter(triage__status=SubmissionTriage.Status.DONE, triage__verdict=value[2:])
        return queryset


class TriageAdminMixin:
    """DataReport、OrgSubmission 後台共用的「AI 初判」（LK-277）：單筆頁的區塊、兩顆按鈕、列表欄與篩選、今天幾筆。

    按鈕只給有這個 model 修改權限的管理員（admin_view 已擋非 staff）、只收 POST（後台修改表單帶的 CSRF）。
    """

    change_form_template = "admin/community/triage_change_form.html"

    def get_urls(self):
        from django.urls import path

        opts = self.model._meta
        name = f"{opts.app_label}_{opts.model_name}"
        return [
            path("<int:pk>/triage/run/", self.admin_site.admin_view(self.triage_run_view), name=f"{name}_triage_run"),
            path("<int:pk>/triage/apply/", self.admin_site.admin_view(self.triage_apply_view),
                 name=f"{name}_triage_apply"),
            *super().get_urls(),
        ]

    def _triage_urls(self, obj):
        opts = self.model._meta
        name = f"admin:{opts.app_label}_{opts.model_name}"
        return reverse(f"{name}_triage_run", args=[obj.pk]), reverse(f"{name}_triage_apply", args=[obj.pk])

    def _back(self, obj):
        from django.http import HttpResponseRedirect

        opts = self.model._meta
        return HttpResponseRedirect(reverse(f"admin:{opts.app_label}_{opts.model_name}_change", args=[obj.pk]))

    def _triage_target(self, request, pk):
        from django.core.exceptions import PermissionDenied
        from django.http import Http404, HttpResponseNotAllowed

        if request.method != "POST":
            return None, HttpResponseNotAllowed(["POST"])
        obj = self.get_object(request, str(pk))
        if obj is None:
            raise Http404
        if not self.has_change_permission(request, obj):
            raise PermissionDenied
        return obj, None

    def triage_run_view(self, request, pk):
        obj, bad = self._triage_target(request, pk)
        if bad:
            return bad
        _, why = triage_service.enqueue(obj)
        if why:
            self.message_user(request, why, messages.WARNING)
        else:
            self.message_user(request, "已排進 AI 初判，排程每 5 分鐘處理一筆", messages.SUCCESS)
        return self._back(obj)

    def triage_apply_view(self, request, pk):
        obj, bad = self._triage_target(request, pk)
        if bad:
            return bad
        t = getattr(obj, "triage", None)
        if t is None:
            self.message_user(request, "這筆還沒有初判", messages.ERROR)
            return self._back(obj)
        chosen = {int(x) for x in request.POST.getlist("triage_action") if x.isdigit()}
        if not chosen:
            self.message_user(request, "沒有勾任何項目，沒有套用", messages.WARNING)
            return self._back(obj)
        try:
            done, skipped = triage_apply.apply(t.pk, chosen, request.user)
        except triage_apply.NotApplicable as exc:
            self.message_user(request, str(exc), messages.WARNING)
            return self._back(obj)
        text = f"已套用 {len(done)} 項" + (f"，跳過 {len(skipped)} 項（站上現況已變，見下方）" if skipped else "")
        self.message_user(request, text, messages.WARNING if skipped else messages.SUCCESS)
        return self._back(obj)

    @admin.display(description="AI 初判")
    def triage_panel(self, obj):
        if obj is None or not obj.pk:
            return "－"
        run_url, apply_url = self._triage_urls(obj)
        return admin_panel.render(obj, run_url, apply_url)

    @admin.display(description="AI 初判", ordering="triage__verdict")
    def triage_verdict(self, obj):
        t = getattr(obj, "triage", None)
        if t is None:
            return "－"
        if t.status == SubmissionTriage.Status.DONE:
            return ("⚠ " if t.injection_suspected else "") + t.get_verdict_display()
        return t.get_status_display()

    def changelist_view(self, request, extra_context=None):
        from django.conf import settings

        extra_context = {**(extra_context or {}),
                         "subtitle": f"AI 初判：今天已初判 {triage_service.today_count()}／{settings.TRIAGE_MAX_PER_DAY} 筆"}
        return super().changelist_view(request, extra_context)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("triage")


@admin.register(DataReport)
class DataReportAdmin(TriageAdminMixin, admin.ModelAdmin):
    """前台的資料有誤回報（LK-61）：看完處理掉就勾「處理完了」。LK-277 起單筆頁有「AI 初判」。"""

    list_display = ("short_message", "kind", "organization", "contact", "created_at", "triage_verdict", "handled")
    list_filter = ("handled", "kind", TriageFilter)
    list_editable = ("handled",)
    search_fields = ("message", "contact", "organization__name", "organization__ubn", "page_url")
    readonly_fields = ("organization", "page_url", "kind", "message", "contact", "created_at", "triage_panel")
    fields = (*readonly_fields[:-1], "handled", "handled_note", "triage_panel")

    def has_add_permission(self, request):
        return False

    @admin.display(description="內容")
    def short_message(self, obj):
        return obj.message[:60]


@admin.register(OrgSubmission)
class OrgSubmissionAdmin(TriageAdminMixin, admin.ModelAdmin):
    """組織在工具包貼的報告網址（LK-106）。讀到的報告在「爬蟲資料（審核佇列）」來源「組織提供」核准；這裡只看送件與讀取結果。"""

    list_display = ("organization", "kind", "year", "short_url", "status", "found", "created_at", "triage_verdict")
    list_filter = ("status", "kind", TriageFilter)
    search_fields = ("url", "note", "contact", "organization__name", "organization__ubn")
    readonly_fields = ("organization", "url", "kind", "year", "note", "contact", "created_at", "status", "read_at",
                       "result", "found", "review_link", "triage_panel")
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

    list_display = ("donor_name", "privacy_note", "recipient_name", "year", "amount_display", "role", "organization", "status",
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

    @admin.display(description="核准前請留意", empty_value="")
    def privacy_note(self, obj):
        """核准是在列表勾選的，不打開單筆也要看得到哪一欄可能有個人資料（LK-384）。"""
        if obj.status != DonationSubmission.Status.PENDING:
            return None
        return "、".join(text.split("：")[0] for text in privacy_warnings(obj)) or None

    def render_change_form(self, request, context, *args, obj=None, **kwargs):
        # 打開單筆就提醒哪一欄可能有個人資料（LK-384）；照樣能核准
        if request.method == "GET" and obj is not None and obj.status == DonationSubmission.Status.PENDING:
            for text in privacy_warnings(obj):
                self.message_user(request, f"核准前請看：{text}", messages.WARNING)
        return super().render_change_form(request, context, *args, obj=obj, **kwargs)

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
            warnings = privacy_warnings(sub)
            try:
                approve(sub)
                done += 1
                for text in warnings:
                    self.message_user(request, f"#{sub.pk} 已核准，請確認：{text}", messages.WARNING)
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
    list_display = ("organization", "name", "email", "method", "status", "source", "created_at", "decided_at")
    list_filter = ("status", "method", "source")
    search_fields = ("name", "email", "organization__name", "organization__ubn")
    readonly_fields = ("organization", "user", "name", "email", "method", "source", "org_contact", "created_at",
                       "decided_at", "decided_by")
    fields = ("organization", "org_contact", "user", "name", "email", "method", "source", "created_at", "status",
              "reason", "decided_at", "decided_by")
    actions = ["approve_selected"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="組織登記的聯絡方式（確認用）")
    def org_contact(self, obj):
        org = obj.organization
        contact = format_html("電話：{}<br>官網：{}", org.phone or "（沒有）", org.website or "（沒有）")
        if doubt := site_watch.claim_doubt(org):  # 暫停之前就送出的申請（LK-319）
            return format_html("{}<br><strong>目前暫停認領（官網檢查：{}）</strong>", contact, doubt)
        return contact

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


class OrgApplicationStatusFilter(admin.SimpleListFilter):
    """預設只看待審核；選「全部」才看全部。"""

    title = "狀態"
    parameter_name = "review"

    def lookups(self, request, model_admin):
        return [*OrgApplication.Status.choices, ("all", "全部")]

    def choices(self, changelist):
        for value, label in self.lookup_choices:
            yield {
                "selected": (self.value() or OrgApplication.Status.PENDING) == value,
                "query_string": changelist.get_query_string({self.parameter_name: value}),
                "display": label,
            }

    def queryset(self, request, queryset):
        value = self.value() or OrgApplication.Status.PENDING
        return queryset if value == "all" else queryset.filter(status=value)


class OrgApplicationForm(forms.ModelForm):
    """單筆頁：上半部可修正組織欄位，下半部選「這次要做什麼」。"""

    DECIDE_SAVE, DECIDE_APPROVE, DECIDE_REJECT = "save", "approve", "reject"
    decision = forms.ChoiceField(
        label="這次要做什麼",
        choices=[
            (DECIDE_SAVE, "只儲存修正，先不審核"),
            (DECIDE_APPROVE, "核准並建立組織頁"),
            (DECIDE_REJECT, "退回"),
        ],
        initial=DECIDE_SAVE,
        widget=forms.RadioSelect,
    )
    also_approve_claim = forms.BooleanField(
        label="也核准認領", required=False,
        help_text="申請人的信箱沒有驗證時才看這一格：勾了，核准後申請人直接成為組織頁管理者；"
                  "不勾，認領會留在「組織認領」等你確認。信箱已驗證的一律直接核准。",
    )
    common_reason = forms.ChoiceField(
        label="常用退回原因", required=False,
        choices=[("", "（不用，自己寫）"), *[(r, r) for r in applications.COMMON_REJECT_REASONS]],
        help_text="選了會用這段當退回原因；下面「退回原因」有寫就以下面為準。",
    )

    class Meta:
        model = OrgApplication
        fields = (*applications.EDITABLE_ORG_FIELDS, "reject_reason")
        widgets = {"reject_reason": forms.Textarea(attrs={"rows": 3, "maxlength": applications.REJECT_REASON_MAX})}

    def clean(self):
        data = super().clean()
        decision = data.get("decision") or self.DECIDE_SAVE
        if decision != self.DECIDE_SAVE and self.instance.status != OrgApplication.Status.PENDING:
            raise forms.ValidationError(f"這筆申請目前是「{self.instance.get_status_display()}」，不能再審核。")
        if decision == self.DECIDE_REJECT:
            reason = (data.get("reject_reason") or "").strip() or data.get("common_reason") or ""
            if not reason:
                self.add_error("reject_reason", "退回要寫原因（申請人看得到）：選一個常用原因或自己寫。")
            data["reject_reason"] = reason
        elif decision == self.DECIDE_APPROVE:
            ubn = data.get("ubn") or ""
            if not ubn.isdigit() or len(ubn) != 8:
                self.add_error("ubn", "統一編號必須是 8 碼數字")
            # 退回原因欄只在退回時有意義，核准時不留
            data["reject_reason"] = self.instance.reject_reason
        return data


@admin.register(OrgApplication)
class OrgApplicationAdmin(admin.ModelAdmin):
    """申請收錄（LK-222）：對照政府資料核對後，「核准並建立組織頁」或「退回」。
    申請人姓名、信箱、關係只在這裡給管理員看，不會出現在組織頁或公開 API。"""

    form = OrgApplicationForm
    list_display = ("ubn", "name", "org_type", "city", "applicant_name", "email_verified", "status", "created_at")
    list_filter = (OrgApplicationStatusFilter, "email_verified")
    search_fields = ("ubn", "name")
    ordering = ("created_at",)
    list_select_related = ("organization",)

    APPLICANT_FIELDS = ("user", "applicant_name", "applicant_email", "relation", "relation_note", "email_verified")
    DECIDED_FIELDS = ("status", "organization_link", "decided_at", "decided_by", "created_at")

    def has_add_permission(self, request):
        return False

    def get_actions(self, request):
        # 不提供整批刪除：申請紀錄是審核的依據，要刪進單筆頁一筆一筆刪
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    def get_fieldsets(self, request, obj=None):
        pending = obj is not None and obj.status == OrgApplication.Status.PENDING
        if pending:
            review = ("decision", "also_approve_claim", "common_reason", "reject_reason")
        else:
            review = ("reject_reason",) if obj is not None and obj.status == OrgApplication.Status.REJECTED else ()
        return (
            ("核對（連結都開新分頁）", {"fields": ("check_links", "evidence_links", "maybe_duplicates")}),
            ("組織資料（核准前可修正；核准時用這裡的值建立組織頁）", {"fields": applications.EDITABLE_ORG_FIELDS}),
            ("申請人原填的值（唯讀）", {"fields": ("original_display",), "classes": ("collapse",)}),
            ("申請人（只有管理員看得到）", {"fields": self.APPLICANT_FIELDS}),
            ("審核", {"fields": (*review, *self.DECIDED_FIELDS)}),
        )

    def get_readonly_fields(self, request, obj=None):
        base = ("check_links", "evidence_links", "maybe_duplicates", "original_display", *self.APPLICANT_FIELDS,
                *self.DECIDED_FIELDS)
        if obj is not None and obj.status != OrgApplication.Status.PENDING:
            return (*base, *applications.EDITABLE_ORG_FIELDS, "reject_reason")
        return base

    def get_form(self, request, obj=None, change=False, **kwargs):
        if obj is not None and obj.status != OrgApplication.Status.PENDING:
            kwargs["fields"] = ()  # 審核過的整頁唯讀
        return super().get_form(request, obj, change, **kwargs)

    @admin.display(description="政府資料查詢")
    def check_links(self, obj):
        return format_html_join(
            mark_safe("<br>"), '<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>（{}）',
            ((link["url"], link["label"], link["hint"]) for link in applications.check_links(obj)),
        )

    @admin.display(description="申請人填的佐證與官網")
    def evidence_links(self, obj):
        urls = [*(obj.evidence_urls or []), *([obj.website] if obj.website else [])]
        if not urls:
            return "（沒有）"
        return format_html_join(
            mark_safe("<br>"), '<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>',
            ((u, u[:100]) for u in urls if u),
        )

    @admin.display(description="你可能在找（站上名稱相近或同統編的組織，可能重複）")
    def maybe_duplicates(self, obj):
        orgs = applications.maybe_duplicates(obj)
        if not orgs:
            return "沒有相近的組織"
        return format_html_join(
            mark_safe("<br>"),
            '{}（{}）{}　<a href="{}" target="_blank" rel="noopener noreferrer">組織頁</a>　'
            '<a href="{}" target="_blank" rel="noopener noreferrer">後台</a>',
            ((o.name, o.ubn, "　⚠ 統編相同" if o.ubn == obj.ubn else "", f"/orgs/{o.ubn}",
              reverse("admin:orgs_organization_change", args=[o.pk])) for o in orgs),
        )

    @admin.display(description="原填資料")
    def original_display(self, obj):
        original = obj.original or {}
        if not original:
            return "（管理員還沒修正過，跟上面相同）"
        labels = {f: OrgApplication._meta.get_field(f).verbose_name for f in applications.EDITABLE_ORG_FIELDS}
        labels["evidence_urls"] = "佐證網址"
        return format_html_join(
            mark_safe("<br>"), "{}：{}",
            ((labels.get(k, k), ", ".join(v) if isinstance(v, list) else (v or "（空白）")) for k, v in original.items()),
        )

    @admin.display(description="建立／連到的組織")
    def organization_link(self, obj):
        org = obj.organization
        if org is None:
            return "（還沒有）"
        return format_html(
            '{}（{}）　<a href="{}" target="_blank" rel="noopener noreferrer">組織頁</a>　<a href="{}">後台</a>',
            org.name, org.ubn, f"/orgs/{org.ubn}", reverse("admin:orgs_organization_change", args=[org.pk]),
        )

    def save_model(self, request, obj, form, change):
        if obj.status != OrgApplication.Status.PENDING:
            return
        decision = form.cleaned_data.get("decision") or OrgApplicationForm.DECIDE_SAVE
        touched = [f for f in form.changed_data if f in applications.EDITABLE_ORG_FIELDS]
        if touched and not obj.original:
            # 第一次修正前，把申請人原填的值留一份（LK-221 送出時已存就不覆蓋）
            obj.original = applications.snapshot(OrgApplication.objects.get(pk=obj.pk))
        super().save_model(request, obj, form, change)
        if decision == OrgApplicationForm.DECIDE_APPROVE:
            self._approve(request, obj, form.cleaned_data.get("also_approve_claim", False))
        elif decision == OrgApplicationForm.DECIDE_REJECT:
            try:
                applications.reject(obj, request.user, form.cleaned_data["reject_reason"])
            except (applications.NotPending, ValueError) as e:
                self.message_user(request, str(e), messages.ERROR)
                return
            self.log_change(request, obj, f"退回：{form.cleaned_data['reject_reason']}")
            self.message_user(request, f"已退回「{obj.name}」，申請人會看到退回原因。", messages.SUCCESS)

    def _approve(self, request, obj, also_approve_claim):
        try:
            org, created = applications.approve(obj, request.user, also_approve_claim=also_approve_claim)
        except applications.NotPending as e:
            self.message_user(request, str(e), messages.ERROR)
            return
        claim = OrgClaim.objects.get(user=obj.user, organization=org)
        claim_text = "申請人已是組織頁管理者" if claim.status == OrgClaim.Status.APPROVED else "認領待你在「組織認領」確認"
        self.log_change(request, obj, f"核准並{'建立' if created else '連到既有'}組織頁 {org.ubn}；{claim_text}")
        if created:
            self.message_user(request, format_html(
                '已建立組織頁 <a href="{}" target="_blank" rel="noopener noreferrer">{}（{}）</a>；{}。',
                f"/orgs/{org.ubn}", org.name, org.ubn, claim_text), messages.SUCCESS)
        else:
            self.message_user(request, format_html(
                '統編 {} 已經在站上（<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>），沒有另外新建，'
                "只把申請連過去；{}。", org.ubn, f"/orgs/{org.ubn}", org.name, claim_text), messages.WARNING)


@admin.register(SubmissionTriage)
class SubmissionTriageAdmin(admin.ModelAdmin):
    """AI 初判一覽（LK-277）：只能看；請初判與套用在各筆回報、組織提供的資料的單筆頁按。"""

    list_display = ("__str__", "organization_name", "status", "verdict", "injection_suspected", "started_at",
                    "applied_at", "target_link")
    list_filter = ("status", "verdict", "injection_suspected")
    search_fields = ("report__organization__name", "submission__organization__name", "report__organization__ubn",
                     "submission__organization__ubn")
    list_select_related = ("report__organization", "submission__organization")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="組織")
    def organization_name(self, obj):
        return obj.organization.name if obj.organization else "－"

    @admin.display(description="去處理")
    def target_link(self, obj):
        if obj.report_id:
            return format_html('<a href="{}">回報 #{}</a>',
                               reverse("admin:community_datareport_change", args=[obj.report_id]), obj.report_id)
        return format_html('<a href="{}">提交 #{}</a>',
                           reverse("admin:community_orgsubmission_change", args=[obj.submission_id]), obj.submission_id)

    def changelist_view(self, request, extra_context=None):
        from django.conf import settings

        extra_context = {**(extra_context or {}),
                         "subtitle": f"今天已初判 {triage_service.today_count()}／{settings.TRIAGE_MAX_PER_DAY} 筆"}
        return super().changelist_view(request, extra_context)
