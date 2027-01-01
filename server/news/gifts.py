"""新聞提到的捐贈（LK-116）：排隊、交給 Claude 讀、對名冊、存檔、前台讀取。

流程：
1. fetch_news 讀到的新聞，標題或前言有捐贈關鍵字、又提到站上任一組織或「名冊上的政治人物＋身分字」（QueueIndex，LK-232）
   → enqueue() 放進 NewsGiftPending（只多幾次字串比對，不拖慢 fetch_news）。
2. extract_news_gifts（每天一次，另外排程）→ process()：逐則交給 reader 讀，回覆先過 npofile_crawler.news_gifts.check()
   （逐字、個人不收、金額照原文算），再對名冊：
   - 受贈方：站上組織，名稱去掉「財團法人／社團法人」後完全相同、而且只有一個組織叫這個名字、名稱不是太常見（同 fetch_news 的規則）。
   - 捐款方：企業名冊（捐款人裡的企業或團體，名稱或商工登記名稱同一位）或站上組織（同上規則）。個人捐款人不算。
   - 例外（LK-227）：個人捐款方在政治人物名冊上，而且新聞在名字旁寫了身分字、分得出是哪一位（politicians.pick）。
   兩邊有一邊對不到就不收。
3. 前台：for_org() 組織頁、for_donor() 企業頁；只列沒下架的，捐款人被隱藏的不列。
"""

from __future__ import annotations

import logging
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from npofile_crawler import donors as donor_names
from npofile_crawler import news as feeds
from npofile_crawler import news_gifts as ng

from npofile import ai

from npofile_crawler import politicians as pc
from orgs.models import Donor, Organization
from politicians import services as politician_services

from .models import NewsGift, NewsGiftPending

log = logging.getLogger(__name__)

# 後端加的丟掉原因（Claude 回覆本身的原因在 npofile_crawler.news_gifts.DROP_LABELS）
DROP_RECIPIENT_ROSTER, DROP_DONOR_ROSTER = "recipient_not_in_roster", "donor_not_in_roster"
DROP_POLITICIAN = "politician_not_identified"
DROP_LABELS = {
    **ng.DROP_LABELS,
    DROP_RECIPIENT_ROSTER: "受贈方對不到站上組織",
    DROP_DONOR_ROSTER: "捐款方對不到企業名冊或站上組織",
    DROP_POLITICIAN: "名冊上有同名政治人物，但新聞沒以公職身分寫他、或分不出是哪一位",
}
MAX_SHOWN = 20


def org_keys() -> dict[str, int]:
    """站上組織的比對字串 → 組織 id：名稱去掉法人字樣後只有一個組織叫這個名字、而且不是太常見。"""
    count: Counter = Counter()
    ids: dict[str, int] = {}
    for pk, name in Organization.objects.values_list("pk", "name").iterator():
        k = feeds.search_key(name)
        count[k] += 1
        ids[k] = pk
    return {k: pk for k, pk in ids.items() if count[k] == 1 and feeds.skip_reason(k) is None}


QUEUE_ORG, QUEUE_POLITICIAN = "org", "politician"


def _fold_name(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").replace("台", "臺")


@dataclass
class QueueIndex:
    """fetch_news 排隊用（LK-232）：有捐贈關鍵字的新聞，還要提到下面其中之一才放進待整理。

    - 站上任一組織（不只「有資料」的那些；規則同 extract_news_gifts 對受贈方的規則）
    - 政治人物名冊上的人，而且名字旁有身分字、分得出是哪一位（politicians.pick，同 LK-227）
    受贈方之後仍要對到站上組織才會存，這裡只決定要不要交給 Claude 讀。
    """

    orgs: frozenset[str] = frozenset()
    politicians: dict[str, list] = field(default_factory=dict)

    @classmethod
    def load(cls) -> QueueIndex:
        return cls(frozenset(org_keys()), politician_services.roster())

    def why(self, entry: feeds.Entry) -> str | None:
        text = f"{entry.title}\n{entry.summary}"
        if not ng.has_keyword(text):
            return None
        folded = feeds.fold(text)
        if any(k in folded for k in self.orgs):
            return QUEUE_ORG
        named = _fold_name(text)
        for name, candidates in self.politicians.items():
            if _fold_name(name) in named and pc.pick(text, name, candidates) is not None:
                return QUEUE_POLITICIAN
        return None


def enqueue(entry: feeds.Entry, published) -> bool:
    """fetch_news 用：有捐贈關鍵字的新聞放進待整理；回傳有沒有放（已經在裡面也算沒放）。"""
    if not ng.has_keyword(f"{entry.title}\n{entry.summary}"):
        return False
    _, created = NewsGiftPending.objects.get_or_create(
        url=entry.url[:500],
        defaults={"title": entry.title[:300], "summary": entry.summary[:ng.MAX_SUMMARY], "media": entry.media,
                  "published_at": published},
    )
    return created


@dataclass
class Roster:
    orgs: dict[str, int] = field(default_factory=dict)  # 比對字串 → 組織 id（名稱唯一、不太常見）
    donors: dict[str, int] = field(default_factory=dict)  # identity_key → 捐款人 id（企業、團體）
    politicians: dict[str, list] = field(default_factory=dict)  # 姓名 → [(名冊 id, Person)]（LK-227）

    @classmethod
    def load(cls) -> Roster:
        orgs = org_keys()
        donors: dict[str, int] = {}
        for pk, name, registered in Donor.objects.filter(kind__in=Donor.PUBLIC_KINDS).values_list(
            "pk", "name", "registered_name"
        ).iterator():
            for n in (name, registered):
                if n:
                    donors.setdefault(donor_names.identity_key(n), pk)
        return cls(orgs, donors, politician_services.roster())

    def org(self, name: str) -> int | None:
        return self.orgs.get(feeds.search_key(name))

    def donor(self, name: str) -> int | None:
        return self.donors.get(donor_names.identity_key(name))

    def is_politician(self, name: str) -> bool:
        return name in self.politicians

    def politician(self, text: str, name: str) -> int | None:
        return pc.pick(text, name, self.politicians.get(name, []))


def reader_from_settings() -> ng.Reader | None:
    """走 `claude -p`（正式站用 ANTHROPIC_API_KEY，本機可用 CLAUDE_CODE_OAUTH_TOKEN，LK-160）；兩個都沒設或找不到指令回 None。"""
    command = ai.claude_cli("news_gifts")
    if command is None:
        return None
    return ng.ClaudeCodeReader(command, model=settings.NEWS_GIFTS_MODEL)


def process(reader: ng.Reader, limit: int | None = None, dry_run: bool = False, roster: Roster | None = None,
            log_line=None) -> Counter:
    """讀待整理的新聞。回傳計數：read（讀了幾則）、failed、gifts（讀出幾筆）、saved（新存幾筆）、各丟掉原因。"""
    roster = roster or Roster.load()
    stats: Counter = Counter()
    now = timezone.now()
    if not dry_run:
        stats["expired"] = NewsGiftPending.objects.filter(
            created_at__lt=now - timedelta(days=NewsGiftPending.PENDING_DAYS)).delete()[0]
    qs = NewsGiftPending.objects.order_by("published_at", "id")
    for p in qs[:limit] if limit else qs:
        raw = reader(p.title, p.summary, timezone.localdate(p.published_at))
        if raw is None:
            stats["failed"] += 1
            if not dry_run:
                p.attempts += 1
                if p.attempts >= NewsGiftPending.MAX_ATTEMPTS:
                    p.delete()
                else:
                    p.save(update_fields=["attempts"])
            continue
        stats["read"] += 1
        gifts, dropped = ng.check(raw, p.title, p.summary, timezone.localdate(p.published_at),
                                  allow_person=roster.is_politician)
        stats.update(dropped)
        with transaction.atomic():
            for g in gifts:
                org_id = roster.org(g.recipient)
                if org_id is None:
                    stats[DROP_RECIPIENT_ROSTER] += 1
                    continue
                donor_id = donor_org_id = politician_id = None
                if g.person:
                    politician_id = roster.politician(f"{p.title}\n{p.summary}", g.donor)
                    if politician_id is None:
                        stats[DROP_POLITICIAN] += 1
                        continue
                else:
                    donor_id = roster.donor(g.donor)
                    donor_org_id = None if donor_id else roster.org(g.donor)
                    if donor_id is None and donor_org_id is None:
                        stats[DROP_DONOR_ROSTER] += 1
                        continue
                if donor_org_id == org_id:
                    stats[ng.DROP_SAME] += 1
                    continue
                stats["gifts"] += 1
                if log_line:
                    log_line(p, g)
                if dry_run:
                    continue
                _, created = NewsGift.objects.get_or_create(
                    url=p.url, organization_id=org_id, donor_name=g.donor,
                    defaults={"recipient_name": g.recipient, "donor_id": donor_id, "donor_org_id": donor_org_id,
                              "politician_id": politician_id,
                              "amount": g.amount, "amount_text": g.amount_text, "goods": g.goods,
                              "gift_date": g.gift_date, "published_at": p.published_at, "media": p.media},
                )
                stats["saved"] += created
            if not dry_run:
                p.delete()
    return stats


# ── 前台 ──────────────────────────────────────────────────────────────


def _visible():
    from orgs import donor_rules  # orgs.serializers 會 import 這個模組，放這裡避免循環

    hidden_name_q = donor_rules.hidden_name_q
    # 個人捐款人不寫出姓名（LK-281）、帶銀行帳號的名稱不寫出（LK-286）；政治人物是公眾人物，照列（LK-227）
    return (NewsGift.objects.filter(hidden=False).exclude(donor__hidden=True).exclude(politician__hidden=True)
            .exclude(donor__kind=Donor.Kind.INDIVIDUAL).exclude(hidden_name_q("donor__name"))
            .exclude(Q(politician__isnull=True) & hidden_name_q("donor_name")))


def _common(g: NewsGift) -> dict:
    return {"amount": g.amount, "amount_text": g.amount_text, "goods": g.goods, "gift_date": g.gift_date,
            "published_at": g.published_at, "media": g.media, "url": g.url, "ai": True}


def for_org(org) -> list[dict]:
    """組織頁「新聞提到的捐贈」：新到舊最多 20 筆。捐款方顯示新聞裡的寫法，對到企業捐款人或組織就附連結用的代號。"""
    from orgs import donor_rules  # orgs.serializers 會 import 這個模組，放這裡避免循環

    rows = list(_visible().filter(organization=org).select_related("donor_org", "politician")[:MAX_SHOWN])
    # 企業頁只開給近 5 年有捐款紀錄的捐款人：沒有頁面的不給代號，前台就不放連結
    with_page = set(donor_rules.public_donors(with_pages=True).filter(pk__in={g.donor_id for g in rows if g.donor_id})
                    .values_list("pk", flat=True)) if any(g.donor_id for g in rows) else set()
    return [{"donor_name": g.donor_name, "donor_id": g.donor_id if g.donor_id in with_page else None,
             "donor_ubn": g.donor_org.ubn if g.donor_org else None,
             "politician": politician_services.public(g.politician) if g.politician else None, **_common(g)} for g in rows]


def for_donor(donor) -> list[dict]:
    """企業頁「新聞提到的捐贈」：這個捐款人在新聞裡捐給了誰。"""
    if donor.hidden:
        return []
    return [
        {"recipient_name": g.organization.name, "recipient_ubn": g.organization.ubn, **_common(g)}
        for g in _visible().filter(donor=donor).select_related("organization")[:MAX_SHOWN]
    ]


def for_politician(politician) -> list[dict]:
    """政治人物頁「新聞提到的公益捐款」（LK-227）：他在新聞裡捐給了誰，新到舊。"""
    if politician.hidden:
        return []
    return [
        {"recipient_name": g.organization.name, "recipient_ubn": g.organization.ubn, **_common(g)}
        for g in _visible().filter(politician=politician).select_related("organization")
    ]
