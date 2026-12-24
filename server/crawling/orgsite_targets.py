"""組織官網來源（orgsite）的參數：要爬哪些組織、用什麼讀報告數字、哪些檔案已經讀過（LK-17）。"""

from __future__ import annotations

import logging
from collections.abc import Iterator

from django.conf import settings
from django.db.models import F, OuterRef, Subquery
from django.utils import timezone
from npofile_crawler import orgsite

from npofile import ai

from orgs import period
from orgs.models import FinancialYear, Organization, OrgDocument

from . import site_watch
from .models import CrawlerSource, CrawlRecord, OrgSiteCheck, ReportReadAttempt
from .shared_sites import OWN, SharedSites, make_judge

log = logging.getLogger(__name__)


def targets(only: list[str] | None = None) -> Iterator[tuple[str, str]]:
    """有官網的組織，從沒爬過的先、再來是最久沒爬的。爬蟲拿走一個就記一次時間（拿走才記，沒跑到的下次優先）。
    only：只看這幾個統編（crawl --ubn，LK-83），排序照舊。"""
    last = OrgSiteCheck.objects.filter(ubn=OuterRef("ubn")).values("checked_at")[:1]
    qs = (
        Organization.objects.exclude(website="")
        .exclude(id__in=site_watch.held_ids())  # 官網疑似換人的先不讀（LK-317）
        .annotate(last_checked=Subquery(last))
        # 沒爬過的（NULL）排最前面：PostgreSQL 預設把 NULL 排最後、SQLite 排最前，要明講
        .order_by(F("last_checked").asc(nulls_first=True), "-disclosure_level", "ubn")
        .values_list("ubn", "website")
    )
    if only:
        qs = qs.filter(ubn__in=only)
    for ubn, website in qs.iterator():
        if not orgsite.is_crawlable_site(website):
            continue
        OrgSiteCheck.objects.update_or_create(ubn=ubn, defaults={"website": website[:500], "checked_at": timezone.now()})
        yield ubn, website


def extractor():
    """用什麼讀報告數字：
    1. 有 ANTHROPIC_API_KEY → 走 API（按用量付費；正式站用這個，LK-160）。
    2. 有 CLAUDE_CODE_OAUTH_TOKEN 而且裝了 Claude Code → 走訂閱帳號（`claude -p`，只給本機開發用）。
    兩種每次都最多讀 FINANCIAL_EXTRACT_MAX_PER_RUN 份（0＝不限），沒讀的下次再讀。
    3. 都沒有 → 只收報告清單，數字由管理員在後台補。
    """
    if not settings.ANTHROPIC_API_KEY:
        return claude_code_extractor()
    try:
        from npofile_crawler.financials import ClaudeExtractor

        import anthropic
    except ImportError:
        log.warning("orgsite: 設了 ANTHROPIC_API_KEY 但沒裝 anthropic 套件，這次只收報告清單")
        return None
    return ClaudeExtractor(anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY), model=settings.FINANCIAL_EXTRACT_MODEL,
                           max_calls=settings.FINANCIAL_EXTRACT_MAX_PER_RUN or None)


def claude_code_extractor():
    command = ai.claude_cli("orgsite")
    if command is None:
        return None
    from npofile_crawler.financials import ClaudeCodeExtractor

    return ClaudeCodeExtractor(command, model=settings.FINANCIAL_EXTRACT_MODEL,
                               max_calls=settings.FINANCIAL_EXTRACT_MAX_PER_RUN or None)


def seen_docs(source: CrawlerSource) -> set[str]:
    """已經讀過的檔案網址，不再花錢重讀：讀出數字的（不論核准或退回），加上讀過沒讀出數字的（LK-218）。"""
    payloads = CrawlRecord.objects.filter(source=source, kind=CrawlRecord.Kind.FINANCIAL).values_list("payload", flat=True)
    return {p.get("document_url") for p in payloads if p.get("document_url")} | empty_docs()


def empty_docs() -> set[str]:
    """讀過、沒讀出數字的檔案網址（LK-218）。"""
    return set(ReportReadAttempt.objects.values_list("url", flat=True))


def record_read(ubn: str, url: str, result: str) -> None:
    """讀過沒讀出數字的報告記下來（LK-218），之後不再讀。"""
    ReportReadAttempt.objects.update_or_create(url=url[:1000], defaults={"ubn": ubn, "result": result})


def _doc_link(doc: OrgDocument) -> orgsite.DocLink:
    return orgsite.DocLink(doc.year, doc.kind, doc.title, doc.url, doc.found_on, file_url=doc.file_url)


def backlog(seen: set[str], empty: set[str], only: list[str] | None = None,
            shared: SharedSites | None = None) -> list[tuple[str, orgsite.DocLink]]:
    """之前爬到、還沒讀過數字的報告（LK-218），一個組織一年挑一份（挑法同 orgsite.pick_for_extraction），排好先後：
    還沒有任何財務數字的組織先，同一家新年度先。讀過沒讀出數字的檔先拿掉再挑（同一年有別份就讀別份）；
    挑到已經讀出數字的那一年就跳過。只看近 5 年、組織官網與組織提供的報告。
    shared：共用官網的對照（LK-283），只讀看得出是這家自己的報告（兄弟組織的、看不出是誰的都不讀）。"""
    docs = (OrgDocument.objects.filter(year__gte=period.since_roc_year(),
                                       kind__in=[OrgDocument.Kind.FINANCIAL, OrgDocument.Kind.ANNUAL])
            .select_related("organization").order_by("organization_id", "-year", "id"))
    if only:
        docs = docs.filter(organization__ubn__in=only)
    by_org: dict[int, list[orgsite.DocLink]] = {}
    ubn_of: dict[int, str] = {}
    for doc in docs:
        link = _doc_link(doc)
        if not link.is_file or orgsite.canonical_url(link.read_url) in empty:
            continue
        if shared is not None and shared.judge_doc(doc.organization.ubn, link) != OWN:
            continue
        by_org.setdefault(doc.organization_id, []).append(link)
        ubn_of[doc.organization_id] = doc.organization.ubn
    has_numbers = set(FinancialYear.objects.filter(organization_id__in=by_org).values_list("organization_id", flat=True))
    picked = []
    for org_id, links in by_org.items():
        for link in orgsite.pick_for_extraction(links):
            if orgsite.canonical_url(link.read_url) not in seen:
                picked.append((org_id in has_numbers, -link.year, ubn_of[org_id], link))
    picked.sort(key=lambda row: row[:3])
    return [(ubn, link) for _, _, ubn, link in picked]


def record_site_status(ubn: str, unreadable: str) -> None:
    """記下官網讀不讀得到（LK-146）：讀不到記原因與日期，讀得到就清掉。"""
    OrgSiteCheck.objects.filter(ubn=ubn).update(
        unreadable=unreadable, unreadable_at=timezone.now() if unreadable else None)


def read_options() -> dict:
    """別的來源要讀財報數字時（LK-236 社會局平台）：同一套 extractor 與每次上限、讀過沒讀出數字的不再讀。"""
    return {"extractor": extractor(), "on_read": record_read, "read_stats": orgsite.new_read_stats(),
            "empty_docs": empty_docs(), "skipped_docs": [0]}


def options(source: CrawlerSource, only: list[str] | None = None) -> dict:
    ex = extractor()
    seen, empty = seen_docs(source), empty_docs()
    shared = SharedSites.from_db()  # 兩家以上登記同一個官網（LK-283）
    return {"targets": targets(only), "extractor": ex, "seen_docs": seen, "skipped_docs": [0],
            "site_status": record_site_status, "judge": make_judge(shared),
            # 積壓的報告只在讀得了數字時才排（排序要查整張報告表）
            "backlog": backlog(seen, empty, only, shared) if ex is not None else [],
            "on_read": record_read, "read_stats": orgsite.new_read_stats(), "empty_docs": empty}


def skipped_note(values: dict) -> str:
    """執行紀錄的讀報告備註：沒設讀取報告的金鑰時寫跳過幾份（LK-53）；有讀就寫讀了幾份、讀出幾份、沒讀出幾份（LK-218）。"""
    n = (values.get("skipped_docs") or [0])[0]
    if n:
        return f"沒設定 ANTHROPIC_API_KEY／CLAUDE_CODE_OAUTH_TOKEN，跳過 {n} 份財報未讀數字"
    stats = values.get("read_stats") or {}
    if not stats.get("read") and not stats.get("download_failed"):
        return ""
    parts = [f"讀報告數字 {stats.get('read', 0)} 份：讀出 {stats.get('found', 0)}、沒讀出數字 {stats.get('empty', 0)}"]
    if stats.get("error"):
        parts.append(f"讀取失敗 {stats['error']}")
    if stats.get("download_failed"):
        parts.append(f"下載失敗 {stats['download_failed']}")
    return "、".join(parts)
