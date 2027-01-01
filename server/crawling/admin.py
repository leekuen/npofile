import json
from urllib.parse import unquote, urlencode

from django.conf import settings
from django import forms
from django.contrib import admin, messages
from django.contrib.admin.views.main import ORDER_VAR, ChangeList
from django.db.models import Exists, OuterRef
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.text import Truncator
from npofile_crawler.financials import AMOUNT_FIELDS, SCOPE_LABELS

from orgs.models import ControlYuanCase, FinancialYear, OrgDocument, Organization, OrgMetric, OrgMission, OrgProgram

from . import health, orgsite_targets, progress, site_watch
from .ingest import apply_records, recompute_ubns, run_source
from .models import (ActivityProgress, BankDisclosurePage, CrawlerSource, CrawlRecord, CrawlRequest, CrawlRun, OrgImpactCheck, OrgLogoCheck, OrgPartnerCheck,
                     OrgMissionCheck, OrgSiteCheck, OrgSiteWatch, ReportReadAttempt, ReportToRead)

TRIAL_LIMIT = 5


class SourceChangeList(ChangeList):
    """沒有點欄位排序時，需要注意的來源排最上面（LK-342）。
    不寫在 ModelAdmin.get_ordering：審核頁的「來源」篩選與下拉選單也會拿那個排序去排，那裡沒有 needs_attention 這一欄。"""

    def get_ordering(self, request, queryset):
        if ORDER_VAR in self.params:
            return super().get_ordering(request, queryset)
        return ["-needs_attention", "key"]


@admin.register(CrawlerSource)
class CrawlerSourceAdmin(admin.ModelAdmin):
    list_display = ("name", "key", "enabled", "auto_approve", "max_items", "max_minutes", "last_run_at",
                    "last_success", "failing")
    list_editable = ("enabled", "auto_approve", "max_items", "max_minutes")
    readonly_fields = ("key", "last_run_at", "activity_progress")
    actions = ["queue_full_crawl", "trial_run"]

    @admin.display(description="抓取進度")
    def activity_progress(self, obj):
        return progress.summary_text() if obj.key == "mohw_activities" else "—"

    def get_queryset(self, request):
        return health.with_health(super().get_queryset(request))

    def get_changelist(self, request, **kwargs):
        return SourceChangeList

    @admin.display(description="最後一次成功", ordering="last_success_at")
    def last_success(self, obj):
        if obj.last_success_at:
            return timezone.localtime(obj.last_success_at).strftime("%Y-%m-%d")
        return "從來沒有" if obj.fail_streak else "—"

    @admin.display(description="連續失敗", ordering="fail_streak")
    def failing(self, obj):
        if not obj.fail_streak:
            return ""
        text = f"連續 {obj.fail_streak} 次（{timezone.localtime(obj.fail_since):%m-%d} 起）"
        if not obj.needs_attention:
            return text
        # 顏色用後台自己的錯誤色，深色模式也看得清楚
        # 給最小寬度：列表欄位多，窄螢幕會把這欄擠到一行只剩兩三個字
        return format_html('<div style="min-width: 13em"><strong style="color: var(--error-fg)">{}</strong><br>{}</div>',
                           text, health.plain_reason(obj.last_error))

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="排入完整爬取（背景執行，一分鐘內開始）")
    def queue_full_crawl(self, request, queryset):
        active = CrawlRequest.objects.filter(  # 單一組織的（LK-224）幾分鐘就跑完，排在它後面就好，不擋
            status__in=[CrawlRequest.Status.QUEUED, CrawlRequest.Status.RUNNING], ubn=""
        ).first()
        if active:
            self.message_user(
                request,
                f"已經有一個還沒跑完的完整爬取（#{active.pk}，{active.get_status_display()}），等它跑完再排。",
                messages.WARNING,
            )
            return
        sources = [s for s in queryset if s.enabled]
        skipped = [s.name for s in queryset if not s.enabled]
        if not sources:
            self.message_user(request, "勾選的來源都是停用的，沒有排入。要跑的話先把它改成啟用。", messages.WARNING)
            return
        req = CrawlRequest.objects.create(requested_by=request.user)
        req.sources.set(sources)
        self.message_user(
            request,
            f"已排入完整爬取 #{req.pk}：{'、'.join(s.name for s in sources)}。排程一分鐘內會開始，"
            "跑完會清掉舊資料並重算揭露層級；進度看「完整爬取請求」與「爬蟲執行紀錄」。"
            + (f"略過停用的來源：{'、'.join(skipped)}。" if skipped else ""),
            messages.SUCCESS,
        )

    @admin.action(description=f"立即試跑（每個來源只抓 {TRIAL_LIMIT} 筆）")
    def trial_run(self, request, queryset):
        for source in queryset:
            run = run_source(source, limit=TRIAL_LIMIT, min_interval=settings.CRAWLER_MIN_INTERVAL)
            level = messages.SUCCESS if run.status == CrawlRun.Status.SUCCESS else messages.ERROR
            self.message_user(
                request,
                f"{source.name}：{run.get_status_display()}，抓到 {run.fetched}、新資料 {run.created}、"
                f"上架 {run.applied}、待審核 {run.pending}、失敗 {run.failed}"
                + (f"（{run.error}）" if run.error else ""),
                level,
            )


class ProgressStateFilter(admin.SimpleListFilter):
    title = "進度"
    parameter_name = "state"

    def lookups(self, request, model_admin):
        return [("done", "已抓"), ("pending", "還沒抓"), ("unmatched", "對不到")]

    def queryset(self, request, queryset):
        value = self.value()
        if value == "done":
            return queryset.filter(checked_at__isnull=False, unmatched_reason="")
        if value == "pending":
            return queryset.filter(checked_at__isnull=True)
        if value == "unmatched":
            return queryset.exclude(unmatched_reason="")
        return queryset


@admin.register(ActivityProgress)
class ActivityProgressAdmin(admin.ModelAdmin):
    list_display = ("activity_id", "name", "org_name", "ubn", "roc_year", "listed_raised", "has_donor_list",
                    "unmatched_reason", "checked_at")
    list_filter = (ProgressStateFilter, "roc_year", "has_donor_list")
    search_fields = ("activity_id", "name", "org_name", "ubn")
    readonly_fields = [f.name for f in ActivityProgress._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        extra_context = {**(extra_context or {}), "title": f"勸募活動抓取進度：{progress.summary_text()}"}
        return super().changelist_view(request, extra_context)


@admin.register(CrawlRun)
class CrawlRunAdmin(admin.ModelAdmin):
    list_display = ("source", "started_at", "finished_at", "status", "fetched", "created", "applied", "pending", "failed",
                    "note")
    list_filter = ("source", "status")
    readonly_fields = [f.name for f in CrawlRun._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class ReviewStatusFilter(admin.SimpleListFilter):
    """預設只看待審核；選「全部」才看全部。"""

    title = "狀態"
    parameter_name = "review"

    def lookups(self, request, model_admin):
        return [*CrawlRecord.Status.choices, ("all", "全部")]

    def choices(self, changelist):
        for value, label in self.lookup_choices:
            yield {
                "selected": (self.value() or CrawlRecord.Status.PENDING) == value,
                "query_string": changelist.get_query_string({self.parameter_name: value}),
                "display": label,
            }

    def queryset(self, request, queryset):
        value = self.value() or CrawlRecord.Status.PENDING
        return queryset if value == "all" else queryset.filter(status=value)


DOC_KIND_LABELS = dict(OrgDocument.Kind.choices)
FIELD_LABELS = {f: FinancialYear._meta.get_field(f).verbose_name for f in AMOUNT_FIELDS}


def _ext_link(url, text):
    if not url:
        return "—"
    return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', url, text)


def _financial_table(rec):
    """年度財務：一個欄位一列，金額加千分位，旁邊放原始報告連結，方便對照 PDF 核准。"""
    p = rec.payload
    period = f"{p['period_start']}～{p['period_end']}" if p.get("period_start") and p.get("period_end") else "—"
    rows = [("年度", f"民國 {p.get('year')} 年"), ("報告", p.get("document_title") or "—"),
            # LK-323：先看是不是整個組織、整年的，再看數字
            ("報表抬頭", p.get("entity") or "—"), ("涵蓋範圍", SCOPE_LABELS.get(p.get("scope"), "—")), ("涵蓋期間", period)]
    rows += [(FIELD_LABELS[f], "—（報告沒列）" if p.get(f) is None else f"{p[f]:,} 元") for f in AMOUNT_FIELDS]
    audited = {True: "有", False: "沒有", None: "看不出來"}[p.get("audited")]
    rows += [("經會計師查核", audited), ("AI 備註", p.get("notes") or "—")]
    body = format_html_join("", "<tr><th style='text-align:left;padding-right:1em'>{}</th><td>{}</td></tr>", rows)
    extra = ""
    if rec.status in (CrawlRecord.Status.APPROVED, CrawlRecord.Status.AUTO) and rec.organization_id:
        fy = FinancialYear.objects.filter(organization_id=rec.organization_id, year=p.get("year")).first()
        if fy:
            extra = format_html(
                '<p>已上架。數字有錯：<a href="{}">到這一年的年度財務修改</a>（改過會鎖住，爬蟲不覆蓋）</p>',
                reverse("admin:orgs_financialyear_change", args=[fy.pk]),
            )
    return format_html(
        "<p>{}　請對照原檔確認數字再核准；AI 讀的數字可能讀錯。</p><table>{}</table>{}",
        _ext_link(p.get("document_url"), "打開原始報告"), body, extra,
    )


SUMMARY_METHOD_LABELS = dict(OrgMission.Method.choices)


def _mission_table(rec):
    """官網成立宗旨（LK-54）：原文、一句話介紹、在哪一頁找到；核准後要改字到「組織理念（官網）」改（改過會鎖住）。"""
    p = rec.payload
    rows = [
        ("一句話介紹", p.get("summary") or "—"),
        ("摘要方式", SUMMARY_METHOD_LABELS.get(p.get("summary_method"), p.get("summary_method") or "—")),
        ("宗旨原文", p.get("text") or "—"),
    ]
    body = format_html_join("", "<tr><th style='text-align:left;padding-right:1em;vertical-align:top'>{}</th>"
                                "<td style='white-space:pre-wrap'>{}</td></tr>", rows)
    extra = ""
    if rec.status in (CrawlRecord.Status.APPROVED, CrawlRecord.Status.AUTO) and rec.organization_id:
        m = OrgMission.objects.filter(organization_id=rec.organization_id).first()
        if m:
            extra = format_html(
                '<p>已上架。字要改：<a href="{}">到組織理念修改</a>（改過會鎖住，官網重抓不覆蓋）</p>',
                reverse("admin:orgs_orgmission_change", args=[m.pk]),
            )
    return format_html(
        "<p>{}　請打開原頁確認這段真的是在講組織的宗旨（不是新聞、活動或捐款說明）再核准。</p><table>{}</table>{}",
        _ext_link(p.get("page_url"), "打開原頁"), body, extra,
    )


def _impact_table(rec):
    """官網服務計畫與成果數字（LK-59）：每個數字附原文那一句與原頁，核准前打開原頁確認；
    核准後要改字、隱藏、排序到「服務計畫（官網）」「成果數字（官網）」改（改過會鎖住）。"""
    p = rec.payload
    metric_rows = format_html_join(
        "", "<tr><td>{}</td><td><b>{}</b> {}</td><td>{}</td><td>{}</td><td>{}</td></tr>",
        ((m.get("label"), m.get("value_text"), m.get("unit") or "", m.get("as_of") or "—", m.get("quote") or "",
          _ext_link(m.get("page_url"), "原頁")) for m in p.get("metrics") or []),
    )
    program_rows = format_html_join(
        "", "<tr><td><b>{}</b></td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>",
        ((g.get("name"), g.get("description") or "", g.get("audience") or "—", g.get("region") or "—",
          _ext_link(g.get("page_url"), "原頁")) for g in p.get("programs") or []),
    )
    extra = ""
    if rec.status in (CrawlRecord.Status.APPROVED, CrawlRecord.Status.AUTO) and rec.organization_id:
        extra = format_html(
            '<p>已上架。要改字、隱藏或排序：<a href="{}?organization__id__exact={}">服務計畫</a>、'
            '<a href="{}?organization__id__exact={}">成果數字</a>（改過會鎖住，官網重抓不覆蓋）</p>',
            reverse("admin:orgs_orgprogram_changelist"), rec.organization_id,
            reverse("admin:orgs_orgmetric_changelist"), rec.organization_id,
        )
    return format_html(
        "<p>由 Claude（{}）從官網整理。每個數字的原文都確認過出現在原頁上，但仍請打開原頁看是不是這個組織自己做到的成果"
        "（不是目標、不是別的組織）再核准；只有一兩項不對，可以先核准、再到下方連結把那一項隱藏。</p>"
        "<h3>成果數字</h3><table><tr><th>指標</th><th>數字</th><th>數據時間</th><th>原文</th><th></th></tr>{}</table>"
        "<h3>服務計畫</h3><table><tr><th>名稱</th><th>做什麼</th><th>服務對象</th><th>地區</th><th></th></tr>{}</table>{}",
        p.get("model") or "—", metric_rows or format_html("<tr><td colspan=5>（沒有）</td></tr>"),
        program_rows or format_html("<tr><td colspan=5>（沒有）</td></tr>"), extra,
    )


CY_TYPE_LABELS = dict(ControlYuanCase.CaseType.choices)
CY_CATEGORY_LABELS = dict(ControlYuanCase.EventCategory.choices)


def _cy_case_table(rec):
    """監察院案件（LK-173）：只有結構化欄位（案由、案文原文不存，常有人名）；核准前打開原文確認機構是事件發生地。"""
    p = rec.payload
    location = "案由" if p.get("location") == "summary" else "只在案文（前台會標「調查報告提及」）"
    pages = "、".join(str(n) for n in p.get("pages") or []) or "—"
    rows = [
        ("案號", p.get("case_no") or "—"),
        ("案件類型", CY_TYPE_LABELS.get(p.get("case_type"), p.get("case_type") or "—")),
        ("審議日期", p.get("decided_on") or "—"),
        ("被糾正機關", p.get("respondent") or "—（調查報告、彈劾案沒有這一項）"),
        ("案文裡的機構名稱", p.get("org_name") or "—"),
        ("附設單位", p.get("facility") or "—"),
        ("提及位置", location),
        ("出現在案文第幾頁", pages),
        ("這份案文寫到幾間機構", f"{p.get('facilities_in_case') or 1} 間" + ("（很多間的多半是列表或統計，不是事件發生地）" if (p.get("facilities_in_case") or 1) >= 4 else "")),
        ("事件類別", CY_CATEGORY_LABELS.get(p.get("event_category"), "（還沒挑，核准前在下方挑）")),
    ]
    body = format_html_join("", "<tr><th style='text-align:left;padding-right:1em'>{}</th><td>{}</td></tr>", rows)
    return format_html(
        "<p>{}　{}</p><p>請打開原文確認：這間機構是<b>事件發生地</b>（不是履勘、座談、統計表順帶提到的）。"
        "是的話在下方挑「事件類別」再按「核准並上架」；不是就退回。對到的組織不對（例：該歸母法人），在「對應組織」改。"
        "前台主詞是監察院、對象是被糾正機關，不算裁罰。</p><table>{}</table>",
        _ext_link(p.get("pdf_url"), "打開原文 PDF"), _ext_link(p.get("page_url"), "監察院網頁"), body,
    )


class CrawlRecordForm(forms.ModelForm):
    """審核頁的表單：監察院案件多一個「事件類別」（存進 payload，核准時寫進監察院案件）。"""

    event_category = forms.ChoiceField(
        label="事件類別", required=False, choices=[("", "（請挑）"), *ControlYuanCase.EventCategory.choices],
        help_text="監察院案件才有：管理員看過原文後挑，核准時一定要有。",
    )

    class Meta:
        model = CrawlRecord
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["event_category"].initial = (self.instance.payload or {}).get("event_category", "")


class MatchFilter(admin.SimpleListFilter):
    """名稱對不上組織的（統編空白，LK-29 勞動局處分）：管理員指定組織後核准，或退回略過。
    LK-61 起資料直接上架，待審核只剩自動檢查沒過的與對不上組織的；預設只看對得到組織的（真的要人看的），
    對不上的幾千筆另外點「對不上組織」看。"""

    title = "對組織"
    parameter_name = "match"

    def lookups(self, request, model_admin):
        return [("matched", "有統編（預設）"), ("unmatched", "對不上組織（待指定）"), ("all", "全部")]

    def choices(self, changelist):
        for value, label in self.lookup_choices:
            yield {
                "selected": (self.value() or "matched") == value,
                "query_string": changelist.get_query_string({self.parameter_name: value}),
                "display": label,
            }

    def queryset(self, request, queryset):
        value = self.value() or "matched"
        if value == "unmatched":
            return queryset.filter(ubn="")
        if value == "matched":
            return queryset.exclude(ubn="")
        return queryset


@admin.register(CrawlRecord)
class CrawlRecordAdmin(admin.ModelAdmin):
    list_display = ("kind", "ubn", "summary", "source", "status", "review_note", "created_at")
    list_filter = (ReviewStatusFilter, MatchFilter, "kind", "source")
    search_fields = ("ubn", "external_id", "payload__org_name")
    readonly_fields = (
        "source", "run", "kind", "ubn", "org_name", "external_id", "pretty_payload", "link", "status",
        "organization", "created_at", "reviewed_at", "reviewed_by",
    )
    fields = readonly_fields + ("review_note",)
    autocomplete_fields = ("organization",)
    actions = ["approve", "reject"]
    form = CrawlRecordForm

    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        if obj is not None and obj.kind == CrawlRecord.Kind.CY_CASE and obj.status == CrawlRecord.Status.PENDING:
            return (*[f for f in fields if f != "event_category"], "event_category")
        return [f for f in fields if f != "event_category"]

    def save_model(self, request, obj, form, change):
        if obj.kind == CrawlRecord.Kind.CY_CASE and obj.status == CrawlRecord.Status.PENDING:
            category = form.cleaned_data.get("event_category") or ""
            obj.payload = {**(obj.payload or {}), "event_category": category}
            if obj.organization_id and obj.organization.ubn != obj.ubn:  # 管理員改了對應組織（例：歸母法人）
                obj.ubn = obj.organization.ubn
        super().save_model(request, obj, form, change)

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        # 對不上組織、還沒審的：可以在「對應組織」指定組織，按「核准並上架」就掛到那個組織
        if obj is not None and obj.status == CrawlRecord.Status.PENDING and (not obj.ubn or obj.kind == CrawlRecord.Kind.CY_CASE):
            return tuple(f for f in self.readonly_fields if f != "organization")
        return self.readonly_fields

    @admin.display(description="內容摘要")
    def summary(self, obj):
        p = obj.payload
        if obj.kind == CrawlRecord.Kind.FINANCIAL:
            total = p.get("total_revenue")
            return f"{p.get('year')} 年 總收入 {total:,} 元" if isinstance(total, int) else f"{p.get('year')} 年"
        if obj.kind == CrawlRecord.Kind.DOCUMENT:
            return f"{p.get('year')} 年 {DOC_KIND_LABELS.get(p.get('doc_kind'), '')}：{p.get('title', '')}"[:60]
        if obj.kind == CrawlRecord.Kind.MISSION:
            return (p.get("summary") or "")[:60]
        if obj.kind == CrawlRecord.Kind.CY_CASE:
            return f"{p.get('case_no', '')} {CY_TYPE_LABELS.get(p.get('case_type'), '')}：{p.get('org_name', '')}"[:60]
        if obj.kind == CrawlRecord.Kind.PENALTY and p.get("org_name"):
            return f"{p['org_name']}：{p.get('content', '')}"[:60]
        return str(p.get("name") or p.get("content") or p.get("title") or p.get("year") or "")[:40]

    @admin.display(description="組織")
    def org_name(self, obj):
        if not obj.ubn:
            return f"（對不上組織：來源上的名稱是「{obj.payload.get('org_name', '')}」，請在下方「對應組織」指定，或退回）"
        org = Organization.objects.filter(ubn=obj.ubn).only("name").first()
        return org.name if org else "（還沒有這個統一編號的組織）"

    @admin.display(description="內容")
    def pretty_payload(self, obj):
        p = obj.payload
        if obj.kind == CrawlRecord.Kind.FINANCIAL:
            return _financial_table(obj)
        if obj.kind == CrawlRecord.Kind.MISSION:
            return _mission_table(obj)
        if obj.kind == CrawlRecord.Kind.IMPACT:
            return _impact_table(obj)
        if obj.kind == CrawlRecord.Kind.CY_CASE:
            return _cy_case_table(obj)
        if obj.kind == CrawlRecord.Kind.DOCUMENT:
            return format_html(
                "<table><tr><th>年度</th><td>民國 {} 年</td></tr><tr><th>種類</th><td>{}</td></tr>"
                "<tr><th>標題</th><td>{}</td></tr><tr><th>檔案</th><td>{}</td></tr><tr><th>在哪一頁找到</th><td>{}</td></tr></table>",
                p.get("year"), DOC_KIND_LABELS.get(p.get("doc_kind"), p.get("doc_kind")), p.get("title", ""),
                _ext_link(p.get("url"), "打開原始報告"), _ext_link(p.get("found_on"), p.get("found_on") or "—"),
            )
        return format_html("<pre style='white-space:pre-wrap'>{}</pre>", json.dumps(p, ensure_ascii=False, indent=2))

    @admin.display(description="來源網址")
    def link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', obj.source_url, obj.source_url) if obj.source_url else "—"

    def response_change(self, request, obj):
        """審核頁上的「核准並上架」「退回」按鈕：照列表動作的同一套規則處理這一筆，回到待審核清單。"""
        qs = CrawlRecord.objects.filter(pk=obj.pk)
        if "_approve" in request.POST:
            self.approve(request, qs)
        elif "_reject" in request.POST:
            self.reject(request, qs)
        else:
            return super().response_change(request, obj)
        return HttpResponseRedirect(reverse("admin:crawling_crawlrecord_changelist"))

    @admin.action(description="核准並上架")
    def approve(self, request, queryset):
        records = list(queryset.filter(status=CrawlRecord.Status.PENDING).select_related("source"))
        ok, failed = apply_records(records, CrawlRecord.Status.APPROVED, user=request.user)
        recompute_ubns({r.ubn for r in records})
        self.message_user(request, f"已核准 {ok} 筆" + (f"，{failed} 筆失敗（看審核備註）" if failed else ""),
                          messages.WARNING if failed else messages.SUCCESS)

    @admin.action(description="退回（不上架）")
    def reject(self, request, queryset):
        n = queryset.filter(status=CrawlRecord.Status.PENDING).update(
            status=CrawlRecord.Status.REJECTED, reviewed_at=timezone.now(), reviewed_by=request.user
        )
        self.message_user(request, f"已退回 {n} 筆", messages.SUCCESS)


@admin.register(CrawlRequest)
class CrawlRequestAdmin(admin.ModelAdmin):
    list_display = ("__str__", "status", "source_names", "ubn", "requested_by", "requested_at", "started_at", "finished_at")
    list_filter = ("status",)
    readonly_fields = ("status", "source_names", "ubn", "requested_by", "requested_at", "started_at", "finished_at",
                       "pretty_output")
    fields = readonly_fields
    actions = ["cancel"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="來源")
    def source_names(self, obj):
        return "、".join(obj.sources.values_list("name", flat=True))

    @admin.display(description="執行紀錄")
    def pretty_output(self, obj):
        if not obj.output:
            return "（還沒有，跑完才會寫入；執行中的進度看「爬蟲執行紀錄」）"
        return format_html("<pre style='white-space:pre-wrap'>{}</pre>", obj.output)

    @admin.action(description="取消（只限排隊中）")
    def cancel(self, request, queryset):
        n = queryset.filter(status=CrawlRequest.Status.QUEUED).update(
            status=CrawlRequest.Status.CANCELED, finished_at=timezone.now()
        )
        self.message_user(request, f"已取消 {n} 筆" + ("（執行中的不能取消）" if n < queryset.count() else ""),
                          messages.SUCCESS)


class _WatchStateFilter(admin.SimpleListFilter):
    """預設只看等你決定的。"""

    title = "狀態"
    parameter_name = "state"

    def lookups(self, request, model_admin):
        S = OrgSiteWatch.State
        return [(S.CONFIRMED.value, S.CONFIRMED.label), (S.CLEARED.value, S.CLEARED.label), ("all", "全部")]

    def choices(self, changelist):
        yield {"selected": self.value() is None, "query_string": changelist.get_query_string(remove=[self.parameter_name]),
               "display": OrgSiteWatch.State.OPEN.label}
        for value, label in self.lookup_choices:
            yield {"selected": self.value() == value, "display": label,
                   "query_string": changelist.get_query_string({self.parameter_name: value})}

    def queryset(self, request, queryset):
        if self.value() == "all":
            return queryset
        return queryset.filter(state=self.value() or OrgSiteWatch.State.OPEN)


@admin.register(OrgSiteWatch)
class OrgSiteWatchAdmin(admin.ModelAdmin):
    """官網疑似換人（LK-317）：每週檢查的結果。疑似換人、網域查不到的，在決定之前前台不放官網、爬蟲不讀。

    標題與網址是外部網站來的字，一律跳脫，連結只給 http(s)。"""

    list_display = ("org_link", "kind", "state", "is_stopped", "site_link", "why", "found_at", "checked_at")
    list_filter = (_WatchStateFilter, "kind")
    search_fields = ("organization__name", "organization__ubn", "website")
    list_select_related = ("organization",)
    list_per_page = 50
    actions = ("confirm_changed", "mark_fine", "undo_confirm")
    fields = ("org_link", "kind", "state", "is_stopped", "site_link", "final_link", "title", "reason", "dns_misses",
              "found_at", "checked_at", "leftover_list", "decided_at", "decided_by")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    # 不關掉刪除權限：後台刪組織時會連這筆一起刪，這裡不准就整個刪不掉；只拿掉清單上的整批刪除
    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    def has_decide_permission(self, request):
        return request.user.has_perm("crawling.change_orgsitewatch") and request.user.has_perm("orgs.change_organization")

    def get_queryset(self, request):
        held = OrgSiteWatch.objects.filter(pk=OuterRef("pk"), pk__in=site_watch.held().values("pk"))
        return super().get_queryset(request).annotate(stopped=Exists(held))

    @admin.display(description="組織", ordering="organization__name")
    def org_link(self, obj):
        url = reverse("admin:orgs_organization_change", args=[obj.organization_id])
        return format_html('<a href="{}">{}</a>（{}）', url, obj.organization.name, obj.organization.ubn)

    @admin.display(description="已停止顯示與抓取", boolean=True)
    def is_stopped(self, obj):
        return obj.stopped

    def _link(self, url):
        if not url.lower().startswith(("http://", "https://")):
            return url or "－"
        return format_html('<a href="{}" target="_blank" rel="noopener noreferrer nofollow">{}</a>', url, url[:60])

    @admin.display(description="檢查的官網")
    def site_link(self, obj):
        return self._link(obj.website)

    @admin.display(description="最後停在")
    def final_link(self, obj):
        return self._link(obj.final_url)

    @admin.display(description="頁面標題與判斷原因")
    def why(self, obj):
        return format_html('<div style="min-width:18em">{}<br>{}</div>', obj.title or "（沒有標題）", obj.reason)

    @admin.display(description="確認換人時不會自動移除")
    def leftover_list(self, obj):
        rows = site_watch.leftovers(obj)
        return "、".join(f"{k} {n} 筆" for k, n in rows.items()) + "（多半是換人之前收的，請自己看過）" if rows else "－"

    def _run(self, request, queryset, func, done: str):
        ok = 0
        for row in queryset.select_related("organization"):
            why = func(row, request.user)
            if why:
                self.message_user(request, f"{row.organization.name}沒有處理：{why}", messages.WARNING)
            else:
                self.log_change(request, row, done)
                ok += 1
        if ok:
            self.message_user(request, f"{done} {ok} 個組織。", messages.SUCCESS)

    @admin.action(description="確認換人（清空並鎖定官網，移除從那裡抓來的標誌、文章、社群連結與介紹）", permissions=["decide"])
    def confirm_changed(self, request, queryset):
        self._run(request, queryset, site_watch.confirm, "已確認換人")

    @admin.action(description="沒問題（恢復顯示與抓取）", permissions=["decide"])
    def mark_fine(self, request, queryset):
        self._run(request, queryset, site_watch.clear, "已標成沒問題")

    @admin.action(description="復原「確認換人」（資料放回去，回到等你決定）", permissions=["decide"])
    def undo_confirm(self, request, queryset):
        self._run(request, queryset, site_watch.restore, "已復原")


@admin.register(OrgSiteCheck)
class OrgSiteCheckAdmin(admin.ModelAdmin):
    list_display = ("ubn", "website", "checked_at", "unreadable", "unreadable_at")
    list_filter = ("unreadable",)
    search_fields = ("ubn", "website")
    readonly_fields = ("ubn", "website", "checked_at", "unreadable", "unreadable_at")

    def has_add_permission(self, request):
        return False


@admin.register(ReportReadAttempt)
class ReportReadAttemptAdmin(admin.ModelAdmin):
    """未採用報告（LK-218、LK-323）：刪掉一筆，下次爬取會再讀那份檔。"""

    list_display = ("ubn", "file", "result", "note", "tried_at")
    list_filter = ("result",)
    search_fields = ("ubn", "url")
    readonly_fields = ("ubn", "url", "result", "note", "tried_at")

    def has_add_permission(self, request):
        return False

    @admin.display(description="檔案網址", ordering="url")
    def file(self, obj):
        """中文檔名編碼後的網址常有上百字，照原樣放會把原因擠出畫面：解碼、截短，點了打開原檔。"""
        return format_html('<div style="min-width:16em;overflow-wrap:anywhere">{}</div>',
                           _ext_link(obj.url, Truncator(unquote(obj.url)).chars(80)))


@admin.register(ReportToRead)
class ReportToReadAdmin(admin.ModelAdmin):
    """要人工看的報告（LK-329）：網站規則檔不准程式打開的報告。管理員打開看過，去填那一年的數字，或標成沒有數字；
    處理完就不在清單上（列哪幾筆寫在 orgsite_targets.reports_to_read()）。
    標錯了：到〈未採用報告〉刪掉那一筆，下次爬到會再列。"""

    list_display = ("org_link", "report_year", "report_title", "file_link", "fill_link")
    list_display_links = None
    list_per_page = 50
    actions = ("mark_read",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_decide_permission(self, request):
        return request.user.has_perm("crawling.change_reporttoread")

    def get_queryset(self, request):
        return orgsite_targets.reports_to_read()

    def get_ordering(self, request):  # 欄位是查的時候算的，不能寫在 ordering
        return ("org_name", "-year")

    @admin.display(description="組織", ordering="org_name")
    def org_link(self, obj):
        return format_html("{}（{}）", _ext_link(reverse("admin:orgs_organization_change", args=[obj.org_id]), obj.org_name), obj.ubn)

    @admin.display(description="年度（民國）", ordering="year")
    def report_year(self, obj):
        return obj.year

    @admin.display(description="標題", ordering="title")
    def report_title(self, obj):
        return obj.title

    @admin.display(description="檔案")
    def file_link(self, obj):
        return _ext_link(obj.url, "打開原始報告")

    @admin.display(description="年度財務")
    def fill_link(self, obj):
        if obj.financial_id:  # 那一年已經建了、只是沒有數字：一個組織一年只有一筆，去改那一筆
            return _ext_link(reverse("admin:orgs_financialyear_change", args=[obj.financial_id]), "去填數字")
        filled = urlencode({"organization": obj.org_id, "year": obj.year, "document_url": obj.url, "document_title": obj.title})
        return _ext_link(f"{reverse('admin:orgs_financialyear_add')}?{filled}", "去填數字")

    @admin.action(description="看過，沒有數字", permissions=["decide"])
    def mark_read(self, request, queryset):
        rows = list(queryset)  # 標了就不在清單上，先取出來
        for attempt in ReportReadAttempt.objects.filter(pk__in=[row.pk for row in rows]):
            orgsite_targets.record_read(attempt.ubn, attempt.url, ReportReadAttempt.Result.EMPTY, "人工看過")
            self.log_change(request, attempt, "看過，沒有數字")
        self.message_user(request, f"{len(rows)} 份已標成看過，沒有數字", messages.SUCCESS)
        left = {(row.ubn, row.year) for row in self.get_queryset(request)}
        more = "、".join(f"{row.org_name} {row.year} 年度" for row in rows if (row.ubn, row.year) in left)
        if more:
            self.message_user(request, f"同一年還有另一份，已換上：{more}", messages.INFO)


@admin.register(OrgMissionCheck)
class OrgMissionCheckAdmin(admin.ModelAdmin):
    list_display = ("ubn", "website", "checked_at")
    search_fields = ("ubn", "website")
    readonly_fields = ("ubn", "website", "checked_at")

    def has_add_permission(self, request):
        return False


@admin.register(OrgLogoCheck)
class OrgLogoCheckAdmin(admin.ModelAdmin):
    list_display = ("ubn", "website", "checked_at")
    search_fields = ("ubn", "website")
    readonly_fields = ("ubn", "website", "checked_at")

    def has_add_permission(self, request):
        return False


@admin.register(OrgImpactCheck)
class OrgImpactCheckAdmin(admin.ModelAdmin):
    list_display = ("ubn", "website", "checked_at")
    search_fields = ("ubn", "website")

    def has_add_permission(self, request):
        return False


@admin.register(BankDisclosurePage)
class BankDisclosurePageAdmin(admin.ModelAdmin):
    """銀行捐贈揭露頁清單（LK-112）：只有管理員（後台）看得到。"""

    list_display = ("bank", "status", "enabled", "parser", "file_format", "period", "url", "checked_on")
    list_filter = ("status", "enabled", "parser")
    list_editable = ("enabled",)
    search_fields = ("bank", "url", "note")


@admin.register(OrgPartnerCheck)
class OrgPartnerCheckAdmin(admin.ModelAdmin):
    list_display = ("ubn", "checked_at")
    search_fields = ("ubn",)

    def has_add_permission(self, request):
        return False
