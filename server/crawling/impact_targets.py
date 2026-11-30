"""官網服務與成果來源（orgsite_impact，LK-59）的參數：要找哪些組織、用什麼整理、哪些網頁文字已經送審過。"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Iterator

from django.conf import settings
from django.db.models import F, OuterRef, Subquery
from django.utils import timezone
from npofile_crawler import impact, orgsite

from orgs.models import Organization, Project

from .models import CrawlerSource, CrawlRecord, OrgImpactCheck

log = logging.getLogger(__name__)

MOHW_REPORT_URL = "https://sasw.mohw.gov.tw/app39/fundactivity/exportResultReport?P_ID={}"


def targets(only: list[str] | None = None) -> Iterator[tuple[str, str, str]]:
    """有資料（has_data）、有官網的組織；從沒找過的先、再來是最久沒找的，同樣久的揭露層級高的先。
    爬蟲拿走一個就記一次時間。
    only：只看這幾個統編（crawl --ubn，LK-83），排序照舊。"""
    last = OrgImpactCheck.objects.filter(ubn=OuterRef("ubn")).values("checked_at")[:1]
    qs = (
        Organization.objects.filter(has_data=True).exclude(website="")
        .annotate(last_checked=Subquery(last))
        .order_by(F("last_checked").asc(nulls_first=True), "-disclosure_level", "ubn")
        .values_list("ubn", "name", "website")
    )
    if only:
        qs = qs.filter(ubn__in=only)
    for ubn, name, website in qs.iterator():
        if not orgsite.is_crawlable_site(website):
            continue
        OrgImpactCheck.objects.update_or_create(ubn=ubn, defaults={"website": website[:500], "checked_at": timezone.now()})
        yield ubn, name, website


def extractor():
    """跟官網財報同一套（orgsite_targets.extractor）：有 ANTHROPIC_API_KEY 走 API；否則有 CLAUDE_CODE_OAUTH_TOKEN
    而且裝了 Claude Code 走訂閱帳號；都沒有回 None（只數有幾家跳過）。每次最多整理 IMPACT_EXTRACT_MAX_PER_RUN 家。"""
    max_calls = settings.IMPACT_EXTRACT_MAX_PER_RUN or None
    if settings.ANTHROPIC_API_KEY:
        try:
            import anthropic
        except ImportError:
            log.warning("orgsite_impact: 設了 ANTHROPIC_API_KEY 但沒裝 anthropic 套件，這次不整理")
            return None
        return impact.ClaudeImpactExtractor(anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY),
                                            model=settings.IMPACT_EXTRACT_MODEL, max_calls=max_calls)
    if not settings.CLAUDE_CODE_OAUTH_TOKEN:
        return None
    command = shutil.which(settings.FINANCIAL_EXTRACT_CLI)
    if command is None:
        log.warning("orgsite_impact: 設了 CLAUDE_CODE_OAUTH_TOKEN 但找不到 %s 指令，這次不整理", settings.FINANCIAL_EXTRACT_CLI)
        return None
    return impact.ClaudeCodeImpactExtractor(command, model=settings.IMPACT_EXTRACT_MODEL, max_calls=max_calls)


def seen(source: CrawlerSource) -> dict[str, str]:
    """每個組織最近一次送審的網頁文字雜湊（不論核准、退回或還在等）：文字沒變就不再整理、不再送審。"""
    out: dict[str, str] = {}
    rows = (CrawlRecord.objects.filter(source=source, kind=CrawlRecord.Kind.IMPACT)
            .order_by("created_at", "id").values_list("ubn", "payload"))
    for ubn, payload in rows.iterator():
        if payload.get("text_hash"):
            out[ubn] = payload["text_hash"]
    return out


def probe_url() -> str | None:
    """試下載用的衛福部成果報告：最近一個結案已備查的勸募活動。"""
    ext = (Project.objects.filter(closed_done=True, source_url__contains="sasw.mohw.gov.tw")
           .exclude(external_id="").order_by("-end_date").values_list("external_id", flat=True).first())
    return MOHW_REPORT_URL.format(ext) if ext and ext.isdigit() else None


def options(source: CrawlerSource, only: list[str] | None = None) -> dict:
    return {"impact_targets": targets(only), "impact_extractor": extractor(), "impact_seen": seen(source),
            "impact_counts": {}, "mohw_probe": probe_url() if settings.IMPACT_PROBE_MOHW else None}


def run_note(values: dict) -> str:
    """執行紀錄的補充：跳過幾家、整理不出東西幾家、丟掉幾個找不到原文的數字、衛福部報告試下載結果。"""
    c = values.get("impact_counts") or {}
    parts = []
    if c.get("skipped"):
        parts.append(f"沒設定 ANTHROPIC_API_KEY／CLAUDE_CODE_OAUTH_TOKEN，跳過 {c['skipped']} 家")
    if c.get("empty"):
        parts.append(f"{c['empty']} 家整理不出計畫或成果")
    if c.get("dropped"):
        parts.append(f"丟掉 {c['dropped']} 個原文找不到的數字")
    if c.get("probe"):
        parts.append(c["probe"])
    return "；".join(parts)
