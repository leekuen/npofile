"""組織提供的報告網址（LK-106）：組織在工具包貼網址，這裡讀一遍、把讀到的報告放進審核佇列（來源「組織提供」）。

- 網址是 PDF／Google 雲端檔：就是那份報告（年度、種類照組織填的）。
- 網址是網頁：從那頁出發照官網爬蟲（orgsite）的規則找報告（同站、最多 MAX_PAGES 頁）；
  沒找到組織說的那一份（同年度同種類），而且網頁標題或網址看得出是報告，就把網頁本身當成網頁形式的報告。
- 組織說的那一年找得到財報／年報檔、主機設了讀報告的金鑰：順便讀出財務數字，一樣待審核（LK-214 起不限組織選的種類）。
- 網站規則檔（LK-329）：貼上的那一個網址照開；從那頁再找到的檔不准程式打開的，只列標題和連結、不讀數字。
- 只讀公開網路：網址（含轉址後）的主機解析到 localhost、私有網段等內部位址就不讀，免得被拿來探內網。

來源「組織提供」不自動上架、也不進每晚的 crawl all；管理員在審核佇列核准才寫進組織資料。
"""

from __future__ import annotations

import ipaddress
import logging
import socket
from urllib.parse import unquote, urlparse

from bs4 import BeautifulSoup
from django.conf import settings
from django.utils import timezone
from npofile_crawler import drive, financials, orgsite
from npofile_crawler.http import PoliteClient
from npofile_crawler.items import Item

from community.models import OrgSubmission
from orgs import period
from orgs.models import OrgDocument

from . import orgsite_targets
from .ingest import run_source
from .models import CrawlerSource, CrawlRecord

log = logging.getLogger(__name__)

SOURCE_KEY = "org_submit"
SOURCE_NAME = "組織提供"
MAX_PAGES = 5
BATCH = 5  # 每分鐘最多讀幾筆


class UnsafeURL(Exception):
    """網址不是公開網路上的網站。"""


def source() -> CrawlerSource:
    src, _ = CrawlerSource.objects.get_or_create(
        key=SOURCE_KEY,
        defaults={
            "name": SOURCE_NAME, "auto_approve": False, "enabled": False,
            "description": "組織在工具包貼的報告網址（LK-106），排程每分鐘讀一次；不自動上架、不進每晚的 crawl all。",
        },
    )
    return src


def review_path(ubn: str) -> str:
    """後台審核佇列：只看這個組織、來源「組織提供」的待審核資料。"""
    return f"/admin/crawling/crawlrecord/?source__id__exact={source().pk}&ubn={ubn}"


def check_public(url: str) -> None:
    """只准 http/https、而且主機的每個位址都是公開網路位址。"""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UnsafeURL("只收 http／https 網址")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise UnsafeURL(f"找不到這個網站（{parts.hostname}）") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        if not ip.is_global:
            raise UnsafeURL("網址指向內部網路，不讀")


def safe_client() -> PoliteClient:
    """每個請求（含轉址）發出前都檢查主機。"""
    client = PoliteClient(min_interval=settings.CRAWLER_MIN_INTERVAL, retries=1)
    client._client.event_hooks["request"].append(lambda request: check_public(str(request.url)))
    return client


def _page_title(client: PoliteClient, url: str) -> tuple[str, str]:
    resp = client.get(url)
    title = ""
    if "html" in resp.headers.get("content-type", "html"):
        tag = BeautifulSoup(resp.text, "html.parser").title
        title = " ".join((tag.get_text(" ") if tag else "").split())
    return str(resp.url), title


def read(sub: OrgSubmission, client: PoliteClient, extractor=None, notes: list[str] | None = None) -> list[Item]:
    """讀組織送來的網址，回傳要進審核佇列的資料。網址本身讀不到會丟例外。
    notes：要讓管理員知道的事寫進這裡（例：財報是附設機構的，數字沒採用），由 process 接在讀取結果後面。"""
    check_public(sub.url)
    ubn = sub.organization.ubn
    label = orgsite.KIND_LABELS[sub.kind]
    # 補充說明不當標題（LK-273：曾出現「管理員代送：#13、#14 貼的頁面…」）；說明照樣寫進審核備註（_review_note）
    default_title = f"{sub.year}年度{label}"
    docs: list[orgsite.DocLink] = []
    if orgsite.is_document_url(sub.url):
        # 有雲端硬碟金鑰時從分享頁確認打不打得開：貼 /uc 下載網址的會轉到規則檔不准的下載主機（LK-337）
        final = orgsite._final_url(client, orgsite.canonical_url(sub.url) if drive.api_key() else sub.url)
        if final is None:
            raise ValueError("檔案打不開")
        docs.append(orgsite.DocLink(sub.year, sub.kind, default_title, final, sub.url))
    else:
        page_url, title = _page_title(client, sub.url)  # 先確定這頁打得開
        robots = orgsite._RobotsByHost(client, pasted={sub.url})
        found = [d for d in orgsite.discover(client, sub.url, period.since_roc_year(), max_pages=MAX_PAGES, robots=robots)
                 if not d.is_donor_list]
        # 沒找到組織說的那一份，而且網頁標題或網址看得出是報告（年報做成網頁）：收網頁本身；首頁、列表頁不收
        looks_like_report = bool(orgsite.WEB_REPORT_RE.search(f"{title} {unquote(urlparse(page_url).path)}"))
        if looks_like_report and not any(d.year == sub.year and d.doc_kind == sub.kind for d in found):
            docs.append(orgsite.DocLink(sub.year, sub.kind, (title or default_title)[:200], page_url, sub.url))
        docs.extend(d for d in found if d.url != page_url)
    items = [d.item(ubn) for d in docs]

    # 讀財務數字（LK-214）：不論組織選的是哪一種，組織說的那一年找得到財報／年報檔就讀；
    # 一年拆成好幾個檔時照官網爬蟲的挑法（收支表優先）；這份檔已經讀過數字（任何來源）就不再讀
    if extractor is not None:
        target = next(iter(orgsite.pick_for_extraction(d for d in docs if d.year == sub.year)), None)
        if target and CrawlRecord.objects.filter(kind=CrawlRecord.Kind.FINANCIAL, ubn=ubn,
                                                 payload__document_url=target.url).exists():
            target = None
        if target and target.later:  # 報告照收，數字等上架後由每晚的爬蟲讀（LK-338）
            if notes is not None:
                notes.append(f"「{target.title}」的數字還沒讀（{orgsite.ROBOTS_UNREAD}）")
            target = None
        pdf = orgsite.download_pdf(client, target.url) if target else None
        if pdf is None and target and notes is not None and drive.is_later(client, orgsite.drive_id(target.url)):
            notes.append(f"「{target.title}」在雲端硬碟，暫時下載不到，還沒讀數字")
        data = extractor(pdf, target.year, target.title, orgsite_targets.org_name(ubn)) if pdf else None
        if pdf and financials.outcome(extractor, data) == financials.PARTIAL:  # 不是整個組織整年的（LK-323）：報告照收，數字不帶
            why = financials.reason(extractor)
            orgsite_targets.record_read(ubn, orgsite.canonical_url(target.read_url), financials.PARTIAL, why)
            if notes is not None:
                notes.append(f"「{target.title}」的數字沒採用（{why}）")
        if data:
            year = data.pop("year", None) or target.year
            items.append(Item("financial", ubn, {"year": year, **data, "document_url": target.url,
                                                  "document_title": target.title},
                              source_url=target.url, external_id=str(year)))
    return items


def _review_note(sub: OrgSubmission) -> str:
    parts = [f"組織提供 #{sub.pk}（{sub.get_kind_display()} {sub.year} 年度）"]
    website = sub.organization.website
    if website and not orgsite._same_org_site(sub.url, website):
        parts.append(f"網域跟登記官網（{website}）不同，請確認是這個組織的")
    if sub.note:
        parts.append(f"說明：{sub.note}")
    return "；".join(parts)[:300]


def process(sub: OrgSubmission, client: PoliteClient, extractor=None) -> OrgSubmission:
    notes: list[str] = []
    try:
        items = read(sub, client, extractor, notes)
    except UnsafeURL as exc:
        sub.status, sub.result = OrgSubmission.Status.FAILED, str(exc)
    except Exception as exc:  # 網站掛了、404、逾時：記下來給管理員看
        log.info("org_submit #%s %s failed: %s", sub.pk, sub.url, exc)
        sub.status, sub.result = OrgSubmission.Status.FAILED, f"讀不到：{type(exc).__name__} {exc}"[:500]
    else:
        # 本站已經有、種類也一樣的報告不再送審（核准也只是把來源改寫成「組織提供」）；
        # 種類不同的照送，讓管理員決定（例：合訂的「工作報告及財務報告」本站歸成財務報告，組織說也是工作報告）
        rows = OrgDocument.objects.filter(organization=sub.organization).values_list("url", "kind", "also_report")
        existing = {url: kind for url, kind, _ in rows}
        both = {url for url, _, also in rows if also}  # 合訂本（LK-122）：財報、年報／工作報告都算了

        def already(i):
            p = i.payload()
            return existing.get(p["url"]) == p["doc_kind"] or (p["url"] in both and p["doc_kind"] in ("annual", "work"))

        docs = [i for i in items if i.kind == "document"]
        have = [i for i in docs if already(i)]
        new_items = [i for i in items if i not in have]
        run = run_source(source(), items=new_items)
        records = list(CrawlRecord.objects.filter(run=run))
        note = _review_note(sub)
        for r in records:
            other = existing.get(r.payload.get("url")) if r.kind == "document" else None
            r.review_note = (note + (f"；本站目前把這份歸成「{dict(OrgDocument.Kind.choices)[other]}」，"
                                     + ("核准後財報與工作報告兩種都算（合訂本）"
                                        if "financial" in (other, r.payload.get("doc_kind")) else "核准會改成這裡的種類") if other else ""))[:300]
        CrawlRecord.objects.bulk_update(records, ["review_note"])
        sub.found = len(records)
        have_text = f"，{len(have)} 份本站已經有" if have else ""
        if records:
            sub.status = OrgSubmission.Status.READ
            sub.result = f"讀到 {len(items)} 筆{have_text}，{len(records)} 筆進待審核"
        elif items:
            sub.status = OrgSubmission.Status.READ
            sub.result = f"讀到 {len(items)} 筆{have_text}，沒有新的要審"
        else:
            sub.status, sub.result = OrgSubmission.Status.NOTHING, "沒找到報告"
        sub.result = "；".join([sub.result, *notes])[:500]
    sub.read_at = timezone.now()
    sub.save(update_fields=["status", "result", "found", "read_at"])
    return sub


def process_queued(limit: int = BATCH) -> list[OrgSubmission]:
    subs = list(OrgSubmission.objects.filter(status=OrgSubmission.Status.QUEUED)
                .select_related("organization").order_by("created_at")[:limit])
    if not subs:
        return []
    # 先標「讀取中」：讀財報數字可能超過一分鐘，下一輪排程不會再拿到同一筆
    OrgSubmission.objects.filter(pk__in=[s.pk for s in subs]).update(status=OrgSubmission.Status.READING)
    extractor = orgsite_targets.extractor()  # 不論組織選哪一種都可能找到財報（LK-214）；沒設金鑰是 None
    with safe_client() as client:
        return [process(s, client, extractor) for s in subs]
