"""官網成立宗旨來源（orgsite_mission，LK-54）的參數：要找哪些組織、用什麼濃縮一句話、哪些原文已經送審過。"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Iterator

from django.conf import settings
from django.db.models import Exists, F, OuterRef, Subquery
from django.utils import timezone
from npofile_crawler import mission, orgsite

from orgs.models import Organization, OrgMission, RegistryEntry

from .models import CrawlerSource, CrawlRecord, OrgMissionCheck

log = logging.getLogger(__name__)


def targets(redo_first: bool = False, only: list[str] | None = None) -> Iterator[tuple[str, str, str]]:
    """有官網、主管機關名冊沒有宗旨（官方的優先，官網只補空白的）、管理員也沒改過理念的組織；
    從沒找過的先、再來是最久沒找的。爬蟲拿走一個就記一次時間。
    redo_first：這次有 Claude——以前只取第一句的組織排最前面，先重新整理（LK-65）。
    only：只看這幾個統編（crawl --ubn，LK-83），排序照舊。"""
    last = OrgMissionCheck.objects.filter(ubn=OuterRef("ubn")).values("checked_at")[:1]
    has_registry = RegistryEntry.objects.exclude(purpose="").exclude(organization=None).values("organization_id")
    locked = OrgMission.objects.filter(locked=True).values("organization_id")
    # 會員頁（twnpos）已經有介紹的，不再到官網找（LK-65）
    better = OrgMission.objects.filter(origin=OrgMission.Origin.TWNPOS).values("organization_id")
    redo = OrgMission.objects.filter(organization_id=OuterRef("pk"), summary_method=OrgMission.Method.FIRST_SENTENCE, locked=False)
    qs = (
        Organization.objects.exclude(website="")
        .exclude(id__in=has_registry)
        .exclude(id__in=locked)
        .exclude(id__in=better)
        .annotate(last_checked=Subquery(last), redo=Exists(redo))
        .order_by(*(["-redo"] if redo_first else []), F("last_checked").asc(nulls_first=True), "-disclosure_level", "ubn")
        .values_list("ubn", "name", "website")
    )
    if only:
        qs = qs.filter(ubn__in=only)
    for ubn, name, website in qs.iterator():
        if not orgsite.is_crawlable_site(website):
            continue
        OrgMissionCheck.objects.update_or_create(ubn=ubn, defaults={"website": website[:500], "checked_at": timezone.now()})
        yield ubn, name, website


def summarizer():
    """整理介紹用的 Claude（LK-65）：有 ANTHROPIC_API_KEY 走 API；否則有 CLAUDE_CODE_OAUTH_TOKEN 而且裝了 Claude Code
    就走 `claude -p`（訂閱帳號，正式站用這個）；都沒有回 None，一句話介紹改取原文第一句。每次最多 MISSION_SUMMARY_MAX_PER_RUN 家。"""
    max_calls = settings.MISSION_SUMMARY_MAX_PER_RUN or None
    if settings.ANTHROPIC_API_KEY:
        try:
            import anthropic
        except ImportError:
            log.warning("orgsite_mission: 設了 ANTHROPIC_API_KEY 但沒裝 anthropic 套件，一句話介紹改取原文第一句")
            return None
        return mission.ClaudeSummarizer(anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY),
                                        model=settings.MISSION_SUMMARY_MODEL, max_calls=max_calls)
    if not settings.CLAUDE_CODE_OAUTH_TOKEN:
        return None
    command = shutil.which(settings.FINANCIAL_EXTRACT_CLI)
    if command is None:
        log.warning("orgsite_mission: 設了 CLAUDE_CODE_OAUTH_TOKEN 但找不到 %s 指令，一句話介紹改取原文第一句",
                    settings.FINANCIAL_EXTRACT_CLI)
        return None
    return mission.ClaudeCodeSummarizer(command, model=settings.MISSION_SUMMARY_MODEL, max_calls=max_calls)


def raw(only: list[str] | None = None) -> Iterator[dict]:
    """主管機關名冊上有宗旨的組織（LK-65）：宗旨＋主要業務＋服務對象一起給 Claude 整理，不用上網。管理員改過的跳過。
    only：只看這幾個統編（crawl --ubn，LK-83）。"""
    locked = set(OrgMission.objects.filter(locked=True).values_list("organization_id", flat=True))
    rows = (RegistryEntry.objects.exclude(purpose="").exclude(organization=None).select_related("organization")
            .order_by("organization_id", "authority", "id"))
    if only:
        rows = rows.filter(organization__ubn__in=only)
    last = None
    for r in rows.iterator():
        if r.organization_id == last or r.organization_id in locked:
            continue
        last = r.organization_id
        parts = [f"成立宗旨：{r.purpose.strip()}"]
        if r.main_business.strip():
            parts.append(f"主要業務：{r.main_business.strip()}")
        if r.service_targets.strip():
            parts.append(f"服務對象：{r.service_targets.strip()}")
        yield {"ubn": r.organization.ubn, "name": r.organization.name, "text": "\n".join(parts),
               "source_name": f"{r.authority}名冊" if r.authority else r.source_name, "source_url": r.source_url}


def seen(source: CrawlerSource, with_claude: bool = False) -> dict[str, str]:
    """每個組織最近一次送出的原文雜湊（不論核准、退回或還在等）：原文沒變就不再送、不再花錢摘要。
    with_claude：這次有 Claude 可用——以前只取第一句的不算數，會重新整理一次（LK-65）。"""
    out: dict[str, str] = {}
    rows = (CrawlRecord.objects.filter(source=source, kind=CrawlRecord.Kind.MISSION)
            .order_by("created_at", "id").values_list("ubn", "payload"))
    for ubn, payload in rows.iterator():
        if not payload.get("text"):
            continue
        if with_claude and payload.get("summary_method") != "claude":
            out.pop(ubn, None)
            continue
        out[ubn] = mission.text_hash(payload["text"])
    return out


def options(source: CrawlerSource, only: list[str] | None = None) -> dict:
    summ = summarizer()
    return {"mission_raw": raw(only), "mission_targets": targets(redo_first=summ is not None, only=only), "summarizer": summ,
            "mission_seen": seen(source, with_claude=summ is not None)}
