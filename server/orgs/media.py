"""組織自己上傳的標誌與活動照片（LK-70）：檢查、去 EXIF、縮圖、公開欄位。唯一出處。

檢查順序：大小 → 讀得出來 → 格式 → 像素總數。全部過了才依 EXIF 方向轉正、重新編碼成 WebP——
新檔不帶任何 EXIF（GPS 定位、機型、拍攝時間），原檔不存。
"""

from __future__ import annotations

import hashlib
import io

from .models import Organization, OrgMedia

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000
ALLOWED_FORMATS = {"JPEG": "JPG", "PNG": "PNG", "WEBP": "WebP"}
PHOTO_MAX_SIDE = 1600
MAX_PHOTOS = 12


class MediaError(ValueError):
    pass


def process(data: bytes, kind: str) -> tuple[bytes, int, int]:
    """回傳 (WebP 位元組, 寬, 高)。不合格丟 MediaError（訊息直接給使用者看）。"""
    from PIL import Image, ImageOps

    if len(data) > MAX_BYTES:
        raise MediaError("檔案超過 5 MB，請縮小後再上傳")
    try:
        img = Image.open(io.BytesIO(data))
        fmt = img.format
    except Exception:
        raise MediaError("讀不了這個檔案，請用 JPG、PNG 或 WebP 圖片") from None
    if fmt not in ALLOWED_FORMATS:
        raise MediaError("只收 JPG、PNG 或 WebP 圖片")
    if img.width * img.height > MAX_PIXELS:
        raise MediaError("圖片太大（超過 4,000 萬像素），請縮小後再上傳")
    try:
        img.load()
        if getattr(img, "n_frames", 1) > 1:
            img.seek(0)
        img = ImageOps.exif_transpose(img)  # 先照 EXIF 轉正，再整個丟掉
    except Exception:
        raise MediaError("讀不了這個檔案，請用 JPG、PNG 或 WebP 圖片") from None

    if kind == OrgMedia.Kind.LOGO:
        from npofile_crawler import logo as crawler_logo

        return crawler_logo.thumbnail(img)  # 跟官網抓的一樣：最長邊 256px、WebP、保留透明

    img = img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")
    img.thumbnail((PHOTO_MAX_SIDE, PHOTO_MAX_SIDE), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=85, method=6)  # 沒傳 exif=，新檔不帶 EXIF
    return buf.getvalue(), img.width, img.height


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def image_url(org_ubn: str, media: OrgMedia) -> str:
    return f"/api/orgs/{org_ubn}/media/{media.pk}?v={media.sha256[:12]}"


def public_item(org_ubn: str, media: OrgMedia) -> dict:
    """公開欄位：圖、說明、攝影者。誰上傳、聲明紀錄（時間、IP）一律不出現。"""
    return {
        "id": media.pk,
        "kind": media.kind,
        "url": image_url(org_ubn, media),
        "width": media.width,
        "height": media.height,
        "caption": media.caption,
        "photographer": media.photographer,
    }


def photos_for(org: Organization) -> list[dict]:
    qs = org.media.filter(kind=OrgMedia.Kind.PHOTO).defer("image").order_by("-created_at")
    return [public_item(org.ubn, m) for m in qs]


def uploaded_logo(org: Organization) -> OrgMedia | None:
    return org.media.filter(kind=OrgMedia.Kind.LOGO).defer("image").first()
