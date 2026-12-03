"""組織標誌（LK-68）：前台拿到什麼、列表怎麼一次查完、管理員上傳的圖怎麼縮。唯一出處。

Logo 是公開欄位（同官網連結），所有訪客看得到；只有「顯示」而且有圖的才送出。
圖片網址帶縮圖雜湊（?v=），換圖網址就變，瀏覽器可以放心快取一週。"""

from __future__ import annotations

import hashlib
from urllib.parse import urlparse

from django.db.models import OuterRef, QuerySet, Subquery
from django.db.models.functions import Coalesce
from npofile_crawler import logo as crawler_logo

from .models import Organization, OrgLogo, OrgMedia


def url(ubn: str, sha256: str) -> str:
    return f"/api/orgs/{ubn}/logo?v={sha256[:12]}"


def for_org(org: Organization) -> dict | None:
    """組織頁用：{url, width, height, page_url}；沒有、下架、不再抓取都是 None。
    組織自己上傳的（LK-70）優先，官網抓的被下架或不再抓取也照樣顯示上傳的；uploaded=True。"""
    from .media import uploaded_logo

    if (mine := uploaded_logo(org)) is not None:
        return {"url": url(org.ubn, mine.sha256), "width": mine.width, "height": mine.height,
                "page_url": "", "manual": True, "uploaded": True}
    try:
        logo = org.logo
    except OrgLogo.DoesNotExist:
        return None
    if not logo.visible:
        return None
    return {"url": url(org.ubn, logo.sha256), "width": logo.width, "height": logo.height,
            "page_url": logo.page_url, "manual": logo.manual, "uploaded": False}


def with_logo(qs: QuerySet) -> QuerySet:
    """列表用：一次帶出顯示中的縮圖雜湊（logo_sha），不逐筆查。組織上傳的（LK-70）優先。"""
    shown = OrgLogo.objects.filter(organization=OuterRef("pk"), status=OrgLogo.Status.SHOWN).exclude(sha256="")
    mine = OrgMedia.objects.filter(organization=OuterRef("pk"), kind=OrgMedia.Kind.LOGO)
    return qs.annotate(logo_sha=Coalesce(Subquery(mine.values("sha256")[:1]), Subquery(shown.values("sha256")[:1])))


def list_url(org: Organization) -> str | None:
    sha = getattr(org, "logo_sha", None)
    return url(org.ubn, sha) if sha else None


def site_host(page_url: str) -> str:
    """比對「是不是同一個網站」用：主機名稱去掉 www.（同一個官網的兩個組織，例如基金會和附設機構，可以共用標誌）。"""
    host = (urlparse(page_url or "").hostname or "").lower()
    return host.removeprefix("www.")


def same_image_other_sites(sha256: str, org: Organization, page_url: str) -> list[OrgLogo]:
    """別的網站的組織顯示著同一張官網抓的圖（LK-177）：多半是架站／募款平台自己的圖示（oen 應援的閃電、
    Wix、Google 協作平台…），不是哪個組織的標誌。管理員上傳的不算。"""
    host = site_host(page_url)
    others = (OrgLogo.objects.filter(sha256=sha256, manual=False, status=OrgLogo.Status.SHOWN)
              .exclude(organization=org).only("pk", "page_url"))
    return [o for o in others if site_host(o.page_url) != host]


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
