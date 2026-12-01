"""組織官網來源（orgsite）的參數：要爬哪些組織、用什麼讀報告數字、哪些檔案已經讀過（LK-17）。"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Iterator

from django.conf import settings
from django.db.models import F, OuterRef, Subquery
from django.utils import timezone
from npofile_crawler import orgsite

from orgs.models import Organization

from .models import CrawlerSource, CrawlRecord, OrgSiteCheck

log = logging.getLogger(__name__)


def targets(only: list[str] | None = None) -> Iterator[tuple[str, str]]:
    """有官網的組織，從沒爬過的先、再來是最久沒爬的。爬蟲拿走一個就記一次時間（拿走才記，沒跑到的下次優先）。
    only：只看這幾個統編（crawl --ubn，LK-83），排序照舊。"""
    last = OrgSiteCheck.objects.filter(ubn=OuterRef("ubn")).values("checked_at")[:1]
    qs = (
        Organization.objects.exclude(website="")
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
    1. 有 ANTHROPIC_API_KEY → 走 API（按用量付費）。
    2. 有 CLAUDE_CODE_OAUTH_TOKEN 而且裝了 Claude Code → 走訂閱帳號（`claude -p`，不另外付費，每次最多讀
       FINANCIAL_EXTRACT_MAX_PER_RUN 份）。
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
    return ClaudeExtractor(anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY), model=settings.FINANCIAL_EXTRACT_MODEL)


def claude_code_extractor():
    if not settings.CLAUDE_CODE_OAUTH_TOKEN:
        return None
    command = shutil.which(settings.FINANCIAL_EXTRACT_CLI)
    if command is None:
        log.warning("orgsite: 設了 CLAUDE_CODE_OAUTH_TOKEN 但找不到 %s 指令，這次只收報告清單", settings.FINANCIAL_EXTRACT_CLI)
        return None
    from npofile_crawler.financials import ClaudeCodeExtractor

    return ClaudeCodeExtractor(command, model=settings.FINANCIAL_EXTRACT_MODEL,
                               max_calls=settings.FINANCIAL_EXTRACT_MAX_PER_RUN)


def seen_docs(source: CrawlerSource) -> set[str]:
    """已經讀過數字的檔案網址（不論核准或退回），不再花錢重讀。"""
    payloads = CrawlRecord.objects.filter(source=source, kind=CrawlRecord.Kind.FINANCIAL).values_list("payload", flat=True)
    return {p.get("document_url") for p in payloads if p.get("document_url")}


def record_site_status(ubn: str, unreadable: str) -> None:
    """記下官網讀不讀得到（LK-146）：讀不到記原因與日期，讀得到就清掉。"""
    OrgSiteCheck.objects.filter(ubn=ubn).update(
        unreadable=unreadable, unreadable_at=timezone.now() if unreadable else None)


def options(source: CrawlerSource, only: list[str] | None = None) -> dict:
    return {"targets": targets(only), "extractor": extractor(), "seen_docs": seen_docs(source), "skipped_docs": [0],
            "site_status": record_site_status}


def skipped_note(values: dict) -> str:
    """沒設讀取報告的金鑰時，執行紀錄寫跳過幾份（LK-53）；有讀或沒跳過就是空字串。"""
    n = (values.get("skipped_docs") or [0])[0]
    return f"沒設定 ANTHROPIC_API_KEY／CLAUDE_CODE_OAUTH_TOKEN，跳過 {n} 份財報未讀數字" if n else ""
