"""組織自己上傳的標誌與活動照片 API（LK-70）。規則見 orgs/media.py；誰能管理只看 community.claims.can_manage。"""

from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, throttle_classes
from rest_framework.exceptions import NotAuthenticated, PermissionDenied, Throttled
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from npofile import ratelimit
from npofile.ratelimit import MediaUploadThrottle, PublicApiThrottle

from . import media
from .models import Organization, OrgMedia

MAX_CAPTION = 100
MAX_PHOTOGRAPHER = 50


def _error(code, message, http_status, fields=None):
    return Response({"error": {"code": code, "message": message, "fields": fields or {}}}, status=http_status)


def _require_manager(request, org):
    from community.claims import can_manage

    if not request.user.is_authenticated:
        raise NotAuthenticated("請先登入")
    if not can_manage(request.user, org):
        raise PermissionDenied("只有這個組織頁的管理者可以上傳或刪除")


def _truthy(value) -> bool:
    return str(value).lower() in ("1", "true", "on", "yes")


def _listing(request, org) -> dict:
    from community.claims import can_manage

    logo = media.uploaded_logo(org)
    return {
        "logo": media.public_item(org.ubn, logo) if logo else None,
        "photos": media.photos_for(org),
        "max_photos": media.MAX_PHOTOS,
        "can_manage": can_manage(request.user, org),
    }


@api_view(["GET", "POST"])
@parser_classes([MultiPartParser])
@throttle_classes([PublicApiThrottle])
def org_media(request, ubn):
    """GET：組織上傳的標誌與照片（公開）。POST：上傳一張（管理者；必勾兩個授權聲明）。"""
    org = get_object_or_404(Organization, ubn=ubn)
    if request.method == "GET":
        return Response(_listing(request, org))

    _require_manager(request, org)
    if (hit := ratelimit.check(MediaUploadThrottle, request)) is not None:
        raise Throttled(wait=hit.wait(), detail="上傳太頻繁了，請稍後再試")

    data = request.data
    kind = data.get("kind")
    if kind not in OrgMedia.Kind.values:
        return _error("bad_kind", "請選擇要上傳標誌還是活動照片", status.HTTP_400_BAD_REQUEST)
    if not (_truthy(data.get("consent_rights")) and _truthy(data.get("consent_people"))):
        return _error("consent_required", "兩個授權聲明都要勾選才能上傳", status.HTTP_400_BAD_REQUEST,
                      {"consent": ["兩個授權聲明都要勾選才能上傳"]})
    caption = (data.get("caption") or "").strip()
    photographer = (data.get("photographer") or "").strip()
    if len(caption) > MAX_CAPTION or len(photographer) > MAX_PHOTOGRAPHER:
        return _error("too_long", f"說明最多 {MAX_CAPTION} 字、攝影者最多 {MAX_PHOTOGRAPHER} 字", status.HTTP_400_BAD_REQUEST)
    upload = request.FILES.get("file")
    if upload is None:
        return _error("no_file", "請選擇圖片", status.HTTP_400_BAD_REQUEST)
    if upload.size > media.MAX_BYTES:
        return _error("too_big", "檔案超過 5 MB，請縮小後再上傳", status.HTTP_400_BAD_REQUEST)
    try:
        image, width, height = media.process(upload.read(), kind)
    except media.MediaError as exc:
        return _error("bad_image", str(exc), status.HTTP_400_BAD_REQUEST, {"file": [str(exc)]})

    item = OrgMedia(
        organization=org, kind=kind, image=image, sha256=media.sha(image), width=width, height=height,
        caption=caption, photographer=photographer, uploaded_by=request.user,
        consent_rights=True, consent_people=True, consent_at=timezone.now(),
        consent_ip=ratelimit.client_ip(request) or None,
    )
    try:
        with transaction.atomic():
            # 鎖住這個組織，兩個分頁同時上傳也不會超過張數、不會有兩張標誌
            Organization.objects.select_for_update().filter(pk=org.pk).first()
            if kind == OrgMedia.Kind.LOGO:
                org.media.filter(kind=OrgMedia.Kind.LOGO).delete()  # 標誌一張，新的換掉舊的
            elif org.media.filter(kind=OrgMedia.Kind.PHOTO).count() >= media.MAX_PHOTOS:
                return _error("too_many", f"最多 {media.MAX_PHOTOS} 張活動照片，請先刪掉一張", status.HTTP_400_BAD_REQUEST)
            item.save()
    except IntegrityError:
        return _error("conflict", "剛好有另一筆上傳，請重新整理後再試", status.HTTP_409_CONFLICT)
    return Response(_listing(request, org), status=status.HTTP_201_CREATED)


@api_view(["GET", "DELETE"])
@throttle_classes([])
def org_media_item(request, ubn, pk):
    """GET：圖本身（公開，網址帶 ?v=雜湊，可快取一週）。DELETE：管理者刪除。"""
    org = get_object_or_404(Organization, ubn=ubn)
    if request.method == "DELETE":
        _require_manager(request, org)
        if (hit := ratelimit.check(PublicApiThrottle, request)) is not None:
            raise Throttled(wait=hit.wait())
        org.media.filter(pk=pk).delete()  # 已經刪過也算成功（雙擊、重送）
        return Response(_listing(request, org))

    item = org.media.filter(pk=pk).only("image", "sha256").first()
    if item is None:
        raise Http404
    etag = f'"{item.sha256[:32]}"'
    resp = HttpResponse(status=304) if request.headers.get("If-None-Match") == etag else HttpResponse(
        bytes(item.image), content_type="image/webp")
    resp["ETag"] = etag
    resp["Cache-Control"] = "public, max-age=604800"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
