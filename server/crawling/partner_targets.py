"""年報與官網的企業夥伴（orgsite_partners，LK-115）的參數：要找哪些組織、用什麼整理、名稱對哪些名冊、哪些來源讀過了。"""

from __future__ import annotations

import logging
from collections.abc import Iterator

from django.conf import settings
from django.db.models import F, OuterRef, Q, Subquery
from django.utils import timezone
from npofile_crawler import donors as donor_names
from npofile_crawler import orgsite, partners

from npofile import ai

from orgs.models import CompanyESG, Donor, Organization, OrgDocument

from . import site_watch
from .models import CrawlerSource, CrawlRecord, OrgPartnerCheck

log = logging.getLogger(__name__)

DOC_KINDS = (OrgDocument.Kind.ANNUAL, OrgDocument.Kind.WORK)
# 檔案形式的報告：網址是 PDF，或放在雲端硬碟（download_pdf 會換成下載網址）；網頁形式的年報（LK-89）不讀
FILE_Q = Q(url__icontains=".pdf") | Q(url__icontains="drive.google.com/file/")


def _docs(org_ids: list[int]) -> dict[int, list[partners.Doc]]:
    """每個組織已收的年報與工作／成果報告（檔案），新的先。"""
    out: dict[int, list[partners.Doc]] = {}
    rows = (OrgDocument.objects.filter(organization_id__in=org_ids, kind__in=DOC_KINDS).filter(FILE_Q)
            .order_by("organization_id", "-year", "id").values_list("organization_id", "url", "title", "year"))
    for org_id, url, title, year in rows:
        out.setdefault(org_id, []).append(partners.Doc(url, title or "", year))
    return out


def targets(only: list[str] | None = None) -> Iterator[tuple[str, str, str, list[partners.Doc]]]:
    """有資料（has_data）、有官網或已收年報／成果報告的組織；從沒找過的先、再來是最久沒找的，同樣久的揭露層級高的先。
    爬蟲拿走一個就記一次時間。only：只看這幾個統編（crawl --ubn）。"""
    last = OrgPartnerCheck.objects.filter(ubn=OuterRef("ubn")).values("checked_at")[:1]
    with_docs = OrgDocument.objects.filter(FILE_Q, kind__in=DOC_KINDS).values("organization_id")
    qs = Organization.objects.filter(has_data=True).filter(~Q(website="") | Q(id__in=with_docs))
    if only:
        qs = qs.filter(ubn__in=only)
    rows = (qs.annotate(last_checked=Subquery(last))
            .order_by(F("last_checked").asc(nulls_first=True), "-disclosure_level", "ubn")
            .values_list("id", "ubn", "name", "website"))
    chunk: list[tuple] = []
    for row in rows.iterator(chunk_size=200):
        chunk.append(row)
        if len(chunk) >= 200:
            yield from _emit(chunk)
            chunk = []
    yield from _emit(chunk)


def _emit(chunk: list[tuple]) -> Iterator[tuple[str, str, str, list[partners.Doc]]]:
    docs = _docs([r[0] for r in chunk])
    # 官網疑似換人的（LK-317）：不讀官網，已收的年報照讀
    held = set(site_watch.held_ids().filter(organization_id__in=[r[0] for r in chunk]).values_list("organization_id", flat=True))
    for org_id, ubn, name, website in chunk:
        site = website if orgsite.is_crawlable_site(website) and org_id not in held else ""
        org_docs = docs.get(org_id, [])
        if not site and not org_docs:
            continue
        OrgPartnerCheck.objects.update_or_create(ubn=ubn, defaults={"checked_at": timezone.now()})
        yield ubn, name, site, org_docs


def extractor():
    """走 `claude -p`：設了 ANTHROPIC_API_KEY（正式站）或 CLAUDE_CODE_OAUTH_TOKEN（本機）而且找得到 Claude Code 指令才整理
    （LK-160）；否則回 None（只數有幾家跳過）。"""
    command = ai.claude_cli("orgsite_partners")
    if command is None:
        return None
    return partners.ClaudeCodePartnerExtractor(command, model=settings.PARTNER_EXTRACT_MODEL,
                                               max_calls=settings.PARTNER_EXTRACT_MAX_PER_RUN or None)


def resolver():
    """名稱 → 名冊（比對用名稱完全相同才算；台／臺、空白、(股) 不同也算同一個）。先對站上組織，再對上市櫃公司全名與簡稱，
    再對站上既有的企業／團體捐款人。個人捐款人、被隱藏的捐款人不拿來比。"""
    index: dict[str, dict] = {}

    def add(name: str, kind: str, ubn: str, shown: str, via: str) -> None:
        key = donor_names.identity_key(name or "")
        if len(key) >= 2 and key not in index:
            index[key] = {"kind": kind, "ubn": ubn or "", "name": shown, "via": via}

    for ubn, name in Organization.objects.values_list("ubn", "name").iterator(chunk_size=5000):
        add(name, Donor.Kind.GROUP, ubn, name, "站上組織")
    for name, short, ubn in CompanyESG.objects.order_by("-report_year").values_list("name", "short_name", "ubn"):
        add(name, Donor.Kind.COMPANY, ubn, name, "上市櫃公司")
        add(short, Donor.Kind.COMPANY, ubn, name, "上市櫃公司簡稱")
    for name, registered, kind, ubn in (Donor.objects.filter(kind__in=Donor.PUBLIC_KINDS, hidden=False)
                                        .values_list("name", "registered_name", "kind", "ubn").iterator(chunk_size=5000)):
        add(name, kind, ubn, name, "站上捐款人")
        add(registered, kind, ubn, name, "站上捐款人")
    return lambda name: index.get(donor_names.identity_key(name or ""))


def seen(source: CrawlerSource) -> dict[str, dict[str, str]]:
    """{統編: {來源網址: 上次讀到的文字雜湊}}：網頁文字沒變、報告讀過了就不再請 Claude 讀。"""
    out: dict[str, dict[str, str]] = {}
    rows = (CrawlRecord.objects.filter(source=source, kind=CrawlRecord.Kind.PARTNER)
            .order_by("created_at", "id").values_list("ubn", "source_url", "payload"))
    for ubn, url, payload in rows.iterator():
        if payload.get("text_hash") is not None:
            out.setdefault(ubn, {})[url] = payload["text_hash"]
    return out


def options(source: CrawlerSource, only: list[str] | None = None) -> dict:
    return {"partner_targets": targets(only), "partner_extractor": extractor(), "partner_seen": seen(source),
            "partner_resolver": resolver(), "partner_counts": {}, "partner_gcis": settings.PARTNER_GCIS}


def run_note(values: dict) -> str:
    """執行紀錄的補充：跳過幾家、讀了幾個來源、收了幾個夥伴、丟掉幾個（原文找不到、個人、名冊對不到）。"""
    c = values.get("partner_counts") or {}
    parts = []
    if c.get("skipped"):
        parts.append(f"沒設定 ANTHROPIC_API_KEY／CLAUDE_CODE_OAUTH_TOKEN 或找不到 Claude Code，跳過 {c['skipped']} 家")
    if c.get("sources"):
        parts.append(f"讀了 {c['sources']} 個來源、收 {c.get('partners', 0)} 個夥伴")
    if c.get("not_in_text"):
        parts.append(f"丟掉 {c['not_in_text']} 個原文找不到的名稱")
    if c.get("person"):
        parts.append(f"丟掉 {c['person']} 個個人或匿名")
    if c.get("unmatched"):
        parts.append(f"{c['unmatched']} 個對不到名冊（只記在後台）")
    return "；".join(parts)
