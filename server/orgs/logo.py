"""組織標誌（LK-68）：前台拿到什麼、列表怎麼一次查完、管理員上傳的圖怎麼縮。唯一出處。

Logo 是公開欄位（同官網連結），所有訪客看得到；只有「顯示」而且有圖的才送出。
圖片網址帶縮圖雜湊（?v=），換圖網址就變，瀏覽器可以放心快取一週。"""

from __future__ import annotations

import hashlib

from django.db.models import OuterRef, QuerySet, Subquery
from npofile_crawler import logo as crawler_logo

from .models import Organization, OrgLogo


def url(ubn: str, sha256: str) -> str:
    return f"/api/orgs/{ubn}/logo?v={sha256[:12]}"


def for_org(org: Organization) -> dict | None:
    """組織頁用：{url, width, height, page_url}；沒有、下架、不再抓取都是 None。"""
    try:
        logo = org.logo
    except OrgLogo.DoesNotExist:
        return None
    if not logo.visible:
        return None
    return {"url": url(org.ubn, logo.sha256), "width": logo.width, "height": logo.height,
            "page_url": logo.page_url, "manual": logo.manual}


def with_logo(qs: QuerySet) -> QuerySet:
    """列表用：一次帶出顯示中的縮圖雜湊（logo_sha），不逐筆查。"""
    shown = OrgLogo.objects.filter(organization=OuterRef("pk"), status=OrgLogo.Status.SHOWN).exclude(sha256="")
    return qs.annotate(logo_sha=Subquery(shown.values("sha256")[:1]))


def list_url(org: Organization) -> str | None:
    sha = getattr(org, "logo_sha", None)
    return url(org.ubn, sha) if sha else None


def make_thumbnail(data: bytes) -> tuple[bytes, int, int]:
    """管理員上傳的圖：跟官網抓的一樣縮成最長邊 256px 的 WebP。讀不了丟 ValueError。"""
    image = crawler_logo.open_image(data)
    if image is None:
        raise ValueError("讀不了這張圖（請用 PNG、JPG、WebP 或 GIF）")
    return crawler_logo.thumbnail(image)


def save_thumbnail(logo: OrgLogo, data: bytes, width: int, height: int) -> None:
    logo.image = data
    logo.sha256 = hashlib.sha256(data).hexdigest()
    logo.width, logo.height = width, height
    logo.content_type = "image/webp"
