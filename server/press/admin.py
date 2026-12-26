import base64
import re

from django import forms
from django.conf import settings
from django.contrib import admin
from django.utils.html import format_html

from orgs import media
from orgs.models import OrgMedia

from . import org_cards
from .models import PressImage, PressKit, PressRelease

# 跟前台 web/lib/press.ts 的 IMAGE_RE 同一個規則：單獨一行才算
IMAGE_LINE = re.compile(r"^[^\S\r\n]*\[圖([1-9][0-9]?)\][^\S\r\n]*\r?$", re.MULTILINE)


class PressImageForm(forms.ModelForm):
    upload = forms.FileField(
        label="圖檔", required=False, widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        help_text="JPG、PNG 或 WebP，5 MB 以內；要換圖就再選一張",
    )

    class Meta:
        model = PressImage
        fields = ("number", "alt", "caption")

    def _get_validation_exclusions(self):
        # 編號重複由 PressImageFormSet 整組一起看；逐張查資料庫會把「兩張圖對調編號」誤當成重複
        return super()._get_validation_exclusions() | {"release"}

    def clean_upload(self):
        f = self.cleaned_data.get("upload")
        if not f:
            if not self.instance.sha256:
                raise forms.ValidationError("請選擇圖片")
            return None
        if f.size > media.MAX_BYTES:
            raise forms.ValidationError("檔案超過 5 MB，請縮小後再上傳")
        try:
            return media.process(f.read(), OrgMedia.Kind.PHOTO)
        except media.MediaError as exc:
            raise forms.ValidationError(str(exc)) from exc

    def save(self, commit=True):
        if done := self.cleaned_data.get("upload"):
            self.instance.image, self.instance.width, self.instance.height = done
            self.instance.sha256 = media.sha(done[0])
        return super().save(commit)


class PressImageFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        numbers = [
            f.cleaned_data["number"] for f in self.forms
            if f.cleaned_data.get("number") and not f.cleaned_data.get("DELETE")
        ]
        if twice := sorted({n for n in numbers if numbers.count(n) > 1}):
            raise forms.ValidationError(f"編號重複：{'、'.join(map(str, twice))}。每張圖要用不同的編號")
        used = {int(n) for n in IMAGE_LINE.findall(self.instance.body or "")}
        if missing := sorted(used - set(numbers)):
            marks = "、".join(f"[圖{n}]" for n in missing)
            raise forms.ValidationError(f"內文寫了 {marks}，但下面沒有這個編號的圖。請上傳，或把內文那一行刪掉")


class PressImageInline(admin.StackedInline):
    model = PressImage
    form = PressImageForm
    formset = PressImageFormSet
    extra = 0
    fields = ("number", "upload", "preview", "alt", "caption")
    readonly_fields = ("preview",)

    @admin.display(description="目前的圖")
    def preview(self, obj):
        if not obj or not obj.sha256:
            return "（還沒有圖）"
        # 草稿的圖前台網址是 404，後台直接把圖嵌進來
        return format_html(
            '<img src="data:image/webp;base64,{}" alt="" style="max-height:240px;max-width:100%">',
            base64.b64encode(bytes(obj.image)).decode("ascii"),
        )


class PressReleaseForm(forms.ModelForm):
    class Meta:
        model = PressRelease
        fields = "__all__"

    def clean_body(self):
        """組織卡片（LK-315）寫錯就不能存：前台會少一塊，發布後才發現就太晚了。"""
        body = self.cleaned_data["body"]
        ubns, errors = org_cards.check(body)
        errors += [f"統編 {u} 在網站上查不到組織" for u in org_cards.missing(ubns)]
        if errors:
            raise forms.ValidationError([f"組織卡片：{e}" for e in errors])
        return body


@admin.register(PressRelease)
class PressReleaseAdmin(admin.ModelAdmin):
    """新聞稿（LK-189）：先存草稿，看過再把狀態改成「已發布」；改回草稿前台就看不到。"""

    form = PressReleaseForm
    list_display = ("title", "status", "published_at", "updated_at", "public_link")
    list_filter = ("status",)
    search_fields = ("title", "summary", "body")
    date_hierarchy = "published_at"
    fields = ("title", "summary", "body", "status", "published_at", "slug", "public_link", "updated_at")
    readonly_fields = ("public_link", "updated_at")
    actions = ["publish", "unpublish"]
    inlines = [PressImageInline]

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
