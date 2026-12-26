from django.http import Http404, HttpResponse
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import org_cards
from .models import PressImage, PressKit, PressRelease

# 後台「標準簡介」空白時用這段（LK-189）
DEFAULT_ABOUT = (
    "NPOFile（非營利檔案）是整理台灣公益組織公開紀錄的網站：把衛生福利部公益勸募管理系統、財政部非營利事業機關團體資料集、"
    "勞動部與環境部的裁處資料、各部會補（捐）助季報、上市櫃公司與保險業公開的捐贈，以及各組織官網公開的年報與財務報告，"
    "依統一編號整理成每個組織的一份檔案：收到多少捐款、錢花到哪裡、有沒有被裁罰，每個數字都附原始出處。"
    "揭露層級只代表資料公開得多齊全，不評論組織好壞；本站不經手捐款。"
)

LIST_LIMIT = 50


def _kit() -> dict:
    kit = PressKit.load()
    return {"about": kit.about.strip() or DEFAULT_ABOUT, "contact": kit.contact.strip()}


def _row(r: PressRelease) -> dict:
    return {
        "slug": r.slug,
        "title": r.title,
        "summary": r.summary,
        "published_at": r.published_at.isoformat(),
        "updated_at": r.updated_at.isoformat(),
    }


def _image(slug: str, m: PressImage) -> dict:
    return {
        "number": m.number,
        "url": f"/api/press/{slug}/images/{m.number}?v={m.sha256[:12]}",
        "width": m.width,
        "height": m.height,
        "alt": m.alt,
        "caption": m.caption,
    }


@api_view(["GET"])
def press_index(request):
    """新聞室（LK-189）：已發布的新聞稿（新的在上）＋媒體素材文字。草稿不出現。"""
    rows = PressRelease.objects.published().order_by("-published_at", "-id")[:LIST_LIMIT]
    return Response({"releases": [_row(r) for r in rows], "kit": _kit()})


@api_view(["GET"])
def press_detail(request, slug):
    """單篇新聞稿（LK-189）：草稿或不存在一律 404。"""
    r = PressRelease.objects.published().filter(slug=slug).first()
    if r is None:
        raise Http404
    images = [_image(r.slug, m) for m in r.images.defer("image")]
    return Response({**_row(r), "body": r.body, "images": images, "orgs": org_cards.orgs(r.body), "kit": _kit()})


def press_image(request, slug, number):
    """新聞稿內文的圖（LK-314）：新聞稿沒公開就 404。瀏覽器每次都回來問，撤回後才不會繼續顯示存著的圖。"""
    m = PressImage.objects.filter(
        release__in=PressRelease.objects.published().filter(slug=slug), number=number
    ).first()
    if m is None:
        raise Http404
    etag = f'"{m.sha256[:32]}"'
    if request.headers.get("If-None-Match") == etag:
        resp = HttpResponse(status=304)
    else:
        resp = HttpResponse(bytes(m.image), content_type="image/webp")
    resp["ETag"] = etag
    resp["Cache-Control"] = "no-cache"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
