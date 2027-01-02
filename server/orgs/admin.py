from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum
from django.http import Http404, HttpResponse
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from . import annual_lists, company_esg, corrections, donor_merge, funder_export, period, taxonomy
from . import logo as org_logo

from .models import (
    CRAWLABLE_FIELDS,
    AgencyReport,
    AnnualDonorList,
    DedupeSwitch,
    DonorAlias,
    DuplicateReview,
    DonorListUrl,
    AnnualFundraising,
    CareEvaluation,
    CompanyESG,
    ControlYuanCase,
    OrgAlias,
    CourtRegistration,
    DisasterDonation,
    Donation,
    DonationCode,
    DonationCorrection,
    Donor,
    DonorListSummary,
    DonorMergeCandidate,
    FinancialYear,
    Grant,
    OrgCategory,
    OrgDocument,
    Organization,
    Penalty,
    Project,
    OrgLogo,
    OrgMedia,
    OrgMetric,
    OrgMission,
    OrgPartner,
    OrgProgram,
    RegistryEntry,
)

admin.site.site_header = "非營利檔案 NPOFile 管理後台"
admin.site.site_title = "NPOFile 後台"
admin.site.index_title = "資料管理"


class AnnualInline(admin.TabularInline):
    model = AnnualFundraising
    extra = 0
    fields = ("year", "raised", "target", "source_name", "source_url")


class DonationInline(admin.TabularInline):
    """組織頁只放手動輸入的捐款；清冊匯入的動輒上千筆，到「捐款紀錄」或「捐款人」看。"""

    model = Donation
    extra = 0
    fields = ("donor_name", "is_anonymous", "amount", "donated_on", "source_name", "source_url")
    verbose_name_plural = "手動輸入的捐款紀錄（清冊匯入的請到「捐款紀錄」查）"

    def get_queryset(self, request):
        return super().get_queryset(request).filter(donor__isnull=True, project__isnull=True)


class ProjectInline(admin.StackedInline):
    model = Project
    extra = 0
    fields = (
        ("name", "category", "channel"),
        ("start_date", "end_date", "region"),
        ("target", "raised", "permit_no"),
        ("monthly_raised", "backers"),
        ("result_filed_on", "closed_filed_on"),
        "description",
        ("source_name", "source_url", "external_id"),
    )


class PenaltyInline(admin.StackedInline):
    model = Penalty
    extra = 0
    fields = (
        ("decided_on", "authority", "document_no"), ("category", "law"), ("level", "level_source", "level_note"),
        "content", "fine_text", "reason", ("source_name", "source_url", "external_id"),
    )
    readonly_fields = ("level_note",)


FINANCIAL_ADMIN_FIELDS = (
    "year",
    ("total_revenue", "contributions", "government_grants"),
    ("program_service_revenue", "investment_income", "other_revenue"),
    ("total_expenses", "program_expenses", "admin_expenses", "fundraising_expenses"),
    ("personnel_expenses", "office_expenses", "activity_expenses"),  # 按費用性質分類（LK-215）
    ("surplus", "total_assets", "total_liabilities", "net_assets"),
    ("audited", "method", "locked"),
    ("document_title", "document_url"),
    "notes",
)


class FinancialYearInline(admin.StackedInline):
    model = FinancialYear
    extra = 0
    fields = FINANCIAL_ADMIN_FIELDS
    readonly_fields = ("method",)
    verbose_name_plural = "年度財務（金額單位：元；改過的年度會自動勾「管理員改過」，爬蟲不再覆蓋）"


class OrgDocumentInline(admin.TabularInline):
    model = OrgDocument
    extra = 0
    fields = ("year", "kind", "title", "url", "found_on", "series", "month")
    verbose_name_plural = "官網報告文件"


def _lock_financials(formset) -> None:
    """管理員新增或改過的年度財務：標成管理員輸入、鎖住不讓爬蟲覆蓋。"""
    changed = formset.save(commit=False)
    for obj in formset.deleted_objects:
        obj.delete()
    for row in changed:
        row.organization = formset.instance
        row.locked = True
        row.method = FinancialYear.Method.MANUAL
        row.save()


def _category_choices():
    choices = []
    for f in taxonomy.FIELDS:
        choices.append((f.code, f.label))
        choices.extend((s.code, f"{f.label} › {s.label}") for s in f.subs)
    choices.extend((t.code, f"服務對象：{t.label}") for t in taxonomy.TARGETS)
    return choices


class OrgCategoryForm(forms.ModelForm):
    code = forms.ChoiceField(label="分類", choices=_category_choices)

    class Meta:
        model = OrgCategory
        fields = ("code", "excluded")


class DonorListUrlInline(admin.TabularInline):
    """清冊網址（LK-111）：只有管理員在後台看得到、改得到。"""

    model = DonorListUrl
    extra = 0
    fields = ("url", "reader", "note", "active")


class OrgAliasInline(admin.TabularInline):
    """別名（LK-142）：前台搜尋會比對，搜尋結果卡顯示「又稱：…」。管理員在這裡加、刪。"""
    model = OrgAlias
    extra = 1
    fields = ("name", "source", "source_url")
    readonly_fields = ("source",)


class OrgCategoryInline(admin.TabularInline):
    model = OrgCategory
    form = OrgCategoryForm
    extra = 0
    fields = ("code", "source", "excluded")
    readonly_fields = ("source",)
    verbose_name_plural = "分類（自動分類判錯：勾「管理員拿掉」；要補上：新增一列）"


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "ubn", "city", "status", "disclosure_level", "updated_at")
    list_filter = ("status", "disclosure_level", "policy_funding", "city", "org_type")
    search_fields = ("ubn", "name")
    readonly_fields = ("disclosure_level", "created_at", "updated_at")
    inlines = [OrgAliasInline, OrgCategoryInline, AnnualInline, FinancialYearInline, OrgDocumentInline, DonationInline, ProjectInline,
               PenaltyInline, DonorListUrlInline]
    actions = ["unlock_fields"]
    change_list_template = "admin/orgs/organization/change_list.html"
    fieldsets = (
        (None, {"fields": ("ubn", "name", "status", "disclosure_level", "policy_funding")}),
        ("基本資料", {"fields": ("org_type", "representative", "registered_address", "contact_address", "phone", "website", "donate_url", "city", "purposes")}),
        ("來源與爬蟲", {"fields": ("source_links", "locked_fields", "created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def save_model(self, request, obj, form, change):
        if change:
            touched = [f for f in form.changed_data if f in CRAWLABLE_FIELDS]
        else:
            touched = [f for f in CRAWLABLE_FIELDS if str(form.cleaned_data.get(f) or "").strip()]
        obj.locked_fields = sorted(set(obj.locked_fields or []) | set(touched))
        super().save_model(request, obj, form, change)

    def save_formset(self, request, form, formset, change):
        if formset.model is FinancialYear:
            return _lock_financials(formset)
        if formset.model is Penalty:
            for f in formset.forms:
                if f.has_changed():
                    mark_admin_level(f.instance, f)
            return super().save_formset(request, form, formset, change)
        if formset.model is not OrgCategory:
            return super().save_formset(request, form, formset, change)
        changed = formset.save(commit=False)  # 只含新增與改過的列；也讓後台的變更紀錄拿得到資料
        for obj in formset.deleted_objects:
            obj.delete()
        for row in changed:
            row.organization = form.instance
            row.source = OrgCategory.Source.ADMIN  # 管理員動過的列，自動分類不再改
            row.save()
            parent = taxonomy.PARENT.get(row.code)
            if parent and not row.excluded:
                OrgCategory.objects.get_or_create(
                    organization=row.organization, code=parent, defaults={"source": OrgCategory.Source.ADMIN}
                )

    @admin.action(description="解除手動鎖定（讓爬蟲可以再更新這些欄位）")
    def unlock_fields(self, request, queryset):
        n = queryset.update(locked_fields=[])
        self.message_user(request, f"已解除 {n} 個組織的手動鎖定。", messages.SUCCESS)

    def get_urls(self):
        view = self.admin_site.admin_view
        return [
            path("funder-lists/", view(self.funder_lists_view), name="orgs_funder_lists"),
            path("funder-lists/<slug:key>.csv", view(self.funder_list_csv_view), name="orgs_funder_list_csv"),
            *super().get_urls(),
        ]

    def funder_lists_view(self, request):
        """LK-354「企業捐款名單」：列出上架的領域與家數，一個領域一個下載連結。"""
        if not self.has_change_permission(request):
            raise PermissionDenied
        context = {
            **self.admin_site.each_context(request), "opts": self.model._meta, "title": "企業捐款名單（付費）",
            "lists": funder_export.overview()["lists"],
        }
        return TemplateResponse(request, "admin/orgs/organization/funder_lists.html", context)

    def funder_list_csv_view(self, request, key):
        """LK-354：付費名單，管理員下載後手動寄給買家。"""
        if not self.has_change_permission(request):
            raise PermissionDenied
        if key not in funder_export.BY_KEY:
            raise Http404
        response = HttpResponse(funder_export.to_csv(funder_export.rows_for(key)), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="funders-{key}-{period.today():%Y%m%d}.csv"'
        response["Cache-Control"] = "private, no-store"
        return response


@admin.register(Grant)
class GrantAdmin(admin.ModelAdmin):
    list_display = ("organization", "year", "agency", "purpose", "amount", "approved_on")
    list_filter = ("year", "source_name", "agency")
    search_fields = ("organization__name", "organization__ubn", "recipient", "purpose")
    autocomplete_fields = ("organization",)


@admin.register(DonorMergeCandidate)
class DonorMergeCandidateAdmin(admin.ModelAdmin):
    """同一家公司被拆成兩筆（LK-144）：`find_donor_merges` 列出，管理員勾選後按「確認合併」才合；不自動合。"""

    list_display = ("source_name", "source_link", "target_link", "target_ubn", "rule", "status", "decided_at")
    list_filter = ("status", "rule")
    search_fields = ("source_name", "target__name", "target__ubn")
    list_select_related = ("source", "target")
    actions = ["merge", "reject"]
    readonly_fields = ("source", "source_old_id", "source_name", "target", "rule", "status", "decided_at", "created_at")

    def has_add_permission(self, request):
        return False

    @admin.display(description="要併掉的（捐款筆數）")
    def source_link(self, obj):
        if obj.source is None:
            return "（已併掉）"
        return format_html('<a href="/donors/{}" target="_blank">{}（{} 筆）</a>', obj.source_id, obj.source.name,
                           obj.source.donations.count())

    @admin.display(description="保留的（捐款筆數）")
    def target_link(self, obj):
        return format_html('<a href="/donors/{}" target="_blank">{}（{} 筆）</a>', obj.target_id, obj.target.name,
                           obj.target.donations.count())

    @admin.display(description="保留的統編")
    def target_ubn(self, obj):
        return obj.target.ubn or "—"

    @admin.action(description="確認合併（捐款改掛到保留的那筆，舊網址會轉過去）")
    def merge(self, request, queryset):
        done = skipped = 0
        for c in queryset.select_related("source", "target"):
            if c.status == DonorMergeCandidate.Status.PENDING and donor_merge.merge_candidate(c):
                done += 1
            else:
                skipped += 1
        msg = f"已合併 {done} 組"
        if skipped:
            msg += f"；略過 {skipped} 組（不是待確認，或要併掉的已經被別組合掉）"
        self.message_user(request, msg, messages.SUCCESS if done else messages.WARNING)

    @admin.action(description="不合併（之後重新列候選也不會再出現）")
    def reject(self, request, queryset):
        from django.utils import timezone

        n = queryset.filter(status=DonorMergeCandidate.Status.PENDING).update(
            status=DonorMergeCandidate.Status.REJECTED, decided_at=timezone.now()
        )
        self.message_user(request, f"已標 {n} 組不合併", messages.SUCCESS)


class DuplicateTodoFilter(admin.SimpleListFilter):
    """預設只列還要人看的；看全部選「全部」。"""

    title = "要做的事"
    parameter_name = "todo"

    def lookups(self, request, model_admin):
        return (("held", "先不標的"), ("marked", "已標成重複的"), ("decided", "人決定過的"), ("all", "全部"))

    def choices(self, changelist):
        yield {"selected": self.value() is None, "query_string": changelist.get_query_string(remove=[self.parameter_name]),
               "display": "等你決定的"}
        for value, title in self.lookup_choices:
            yield {"selected": self.value() == value, "display": title,
                   "query_string": changelist.get_query_string({self.parameter_name: value})}

    def queryset(self, request, queryset):
        verdict = DuplicateReview.Verdict
        if self.value() == "all":
            return queryset
        queryset = queryset.filter(active=True)
        if self.value() == "held":
            return queryset.filter(verdict=verdict.HOLD)
        if self.value() == "marked":
            return queryset.filter(applied=True)
        if self.value() == "decided":
            return queryset.exclude(verdict=verdict.NONE)
        return queryset.filter(verdict=verdict.NONE, level=DuplicateReview.Level.REVIEW)


@admin.register(DuplicateReview)
class DuplicateReviewAdmin(admin.ModelAdmin):
    """跨來源的重複捐款（LK-357）：兩邊並排，管理員逐筆決定。決定之後每天重算不會改掉。"""

    list_display = ("who", "both_sides", "amount_text", "rule", "verdict")
    list_filter = (DuplicateTodoFilter, "level")
    search_fields = ("donor_name", "organization__name", "organization__ubn")
    list_select_related = ("organization",)
    list_per_page = 50
    actions = ["same", "different", "hold", "undo"]
    fields = ("donor_name", "organization", "amount_text", "marked_lines", "kept_lines", "rule", "level", "verdict", "applied",
              "active", "decided_by", "decided_at", "updated_at")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if request.method == "GET" and not DedupeSwitch.is_on():
            self.message_user(request, "跨來源判重還沒打開，這裡先是空的；目前網站的數字沒有受影響。", messages.INFO)
        return super().changelist_view(request, extra_context)

    @admin.display(description="標了會少算（元）", ordering="amount")
    def amount_text(self, obj):
        return f"{obj.amount:,}"

    @staticmethod
    def _lines(text, ids):
        rows = text.split("\n") if text else []
        return format_html_join(mark_safe("<br>"), '<a href="{}">{}</a>', [
            (reverse("admin:orgs_donation_change", args=[pk]), text) for pk, text in zip(ids, rows)])

    @admin.display(description="誰捐給誰", ordering="donor_name")
    def who(self, obj):
        return format_html("{}<br>→ {}", obj.donor_name, obj.organization.name)

    @admin.display(description="兩邊的紀錄")
    def both_sides(self, obj):
        """清單上兩邊疊著看，一邊最多列 3 筆；全部的在點進去的那一頁。"""
        def few(text, ids):
            more = len(ids) - 3
            return format_html("{}{}", self._lines("\n".join(text.split("\n")[:3]), ids[:3]),
                               format_html("<br>…還有 {} 筆", more) if more > 0 else "")
        return format_html("<b>多出來的</b><br>{}<br><b>留下的</b><br>{}",
                           few(obj.marked_text, obj.marked_ids), few(obj.kept_text, obj.kept_ids))

    @admin.display(description="多出來的（標了就不算）")
    def marked_lines(self, obj):
        return self._lines(obj.marked_text, obj.marked_ids)

    @admin.display(description="留下的（照算）")
    def kept_lines(self, obj):
        return self._lines(obj.kept_text, obj.kept_ids)

    def _decide(self, request, queryset, verdict, done):
        org_ids = set(queryset.values_list("organization_id", flat=True))
        decided = verdict != DuplicateReview.Verdict.NONE
        n = queryset.update(
            verdict=verdict, decided_by=request.user if decided else None, decided_at=timezone.now() if decided else None,
        )
        if DedupeSwitch.is_on():
            annual_lists.mark_duplicates(org_ids)
        self.message_user(request, f"{n} 筆{done}", messages.SUCCESS)

    @admin.action(description="是同一筆：只算一次", permissions=["change"])
    def same(self, request, queryset):
        self._decide(request, queryset, DuplicateReview.Verdict.DUPLICATE, "已標成重複，總額只算一次")

    @admin.action(description="不是同一筆：兩筆都算", permissions=["change"])
    def different(self, request, queryset):
        self._decide(request, queryset, DuplicateReview.Verdict.DIFFERENT, "照舊兩筆都算，之後不會再問")

    @admin.action(description="先不標，等核對來源", permissions=["change"])
    def hold(self, request, queryset):
        self._decide(request, queryset, DuplicateReview.Verdict.HOLD, "先不標，列在「先不標的」")

    @admin.action(description="清掉決定，回到程式的判斷", permissions=["change"])
    def undo(self, request, queryset):
        self._decide(request, queryset, DuplicateReview.Verdict.NONE, "已清掉決定，回到程式的判斷")


@admin.register(DonationCorrection)
class DonationCorrectionAdmin(admin.ModelAdmin):
    """單筆捐款的更正（LK-357）：人看過來源後決定不計入、或改到實際捐款人名下。由 `apply_corrections` 指令寫入，這裡可以改回。"""

    list_display = ("donated_on", "what", "amount_text", "active")
    list_filter = ("active", "action")
    search_fields = ("from_donor__name", "to_donor__name", "organization__name", "reason")
    list_select_related = ("organization", "from_donor", "to_donor")
    actions = ["undo_selected", "apply_selected"]
    fields = ("donated_on", "from_donor", "organization", "amount_text", "source_name", "action", "to_donor", "subsidiary_names", "reason",
              "evidence_url", "active", "decided_at")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False  # 刪掉紀錄不會把捐款改回來；要改回用下面的動作

    @admin.display(description="記在哪幾家子公司名下")
    def subsidiary_names(self, obj):
        return "、".join(obj.subsidiaries.values_list("name", flat=True)) or "—"

    @admin.display(description="改了什麼")
    def what(self, obj):
        change = f"改到「{obj.to_donor.name}」名下" if obj.to_donor_id else "不計入總額"
        return format_html("{} → {}<br>{}", obj.from_donor.name, obj.organization.name, change)

    @admin.display(description="金額（元）", ordering="amount")
    def amount_text(self, obj):
        return f"{obj.amount:,}"

    def _run(self, request, queryset, run, done):
        org_ids, n = set(), 0
        for c in queryset.select_related("organization", "from_donor", "to_donor"):
            try:
                run(c)
            except corrections.CorrectionError as e:
                self.message_user(request, f"沒有處理「{c}」：{e}", messages.ERROR)
                continue
            org_ids.add(c.organization_id)
            n += 1
        annual_lists.mark_duplicates(org_ids)
        if n:
            self.message_user(request, f"{n} 筆{done}", messages.SUCCESS)

    @admin.action(description="改回來源原本的寫法", permissions=["change"])
    def undo_selected(self, request, queryset):
        self._run(request, queryset, corrections.undo, "已改回來源原本的寫法")

    @admin.action(description="重新套用", permissions=["change"])
    def apply_selected(self, request, queryset):
        self._run(request, queryset, corrections.apply, "已重新套用")


@admin.register(DonorAlias)
class DonorAliasAdmin(admin.ModelAdmin):
    """合併掉的名稱（LK-357）：之後匯入同一個名稱，直接歸到保留的那一位。合併時自動記，這裡只看。"""

    list_display = ("name", "donor", "created_at")
    search_fields = ("name", "donor__name", "donor__ubn")
    list_select_related = ("donor",)
    readonly_fields = ("name", "donor", "created_at")

    def has_add_permission(self, request):
        return False


class MatchedFilter(admin.SimpleListFilter):
    title = "對到組織"
    parameter_name = "matched"

    def lookups(self, request, model_admin):
        return (("yes", "有"), ("no", "沒有（前台不顯示）"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(organization__isnull=False)
        if self.value() == "no":
            return queryset.filter(organization__isnull=True)
        return queryset


@admin.register(RegistryEntry)
class RegistryEntryAdmin(admin.ModelAdmin):
    """主管機關名冊（LK-32、LK-191）：名稱對不上的列在這裡，管理員指定組織後重新匯入不會改掉。
    內政部三份名冊合計三萬多列：依「來源」篩選，清單一頁 100 列、組織一起查出來。"""

    list_display = ("registry_name", "authority", "source_name", "organization", "status", "religion", "org_manual")
    list_filter = (MatchedFilter, "source_name", "authority", "status", "registration", "org_manual")
    list_select_related = ("organization",)
    search_fields = ("registry_name", "permit_no", "organization__name", "organization__ubn")
    autocomplete_fields = ("organization",)
    fields = (
        "organization", "org_manual", "authority", "registry_name", "permit_no", "founded_on", "permitted_assets",
        "registered_assets", "status", "religion", "registration", "purpose", "main_business", "service_targets",
        "business_category", "data_date", "source_name", "source_url",
    )

    def save_model(self, request, obj, form, change):
        if "organization" in form.changed_data:
            obj.org_manual = True
        super().save_model(request, obj, form, change)


class OrgLogoForm(forms.ModelForm):
    upload = forms.FileField(
        label="換一張圖", required=False,
        help_text="PNG、JPG、WebP 或 GIF；會縮成最長邊 256px。換過就勾「管理員換過圖」，官網重抓不覆蓋。",
    )

    class Meta:
        model = OrgLogo
        fields = ("organization", "status", "manual", "note")

    def clean_upload(self):
        f = self.cleaned_data.get("upload")
        if not f:
            return None
        if f.size > 5 * 1024 * 1024:
            raise forms.ValidationError("圖檔太大（上限 5MB）")
        try:
            return org_logo.make_thumbnail(f.read())
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc


@admin.register(OrgLogo)
class OrgLogoAdmin(admin.ModelAdmin):
    """組織標誌（LK-68）：官網首頁抓的小圖。要下架改「狀態」；組織申請移除就選「不再抓取」並在備註寫來由。
    不要直接刪掉這一筆：同一張圖之後重抓會被當成「抓過了」而不會回來，要恢復請改狀態。"""

    form = OrgLogoForm
    list_display = ("preview", "organization", "status", "method", "manual", "fetched_on", "updated_at")
    list_filter = ("status", "method", "manual")
    search_fields = ("organization__name", "organization__ubn", "note")
    autocomplete_fields = ("organization",)
    readonly_fields = ("preview_large", "method", "image_url", "page_url", "fetched_on", "size")
    fields = ("organization", "preview_large", "upload", "status", "manual", "note", "method", "size", "image_url",
              "page_url", "fetched_on")
    actions = ("hide", "show", "block")

    @admin.display(description="標誌")
    def preview(self, obj):
        if not obj.sha256:
            return "—"
        if obj.status != OrgLogo.Status.SHOWN:
            return "（不顯示）"
        return format_html('<img src="{}" alt="" style="height:32px;width:32px;object-fit:contain">',
                           org_logo.url(obj.organization.ubn, obj.sha256))

    @admin.display(description="目前的圖")
    def preview_large(self, obj):
        if not obj or not obj.sha256:
            return "（沒有圖）"
        # 下架、不再抓取的圖前台網址是 404，後台改用 data URL 顯示
        import base64

        return format_html('<img src="data:{};base64,{}" alt="" style="max-height:128px;max-width:128px;background:#f4f4f5">',
                           obj.content_type, base64.b64encode(bytes(obj.image)).decode("ascii"))

    @admin.display(description="尺寸")
    def size(self, obj):
        return f"{obj.width}×{obj.height}" if obj.width else "—"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("organization").defer("image")

    def save_model(self, request, obj, form, change):
        thumb = form.cleaned_data.get("upload")
        if thumb:
            data, w, h = thumb
            org_logo.save_thumbnail(obj, data, w, h)
            obj.manual = True
            obj.method = OrgLogo.Method.MANUAL
            obj.image_url = ""
            obj.page_url = ""
        super().save_model(request, obj, form, change)

    @admin.action(description="下架（不顯示）")
    def hide(self, request, queryset):
        n = queryset.update(status=OrgLogo.Status.HIDDEN)
        self.message_user(request, f"已下架 {n} 個標誌")

    @admin.action(description="恢復顯示")
    def show(self, request, queryset):
        n = queryset.update(status=OrgLogo.Status.SHOWN)
        self.message_user(request, f"已恢復顯示 {n} 個標誌")

    @admin.action(description="不再抓取（組織申請移除）")
    def block(self, request, queryset):
        n = queryset.update(status=OrgLogo.Status.BLOCKED)
        self.message_user(request, f"{n} 個標誌改成不再抓取")


@admin.register(OrgMission)
class OrgMissionAdmin(admin.ModelAdmin):
    """組織理念（LK-54）：官網抓到、核准後的成立宗旨與一句話介紹。在這裡改過就鎖住，官網重抓不覆蓋；
    名冊上已有宗旨的組織，在這裡新增一筆也會優先顯示（管理員改過的最優先）。"""

    list_display = ("organization", "summary", "origin", "summary_method", "fetched_on", "locked")
    list_filter = ("summary_method", "locked", "source_name")
    search_fields = ("organization__name", "organization__ubn", "summary", "text")
    autocomplete_fields = ("organization",)
    fields = ("organization", "summary", "intro", "text", "origin", "summary_method", "source_name", "source_url", "fetched_on", "locked")
    readonly_fields = ("origin", "summary_method", "source_name", "fetched_on")

    def save_model(self, request, obj, form, change):
        if "locked" in form.changed_data and not obj.locked:  # 管理員取消勾選：放回給官網重抓
            super().save_model(request, obj, form, change)
            return
        obj.locked = True
        obj.summary_method = OrgMission.Method.MANUAL
        if not obj.source_name:
            obj.source_name = "管理員填寫"
        super().save_model(request, obj, form, change)


class _LockOnEdit(admin.ModelAdmin):
    """服務計畫、成果數字（LK-59）：在後台改過就鎖住，官網重抓不覆蓋；取消勾選「管理員改過」才放回給官網。"""

    list_editable = ("position", "hidden")
    search_fields = ("organization__name", "organization__ubn")
    autocomplete_fields = ("organization",)
    readonly_fields = ("source_name", "fetched_on")

    def save_model(self, request, obj, form, change):
        if not ("locked" in form.changed_data and not obj.locked) and form.changed_data:
            obj.locked = True
        if not obj.source_name:
            obj.source_name = "管理員填寫"
        super().save_model(request, obj, form, change)


@admin.register(OrgProgram)
class OrgProgramAdmin(_LockOnEdit):
    list_display = ("organization", "name", "audience", "region", "position", "hidden", "locked")
    list_filter = ("hidden", "locked")
    search_fields = _LockOnEdit.search_fields + ("name", "description")
    fields = ("organization", "name", "description", "audience", "region", "source_url", "position", "hidden", "locked",
              "source_name", "fetched_on")


@admin.register(OrgMetric)
class OrgMetricAdmin(_LockOnEdit):
    list_display = ("organization", "label", "value_text", "unit", "as_of", "position", "hidden", "locked")
    list_filter = ("hidden", "locked")
    search_fields = _LockOnEdit.search_fields + ("label", "quote")
    fields = ("organization", "label", "value_text", "value", "unit", "as_of", "quote", "source_url", "position", "hidden",
              "locked", "source_name", "fetched_on")


@admin.register(AgencyReport)
class AgencyReportAdmin(admin.ModelAdmin):
    """一起夢想月報（LK-271）：金額以一起夢想公開的原文為準、不能改；讀錯的月份勾「隱藏」，重新抓取不會取消。"""

    list_display = ("organization", "month_label", "raised", "topped_up", "spent", "balance", "total_balance", "report_link", "hidden")
    list_editable = ("hidden",)
    list_filter = ("hidden", "year", "month")
    list_select_related = ("organization",)
    search_fields = ("organization__name", "organization__ubn")
    readonly_fields = ("organization", "year", "month", "raised", "topped_up", "spent", "balance", "total_balance", "report_link",
                       "source_name", "updated_at")
    fields = (*readonly_fields, "hidden")

    def has_add_permission(self, request):
        return False

    @admin.display(description="年月", ordering="year")
    def month_label(self, obj):
        return f"{obj.year}-{obj.month:02d}"

    @admin.display(description="原文")
    def report_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">看報告</a>', obj.url)


class CodeMatchedFilter(admin.SimpleListFilter):
    title = "對到組織"
    parameter_name = "matched"

    def lookups(self, request, model_admin):
        return (("yes", "有"), ("no", "沒有（前台不顯示）"))

    def queryset(self, request, queryset):
        known = Organization.objects.values("ubn")
        if self.value() == "yes":
            return queryset.filter(ubn__in=known)
        if self.value() == "no":
            return queryset.exclude(ubn__in=known)
        return queryset


@admin.register(DonationCode)
class DonationCodeAdmin(admin.ModelAdmin):
    """發票捐贈碼（LK-32）：用統編對組織；統編不在組織名冊的前台不顯示。"""

    list_display = ("code", "registered_name", "short_name", "ubn", "county")
    list_filter = (CodeMatchedFilter, "county")
    search_fields = ("code", "registered_name", "short_name", "ubn")


@admin.register(FinancialYear)
class FinancialYearAdmin(admin.ModelAdmin):
    list_display = ("organization", "year", "total_revenue", "total_expenses", "net_assets", "method", "locked")
    list_filter = ("year", "method", "locked")
    search_fields = ("organization__name", "organization__ubn")
    autocomplete_fields = ("organization",)
    fields = ("organization", *FINANCIAL_ADMIN_FIELDS)
    readonly_fields = ("method",)

    def save_model(self, request, obj, form, change):
        obj.locked = True
        obj.method = FinancialYear.Method.MANUAL
        super().save_model(request, obj, form, change)


@admin.register(OrgDocument)
class OrgDocumentAdmin(admin.ModelAdmin):
    list_display = ("organization", "year", "kind", "title", "series")
    list_filter = ("kind", "year")
    search_fields = ("organization__name", "organization__ubn", "title")
    autocomplete_fields = ("organization",)


@admin.register(Penalty)
class PenaltyAdmin(admin.ModelAdmin):
    # 等級（LK-57）：改了等級就記成「管理員指定」，之後 reclassify_penalties 不會改回；要回到規則就把等級來源改回去
    list_display = ("organization", "decided_on", "level", "level_source", "category", "authority", "fine_text")
    list_filter = ("level", "level_source", "category", "source_name", "decided_on")
    search_fields = ("organization__name", "organization__ubn", "content", "document_no")
    autocomplete_fields = ("organization",)
    readonly_fields = ("level_note",)

    def save_model(self, request, obj, form, change):
        mark_admin_level(obj, form)
        super().save_model(request, obj, form, change)


def mark_admin_level(obj, form) -> None:
    """表單上改了等級（來源沒一起改回規則）＝管理員指定。"""
    if "level" in form.changed_data and "level_source" not in form.changed_data:
        obj.level_source = Penalty.LevelSource.ADMIN


class DonorListSummaryInline(admin.StackedInline):
    model = DonorListSummary
    extra = 0
    can_delete = False
    readonly_fields = [f.name for f in DonorListSummary._meta.fields if f.name not in ("id", "project")]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "channel", "target", "raised", "result_filed_on")
    list_filter = ("channel",)
    search_fields = ("name", "organization__name", "organization__ubn")
    autocomplete_fields = ("organization",)
    inlines = [DonorListSummaryInline]


class AnnualListDonationInline(admin.TabularInline):
    model = Donation
    fk_name = "annual_list"
    extra = 0
    can_delete = False
    fields = ("organization", "donor", "donor_name", "amount", "year", "duplicate")
    readonly_fields = fields
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False


class ReviewNoteFilter(admin.SimpleListFilter):
    """解析結果不合理、整份沒入帳的清冊（LK-282）。"""

    title = "需要人工檢查"
    parameter_name = "review"

    def lookups(self, request, model_admin):
        return [("yes", "是")]

    def queryset(self, request, queryset):
        return queryset.exclude(review_note="") if self.value() == "yes" else queryset


@admin.register(AnnualDonorList)
class AnnualDonorListAdmin(admin.ModelAdmin):
    """財團法人年度捐贈名單清冊（LK-48）：收到哪些檔、解析出幾筆。內容由爬蟲寫，這裡只看；
    要讓某位捐款人不出現，到「捐款人」勾隱藏。"""

    list_display = ("organization", "year", "direction", "title", "file_format", "scanned", "total_rows", "kept_rows",
                    "unmatched_count", "review_note", "updated_at")
    list_filter = ("direction", "scanned", "file_format", "year", ReviewNoteFilter)
    search_fields = ("organization__name", "organization__ubn", "title", "url")
    autocomplete_fields = ("organization",)
    readonly_fields = [f.name for f in AnnualDonorList._meta.fields if f.name != "id"]
    inlines = [AnnualListDonationInline]

    @admin.display(description="對不上組織")
    def unmatched_count(self, obj):
        return len(obj.unmatched or [])

    def has_add_permission(self, request):
        return False


@admin.register(DonorListUrl)
class DonorListUrlAdmin(admin.ModelAdmin):
    """清冊網址（LK-111）：資助型基金會公開年度清冊的那一頁；爬蟲「清冊網址（管理員登記）」每 7 天回去看新年度的檔。"""

    list_display = ("organization", "url", "note", "active", "updated_at")
    list_filter = ("active",)
    search_fields = ("organization__name", "organization__ubn", "url", "note")
    autocomplete_fields = ("organization",)


@admin.register(Donation)
class DonationAdmin(admin.ModelAdmin):
    list_display = ("organization", "donor_display", "amount", "donated_on", "year", "project", "source_name",
                    "duplicate", "receipt_no")
    list_filter = ("donor__kind", "source_name", "duplicate")
    search_fields = ("donor_name", "donor__name", "receipt_no", "organization__name", "organization__ubn")
    autocomplete_fields = ("organization", "donor", "project")
    readonly_fields = ("why_not_counted",)
    list_select_related = ("organization", "donor", "project")

    @admin.display(description="為什麼不算、或改過捐款人")
    def why_not_counted(self, obj):
        fix = corrections.for_donation(obj) if obj.pk else None
        if fix is not None:
            return f"{fix.get_action_display()}：{fix.reason}"
        return "跟別的來源列到的是同一筆，只算一次" if obj.duplicate else "照算"

    @admin.display(description="捐款人")
    def donor_display(self, obj):
        return obj.donor.name if obj.donor_id else (obj.donor_name or "匿名")


@admin.register(DisasterDonation)
class DisasterDonationAdmin(admin.ModelAdmin):
    """政府賑災專戶的法人捐款（LK-113）：只在企業頁「災害捐款」一段顯示，不算進組織與捐款總額。"""

    list_display = ("donor_name", "donor", "campaign", "recipient", "amount", "donated_on", "source_name")
    list_filter = ("campaign", "recipient", "source_name")
    search_fields = ("donor_name", "donor__name", "donor__ubn", "campaign")
    autocomplete_fields = ("donor",)
    list_select_related = ("donor",)
    date_hierarchy = "donated_on"


@admin.register(Donor)
class DonorAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "kind_manual", "ubn", "hidden", "total_amount", "org_count")
    list_editable = ("kind", "hidden")
    list_filter = ("kind", "hidden", "kind_manual")
    search_fields = ("name", "ubn", "registered_name")
    readonly_fields = ("registered_name", "representative", "capital", "address", "registry_checked_at")
    actions = ["hide", "unhide"]

    def save_model(self, request, obj, form, change):
        if "kind" in form.changed_data:
            obj.kind_manual = True
        super().save_model(request, obj, form, change)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _total=Sum("donations__amount"), _orgs=Count("donations__organization", distinct=True)
        )

    @admin.display(description="捐款總額", ordering="_total")
    def total_amount(self, obj):
        return f"{obj._total or 0:,}"

    @admin.display(description="捐給幾個組織", ordering="_orgs")
    def org_count(self, obj):
        return obj._orgs

    @admin.action(description="隱藏（前台不再出現，金額併入匿名）")
    def hide(self, request, queryset):
        self.message_user(request, f"已隱藏 {queryset.update(hidden=True)} 位捐款人", messages.SUCCESS)

    @admin.action(description="取消隱藏")
    def unhide(self, request, queryset):
        self.message_user(request, f"已取消隱藏 {queryset.update(hidden=False)} 位捐款人", messages.SUCCESS)


class MatchedFilter(admin.SimpleListFilter):
    title = "對到組織"
    parameter_name = "matched"

    def lookups(self, request, model_admin):
        return (("yes", "對到"), ("no", "沒對到"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(organization__isnull=False)
        if self.value() == "no":
            return queryset.filter(organization__isnull=True)
        return queryset


@admin.register(CourtRegistration)
class CourtRegistrationAdmin(admin.ModelAdmin):
    """法院登記公告（LK-31）：公告內容來自法院、不能改；只能指定（或清掉）對到的組織。"""

    list_display = ("posted_on", "court", "name", "case_type", "organization", "org_manual", "property_total")
    list_filter = ("case_type", MatchedFilter, "org_manual", "category", "court")
    search_fields = ("name", "case_no", "organization__name", "organization__ubn")
    autocomplete_fields = ("organization",)
    date_hierarchy = "posted_on"
    list_select_related = ("organization",)
    readonly_fields = (
        "court", "case_no", "reg_no", "category", "name", "case_type", "posted_on", "registered_on",
        "property_total", "change_items", "detail_fetched", "source_name", "source_link", "updated_at",
    )
    fields = ("organization", "org_manual", *readonly_fields)
    actions = ["rematch"]

    @admin.display(description="公告網址")
    def source_link(self, obj):
        from django.utils.html import format_html

        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', obj.source_url, obj.source_url) if obj.source_url else "—"

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        if "organization" in form.changed_data:
            obj.org_manual = True  # 管理員指定（或清掉）過，重新比對不改
        super().save_model(request, obj, form, change)

    @admin.action(description="重新比對組織（管理員指定過的不動）")
    def rematch(self, request, queryset):
        from .court_match import rematch

        n = rematch(queryset)
        self.message_user(request, f"重新比對完成：{n} 筆的組織有變動。內頁還沒讀過的，下次排程會用 match_court_registrations 補抓。", messages.SUCCESS)


@admin.register(CareEvaluation)
class CareEvaluationAdmin(admin.ModelAdmin):
    """兒少安置機構評鑑（LK-174）：等第來自主管機關公告、不能改；只能指定（或清掉）對到的組織。
    篩「對到組織：沒對到」就是對不上組織的機構清單。"""

    list_display = ("year", "seq", "name", "grade", "recheck_label", "organization", "org_manual")
    list_filter = (MatchedFilter, "year", "grade", "org_manual")
    search_fields = ("name", "organization__name", "organization__ubn")
    autocomplete_fields = ("organization",)
    list_select_related = ("organization",)
    readonly_fields = (
        "year", "seq", "name", "grade", "recheck", "recheck_passed", "note", "city", "authority",
        "source_name", "source_link", "file_link", "updated_at",
    )
    fields = ("organization", "org_manual", *readonly_fields)
    actions = ["rematch"]

    @admin.display(description="複評")
    def recheck_label(self, obj):
        if not obj.recheck:
            return "—"
        return "通過" if obj.recheck_passed else "不通過"

    @admin.display(description="公告網址")
    def source_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', obj.source_url, obj.source_url) if obj.source_url else "—"

    @admin.display(description="結果檔案")
    def file_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', obj.file_url, obj.file_url) if obj.file_url else "—"

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        if "organization" in form.changed_data:
            obj.org_manual = True  # 管理員指定（或清掉）過，重新匯入與重新比對都不改
        super().save_model(request, obj, form, change)

    @admin.action(description="重新比對組織（管理員指定過的不動）")
    def rematch(self, request, queryset):
        from .care_eval import rematch

        n = rematch(queryset)
        self.message_user(request, f"重新比對完成：{n} 筆的組織有變動。", messages.SUCCESS)


@admin.register(CompanyESG)
class CompanyESGAdmin(admin.ModelAdmin):
    """LK-39：公司自己申報的內容，管理員不能改；對錯捐款人時用「解除對應」。"""

    list_display = ("short_name", "market", "code", "report_year", "ubn", "donor", "link_blocked", "fetched_at")
    list_filter = ("market", "report_year", "link_blocked")
    search_fields = ("name", "short_name", "code", "ubn", "donor__name")
    actions = ["unlink"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False  # 唯讀：只能看、只能用「解除對應」

    @admin.action(description="解除對應（這家公司每個年度都不再自動對到捐款人）", permissions=["view"])
    def unlink(self, request, queryset):
        n = company_esg.unlink(queryset)
        self.message_user(request, f"已解除 {n} 筆對應", messages.SUCCESS)


@admin.register(OrgPartner)
class OrgPartnerAdmin(admin.ModelAdmin):
    """企業與基金會夥伴（LK-115）：AI 整理、直接公開；管理員可改、可下架。在後台改過就鎖住，重抓不覆蓋。"""

    list_display = ("organization", "display_name", "name", "kind", "relation", "year", "amount_text", "counted",
                    "same_as_other", "source_kind", "hidden", "locked")
    list_filter = ("hidden", "locked", "kind", "relation", "source_kind", "same_as_other")
    list_editable = ("hidden",)
    search_fields = ("organization__name", "organization__ubn", "name", "display_name", "ubn")
    autocomplete_fields = ("organization",)
    raw_id_fields = ("donor", "donation")
    readonly_fields = ("matched_via", "same_as_other", "source_name", "fetched_on", "updated_at")
    fields = ("organization", "name", "display_name", "kind", "ubn", "donor", "relation", "year", "amount", "amount_text",
              "donation", "same_as_other", "source_kind", "source_title", "source_url", "hidden", "locked",
              "matched_via", "source_name", "fetched_on", "updated_at")

    @admin.display(boolean=True, description="算進捐款")
    def counted(self, obj):
        return obj.donation_id is not None

    def save_model(self, request, obj, form, change):
        if not ("locked" in form.changed_data and not obj.locked) and form.changed_data:
            obj.locked = True
        if not obj.source_name:
            obj.source_name = "管理員填寫"
        super().save_model(request, obj, form, change)


@admin.register(OrgMedia)
class OrgMediaAdmin(admin.ModelAdmin):
    """組織自己上傳的標誌與活動照片（LK-70）。授權聲明紀錄（勾選人、時間、IP）只在這裡看得到。
    有人申請移除（例：照片裡的人沒同意）就直接刪除這筆；說明與攝影者可以改。"""

    list_display = ("preview", "organization", "kind", "caption", "uploaded_by", "consent_at", "created_at")
    list_filter = ("kind",)
    search_fields = ("organization__name", "organization__ubn", "caption", "photographer")
    readonly_fields = ("preview", "organization", "kind", "width", "height", "uploaded_by", "consent_rights",
                       "consent_people", "consent_at", "consent_ip", "created_at")
    fields = ("preview", "organization", "kind", "caption", "photographer", "width", "height", "uploaded_by",
              "consent_rights", "consent_people", "consent_at", "consent_ip", "created_at")

    def has_add_permission(self, request):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).defer("image").select_related("organization", "uploaded_by")

    @admin.display(description="圖")
    def preview(self, obj):
        from .media import image_url

        return format_html('<img src="{}" style="max-height:80px;max-width:160px" alt="">', image_url(obj.organization.ubn, obj))


@admin.register(ControlYuanCase)
class ControlYuanCaseAdmin(admin.ModelAdmin):
    """監察院案件（LK-173）：審核佇列（爬蟲資料）核准後才有。這裡只改事件類別、提及位置、上下架；
    新的一律從審核佇列進來（不在這裡新增）。"""

    list_display = ("decided_on", "case_no", "case_type", "organization", "event_category", "mention", "status")
    list_filter = ("status", "case_type", "event_category", "mention")
    search_fields = ("case_no", "facility_name", "organization__name", "organization__ubn")
    autocomplete_fields = ("organization",)
    list_select_related = ("organization",)
    readonly_fields = ("case_no", "case_type", "decided_on", "respondent", "facility_name", "pdf_link", "page_link",
                       "source_name", "reviewed_at", "updated_at")
    fields = ("organization", "status", "event_category", "mention", *readonly_fields)

    def has_add_permission(self, request):
        return False

    @admin.display(description="原文 PDF")
    def pdf_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', obj.pdf_url, obj.pdf_url) if obj.pdf_url else "—"

    @admin.display(description="監察院網頁")
    def page_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', obj.page_url, obj.page_url) if obj.page_url else "—"
