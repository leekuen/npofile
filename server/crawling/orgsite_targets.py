"""組織官網來源（orgsite）的參數：要爬哪些組織、用什麼讀報告數字、哪些檔案已經讀過（LK-17）。"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from collections.abc import Collection, Iterator
from functools import reduce
from operator import or_

from django.conf import settings
from django.db.models import Exists, F, OuterRef, Q, QuerySet, Subquery
from django.utils import timezone
from npofile_crawler import orgsite
from npofile_crawler.financials import AMOUNT_FIELDS

from npofile import ai

from orgs import period
from orgs.models import FinancialYear, OrgAlias, Organization, OrgDocument

from . import site_watch
from .checks import NOTHING_READ
from .models import CrawlerSource, CrawlRecord, OrgSiteCheck, ReportReadAttempt, ReportToRead
from .shared_sites import OWN, SharedSites, make_judge

log = logging.getLogger(__name__)

MAX_ALIASES = 5  # 讀報告時最多附幾個別名
# 規則檔（robots.txt）不准、所以沒打開的檔，寫給管理員看的說明（LK-329）
ROBOTS_NOTE = "網站規則檔不准程式自動打開，請人工看"


def robots_note(robots: orgsite._RobotsByHost, url: str) -> str:
    """這個網址為什麼沒打開：規則檔不准，或這次讀不到規則檔（LK-338）。"""
    return ROBOTS_NOTE if robots.error(url) is None else orgsite.ROBOTS_UNREAD


NO_FIGURES_RE = re.compile(r"業務報告|業務執行|監察報告|工作報告")  # 標題看得出多半沒有報表的
REPORT_KINDS = (OrgDocument.Kind.FINANCIAL, OrgDocument.Kind.ANNUAL)  # 多半有報表的種類
HAS_NUMBERS = reduce(or_, (Q(**{f"{field}__isnull": False}) for field in AMOUNT_FIELDS))  # 年度財務至少有一個金額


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
    """已經讀過的檔案網址，不再花錢重讀：讀出數字的，加上讀過沒讀出數字的（LK-218）。
    只有退回紀錄的不算（LK-323）：退回只代表這個組織不採用（read_years 會擋），共用官網時正主還是要讀得到同一份檔。"""
    payloads = (CrawlRecord.objects.filter(source=source, kind=CrawlRecord.Kind.FINANCIAL)
                .exclude(status=CrawlRecord.Status.REJECTED).values_list("payload", flat=True))
    return {p.get("document_url") for p in payloads if p.get("document_url")} | empty_docs()


def empty_docs() -> set[str]:
    """讀過、沒讀出數字的檔案網址（LK-218），不管哪個組織都不再讀。"""
    return set(ReportReadAttempt.objects.filter(result=ReportReadAttempt.Result.EMPTY).values_list("url", flat=True))


def record_read(ubn: str, url: str, result: str, note: str = "") -> None:
    """讀過不採用的報告記下來，之後不再讀：沒讀出數字（LK-218），或不是這個組織整年的財報（LK-323，note 寫原因）。
    規則檔不准的（LK-329）沒有打開過，只在還沒有紀錄時記，不蓋掉讀過或管理員看過的結果。"""
    key = {"url": url[:1000], "ubn": ubn}
    if result == ReportReadAttempt.Result.ROBOTS:
        ReportReadAttempt.objects.get_or_create(**key, defaults={"result": result})
        return
    ReportReadAttempt.objects.update_or_create(**key, defaults={"result": result, "note": note[:300]})


def read_years(source: CrawlerSource) -> dict[str, dict[str, set[int]]]:
    """{統編: {檔案網址: 讀出過哪幾年的數字}}（LK-323），給 orgsite.pick_for_extraction 決定每年要讀哪一份。
    空集合＝對這個組織不採用：被管理員退回的、範圍或期間不合的。別的來源讀不出數字而自動略過的不算退回，官網這邊照樣可以讀。"""
    out: dict[str, dict[str, set[int]]] = defaultdict(dict)
    skipped = f"自動略過：{NOTHING_READ}"
    rows = (CrawlRecord.objects.filter(kind=CrawlRecord.Kind.FINANCIAL)
            .exclude(~Q(source=source) & Q(status=CrawlRecord.Status.REJECTED, review_note=skipped))
            .values_list("ubn", "payload", "status"))
    for ubn, payload, status in rows.iterator(chunk_size=2000):
        url = orgsite.canonical_url(payload.get("document_url") or "")
        if url:
            years = out[ubn].setdefault(url, set())
            if status != CrawlRecord.Status.REJECTED:
                years.add(payload.get("year"))
    for ubn, url in ReportReadAttempt.objects.filter(result=ReportReadAttempt.Result.PARTIAL).values_list("ubn", "url"):
        out[ubn].setdefault(orgsite.canonical_url(url), set())
    return dict(out)


def settled_years() -> set[tuple[str, int]]:
    """（統編, 年度）已有政府公開決算、或管理員鎖定的數字（LK-323）：官網的報告讀了也不會採用（ingest._apply_financial），不花額度讀。"""
    rows = FinancialYear.objects.filter(HAS_NUMBERS & (Q(locked=True) | Q(method=FinancialYear.Method.OFFICIAL)))
    return set(rows.values_list("organization__ubn", "year"))


def blank_locked_years() -> set[tuple[str, int]]:
    """（統編, 年度）管理員鎖定了、但沒有數字的（LK-329）：讀了一樣不會採用，規則檔不准的照樣請管理員看。"""
    rows = FinancialYear.objects.filter(locked=True).exclude(HAS_NUMBERS)
    return set(rows.values_list("organization__ubn", "year"))


def org_name(ubn: str) -> str:
    """讀報告時告訴模型這是哪個組織（LK-323）：名稱，有簡稱、舊名的附在後面。
    AI 從搜尋紀錄判讀出來的別名不帶：可能是計畫或品牌名稱，反而讓模型把單一專案當成整個組織。"""
    org = Organization.objects.filter(ubn=ubn).first()
    if org is None:
        return ""
    names = org.aliases.exclude(source=OrgAlias.Source.SEARCH_AI).values_list("name", flat=True)[:MAX_ALIASES]
    return org.name + (f"（又稱：{'、'.join(names)}）" if names else "")


def _doc_link(doc: OrgDocument) -> orgsite.DocLink:
    return orgsite.DocLink(doc.year, doc.kind, doc.title, doc.url, doc.found_on, file_url=doc.file_url)


def backlog(seen: set[str], empty: set[str], only: list[str] | None = None, shared: SharedSites | None = None,
            read: dict[str, dict[str, set[int]]] | None = None,
            settled: Collection[tuple[str, int]] = ()) -> list[tuple[str, orgsite.DocLink]]:
    """之前爬到、還沒讀過數字的報告（LK-218），排好先後：還沒有任何財務數字的組織先，同一家新年度先。
    讀過沒讀出數字的檔先拿掉；一個組織一年挑一份（挑法同 orgsite.pick_for_extraction），挑到已經讀出數字的那一年就跳過。
    同一年有好幾份就都列、排在一起：哪一份能打開要看過規則檔才知道，由爬蟲再挑（LK-329）。
    只看近 5 年、組織官網與組織提供的報告。
    shared：共用官網的對照（LK-283），只讀看得出是這家自己的報告（兄弟組織的、看不出是誰的都不讀）。
    read：read_years()，同一年讀過的優先、對這個組織不採用的先拿掉；settled：settled_years()，這些年度不讀（LK-323）。
    鎖定了但沒有數字的年度照列，爬蟲看規則檔准不准、不會讀（LK-329）。"""
    docs = (OrgDocument.objects.filter(year__gte=period.since_roc_year(), kind__in=REPORT_KINDS)
            .select_related("organization").order_by("organization_id", "-year", "id"))
    if only:
        docs = docs.filter(organization__ubn__in=only)
    by_org: dict[int, list[orgsite.DocLink]] = {}
    ubn_of: dict[int, str] = {}
    for doc in docs:
        link = _doc_link(doc)
        if not link.is_file or orgsite.canonical_url(link.read_url) in empty:
            continue
        if (doc.organization.ubn, link.year) in settled:
            continue
        if shared is not None and shared.judge_doc(doc.organization.ubn, link) != OWN:
            continue
        by_org.setdefault(doc.organization_id, []).append(link)
        ubn_of[doc.organization_id] = doc.organization.ubn
    has_numbers = set(FinancialYear.objects.filter(organization_id__in=by_org).values_list("organization_id", flat=True))
    picked = []
    for org_id, links in by_org.items():
        tried = (read or {}).get(ubn_of[org_id])
        links = [d for d in links if orgsite.pick_for_extraction([d], tried)]  # 對這個組織不採用的先拿掉
        years = {d.year for d in orgsite.pick_for_extraction(links, tried) if orgsite.canonical_url(d.read_url) not in seen}
        picked += [(org_id in has_numbers, -d.year, ubn_of[org_id], d) for d in links if d.year in years]
    picked.sort(key=lambda row: row[:3])
    return [(ubn, link) for _, _, ubn, link in picked]


def record_site_status(ubn: str, unreadable: str) -> None:
    """記下官網讀不讀得到（LK-146）：讀不到記原因與日期，讀得到就清掉。"""
    OrgSiteCheck.objects.filter(ubn=ubn).update(
        unreadable=unreadable, unreadable_at=timezone.now() if unreadable else None)


def read_options() -> dict:
    """別的來源要讀財報數字時（LK-236 社會局平台）：同一套 extractor 與每次上限。
    讀過不採用的都不再讀：平台上一份檔只屬於一家，範圍或期間不合的也不用分組織看。規則檔不准的沒有讀過，不算（LK-329）。"""
    tried = ReportReadAttempt.objects.exclude(result=ReportReadAttempt.Result.ROBOTS)
    return {"extractor": extractor(), "on_read": record_read, "read_stats": orgsite.new_read_stats(),
            "empty_docs": set(tried.values_list("url", flat=True)), "skipped_docs": [0]}


def options(source: CrawlerSource, only: list[str] | None = None) -> dict:
    ex = extractor()
    seen, empty = seen_docs(source), empty_docs()
    shared = SharedSites.from_db()  # 兩家以上登記同一個官網（LK-283）
    read, settled = read_years(source), settled_years()
    return {"targets": targets(only), "extractor": ex, "seen_docs": seen, "skipped_docs": [0],
            "site_status": record_site_status, "judge": make_judge(shared),
            # 積壓的報告只在讀得了數字時才排（排序要查整張報告表）
            "backlog": backlog(seen, empty, only, shared, read, settled) if ex is not None else [],
            "on_read": record_read, "read_stats": orgsite.new_read_stats(), "empty_docs": empty,
            "org_name": org_name, "read_years": read, "settled": settled, "blank": blank_locked_years()}


def reports_to_read() -> QuerySet[ReportToRead]:
    """〈要人工看的報告〉列哪幾筆（LK-329）：規則檔不准程式打開的報告（程式會去讀數字的那幾種），近 5 年、年度已經結束、
    那一年還沒有任何數字的，一個組織一年一份。挑法同 orgsite.pick_for_extraction，工作報告和看標題多半沒有報表的，別份都看過了才列。
    每次都現算：填了數字、標成看過的就不在了。
    每一列另外帶組織（org_id、org_name）、報告（year、kind、title）與那一年的年度財務（financial_id，還沒建是 None）。"""
    docs = (OrgDocument.objects.filter(organization__ubn=OuterRef("ubn"), kind__in=list(orgsite.KIND_PRIORITY),
                                       year__gte=period.since_roc_year(), year__lt=period.today().year - 1911)
            .filter(Q(url=OuterRef("url")) | Q(file_url=OuterRef("url"))).order_by("id"))
    financials = FinancialYear.objects.filter(organization_id=OuterRef("org_id"), year=OuterRef("year"))
    rows = (ReportToRead.objects.filter(result=ReportReadAttempt.Result.ROBOTS)
            .annotate(org_id=Subquery(docs.values("organization_id")[:1]), org_name=Subquery(docs.values("organization__name")[:1]),
                      year=Subquery(docs.values("year")[:1]), kind=Subquery(docs.values("kind")[:1]),
                      title=Subquery(docs.values("title")[:1]))
            .filter(org_id__isnull=False)
            .annotate(financial_id=Subquery(financials.values("pk")[:1]))
            .exclude(Exists(financials.filter(HAS_NUMBERS))))
    by_org: dict[str, dict[orgsite.DocLink, int]] = defaultdict(dict)
    for row in rows.order_by("pk"):  # file_url 一定給：網址不是 .pdf 結尾的也算報告檔
        by_org[row.ubn][orgsite.DocLink(row.year, row.kind, row.title, row.url, "", file_url=row.url)] = row.pk
    best = []
    for links in by_org.values():
        picked = orgsite.pick_for_extraction(d for d in links if d.doc_kind in REPORT_KINDS and not NO_FIGURES_RE.search(d.title))
        done = {d.year for d in picked}
        picked += orgsite.pick_for_extraction(d for d in links if d.year not in done)
        best += [links[d] for d in picked]
    return rows.filter(pk__in=best)


def to_read_note() -> str:
    """執行紀錄寫〈要人工看的報告〉現在有幾份（LK-329），沒有就不寫。"""
    n = reports_to_read().count()
    return f"規則檔不准、列給人工看 {n} 份" if n else ""


def skipped_note(values: dict) -> str:
    """執行紀錄的讀報告備註：沒設讀取報告的金鑰時寫跳過幾份（LK-53）；有讀就寫讀了幾份、讀出幾份、沒讀出幾份（LK-218）。"""
    n = (values.get("skipped_docs") or [0])[0]
    if n:
        return f"沒設定 ANTHROPIC_API_KEY／CLAUDE_CODE_OAUTH_TOKEN，跳過 {n} 份財報未讀數字"
    stats = values.get("read_stats") or {}
    later = f"規則檔讀不到、先不打開 {stats['later']} 份" if stats.get("later") else ""
    if not stats.get("read") and not stats.get("download_failed"):
        return later
    parts = [f"讀報告數字 {stats.get('read', 0)} 份：讀出 {stats.get('found', 0)}、沒讀出數字 {stats.get('empty', 0)}"]
    if stats.get("partial"):
        parts.append(f"範圍或期間不合 {stats['partial']}")
    if stats.get("error"):
        parts.append(f"讀取失敗 {stats['error']}")
    if stats.get("download_failed"):
        parts.append(f"下載失敗 {stats['download_failed']}")
    if later:
        parts.append(later)
    return "、".join(parts)
