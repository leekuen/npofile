"""挑出現在仍搜不到的字、請 Claude 判讀、存結果（LK-316）。每個字做完就存，中斷後重跑會接著做。"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from analytics.models import SearchQuery, SearchTermReview
from crawling import site_watch
from orgs import name_search, search_suggest
from orgs.aliases import create_alias
from orgs.models import OrgAlias, Organization
from orgs.name_key import name_key

from . import claude, validate

Status, Relation = SearchTermReview.Status, SearchTermReview.Relation
MAX_ATTEMPTS = 2
FIND_LIMIT = 8

_EMAIL = re.compile(r"\S@\S")
_PHONE = re.compile(r"(?<!\d)(0|886)\d{8,9}(?!\d)")  # 前後夾著別的字也算
_TW_ID = re.compile(r"[A-Z][1289]\d{8}", re.I)


def private(term: str) -> bool:
    """字裡有 Email、電話、身分證字號的不送出去。"""
    compact = re.sub(r"[\s\-－()（）+.]", "", term)
    return bool(_EMAIL.search(term) or _TW_ID.search(term) or _PHONE.search(compact))


def terms(days: int) -> Iterator[tuple[str, str, int]]:
    """（比對寫法, 關鍵字, 次數），次數多的先。筆數是前台送來的不能信，這裡重搜一次，現在搜得到的跳過。"""
    since = timezone.localdate() - timedelta(days=days - 1)
    rows = SearchQuery.objects.filter(day__gte=since, result_count=0).values("query").annotate(n=Count("id"))
    grouped: dict[str, list] = {}  # 比對寫法 → [最多人打的寫法, 次數]
    for r in rows.order_by("-n", "query"):
        if key := name_key(r["query"]):
            grouped.setdefault(key, [r["query"], 0])[1] += r["n"]
    need = settings.SEARCH_REVIEW_MIN_SEARCHES
    done = set(SearchTermReview.objects.exclude(status=Status.FAILED, attempts__lt=MAX_ATTEMPTS)
               .values_list("key", flat=True))
    for key, (query, n) in sorted(grouped.items(), key=lambda kv: -kv[1][1]):
        # 冷門字、統編與文號查了幾乎沒用，不花錢（2026-12-24 使用者同意）
        if n < need or key in done or private(query) or validate.is_number(query):
            continue
        if not name_search.search(Organization.objects.all(), query, synonyms=True).exists():
            yield key, query, n


def find_org(query: str, hidden: str = "") -> list[dict]:
    """名冊查詢（給 Claude 的工具）。hidden＝試跑時要藏起來的別名（比對寫法）：不列出，也不讓人靠它找到組織。"""
    query = query.strip()
    if not name_key(query):
        return []
    found = name_search.search(Organization.objects.all(), query, synonyms=True)
    orgs = list(name_search.match_rank(found, query, synonyms=True).order_by(
        "match_rank", "-has_data", "name")[:FIND_LIMIT])
    if len(orgs) < FIND_LIMIT:
        have = {o.pk for o in orgs}
        orgs += [o for o in search_suggest.suggest(query) if o.pk not in have][:FIND_LIMIT - len(orgs)]
    names: dict[int, list[str]] = {}
    for a in OrgAlias.objects.filter(organization__in=orgs):
        names.setdefault(a.organization_id, []).append(a.name)
    out = []
    asked = name_key(query)
    for o in orgs:
        if hidden and (hidden in asked or asked in hidden) and asked not in o.name_key and any(
                name_key(n) == hidden for n in names.get(o.pk, [])):
            continue
        out.append({"ubn": o.ubn, "name": o.name, "website": site_watch.public_website(o),
                    "aliases": [n for n in names.get(o.pk, []) if name_key(n) != hidden][:10]})
    return out


def judge(ai, web, term: str, hidden: str = "") -> tuple[claude.Answer, Organization | None, list[dict]]:
    """查一個字、逐項檢查，不寫資料庫。"""
    a = claude.ask(ai, term, lambda q: find_org(q, hidden))
    org = Organization.objects.filter(ubn=a.ubn).first() if a.ubn else None
    checks = validate.check(term, a, org, web) if a.relation in (*validate.OWN_RELATIONS, "mentioned") else []
    return a, org, checks


def status_of(a: claude.Answer, org: Organization | None) -> str:
    if a.relation in (Relation.NOT_ORG, Relation.PERSON):
        return Status.NOT_ORG
    if a.relation == Relation.NOT_FOUND or org is None:  # 查到名稱但名冊沒有的也算查不到，名稱記在 org_name
        return Status.NOT_FOUND
    return Status.PENDING


def save(key: str, query: str, n: int, a: claude.Answer, org: Organization | None, checks: list[dict]) -> SearchTermReview:
    ok = bool(checks) and all(c["ok"] for c in checks)
    status, alias = status_of(a, org), None
    with transaction.atomic():
        if ok and status == Status.PENDING and settings.SEARCH_REVIEW_AUTO_APPLY:
            alias, _ = create_alias(org, query, OrgAlias.Source.SEARCH_AI, a.evidence_url)
            if alias:
                status = Status.AUTO
        return _store(key, query=query, searches=n, status=status, organization=org, org_name=a.org_name,
                      relation=a.relation, reason=a.reason, evidence_url=a.evidence_url, quote=a.quote, checks=checks,
                      checks_ok=ok, alias=alias, error="", usage=a.usage)


def save_failure(key: str, query: str, n: int, exc: claude.ReviewError) -> SearchTermReview:
    return _store(key, query=query, searches=n, status=Status.FAILED, error=str(exc)[:300], usage=exc.usage)


def _store(key: str, **values) -> SearchTermReview:
    r = SearchTermReview.objects.filter(key=key).first() or SearchTermReview(key=key)
    for name, value in values.items():
        setattr(r, name, value)
    r.attempts += 1
    r.judged_at = timezone.now()
    r.save()
    return r


# ── 管理員在後台按的；回傳不能處理的原因，成功回空字串 ──────────────────

def approve(r: SearchTermReview) -> str:
    if r.status != Status.PENDING:
        return f"狀態是「{r.get_status_display()}」，只有「等你看」的可以同意。"
    if r.organization is None:
        return "沒有對到名冊裡的組織。"
    with transaction.atomic():
        url = r.evidence_url if r.evidence_url.lower().startswith(("http://", "https://")) else ""
        alias, why = create_alias(r.organization, r.query, OrgAlias.Source.SEARCH_AI, url)
        if alias is None:
            return why
        r.alias = alias
        _decide(r, Status.APPROVED)
    return ""


def reject(r: SearchTermReview) -> str:
    if r.status != Status.PENDING:
        return f"狀態是「{r.get_status_display()}」，只有「等你看」的可以退回。"
    _decide(r, Status.REJECTED)
    return ""


def undo(r: SearchTermReview) -> str:
    if r.status not in (Status.AUTO, Status.APPROVED):
        return f"狀態是「{r.get_status_display()}」，沒有別名可以撤回。"
    with transaction.atomic():
        if r.alias_id:
            OrgAlias.objects.filter(pk=r.alias_id).delete()
            r.alias = None
        _decide(r, Status.UNDONE)
    return ""


def _decide(r: SearchTermReview, status: str) -> None:
    r.status = status
    r.decided_at = timezone.now()
    r.save(update_fields=["status", "decided_at", "alias"])
