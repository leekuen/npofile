"""把爬蟲解析出來的 Item 存成 CrawlRecord，並在核准（或自動上架）時寫進組織資料。"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import time
import zlib
from collections.abc import Iterable
from datetime import date, timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
from npofile_crawler import donors as donor_names
from npofile_crawler import corporate_gifts
from npofile_crawler import child_welfare, control_yuan, drive, five_ten, judicial, labor, orgsite, preschool
from npofile_crawler.grants import OrgMatcher
from npofile_crawler.http import PoliteClient
from npofile_crawler.items import Item
from npofile_crawler.orgsite import is_crawlable_site as orgsite_is_crawlable
from npofile_crawler.sources import SOURCES
from npofile_crawler.website import clean as clean_website

from orgs import annual_lists, corrections, donation_code_orgs, period, scoring
from orgs import logo as org_logo
from orgs import mission as org_mission
from orgs import aliases as org_aliases
from orgs.categorize import categorize
from community.models import OrgApplication
from orgs.models import (
    CRAWLABLE_FIELDS,
    AgencyReport,
    AnnualDonorList,
    AnnualFundraising,
    CompanyESG,
    DisasterDonation,
    Donation,
    DonationCode,
    DedupeSwitch,
    Donor,
    DonorAlias,
    DonorListSummary,
    DonorListUrl,
    FinancialYear,
    Grant,
    OrgDocument,
    Organization,
    OrgMetric,
    OrgAlias,
    OrgPartner,
    OrgLogo,
    OrgMission,
    OrgProgram,
    CareEvaluation,
    ControlYuanCase,
    CourtRegistration,
    Penalty,
    Project,
    RegistryEntry,
)
from orgs.signals import suspend_scoring

from . import bank_targets, five_ten_targets, impact_targets, logo_targets, mission_targets, orgsite_targets, out_of_scope, partner_targets, progress
from .checks import METHOD_RANK, nothing_to_show
from .financial_checks import batch_problems
from .models import CrawlerSource, CrawlRecord, CrawlRun
from .progress import DbActivityPlan

log = logging.getLogger(__name__)

MOPS_KEY = "mops_donations"  # 公開資訊觀測站重大訊息（企業捐贈）

BATCH = 500
STORE_EVERY = 60  # 秒
KIND_ORDER = {"org": 0, "annual": 1, "project": 2, "penalty": 3, "donor_list": 4, "grant": 5, "document": 6, "financial": 7,
              "court_reg": 8, "registry": 9, "einvoice": 10, "annual_list": 11, "gift": 12,
              "mission": 13, "impact": 14, "logo": 15, "website": 16, "relief": 17, "partner": 18, "monthly_donations": 19,
              "cy_case": 20, "care_eval": 21, "agency_report": 22}
PROJECT_FIELDS = (
    "category", "start_date", "end_date", "target", "raised", "permit_no", "authority", "region",
    "result_filed_on", "closed_filed_on", "description", "channel", "monthly_raised", "backers",
    "result_due_on", "result_done", "result_late", "closed_due_on", "closed_done", "closed_late",
    "expense_total", "expense_service", "expense_necessary", "expense_lines",
)
DATE_FIELDS = {"start_date", "end_date", "result_filed_on", "closed_filed_on", "result_due_on", "closed_due_on"}
# 名冊類（LK-32）：對不到組織也照樣存（前台不顯示、後台可查），不算失敗
ORGLESS_KINDS = {"registry", "einvoice", "relief"}  # relief：政府賑災專戶的法人捐款（LK-113），受款方不是組織


def record_source_name(source: CrawlerSource) -> str:
    s = SOURCES.get(source.key)
    return s.record_name if s else source.name


# 新建來源時的「每次最多跑幾分鐘」：勸募活動與捐贈人清冊每晚接著抓，不讓一次跑整晚（已存在的來源照後台設定）
# twnpos：自律聯盟財報要影像辨識，很慢（LK-25）；orgsite：整份官網名單一晚爬不完（約 6 小時），最久沒爬的先、隔天接著爬（LK-60）
# orgsite_impact：每週日一次，每次 90 分鐘，接著上次最久沒找的組織（LK-59）
# org_websites：每週一次，下載幾份公開名冊、逐一連上候選官網驗證（LK-121）
# tpe_foundations：每週一次，兩百多家明細＋少量下載與讀財報，30 分鐘封頂（LK-236）
# 510_agencies：每 30 天一次，約 300 頁＋整理介紹（LK-270）
# 510_reports：每天 08:20，第一輪約一萬份、每秒一份，每次 50 分鐘接著補（LK-271；監控服務的寬限是 1 小時，不要超過）
# orgsite_partners：每週日 13:30 一次，每次 90 分鐘，接著上次最久沒找的組織（LK-115；排在理念 07:00、成果 11:00 之後）
# orgsite_logo：每週六一次，每次 180 分鐘（約兩千家、每家三到五個請求、每秒一個），沒跑完的下週接著（LK-68）
DEFAULT_MINUTES = {"mohw_activities": 120, "moe_donor_lists": 120, "judicial": 120, "twnpos": 120, "orgsite_mission": 180, "orgsite": 120,
                   "orgsite_impact": 90, "orgsite_logo": 180, "orgsite_partners": 90,
                   "org_websites": 60, "tpe_foundations": 30, "510_agencies": 60, "510_reports": 50}


def ensure_sources() -> None:
    for s in SOURCES.values():
        CrawlerSource.objects.get_or_create(
            key=s.key,
            defaults={"name": s.name, "url": s.url, "auto_approve": not s.always_review, "description": s.description,
                      "max_minutes": DEFAULT_MINUTES.get(s.key, 0)},
        )


INTERRUPTED_ERROR = "沒有正常結束：程式被中斷（多半是 container 重啟或自動更新），這一次抓到的照樣保留，下次重新抓"


def close_interrupted_runs(source: CrawlerSource) -> int:
    """同一個來源又要開始跑時，上一次還是「執行中」的就是被中斷、不會再結束了：標成失敗（LK-44）。
    同一個來源不會同時跑兩份（排程一次跑一輪、後台完整爬取一次一個），所以不用怕標錯正在跑的。"""
    return CrawlRun.objects.filter(source=source, status=CrawlRun.Status.RUNNING).update(
        status=CrawlRun.Status.FAILED, finished_at=timezone.now(), error=INTERRUPTED_ERROR
    )


def run_source(source: CrawlerSource, limit: int | None = None, items: Iterable[Item] | None = None,
               min_interval: float = 1.0, client=None, only_ubns: list[str] | None = None) -> CrawlRun:
    """client：測試可塞假的；不給就照來源設定開一個每秒最多一個請求的。
    only_ubns：官網類來源只爬這幾個組織（crawl --ubn，LK-83）。"""
    close_interrupted_runs(source)
    run = CrawlRun.objects.create(source=source)
    limit = limit if limit is not None else (source.max_items or None)
    deadline = time.monotonic() + source.max_minutes * 60 if source.max_minutes else None
    own_client = False
    plan = None
    touched: set[str] = set()
    batch: list[Item] = []
    known = set(CrawlRecord.objects.filter(source=source).values_list("content_hash", flat=True))
    known |= _read_announcements(source)
    skipped = 0
    values: dict = {}

    last_store = time.monotonic()

    def store() -> None:
        nonlocal last_store
        _store_batch(source, run, batch, known, touched)
        batch.clear()
        last_store = time.monotonic()
        if plan is not None:
            plan.flush()  # 資料寫進去了，才把對應的活動記成已抓

    try:
        with suspend_scoring():
            try:
                if items is None:
                    if client is None:
                        client, own_client = PoliteClient(min_interval=min_interval), True
                    src = SOURCES[source.key]
                    if "plan" in src.options:
                        plan = DbActivityPlan()
                    values = {"threshold": settings.DONOR_INDIVIDUAL_THRESHOLD, "since_roc": period.since_roc_year(),
                              "plan": plan}
                    if "revisit" in src.options:
                        values["revisit"] = revisit_ids(source)
                    if "orgs" in src.options:  # 名稱對統編的名冊（約十萬筆，逐筆讀，不一次載入物件）
                        orgs = Organization.objects.all()
                        if only_ubns:  # crawl --ubn：會員頁那類「名稱對組織」的段落也只留指定組織（LK-83）
                            orgs = orgs.filter(ubn__in=only_ubns)
                        values["orgs"] = orgs.values_list("ubn", "name").iterator(chunk_size=5000)
                    if "have" in src.options:  # 已經收過的財報（決算、會員財報備查後不會再變），不再下載
                        have = CrawlRecord.objects.filter(source=source)
                        if src.parser_version:  # 舊版規則解析的報告不算收過，重新下載再解析一次（LK-74）
                            have = have.filter(payload__parser__gte=src.parser_version)
                        if "list_urls" in src.options:  # 後來才設站別讀法的組織：之前用別的讀法收的檔不算收過，用新讀法重讀一次（LK-111：聯徵中心 4 份 0 筆）
                            have = have.exclude(stale_reader_q())
                        values["have"] = set(have.values_list("external_id", flat=True))
                        if "have_ubns" in src.options:  # 收過的檔記在哪些組織名下（LK-124：記錯組織的要能重抓改記）
                            owners: dict[str, set[str]] = {}
                            for ext, ubn in have.values_list("external_id", "ubn"):
                                owners.setdefault(ext, set()).add(ubn)
                            values["have_ubns"] = owners
                    if "have_hashes" in src.options:  # 收過的清冊檔內容（LK-236：平台把同一份檔重傳到別的年度）
                        payloads = CrawlRecord.objects.filter(source=source, kind=CrawlRecord.Kind.ANNUAL_LIST).values_list(
                            "payload", flat=True)
                        values["have_hashes"] = {h for p in payloads for h in (p.get("sha256"), p.get("signature")) if h}
                    if "orgs_city" in src.options:
                        values["orgs_city"] = Organization.objects.values_list("ubn", "name", "city").iterator(chunk_size=5000)
                    if "moenv_api_key" in src.options:
                        values["moenv_api_key"] = settings.MOENV_API_KEY
                    if "since_date" in src.options:
                        values["since_date"] = since_last_success(source)
                    if "listed" in src.options:
                        values["listed"] = [0]
                    if "stats" in src.options:  # 監察院案件（LK-173）：列表、候選、下載、對到幾案，寫進執行紀錄
                        values["stats"] = control_yuan.Stats()
                    if "skipped" in src.options:  # 讀不到、略過的檔（例：下載到機器人驗證頁），原因寫進執行紀錄（LK-109）
                        values["skipped"] = []
                    if "seen_regs" in src.options:
                        values.update(court_registration_options())
                    if "labor_docs" in src.options:
                        values["labor_docs"] = labor_docs(source.key)
                    if "list_urls" in src.options:  # 管理員登記的清冊網址（LK-111）
                        urls = DonorListUrl.objects.filter(active=True)
                        if only_ubns:
                            urls = urls.filter(organization__ubn__in=only_ubns)
                        values["list_urls"] = list(urls.order_by("id").values_list("organization__ubn", "url", "reader"))
                    if source.key == "orgsite":
                        values.update(orgsite_targets.options(source, only_ubns))
                    if source.key == "tpe_foundations":  # 讀財報數字跟官網財報同一套（LK-236）
                        values.update(orgsite_targets.read_options())
                    if source.key == "orgsite_mission":
                        values.update(mission_targets.options(source, only_ubns))
                    if source.key == "510_agencies":
                        values.update(five_ten_targets.options(source))
                    if source.key == "510_reports":
                        values.update(five_ten_targets.report_options())
                    if source.key == "orgsite_impact":
                        values.update(impact_targets.options(source, only_ubns))
                    if source.key == "orgsite_logo":
                        values.update(logo_targets.options(source, only_ubns))
                    if "website_needed" in src.options:  # 補官網（LK-121）：只替還沒有能爬的官網的組織找
                        values["website_needed"] = website_needed(only_ubns)
                        values["workers"] = settings.LOGO_WORKERS
                    if "bank_pages" in src.options:
                        values.update(bank_targets.options())
                    if source.key == "orgsite_partners":
                        values.update(partner_targets.options(source, only_ubns))
                    items = src.fetch(client, limit, **{k: values[k] for k in src.options})
                org_ubns = None
                if source.key in SOURCES and SOURCES[source.key].known_orgs_only:
                    org_ubns = set(Organization.objects.values_list("ubn", flat=True))
                for item in items:
                    run.fetched += 1
                    if org_ubns is not None and item.ubn not in org_ubns:
                        skipped += 1
                        continue
                    batch.append(item)
                    # 記進度的來源至少每分鐘存一次：程式中途被關掉（電腦重開、主機重啟），最多只白做一分鐘
                    if len(batch) >= BATCH or (plan is not None and time.monotonic() - last_store >= STORE_EVERY):
                        store()
                    if deadline is not None and time.monotonic() >= deadline:
                        run.note = f"到達每次最多 {source.max_minutes} 分鐘的上限先停，下次接著抓"
                        break
                run.status = CrawlRun.Status.SUCCESS
                stopped_early = bool(run.note) or (limit is not None and run.fetched >= limit)
                if "since_date" in values and values.get("listed") is not None and not stopped_early:
                    run.note = READ_ALL_NOTE  # 這次有讀完（沒被筆數或分鐘上限切斷），下次才只抓新的
                if values.get("listed") is not None:  # 只抓新的的來源：改看列表有沒有讀到東西
                    run.listed_cards = values["listed"][0]
            except Exception as exc:  # 抓到一半失敗：已抓到的照樣存，錯誤記進執行紀錄
                log.exception("crawl %s failed", source.key)
                run.status = CrawlRun.Status.FAILED
                run.error = f"{type(exc).__name__}: {exc}"[:2000]
            store()
            if skipped:
                run.note = "；".join(x for x in (run.note, f"跳過 {skipped} 筆（提案者不是收錄的組織）") if x)[:300]
            if values.get("stats") is not None:
                run.note = "；".join(x for x in (run.note, values["stats"].note()) if x)[:300]
            if values.get("unmatched"):  # 一起夢想的機構站上沒有這個統編（LK-270），給管理員看
                run.note = "；".join(x for x in (run.note, f"站上沒有 {len(values['unmatched'])} 家："
                                    + "、".join(values["unmatched"])) if x)[:300]
            if values.get("skipped"):
                run.note = "；".join(x for x in (run.note, "略過：" + "、".join(values["skipped"])) if x)[:300]
            if source.key in ("orgsite", "tpe_foundations") and (note := orgsite_targets.skipped_note(values)):
                run.note = "；".join(x for x in (run.note, note) if x)[:300]
            if client is not None and (note := drive.note(client)):  # 雲端硬碟下載了幾份、哪些下次再試（LK-337）
                run.note = "；".join(x for x in (run.note, note) if x)[:300]
            if source.key == "orgsite" and (note := orgsite_targets.to_read_note()):
                run.note = "；".join(x for x in (run.note, note) if x)[:300]
            if source.key == "einvoice_codes" and run.status == CrawlRun.Status.SUCCESS:
                # 只在捐贈碼清單上、組織表沒有的統編補建組織（LK-248）；清單讀完了才補，讀到一半失敗的不補
                stats, created = donation_code_orgs.add()
                touched.update(created)
                run.note = "；".join(x for x in (run.note, f"補建組織 {stats['created']} 個") if x)[:300]
            if source.key == "orgsite_impact" and (note := impact_targets.run_note(values)):
                run.note = "；".join(x for x in (run.note, note) if x)[:300]
            if note := bank_targets.run_note(values):
                run.note = "；".join(x for x in (run.note, note) if x)[:300]
            if source.key == "orgsite_partners" and (note := partner_targets.run_note(values)):
                run.note = "；".join(x for x in (run.note, note) if x)[:300]
            if source.key == "orgsite_logo" and run.status == CrawlRun.Status.SUCCESS and logo_targets.nothing_due(values):
                # 不存資料庫：給 crawl 指令判斷「抓到 0 筆是因為今天沒有該找的組織」，不發 0 筆警告（LK-300）
                run.nothing_due = True
                run.note = "；".join(x for x in (run.note, logo_targets.NOTHING_DUE_NOTE) if x)[:300]
            if plan is not None:
                run.note = "；".join(x for x in (run.note, progress.summary_text()) if x)[:300]
                run.listed_cards = plan.listed_count  # 不存資料庫：給 crawl 指令判斷「來源網站是不是改版了」
    finally:
        if hasattr(items, "close"):
            items.close()
        if own_client:
            client.close()
        recompute_ubns(touched)
        run.finished_at = timezone.now()
        run.save()
        source.last_run_at = run.finished_at
        source.save(update_fields=["last_run_at"])
    return run


# 只抓新的來源（環境部裁處，LK-36）：從上次成功的那天再往前推這麼多天，接住晚匯入的舊裁處
SINCE_LOOKBACK_DAYS = 120
READ_ALL_NOTE = "已讀完（下次只抓新的）"


def since_last_success(source: CrawlerSource):
    """上次成功抓取的日期往前推 SINCE_LOOKBACK_DAYS 天；從沒成功過回 None（全部回補）。"""
    last = (source.runs.filter(status=CrawlRun.Status.SUCCESS, note__contains=READ_ALL_NOTE)
            .order_by("-started_at").first())
    if last is None:
        return None
    return timezone.localtime(last.started_at).date() - timedelta(days=SINCE_LOOKBACK_DAYS)


def penalty_category(source_name: str, data: dict) -> str:
    """裁罰的類別（LK-36）：爬蟲在 data["category"] 寫明的為準；沒寫的，名稱含「勞動」算勞動法令（同 0015 回填），其餘公益勸募。"""
    category = data.get("category") or ""
    if category in Penalty.Category.values:
        return category
    return Penalty.Category.LABOR if "勞動" in source_name else Penalty.Category.FUNDRAISING


# 不影響揭露層級與分類的資料：存了不用重算
NO_SCORE_KINDS = {"court_reg", "logo", "cy_case", "care_eval"}  # 標誌（LK-68）、監察院案件（LK-173，不算裁罰）、兒少安置機構評鑑（LK-174）不影響指數與分類
# 對不到組織也照存、不算失敗的（法院公告 LK-31、兒少安置機構評鑑 LK-174）；跟名冊類不同的是有對到就掛在組織上
ORG_OPTIONAL_KINDS = {"court_reg", "care_eval"}


def stale_reader_q() -> Q:
    """清冊網址來源裡，組織設了站別讀法、這份檔卻不是用那個讀法讀的紀錄（LK-111）。
    例：聯徵中心的清冊 12-01 用通用讀法收進來 0 筆，12-05 設了 jcic 讀法；不排除的話會一直被當成收過、不再讀。"""
    q = Q(pk__in=[])
    for ubn, reader in DonorListUrl.objects.filter(active=True).exclude(reader="").values_list("organization__ubn", "reader"):
        q |= Q(ubn=ubn) & (Q(payload__reader__isnull=True) | ~Q(payload__reader=reader))
    return q


def court_registration_options() -> dict:
    """法院登記公告：已存過哪些（法院｜案號），回補完了沒。"""
    seen = {f"{c}|{n}" for c, n in CourtRegistration.objects.values_list("court", "case_no").iterator(chunk_size=5000)}
    oldest = CourtRegistration.objects.order_by("posted_on").values_list("posted_on", flat=True).first()
    return {"seen_regs": seen, "floor_reached": judicial.backfill_done(oldest)}


def labor_docs(key: str) -> set[str]:
    """別的勞動來源已收過的處分字號（LK-37）：臺北市總表與勞動部全國系統會列到同一張處分，先收到的算數，
    另一邊不再收（含退回的：管理員已經判過這張不是收錄的組織）。"""
    others = [k for k in (*(s.key for s in labor.SPECS), labor.MOL_KEY) if k != key]
    # 讀整份 payload 再取欄位：SQLite 用 payload__document_no 取值會把全是數字的字號（例「1150253854」）讀成整數
    payloads = (CrawlRecord.objects.filter(source__key__in=others, kind=CrawlRecord.Kind.PENALTY)
                .values_list("payload", flat=True).iterator(chunk_size=5000))
    return {str(d) for p in payloads if (d := (p or {}).get("document_no"))}


# 已收過的群眾集資專案：長期集資或結束未滿這麼多天的，列表上沒有也要回頭再看（記下結束時的金額）
REVISIT_DAYS = 14


def revisit_ids(source: CrawlerSource) -> list[str]:
    since = timezone.localdate() - timedelta(days=REVISIT_DAYS)
    return list(
        Project.objects.filter(source_name=record_source_name(source), channel=Project.Channel.CROWDFUNDING)
        .filter(Q(end_date__isnull=True) | Q(end_date__gte=since))
        .exclude(external_id="")
        .values_list("external_id", flat=True)
        .distinct()
    )


def recompute_ubns(ubns: set[str], chunk: int = 900) -> None:
    """資料有更新的組織：重算揭露層級、重新分類。SQLite 單一查詢的參數有上限，分批送。"""
    items = sorted(ubns)
    for i in range(0, len(items), chunk):
        orgs = Organization.objects.filter(ubn__in=items[i : i + chunk])
        scoring.recompute(orgs)
        categorize(orgs)


def _no_nul(value):
    """PostgreSQL 的文字與 JSONB 存不了 \u0000：網頁或 PDF 偶爾夾帶，整批存檔會失敗（prod 官網宗旨曾因此一筆都沒存進去）。"""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {k: _no_nul(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_no_nul(v) for v in value]
    return value


# 從公告主旨判讀出來的欄位：判讀規則改了會變，但還是同一則公告（LK-357）
_DERIVED_GIFT_FIELDS = ("subsidiary", "donor_name")


def _announcement_key(payload: dict, ubn: str) -> str:
    """重大訊息一則公告的識別：原文的欄位都一樣就是同一則，不管是用哪一版規則判讀子公司的。
    統編也算在內：以前對不到組織、現在對到了的，照舊當成新的收進來。"""
    raw = {k: v for k, v in payload.items() if k not in _DERIVED_GIFT_FIELDS}
    return f"gift:{ubn}:" + hashlib.sha256(json.dumps(raw, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _read_announcements(source: CrawlerSource) -> set[str]:
    """已經收過的公告。規則改了之後重讀舊公告，判讀結果跟以前不同也不能當成新的一則，
    不然母公司名下原本那筆還在、子公司名下又多一筆，金額就加倍；退回過的也不會再跑回審核清單。"""
    if source.key != MOPS_KEY:
        return set()
    return {_announcement_key(p, ubn) for p, ubn in CrawlRecord.objects.filter(source=source, kind=CrawlRecord.Kind.GIFT)
            .values_list("payload", "ubn").iterator(chunk_size=2000)}


def _store_batch(source: CrawlerSource, run: CrawlRun, batch: list[Item], known: set[str], touched: set[str]) -> None:
    fresh: list[CrawlRecord] = []
    for item in batch:
        h = item.content_hash(source.key)
        if h in known:
            continue
        if source.key == MOPS_KEY and item.kind == "gift":
            key = _announcement_key(_no_nul(item.payload()), item.ubn)
            if key in known:
                continue
            known.add(key)
        known.add(h)
        fresh.append(
            CrawlRecord(
                source=source, run=run, kind=item.kind, ubn=item.ubn, external_id=_no_nul(item.external_id),
                payload=_no_nul(item.payload()), source_url=_no_nul(item.source_url), content_hash=h,
            )
        )
    if not fresh:
        return
    CrawlRecord.objects.bulk_create(fresh, ignore_conflicts=True)
    saved = list(CrawlRecord.objects.filter(source=source, run=run, content_hash__in=[r.content_hash for r in fresh]))
    run.created += len(saved)
    src = SOURCES.get(source.key)
    if source.auto_approve and not (src and src.always_review):  # 監察院案件（LK-173）：一律待審核
        # 統編空白＝名稱對不上組織（LK-29 勞動局處分）：不上架，留在審核清單等管理員指定組織或退回
        matched = [r for r in saved if r.ubn or r.kind in NO_SCORE_KINDS or r.kind in ORGLESS_KINDS]  # 法院公告、名冊對不到也照存（LK-31、LK-32）
        matched = hold_failed_checks(matched)  # LK-61：程式／AI 讀的數字自己對帳，對不上的留給管理員
        ok, failed = apply_records(matched, CrawlRecord.Status.AUTO)
        run.applied += ok
        run.failed += failed
        matched_ids = {r.pk for r in matched}
        rejected = sum(out_of_scope.reject([r for r in saved if r.pk not in matched_ids]).values())  # LK-64 非收錄對象
        run.pending += len(saved) - len(matched) - rejected
        touched.update(r.ubn for r in matched if r.kind not in NO_SCORE_KINDS and r.kind not in ORGLESS_KINDS)  # 名冊、法院公告不影響指數與分類
    else:
        updates = _approved_updates(source, saved)
        if updates:
            ok, failed = apply_records(updates, CrawlRecord.Status.AUTO)
            run.applied += ok
            run.failed += failed
            touched.update(r.ubn for r in updates if r.kind not in ORGLESS_KINDS)
        run.pending += len(saved) - len(updates)
    run.save(update_fields=["fetched", "created", "applied", "pending", "failed"])


def hold_failed_checks(records: list[CrawlRecord]) -> list[CrawlRecord]:
    """自動檢查沒過的留在待審核、把原因寫進審核備註；什麼都沒讀到的直接略過（退回）。回傳可以直接上架的。

    財報一個數字都沒讀到、但有報告檔連結：照常上架成「只有報告連結」的年度（LK-280）。
    LK-71 定了「有財報檔就算有公開」，讀不讀得出數字是本站的事，不能因此把組織公開的報告丟掉。"""
    ready, held = [], []
    for r, problems in zip(records, batch_problems(records)):
        if not problems or (nothing_to_show(problems) and r.kind == CrawlRecord.Kind.FINANCIAL
                            and (r.payload or {}).get("document_url")):
            ready.append(r)
            continue
        if nothing_to_show(problems):
            r.status = CrawlRecord.Status.REJECTED
            r.review_note = f"自動略過：{problems[0]}"
        else:
            r.review_note = ("自動檢查沒過：" + "；".join(problems))[:300]
        held.append(r)
    if held:
        CrawlRecord.objects.bulk_update(held, ["status", "review_note"], batch_size=500)
    return ready


def _approved_updates(source: CrawlerSource, saved: list[CrawlRecord]) -> list[CrawlRecord]:
    """來源設了 update_approved：同一筆（同類型、同編號、同統編）已核准過的，新版本直接上架。"""
    src = SOURCES.get(source.key)
    if not (src and src.update_approved):
        return []
    ids = {r.external_id for r in saved if r.external_id}
    done = set(
        CrawlRecord.objects.filter(
            source=source, external_id__in=ids,
            status__in=[CrawlRecord.Status.APPROVED, CrawlRecord.Status.AUTO],
        ).values_list("kind", "external_id", "ubn")
    )
    return [r for r in saved if (r.kind, r.external_id, r.ubn) in done]


@transaction.atomic
def apply_records(records: list[CrawlRecord], status: str, user=None) -> tuple[int, int]:
    """把紀錄寫進組織資料；回傳（成功筆數, 失敗筆數）。失敗的保持原狀態並寫備註。
    揭露層級不在這裡逐筆重算：呼叫的人寫完後用 recompute_ubns 一次算。"""
    with suspend_scoring():
        return _apply_records(records, status, user)


def _apply_records(records: list[CrawlRecord], status: str, user) -> tuple[int, int]:
    records = sorted(records, key=lambda r: KIND_ORDER[r.kind])
    sources = {r.source_id: r.source for r in records}
    # 對不上組織、管理員在「對應組織」指定了的：用指定的組織的統編上架
    assigned = Organization.objects.in_bulk({r.organization_id for r in records if not r.ubn and r.organization_id})
    for rec in records:
        if not rec.ubn and rec.organization_id in assigned:
            rec.ubn = assigned[rec.organization_id].ubn
    orgs = _apply_org_records([r for r in records if r.kind == "org"], sources)
    for ubn, org in Organization.objects.in_bulk(
        {r.ubn for r in records} - set(orgs), field_name="ubn"
    ).items():
        orgs[ubn] = org

    now = timezone.now()
    ok = failed = 0
    for rec in records:
        org = orgs.get(rec.ubn) if rec.ubn else None
        if rec.kind in ORG_OPTIONAL_KINDS or rec.kind in ORGLESS_KINDS:  # 對不到組織也照存（法院公告 LK-31、名冊 LK-32），不算失敗
            if rec.kind == "court_reg":
                _apply_court_registration(rec, org, record_source_name(sources[rec.source_id]))
            elif rec.kind == "care_eval":
                _apply_care_evaluation(rec, org, record_source_name(sources[rec.source_id]))
            elif rec.kind == "relief":
                _apply_relief(rec, record_source_name(sources[rec.source_id]))
            else:
                _apply_registry(rec, org, record_source_name(sources[rec.source_id]))
            rec.organization = org
            rec.status = status
            rec.reviewed_at = now
            rec.reviewed_by = user
            ok += 1
        elif not rec.ubn:
            rec.review_note = "名稱對不上組織：先在「對應組織」指定是哪個組織再核准；不是收錄的組織就退回"
            failed += 1
        elif rec.kind == "cy_case" and (rec.payload or {}).get("event_category") not in ControlYuanCase.EventCategory.values:
            rec.review_note = "監察院案件要先在審核頁挑「事件類別」再核准（不是事件發生地就退回）"
            failed += 1
        elif org is None:
            rec.review_note = "找不到這個統一編號的組織，請先核准該組織的基本資料"
            failed += 1
        else:
            if rec.kind != "org":
                _apply_child(rec, org, record_source_name(sources[rec.source_id]))
            rec.organization = org
            rec.status = status
            rec.reviewed_at = now
            rec.reviewed_by = user
            ok += 1
    # 分批：一次幾千筆塞進同一條 UPDATE，資料庫要逐筆比對 CASE，後台整批核准會跑好幾分鐘而逾時（LK-61）
    CrawlRecord.objects.bulk_update(
        records, ["ubn", "organization", "status", "reviewed_at", "reviewed_by", "review_note"], batch_size=500
    )
    return ok, failed


def _apply_org_records(records: list[CrawlRecord], sources: dict) -> dict[str, Organization]:
    if not records:
        return {}
    existing = Organization.objects.in_bulk({r.ubn for r in records}, field_name="ubn")
    created: dict[str, Organization] = {}
    changed: dict[str, Organization] = {}
    former_names: dict[int, set[str]] = {}  # 申請收錄的組織被政府名冊改名（LK-224）：舊名稱留成別名
    for rec in records:
        data = rec.payload
        link = {"name": record_source_name(sources[rec.source_id]), "url": rec.source_url}
        org = existing.get(rec.ubn) or created.get(rec.ubn)
        if org is None:
            fields = {f: str(data.get(f) or "").strip() for f in CRAWLABLE_FIELDS if data.get(f)}
            org = Organization(ubn=rec.ubn, source_links=[link], **fields)
            if not org.name:
                continue
            created[rec.ubn] = org
            continue
        dirty = False
        old_name = org.name
        for f in CRAWLABLE_FIELDS:
            value = str(data.get(f) or "").strip()
            if value and f not in (org.locked_fields or []) and getattr(org, f) != value:
                setattr(org, f, value)
                dirty = True
        links = _merge_source_links(org.source_links or [], link)
        if org.pk and org.name != old_name and _self_applied(links):
            former_names.setdefault(org.pk, set()).add(old_name)
        if links != org.source_links:
            org.source_links = links
            dirty = True
        if dirty and org.pk:
            org.updated_at = timezone.now()
            changed[rec.ubn] = org
    if created:
        Organization.objects.bulk_create(list(created.values()), ignore_conflicts=True)
    if changed:
        Organization.objects.bulk_update(list(changed.values()), [*CRAWLABLE_FIELDS, "source_links", "updated_at"], batch_size=500)
    if former_names:
        _add_former_name_aliases(former_names, {o.pk: o.name for o in changed.values()})
    return Organization.objects.in_bulk({r.ubn for r in records}, field_name="ubn")


def _is_self_applied(link: dict) -> bool:
    """申請收錄核准時寫的來源（LK-222）：「組織自行申請（管理員 YYYY-MM-DD 核對）」與「組織自行申請－佐證 N」。"""
    return (link.get("name") or "").startswith(OrgApplication.SOURCE_NAME)


def _self_applied(links: list[dict]) -> bool:
    return any(_is_self_applied(l) for l in links)


def _merge_source_links(links: list[dict], link: dict) -> list[dict]:
    """同名來源換成這次的；申請收錄那幾筆（LK-224）一律排最後、彼此順序不變：政府來源排前面，
    揭露指數（scoring）與組織頁拿第一個有名稱的當基本資料出處。"""
    merged = [l for l in links if l.get("name") != link["name"]] + [link]
    return [l for l in merged if not _is_self_applied(l)] + [l for l in merged if _is_self_applied(l)]


def _add_former_name_aliases(former: dict[int, set[str]], current: dict[int, str]) -> None:
    """申請時填的名稱被政府名冊改掉：舊名稱加成別名，搜尋原名照樣找得到。別名欄位放不下（超過 50 字）的不加。"""
    max_len = OrgAlias._meta.get_field("name").max_length
    aliases = [
        OrgAlias(organization_id=pk, name=name, source=OrgAlias.Source.FORMER_NAME)
        for pk, names in former.items() for name in names
        if name and len(name) <= max_len and name != current.get(pk)
    ]
    OrgAlias.objects.bulk_create(aliases, ignore_conflicts=True)


def _date(value) -> date | None:
    return date.fromisoformat(value) if value else None


def _same_as_mohw(org: Organization, name: str, values: dict) -> bool:
    """衛福部系統裡已有的同一檔（核准機關空白）：衛福部也收了一部分地方許可（北市社團字、中市社團字…），
    許可文號號碼相同就是同一檔；文號對不上時，同起迄日期、名稱相同（去掉空白與引號比）也算。"""
    mohw = Project.objects.filter(organization=org, authority="", channel=Project.Channel.PERMIT)
    if (m := re.search(r"\d{9,12}", values.get("permit_no") or "")) and mohw.filter(permit_no__contains=m.group(0)).exists():
        return True
    start, end = values.get("start_date"), values.get("end_date")
    if not (start and end):
        return False
    key, raised = _activity_key(name), values.get("raised")
    for other, other_raised in mohw.filter(start_date=start, end_date=end).values_list("name", "raised"):
        other_key = _activity_key(other)
        if key == other_key or (min(len(key), len(other_key)) >= 4 and (key in other_key or other_key in key)):
            return True
        if raised and raised == other_raised:  # 同期間、同實募金額：衛福部改過文號或活動名稱的同一檔
            return True
    return False


def _activity_key(name: str) -> str:
    """比對活動名稱用：去掉開頭的年度（「114年度」「2025」）、標點與空白，臺→台、英文小寫。"""
    name = re.sub(r"^\s*(?:\d{2,4}\s*年度?|\d{4})", "", (name or "").replace("臺", "台"))
    return re.sub(r"[^0-9A-Za-z一-鿿]", "", name).lower()


def _apply_child(rec: CrawlRecord, org: Organization, source_name: str) -> None:
    d = rec.payload
    if rec.kind == "annual":
        AnnualFundraising.objects.update_or_create(
            organization=org, year=d["year"], source_name=source_name,
            defaults={"raised": d.get("raised") or 0, "target": d.get("target") or 0, "source_url": rec.source_url},
        )
    elif rec.kind == "project":
        # 團體頁與活動頁各有一部分欄位：只寫有值的，不拿空值蓋掉另一頁抓到的
        values = {f: (_date(d.get(f)) if f in DATE_FIELDS else d.get(f)) for f in PROJECT_FIELDS}
        values = {f: v for f, v in values.items() if v not in (None, "")}
        if values.get("channel") == Project.Channel.CROWDFUNDING:
            # LK-346：群眾集資的專案會改型態，頁面寫明的才清掉舊值；單純沒讀到的照樣留著
            if d.get("long_term"):
                values["end_date"] = None  # 改成長期集資，沒有結束日
            if values.get("monthly_raised") is not None:
                values["target"] = None  # 有定期定額的，目標是每月的，不能留著以前的總目標
        if values.get("authority") and _same_as_mohw(org, d["name"], values):
            # LK-170：地方核准的活動跟衛福部的同組織、同期間、同名＝同一檔，只留衛福部那筆
            Project.objects.filter(organization=org, source_name=source_name, external_id=rec.external_id).delete()
            rec.review_note = "跟衛福部的勸募活動重複（同組織、同期間、同名），只留衛福部那筆"
            return
        project, created = Project.objects.get_or_create(
            organization=org, source_name=source_name, external_id=rec.external_id,
            defaults={"name": d["name"][:300], "source_url": rec.source_url, **values},
        )
        if not created:
            for f, v in values.items():
                setattr(project, f, v)
            project.name = d["name"][:300]
            project.save()
        if not project.authority and (m := re.search(r"\d{9,12}", project.permit_no or "")):
            # 衛福部後來才收的地方許可（LK-170）：先存過的地方那筆拿掉，只留衛福部的
            Project.objects.filter(organization=org, permit_no__contains=m.group(0)).exclude(authority="").delete()
    elif rec.kind == "penalty":
        # 團體頁的裁處卡片欄位少、違規公告的完整：同一筆（同編號）只補有值的欄位，不拿空值蓋掉
        values = {
            "decided_on": _date(d.get("decided_on")),
            "authority": d.get("authority", ""),
            "document_no": (d.get("document_no") or "")[:200],
            "content": d.get("content", ""),
            "fine_text": (d.get("fine_text") or "")[:300],
            "reason": d.get("reason", ""),
            "law": (d.get("law") or "")[:300],
            "category": penalty_category(source_name, d),
        }
        values = {k: v for k, v in values.items() if v not in (None, "")}
        penalty, created = Penalty.objects.get_or_create(
            organization=org, source_name=source_name, external_id=rec.external_id,
            defaults={"source_url": rec.source_url, **values},
        )
        if not created:
            for k, v in values.items():
                setattr(penalty, k, v)
            if "violationDetails" in rec.source_url:
                penalty.source_url = rec.source_url
            penalty.save()
    elif rec.kind == "grant":
        Grant.objects.update_or_create(
            source_name=source_name, external_id=rec.external_id,
            defaults={
                "organization": org, "source_url": rec.source_url, "year": d["year"], "quarter": d.get("quarter") or 4,
                "agency": (d.get("agency") or "")[:100], "county": (d.get("county") or "")[:20],
                "recipient": (d.get("recipient") or "")[:300], "facility": (d.get("facility") or "")[:200],
                "purpose": (d.get("purpose") or "")[:500], "approved_on": _date(d.get("approved_on")),
                "amount": d.get("amount") or 0,
            },
        )
    elif rec.kind == "donor_list":
        _apply_donor_list(rec, org, source_name)
    elif rec.kind == "document":
        _apply_document(d, org, source_name)
    elif rec.kind == "financial":
        _apply_financial(rec, org, source_name)
    elif rec.kind == "annual_list":
        _apply_annual_donor_list(rec, org, source_name)
    elif rec.kind == "gift":
        _apply_gift(rec, org, source_name)
    elif rec.kind == "monthly_donations":
        _apply_monthly_donations(rec, org, source_name)
    elif rec.kind == "mission":
        _apply_mission(rec, org, source_name)
    elif rec.kind == "impact":
        _apply_impact(rec, org, source_name)
    elif rec.kind == "logo":
        _apply_logo(rec, org)
    elif rec.kind == "website":
        _apply_website(rec, org)
    elif rec.kind == "partner":
        _apply_partner(rec, org, source_name)
    elif rec.kind == "cy_case":
        _apply_cy_case(rec, org, source_name)
    elif rec.kind == "agency_report":
        AgencyReport.objects.update_or_create(  # 隱藏是管理員設的，重抓不動它
            organization=org, year=d["year"], month=d["month"],
            defaults={**{f: d.get(f) for f in ("raised", "topped_up", "spent", "balance", "total_balance")},
                      "url": rec.source_url, "source_name": source_name},
        )


REPORT_KINDS = (OrgDocument.Kind.ANNUAL, OrgDocument.Kind.WORK)


def _apply_document(d: dict, org: Organization, source_name: str) -> None:
    """報告文件；財報與工作報告的合訂本（LK-122）存成財務報告、勾「也是年報／工作報告」：
    標題看得出合訂，或同一份檔案一邊說是財報、一邊說是年報／工作報告（例：組織在工具包說這份財報也是工作報告，LK-106）。"""
    url, kind, title = d["url"][:1000], d["doc_kind"], (d.get("title") or "")[:200]
    existing = OrgDocument.objects.filter(organization=org, url=url).first()
    if existing is None and (file_id := orgsite.drive_id(url)):
        # 同一個雲端檔案、網址寫法不同（?usp=sharing、人工補的 /view，LK-206）：更新那一筆、網址改成這次的寫法
        existing = next((x for x in OrgDocument.objects.filter(organization=org, url__contains=file_id)
                         if orgsite.drive_id(x.url) == file_id), None)
    elif existing is None and "?" not in url:
        # 網頁形式的報告只差結尾斜線（人工補的 ocf.tw/p/2024/、爬到的 /p/2024）也是同一份
        existing = OrgDocument.objects.filter(organization=org, url=url[:-1] if url.endswith("/") else url + "/").first()
    also = kind == OrgDocument.Kind.FINANCIAL and orgsite.also_report(title)
    if existing is not None:
        kinds = {existing.kind, kind}
        if OrgDocument.Kind.FINANCIAL in kinds and kinds & set(REPORT_KINDS):
            kind, also = OrgDocument.Kind.FINANCIAL, True
        elif existing.also_report and kind == OrgDocument.Kind.FINANCIAL:
            also = True  # 合過的不會因為下次爬到同一份財報又拆掉
    defaults = {"year": d["year"], "kind": kind, "title": title, "also_report": also,
                "found_on": (d.get("found_on") or "")[:1000], "source_name": source_name}
    if d.get("series"):  # 每月報告的系列與月份（LK-287）：一般報告不帶，不會清掉管理員設的
        defaults["series"], defaults["month"] = d["series"][:100], d.get("month")
    if d.get("file_url"):  # 讀數字用的檔案網址（LK-218）：這次沒找到不清掉（可能只是那頁暫時連不上）
        defaults["file_url"] = d["file_url"][:1000]
    if existing is not None and existing.url != url:
        OrgDocument.objects.filter(pk=existing.pk).update(url=url, **defaults)
        return
    OrgDocument.objects.update_or_create(organization=org, url=url, defaults=defaults)


def _gift_donor(d: dict) -> Donor:
    """企業捐贈公告的捐款者（LK-49）：重大訊息用公司代號對上市櫃公司全名與統編（LK-39 的公司資料），
    代子公司公告的用子公司名稱；保險業用捐贈情形表那家公司的名稱與統編。都建成企業捐款人。"""
    name, ubn = d.get("donor_name") or "", d.get("donor_ubn") or ""
    if d.get("company_code") and not d.get("subsidiary"):
        company = (CompanyESG.objects.filter(code=d["company_code"]).order_by("-report_year")
                   .values_list("name", "ubn").first())
        if company:
            name, ubn = company[0] or name, company[1] or ubn
    if ubn:  # 同一家公司在別的清冊用過別的寫法：統編對得到就用那一位
        same = Donor.objects.filter(ubn=ubn, kind=Donor.Kind.COMPANY).order_by("id").first()
        if same:
            return same
    if d.get("subsidiary") and not ubn and (full := _full_name_company(name)):
        return full
    donor = _donors_for([{"name": name, "kind": Donor.Kind.COMPANY}])[donor_names.identity_key(name)[:200]]
    if ubn and not donor.ubn:
        donor.ubn = ubn
        donor.save(update_fields=["ubn"])
    return donor


def _full_name_company(name: str) -> Donor | None:
    """母公司代子公司公告時只寫簡稱（「範例人壽」）：剛好有一家全名（「範例人壽保險股份有限公司」）而且有統編的，就用那一家，
    不另外建一位（LK-357，開關打開後才用）。名稱已經寫「公司」的、已經有這位捐款人或別名的照原本的走。"""
    if not name or "公司" in name or not DedupeSwitch.is_on():
        return None
    key = donor_names.identity_key(name)[:200]
    if Donor.objects.filter(name_key=key).exists() or DonorAlias.objects.filter(name_key=key).exists():
        return None
    found = Donor.objects.filter(
        kind=Donor.Kind.COMPANY, name_key__in=[f"{key}股份有限公司", f"{key}保險股份有限公司"],
    ).exclude(ubn="")
    return found[0] if len(found) == 1 else None


def _fill_subsidiary(rec: CrawlRecord) -> None:
    """還沒上架過的舊公告（審核清單裡的），上架時用現在的規則補認子公司（LK-357）。上架過的照當時的，不改。"""
    d = rec.payload
    if rec.status != CrawlRecord.Status.PENDING or not d.get("company_code") or d.get("subsidiary"):
        return
    if name := corporate_gifts.subsidiary_name(d.get("subject") or ""):
        rec.payload = {**d, "subsidiary": name, "donor_name": name[:200]}
        if rec.pk:
            CrawlRecord.objects.filter(pk=rec.pk).update(payload=rec.payload)


def _under_old_rule(rec: CrawlRecord, org: Organization, on: date | None, source_name: str) -> Donation | None:
    """同一則公告以前用舊規則認成別人（多半是認不得子公司、算在母公司名下），而且那筆還在：回那一筆（LK-357）。
    公告更正重發、內容差幾個字時會走到這裡；人決定要不要改到子公司，這裡不搬、也不再記一筆。
    母公司自己另外公告的捐款（主旨不是代那家子公司）不算。"""
    d = rec.payload
    me = donor_names.identity_key(d["subsidiary"])
    olds = CrawlRecord.objects.filter(
        source_id=rec.source_id, kind=CrawlRecord.Kind.GIFT, organization=org,
        status__in=[CrawlRecord.Status.AUTO, CrawlRecord.Status.APPROVED],
        payload__company_code=d["company_code"],
    ).exclude(pk=rec.pk)
    for old in olds:
        p = old.payload
        if (_date(p.get("donated_on")) != on or p.get("amount") != d.get("amount")
                or p.get("amount_text") != d.get("amount_text")
                or donor_names.identity_key(p.get("subsidiary") or "") == me
                or donor_names.identity_key(corporate_gifts.subsidiary_name(p.get("subject") or "")) != me):
            continue
        found = Donation.objects.filter(
            organization=org, donor=_gift_donor(p), donated_on=on, amount=p.get("amount") or 0, source_name=source_name,
        ).first()
        if found is not None:
            return found
    return None


def _apply_gift(rec: CrawlRecord, org: Organization, source_name: str) -> None:
    """一則企業捐贈公告＝一筆捐款（LK-49）。同捐款者、同受捐組織、同日期、同金額已經有一筆（別的來源先收到、
    或同一則換了寫法重發）就不再建；金額讀不出確定數字的存 0、原文進 amount_note，不算進加總（口徑見 tickets/LK-49）。"""
    _fill_subsidiary(rec)
    d = rec.payload
    donor = _gift_donor(d)
    on = _date(d.get("donated_on"))
    amount = d.get("amount") or 0
    note = "" if d.get("amount") else (d.get("amount_text") or "未列金額")[:100]
    # 人看過公告決定的更正（LK-357）：改到實際捐款人名下，或不計入。重讀同一則公告照樣套用
    fix = corrections.find_for_gift(org_id=org.id, donor_id=donor.id, on=on, amount=amount, source_name=source_name)
    if fix is not None and fix.to_donor is not None:
        donor = fix.to_donor
    # 同一份表上同一天、同一對象、同金額列兩次＝兩筆真的捐款（爬蟲給第二筆的編號加「-2」）：各自保留；
    # 第一筆不帶序號，才能跟別的來源的同一筆對上
    seq = m.group(1) if (m := re.search(r"-(\d+)$", rec.external_id or "")) else ""
    key = f"{donor.id}|{org.id}|{on.isoformat() if on else ''}|{amount or note}{'#' + seq if seq else ''}"[:60]
    if d.get("donation_key"):
        # 沒有逐筆日期、只有期間的（銀行揭露，LK-112）：同一期同一對象＝同一筆，累計數字或「截至」日期更新時蓋掉舊的
        key = f"p|{donor.id}|{org.id}|{d['donation_key']}"[:60]
        start, end = _date(d.get("period_start")), _date(d.get("period_end"))
        if amount and start and end:  # 別的來源（重大訊息）在這段期間收過同捐款者、同組織、同金額的：同一筆，不重複算
            other = (Donation.objects.filter(organization=org, donor=donor, amount=amount, donated_on__range=(start, end))
                     .exclude(source_name=source_name).first())
            if other is not None:
                rec.review_note = f"同一筆捐款已經從「{other.source_name}」收過，沒有重複記"
                return
    values = {
        "donor": donor, "donor_name": donor.name[:200], "amount": amount, "amount_note": note, "donated_on": on,
        "purpose": (d.get("purpose") or "")[:200], "source_name": source_name, "source_url": rec.source_url,
    }
    if d.get("year"):  # 國營事業的表有年度（LK-109）：「近 5 年」看年度
        values["year"] = d["year"]
    existing = Donation.objects.filter(organization=org, external_id=key).first()
    if existing is None and d.get("subsidiary") and d.get("company_code") and (
            old := _under_old_rule(rec, org, on, source_name)) is not None:
        rec.review_note = f"同一則公告之前算在「{old.donor.name}」名下，沒有再記一筆；要改到「{donor.name}」請用後台〈捐款更正〉"[:300]
        return
    if existing is None:
        excluded = fix is not None and fix.to_donor is None
        Donation.objects.create(organization=org, external_id=key, duplicate=excluded, **values)
        changed = True
    elif existing.source_name == source_name:
        changed = any(getattr(existing, k) != v for k, v in values.items())
        for k, v in values.items():
            setattr(existing, k, v)
        existing.save()
    else:
        rec.review_note = f"同一筆捐款已經從「{existing.source_name}」收過，沒有重複記"
        changed = False
    if changed and DedupeSwitch.is_on():  # 別的來源可能已經有同一筆（LK-357）
        annual_lists.mark_duplicates({org.id})


def _fingerprint(model, *fields: str) -> tuple:
    """名冊指紋（LK-355）：筆數、最大編號、每一筆指定欄位的雜湊加總。新增、刪除、改到任何一個指定欄位都會變。

    原本的快取只看筆數：組織改名、或一筆刪掉又新增一筆（筆數剛好一樣）時，會繼續拿舊名冊去比對。
    PostgreSQL 在資料庫裡算（掃一次表，不把十萬筆名稱搬出來）；其他資料庫（本機沒設 DATABASE_URL 時的 SQLite，資料量小）讀出來算。
    加總跟讀到的順序無關，所以不用排序。"""
    meta = model._meta
    if connection.vendor == "postgresql":
        qn = connection.ops.quote_name
        text = " || chr(31) || ".join(f"coalesce({qn(meta.get_field(f).column)}::text, '')" for f in fields)
        with connection.cursor() as cur:
            cur.execute(
                f"SELECT count(*), coalesce(max({qn(meta.pk.column)}), 0), coalesce(sum(hashtext({text})::bigint), 0)"
                f" FROM {qn(meta.db_table)}"
            )
            n, top, total = cur.fetchone()
        return n, top, int(total)
    n = top = total = 0
    for pk, *values in model.objects.values_list("pk", *fields).iterator(chunk_size=5000):
        n, top = n + 1, max(top, pk)
        total += zlib.crc32("\x1f".join("" if v is None else str(v) for v in values).encode("utf-8"))
    return n, top, total


_esg_cache: dict[str, tuple[tuple, dict[str, str]]] = {}


def _esg_ubns() -> dict[str, str]:
    """上市櫃公司名冊（LK-39）：比對用名稱 → 統編。名冊內容變了才重建（LK-355：原本只看公司數）。"""
    n = _fingerprint(CompanyESG, "name", "ubn", "report_year")
    cached = _esg_cache.get("esg")
    if cached is None or cached[0] != n:
        names: dict[str, str] = {}
        for name, ubn in CompanyESG.objects.exclude(ubn="").order_by("report_year").values_list("name", "ubn"):
            names[donor_names.identity_key(name)[:200]] = ubn  # 新年度的蓋掉舊的
        cached = _esg_cache["esg"] = (n, names)
    return cached[1]


def _relief_donor(d: dict) -> Donor:
    """賑災專戶清冊上的法人（LK-113）→ 捐款人。統編的來源依序：名稱後面寫的統編、上市櫃公司名冊（LK-39）同名的、
    站上組織（含營業稅籍名冊補進來的財團法人，LK-62）同名的；統編對得到既有捐款人就用那一位，否則用名稱對（台／臺、(股) 不同也算同一位），
    都沒有才新建（企業或團體）。"""
    name, ubn = d.get("donor_name") or "", d.get("donor_ubn") or ""
    key = donor_names.identity_key(name)[:200]
    kind = Donor.Kind.GROUP if d.get("donor_kind") == "group" else Donor.Kind.COMPANY
    if not ubn:
        ubn = _esg_ubns().get(key, "")
    if not ubn and kind == Donor.Kind.GROUP and (hit := org_matcher(loose_prefix=False).match(name)):
        ubn = hit[0]
    if ubn:
        same = Donor.objects.filter(ubn=ubn, kind__in=Donor.PUBLIC_KINDS).order_by("id").first()
        if same:
            return same
    donor = _donors_for([{"name": name, "kind": kind}])[key]
    if ubn and not donor.ubn:
        donor.ubn = ubn
        donor.save(update_fields=["ubn"])
    return donor


def _apply_cy_case(rec: CrawlRecord, org: Organization, source_name: str) -> None:
    """監察院案件（LK-173）：管理員核准（已挑事件類別）→ 組織頁「監察院案件」一筆。同組織同案號的再核准就更新。
    不是裁罰：不建 Penalty，也不影響揭露層級（cy_case 在 NO_SCORE_KINDS）。"""
    d = rec.payload
    types = ControlYuanCase.CaseType.values
    ControlYuanCase.objects.update_or_create(
        organization=org, case_no=(d.get("case_no") or "")[:40],
        defaults={
            "case_type": d.get("case_type") if d.get("case_type") in types else ControlYuanCase.CaseType.INVESTIGATION,
            "decided_on": _date(d.get("decided_on")),
            "respondent": (d.get("respondent") or "")[:200],
            "event_category": d["event_category"],
            "facility_name": (d.get("org_name") or "")[:200],
            "mention": ControlYuanCase.Mention.BODY if d.get("location") == "body" else ControlYuanCase.Mention.SUMMARY,
            "pdf_url": d.get("pdf_url") or "",
            "page_url": d.get("page_url") or "",
            "status": ControlYuanCase.Status.PUBLISHED,
            "source_name": source_name,
            "reviewed_at": timezone.now(),
        },
    )


def _apply_relief(rec: CrawlRecord, source_name: str) -> None:
    """一列賑災專戶的法人捐款＝一筆災害捐款（LK-113）。只進 DisasterDonation：不建 Donation、不掛組織，
    所以企業捐款總額、排名、組織頁都不受影響。同來源同編號的再抓到就更新。"""
    d = rec.payload
    donor = _relief_donor(d)
    DisasterDonation.objects.update_or_create(
        source_name=source_name, external_id=rec.external_id,
        defaults={"donor": donor, "donor_name": (d.get("donor_name") or "")[:200], "campaign": (d.get("campaign") or "")[:100],
                  "recipient": (d.get("recipient") or "")[:100], "amount": d.get("amount") or 0,
                  "donated_on": _date(d.get("donated_on")), "source_url": rec.source_url},
    )


MISSION_RANK = {OrgMission.Origin.REGISTRY: 3, OrgMission.Origin.TWNPOS: 2, OrgMission.Origin.WEBSITE: 1,
                OrgMission.Origin.FIVE_TEN: 0}


def _apply_mission(rec: CrawlRecord, org: Organization, source_name: str) -> None:
    """組織理念（LK-54／LK-65）：一個組織一筆。管理員改過（locked）的不動；名冊 > 會員頁 > 官網，
    前面來源的不被後面的蓋掉。順便帶來的官方網站只補組織目前空白的官網。"""
    d = rec.payload
    notes = []
    website = clean_website(d.get("website"))
    # 管理員清空並鎖定的（官網被別人拿走）不能補回去（LK-317）
    if website and not org.website and "website" not in (org.locked_fields or []):
        org.website = website
        org.save(update_fields=["website"])
        notes.append("補上官網")
    if not (d.get("text") and d.get("summary")):
        rec.review_note = "、".join(notes) or "沒有新的介紹"
        return
    origin = d.get("origin") if d.get("origin") in OrgMission.Origin.values else OrgMission.Origin.WEBSITE
    existing = OrgMission.objects.filter(organization=org).first()
    if existing and existing.locked:
        rec.review_note = "、".join(notes + ["這個組織的理念管理員改過，沒有覆蓋"])
        return
    # 一起夢想的介紹（LK-270）只補前台還沒有介紹的：前面來源只取了原文第一句、沒顯示的，讓它先補上；之後整理過照樣蓋回來
    fills_blank = origin == OrgMission.Origin.FIVE_TEN and not org_mission.shown(existing)
    if existing and not fills_blank and MISSION_RANK.get(existing.origin, 0) > MISSION_RANK[origin]:
        rec.review_note = "、".join(notes + [f"已有{existing.get_origin_display()}的介紹，沒有覆蓋"])
        return
    method = d.get("summary_method")
    if method not in OrgMission.Method.values:
        method = OrgMission.Method.FIRST_SENTENCE
    intro = "\n".join(str(x).strip() for x in (d.get("intro") or []) if str(x).strip())
    OrgMission.objects.update_or_create(
        organization=org,
        defaults={"text": d.get("text") or "", "summary": (d.get("summary") or "")[:80], "intro": intro,
                  "summary_method": method, "origin": origin,
                  "source_name": (d.get("source_name") or source_name)[:100],
                  "source_url": (d.get("page_url") or rec.source_url)[:1000],
                  "fetched_on": rec.created_at.date() if rec.created_at else timezone.now().date()},
    )
    # 理念原文裡「（以下簡稱 X）」的 X 補成搜尋用的別名（LK-142）
    org_aliases.sync_from_mission(org, d.get("text") or "")


def website_needed(only: list[str] | None = None) -> set[str]:
    """還沒有能爬的官網的組織（空白、或只有臉書這類社群頁）；管理員改過官網的不算。
    只替營運中的找：已註銷、撤銷、歇業的組織找官網沒有意義（LK-219 條件確認，使用者 2026-12-06）。"""
    qs = Organization.objects.filter(status=Organization.Status.ACTIVE)
    if only:
        qs = qs.filter(ubn__in=only)
    out = set()
    for ubn, website, locked in qs.values_list("ubn", "website", "locked_fields").iterator(chunk_size=5000):
        if "website" in (locked or []):
            continue
        if not website or not orgsite_is_crawlable(website):
            out.add(ubn)
    return out


def _apply_website(rec: CrawlRecord, org: Organization) -> None:
    """公開名冊上的官網（LK-121）：爬蟲已經連上去確認首頁寫著組織名稱。只補「還沒有能爬的官網」的組織
    （空白、或只有臉書這類社群頁）；管理員改過官網的（locked_fields）不動，已有官網的不換。"""
    website = clean_website(rec.payload.get("website"))
    if not website:
        rec.review_note = "網址不完整"
    elif "website" in (org.locked_fields or []):
        rec.review_note = "管理員改過官網，沒有覆蓋"
    elif org.website and orgsite_is_crawlable(org.website):
        rec.review_note = "已經有官網，沒有換"
    else:
        org.website = website
        org.save(update_fields=["website"])


def _apply_logo(rec: CrawlRecord, org: Organization) -> None:
    """組織標誌（LK-68）：一個組織一筆。管理員換過圖、標成「不再抓取」的不動；下架的照樣換圖但維持下架。
    縮圖寫進 OrgLogo 之後，紀錄裡的圖片資料清掉（只留雜湊與網址），審核表才不會越存越大。"""
    d = rec.payload
    existing = OrgLogo.objects.filter(organization=org).first()
    if existing and (existing.manual or existing.status == OrgLogo.Status.BLOCKED):
        rec.review_note = "管理員換過圖或標成不再抓取，沒有覆蓋"
    else:
        try:
            data = base64.b64decode(d.get("image_b64") or "", validate=True)
        except ValueError:
            data = b""
        if not data:
            rec.review_note = "沒有圖片資料"
            return
        page_url = (d.get("page_url") or rec.source_url)[:1000]
        if dupes := org_logo.same_image_other_sites(hashlib.sha256(data).hexdigest(), org, page_url):
            # 不同網站的組織抓到同一張圖＝架站／募款平台自己的圖示（LK-177）：這張不收，先前收的也拿掉
            OrgLogo.objects.filter(pk__in=[x.pk for x in dupes]).delete()
            if existing and existing.status == OrgLogo.Status.SHOWN:
                existing.delete()
            rec.review_note = f"和其他 {len(dupes)} 個網站的組織是同一張圖（多半是架站平台的圖示），不收"
            return
        logo = existing or OrgLogo(organization=org)
        org_logo.save_thumbnail(logo, data, int(d.get("width") or 0), int(d.get("height") or 0))
        method = d.get("method") if d.get("method") in OrgLogo.Method.values else ""
        logo.method = method
        logo.image_url = (d.get("image_url") or "")[:1000]
        logo.page_url = page_url
        logo.fetched_on = rec.created_at.date() if rec.created_at else timezone.now().date()
        logo.save()
    if "image_b64" in d:
        rec.payload = {k: v for k, v in d.items() if k != "image_b64"}
        CrawlRecord.objects.filter(pk=rec.pk).update(payload=rec.payload)


def _apply_impact(rec: CrawlRecord, org: Organization, source_name: str) -> None:
    """官網服務計畫與成果數字（LK-59）。服務計畫：沒鎖的整批換新（管理員改過的、隱藏的留著）。
    成果數字：同指標同時間的更新數值，不同時間的另存一筆（留著畫趨勢）；管理員改過的不動。"""
    d = rec.payload
    fetched = rec.created_at.date() if rec.created_at else timezone.now().date()
    kept = set(OrgProgram.objects.filter(organization=org).filter(Q(locked=True) | Q(hidden=True)).values_list("name", flat=True))
    OrgProgram.objects.filter(organization=org, locked=False, hidden=False).delete()
    OrgProgram.objects.bulk_create([
        OrgProgram(organization=org, name=p["name"][:60], description=(p.get("description") or "")[:300],
                   audience=(p.get("audience") or "")[:60], region=(p.get("region") or "")[:40], source_name=source_name,
                   source_url=(p.get("page_url") or rec.source_url)[:1000], fetched_on=fetched, position=i)
        for i, p in enumerate(d.get("programs") or []) if p.get("name") and p["name"][:60] not in kept
    ])
    locked_note = 0
    for i, m in enumerate(d.get("metrics") or []):
        if not m.get("label") or m.get("value") is None:
            continue
        existing = OrgMetric.objects.filter(organization=org, label=m["label"][:40], as_of=(m.get("as_of") or "")[:7]).first()
        if existing and (existing.locked or existing.hidden):
            locked_note += 1
            continue
        values = {"value": m["value"], "value_text": (m.get("value_text") or "")[:30], "unit": (m.get("unit") or "")[:20],
                  "quote": (m.get("quote") or "")[:200], "source_name": source_name,
                  "source_url": (m.get("page_url") or rec.source_url)[:1000], "fetched_on": fetched, "position": i}
        if existing:
            for k, v in values.items():
                setattr(existing, k, v)
            existing.save()
        else:
            OrgMetric.objects.create(organization=org, label=m["label"][:40], as_of=(m.get("as_of") or "")[:7], **values)
    if kept or locked_note:
        rec.review_note = f"管理員改過或隱藏的 {len(kept) + locked_note} 項沒有覆蓋"


PARTNER_DONATION_PREFIX = "partner|"


def _partner_donor(p: dict) -> Donor | None:
    """夥伴對到的企業／團體捐款人：有統編先找同統編同類型的那一位，沒有就用名冊名稱建（或對到既有的）。
    名稱剛好跟個人捐款人同名的不連（個人不會因為這張票出現在新的地方）。"""
    kind = p.get("matched_kind") if p.get("matched_kind") in Donor.PUBLIC_KINDS else Donor.Kind.COMPANY
    ubn = (p.get("matched_ubn") or "")[:8]
    if ubn:
        same = Donor.objects.filter(ubn=ubn, kind=kind).order_by("id").first()
        if same:
            return same
    name = p.get("matched_name") or p.get("name") or ""
    donor = _donors_for([{"name": name, "kind": kind}]).get(donor_names.identity_key(name)[:200])
    if donor is None or donor.kind not in Donor.PUBLIC_KINDS:
        return None
    if ubn and not donor.ubn:
        donor.ubn = ubn
        donor.save(update_fields=["ubn"])
    return donor


def _partner_donation(org: Organization, donor: Donor, roc_year: int, amount: int, rec: CrawlRecord,
                      source_name: str, relation_label: str) -> tuple[Donation, bool]:
    """有金額、有年度的夥伴算一筆捐款。同組織、同捐款者、同年、同金額已經有一筆（別的來源，或同一組織的另一份年報／網頁）
    就用那一筆、不另建（第二個值＝跟別的來源同一筆）。"""
    same = (Donation.objects.filter(organization=org, donor=donor, amount=amount, duplicate=False)
            .filter(Q(year=roc_year) | Q(year__isnull=True, donated_on__year=roc_year + 1911))
            .exclude(source_name=source_name).order_by("id").first())
    if same:
        return same, True
    key = f"{PARTNER_DONATION_PREFIX}{donor.id}|{roc_year}|{amount}"[:60]
    donation, created = Donation.objects.get_or_create(
        organization=org, external_id=key,
        defaults={"donor": donor, "donor_name": donor.name[:200], "amount": amount, "year": roc_year,
                  "purpose": f"組織公開資料：{relation_label}"[:200], "source_name": source_name, "source_url": rec.source_url},
    )
    return donation, not created and donation.source_url != rec.source_url


def _apply_partner(rec: CrawlRecord, org: Organization, source_name: str) -> None:
    """年報與官網的企業夥伴（LK-115）。同一個來源（網頁或報告）沒鎖、沒隱藏的整批換新；
    這個來源上次建的捐款，這次沒有再出現、也沒有別的夥伴列用到的，一起刪掉。"""
    d = rec.payload
    fetched = rec.created_at.date() if rec.created_at else timezone.now().date()
    url = rec.source_url[:1000]
    rows = OrgPartner.objects.filter(organization=org, source_url=url)
    kept = list(rows.filter(Q(locked=True) | Q(hidden=True)))
    kept_keys = {(p.display_name, p.year) for p in kept}
    old_donations = set(rows.filter(locked=False, hidden=False, donation__isnull=False,
                                    donation__source_name=source_name).values_list("donation_id", flat=True))
    rows.filter(locked=False, hidden=False).delete()
    relation_labels = dict(OrgPartner.Relation.choices)
    used: set[int] = set()
    for p in d.get("partners") or []:
        if not p.get("name"):
            continue
        roc = p["year"] - 1911 if p.get("year") else None
        display = (p.get("matched_name") or p["name"])[:200]
        if (display, roc) in kept_keys:
            continue
        donor = _partner_donor(p)
        relation = p.get("relation") if p.get("relation") in OrgPartner.Relation.values else OrgPartner.Relation.PARTNER
        donation, same = None, False
        if donor is not None and p.get("amount") and roc:
            donation, same = _partner_donation(org, donor, roc, int(p["amount"]), rec, source_name, relation_labels[relation])
            used.add(donation.id)
        OrgPartner.objects.create(
            organization=org, donor=donor, name=p["name"][:200], display_name=display,
            kind=p.get("matched_kind") if p.get("matched_kind") in Donor.PUBLIC_KINDS else Donor.Kind.COMPANY,
            ubn=(p.get("matched_ubn") or "")[:8], matched_via=(p.get("matched_via") or "")[:40], relation=relation,
            year=roc, amount=p.get("amount"), amount_text=(p.get("amount_text") or "")[:60], donation=donation,
            same_as_other=same, source_kind=d.get("source_kind") if d.get("source_kind") in OrgPartner.SourceKind.values
            else OrgPartner.SourceKind.PAGE, source_title=(d.get("title") or "")[:200], source_name=source_name,
            source_url=url, fetched_on=fetched,
        )
    stale = old_donations - used
    if stale:  # 只刪沒有別的夥伴列還指著的
        still = set(OrgPartner.objects.filter(donation_id__in=stale).values_list("donation_id", flat=True))
        Donation.objects.filter(id__in=stale - still, external_id__startswith=PARTNER_DONATION_PREFIX).delete()
    if kept:
        rec.review_note = f"管理員改過或下架的 {len(kept)} 筆沒有覆蓋"


def _apply_registry(rec: CrawlRecord, org: Organization | None, source_name: str) -> None:
    """名冊與捐贈碼（LK-32）：只寫自己的表，不動組織的基本欄位（財政部名冊那幾欄）。"""
    d = rec.payload
    if rec.kind == "einvoice":
        DonationCode.objects.update_or_create(
            source_name=source_name, code=d["code"][:10],
            defaults={"ubn": rec.ubn, "registered_name": (d.get("name") or "")[:200],
                      "short_name": (d.get("short_name") or "")[:100], "county": (d.get("county") or "")[:10],
                      "source_url": rec.source_url},
        )
        return
    values = {
        "authority": (d.get("authority") or "")[:50], "registry_name": (d.get("name") or "")[:200],
        "permit_no": (d.get("permit_no") or "")[:100], "founded_on": _date(d.get("founded_on")),
        "permitted_assets": d.get("permitted_assets"), "registered_assets": d.get("registered_assets"),
        "purpose": d.get("purpose") or "", "main_business": d.get("main_business") or "",
        "service_targets": (d.get("service_targets") or "")[:300],
        "business_category": (d.get("business_category") or "")[:300],
        "status": (d.get("status") or "")[:20], "religion": (d.get("religion") or "")[:30],
        "registration": (d.get("registration") or "")[:20], "data_date": _date(d.get("data_date")),
        "group_type": (d.get("group_type") or "")[:50], "county": (d.get("county") or "").replace("台", "臺")[:10],
        "registry_ubn": (d.get("registry_ubn") or "")[:8],
        "source_url": rec.source_url,
    }
    entry = RegistryEntry.objects.filter(source_name=source_name, external_id=rec.external_id).first()
    if entry is None:
        RegistryEntry.objects.create(source_name=source_name, external_id=rec.external_id, organization=org, **values)
        return
    for k, v in values.items():
        setattr(entry, k, v)
    if not entry.org_manual:  # 管理員指定過的組織，重新匯入不改
        entry.organization = org
    entry.save()


FINANCIAL_FIELDS = (
    "total_revenue", "contributions", "government_grants", "program_service_revenue", "investment_income",
    "other_revenue", "total_expenses", "program_expenses", "admin_expenses", "fundraising_expenses",
    "personnel_expenses", "office_expenses", "activity_expenses",  # 按性質分類（LK-215）
    "surplus", "total_assets", "total_liabilities", "net_assets", "audited",
)


def _has_numbers(values) -> bool:
    return any(values.get(f) is not None for f in FINANCIAL_FIELDS)


def _apply_financial(rec: CrawlRecord, org: Organization, source_name: str) -> None:
    """同一年整列取代；管理員改過（locked）的那一年不動；可信度較低的來源不蓋過較高的。"""
    d = rec.payload
    existing = FinancialYear.objects.filter(organization=org, year=d["year"]).first()
    if existing and existing.locked:
        rec.review_note = "這一年的財務數字管理員改過，沒有覆蓋"
        return
    method = d.get("method") if d.get("method") in FinancialYear.Method.values else FinancialYear.Method.MANUAL
    if existing:
        have = METHOD_RANK.get(existing.method, 0) if _has_numbers(vars(existing)) else 0
        new = METHOD_RANK.get(method, 0) if _has_numbers(d) else 0
        if new < have:
            rec.review_note = f"這一年已有{existing.get_method_display()}的數字（{existing.source_name}），沒有覆蓋"
            return
    # 官網來源每晚會順便讀別處收到的報告檔；一起夢想機構頁的（LK-270），出處照那份文件，不寫成組織官網
    if OrgDocument.objects.filter(organization=org, url=(d.get("document_url") or "")[:1000], source_name=five_ten.SOURCE_NAME).exists():
        source_name = five_ten.SOURCE_NAME
    values = {f: d.get(f) for f in FINANCIAL_FIELDS}
    values.update(
        document_url=(d.get("document_url") or "")[:1000], document_title=(d.get("document_title") or "")[:200],
        method=method, notes=(d.get("notes") or "")[:300], source_name=source_name,
    )
    FinancialYear.objects.update_or_create(organization=org, year=d["year"], defaults=values)


def _apply_donor_list(rec: CrawlRecord, org: Organization, source_name: str) -> None:
    """一份清冊整份取代：先刪這個專案這個來源的舊逐筆，再寫新的；摘要同步更新。"""
    d = rec.payload
    project, _ = Project.objects.get_or_create(
        organization=org, source_name=source_name, external_id=rec.external_id,
        defaults={"name": d.get("project_name", "")[:300] or "（未命名活動）", "source_url": rec.source_url},
    )
    donors = _donors_for(d.get("rows", []))
    Donation.objects.filter(project=project, source_name=source_name).delete()
    Donation.objects.bulk_create(
        [
            Donation(
                organization=org, project=project, donor=donors.get(donor_names.identity_key(r["name"])[:200]),
                donor_name=donor_names.normalize(r["name"])[:200],
                amount=r.get("amount") or 0, donated_on=_date(r.get("donated_on")),
                receipt_no=(r.get("receipt_no") or "")[:50], purpose=(r.get("purpose") or "")[:200],
                source_name=source_name, source_url=rec.source_url,
            )
            for r in d.get("rows", [])
            if r.get("name")
        ],
        batch_size=500,
    )
    summary = d.get("summary", {})
    DonorListSummary.objects.update_or_create(
        project=project,
        defaults={
            **{k: summary.get(k, 0) for k in (
                "total_rows", "total_amount", "small_individual_count", "small_individual_amount",
                "anonymous_rows", "anonymous_amount", "threshold",
            )},
            "source_name": source_name,
            "source_url": rec.source_url,
        },
    )
    annual_lists.mark_duplicates({org.id})  # 衛福部清冊進來後，同一筆在年度清冊上的就不再算（LK-48）


def _donors_for(rows: list[dict]) -> dict[str, Donor]:
    """比對用名稱 → 捐款人（對到既有的，沒有就建）：台／臺、空白、(股) 不同的寫法都算同一位（LK-16）。
    bulk_create 不會跑 Donor.save()，name_key、name_masked 要在這裡寫。"""
    first: dict[str, dict] = {}
    for r in rows:
        if r.get("name"):
            first.setdefault(donor_names.identity_key(r["name"])[:200], r)
    keys = sorted(first)
    donors: dict[str, Donor] = {}
    for i in range(0, len(keys), 900):
        donors.update(Donor.objects.in_bulk(keys[i : i + 900], field_name="name_key"))
    if len(donors) < len(keys) and DedupeSwitch.is_on():  # 合併掉的名稱歸到保留的那一位，不再長出來（LK-357）
        gone = [k for k in keys if k not in donors]
        for i in range(0, len(gone), 900):
            for alias in DonorAlias.objects.filter(name_key__in=gone[i : i + 900]).select_related("donor"):
                donors[alias.name_key] = alias.donor
    missing = [
        Donor(name=(name := donor_names.normalize(first[k]["name"])[:200]), name_key=k, kind=first[k]["kind"],
              name_masked=donor_names.is_masked(name))
        for k in keys if k not in donors
    ]
    if missing:
        Donor.objects.bulk_create(missing, ignore_conflicts=True)
        for i in range(0, len(keys), 900):
            donors.update(Donor.objects.in_bulk(keys[i : i + 900], field_name="name_key"))
    return donors


_org_matchers: dict[bool, tuple[tuple, OrgMatcher]] = {}


def org_matcher(loose_prefix: bool = True) -> OrgMatcher:
    """名稱對組織：規則同政府補助（名稱正規化後完全相同且唯一；「X附設Y」歸 X）。
    組織名冊（統編、名稱）有任何變動才重建（LK-355：原本只看組織數，改名或一增一減時會拿到舊的）。
    loose_prefix=True（預設）給支付清冊與企業捐贈：受捐名稱常省略「財團法人」（LK-58）；裁罰用嚴格的（LK-63）。"""
    n = _fingerprint(Organization, "ubn", "name")
    cached = _org_matchers.get(loose_prefix)
    if cached is None or cached[0] != n:
        cached = (n, OrgMatcher(Organization.objects.values_list("ubn", "name").iterator(chunk_size=5000),
                                loose_prefix=loose_prefix))
        _org_matchers[loose_prefix] = cached
    return cached[1]


def _gift_hit(matcher: OrgMatcher, d: dict):
    if d.get("party") or not d.get("recipient"):
        return None
    return matcher.match(d["recipient"])


def _penalty_hit(matcher: OrgMatcher, d: dict):
    """勞動裁罰的受處分名稱：同爬蟲的規則（LK-37），整個名稱對不到再試括號裡寫的委託／承辦經營組織。"""
    name = d.get("org_name") or ""
    if d.get("category") == "preschool":  # 園名的比對規則跟爬蟲同一份（LK-349）：分不出是哪一手承辦的不掛
        ubn = preschool.match(matcher, name) if name else ""
        return (ubn, "") if ubn else None
    hit = matcher.match(name) if name else None
    if hit is None and (op := labor.operator_name(name)):
        hit = matcher.match(op)
    if hit is None and (parent := child_welfare.parent_name(name)):  # 兒少機構「某某團契附設…」歸母法人（LK-172）
        hit = matcher.match(parent)
    return hit


def _scoped_matcher(loose_prefix: bool, only_ubn: str) -> OrgMatcher:
    """只對一個組織重新對（LK-224）：全站組織名稱照樣放進去（名稱要唯一才認，別的組織同名就不認），
    再加上這個組織的別名——別名跟別的組織名稱相同時一樣不唯一、不認。"""
    pairs = list(Organization.objects.values_list("ubn", "name").iterator(chunk_size=5000))
    pairs += [(only_ubn, a) for a in OrgAlias.objects.filter(organization__ubn=only_ubn).values_list("name", flat=True)]
    return OrgMatcher(pairs, loose_prefix=loose_prefix)


def _rematch(kind: str, matcher: OrgMatcher, hit_of, dry_run: bool, only_ubn: str = "") -> tuple[int, int]:
    found: list[CrawlRecord] = []
    pending = CrawlRecord.objects.filter(
        Q(status=CrawlRecord.Status.PENDING)
        | Q(status=CrawlRecord.Status.REJECTED, review_note__startswith=out_of_scope.NOTE_PREFIX),  # LK-64 自動退回的也再對一次
        kind=kind, ubn="", organization__isnull=True,
    ).select_related("source")
    for rec in pending.iterator(chunk_size=500):
        hit = hit_of(matcher, rec.payload or {})
        if hit and (not only_ubn or hit[0] == only_ubn):
            rec.ubn = hit[0]
            if rec.status == CrawlRecord.Status.REJECTED:  # 站上有了這個組織：回到待審核，自動上架的來源下面直接上架
                rec.status, rec.review_note, rec.reviewed_at = CrawlRecord.Status.PENDING, "", None
            found.append(rec)
    if dry_run or not found:
        return len(found), 0
    CrawlRecord.objects.bulk_update(found, ["ubn", "status", "review_note", "reviewed_at"], batch_size=500)
    auto = [r for r in found if r.source.auto_approve]
    ok, _failed = apply_records(auto, CrawlRecord.Status.AUTO)
    recompute_ubns({r.ubn for r in auto})
    return len(found), ok


def _matcher(loose_prefix: bool, only_ubn: str) -> OrgMatcher:
    return _scoped_matcher(loose_prefix, only_ubn) if only_ubn else org_matcher(loose_prefix=loose_prefix)


def rematch_pending_gifts(dry_run: bool = False, only_ubn: str = "") -> tuple[int, int]:
    """比對規則放寬後（LK-58），把還在審核清單、沒指定組織的企業捐贈公告重新對一次組織。
    對到的：自動上架的來源直接上架，否則只補上統編、留在審核清單。回傳（對到筆數, 上架筆數）。"""
    return _rematch("gift", _matcher(True, only_ubn), _gift_hit, dry_run, only_ubn)


def rematch_pending_penalties(dry_run: bool = False, only_ubn: str = "") -> tuple[int, int]:
    """組織後來才建、或比對規則改了（LK-63）：審核清單裡對不上組織的裁罰重新對一次。規則同勞動爬蟲（名稱要完全相同）。"""
    return _rematch("penalty", _matcher(False, only_ubn), _penalty_hit, dry_run, only_ubn)


def _project_hit(matcher: OrgMatcher, d: dict):
    name = d.get("org_name") or ""
    return matcher.match(name) if name else None


def rematch_pending_projects(dry_run: bool = False, only_ubn: str = "") -> tuple[int, int]:
    """地方核准的勸募活動（LK-170）表上只有名稱、常省略法人類別：規則同企業捐贈（名稱唯一才認）。"""
    return _rematch("project", _matcher(True, only_ubn), _project_hit, dry_run, only_ubn)


def rematch_pending(dry_run: bool = False, only_ubn: str = "") -> dict[str, tuple[int, int]]:
    """審核清單裡對不上組織的企業捐贈、裁罰（LK-63）與地方勸募活動（LK-170）都重新對一次。回傳 {類型: (對到, 上架)}。
    only_ubn（LK-224）：只認對到這個組織（名稱或別名）的，其他對得到別的組織的照舊擱著。"""
    return {"gift": rematch_pending_gifts(dry_run, only_ubn), "penalty": rematch_pending_penalties(dry_run, only_ubn),
            "project": rematch_pending_projects(dry_run, only_ubn)}


def _apply_annual_donor_list(rec: CrawlRecord, org: Organization, source_name: str) -> None:
    """財團法人年度捐贈名單清冊（LK-48）。一份清冊整份取代：先刪這份的舊捐款再寫新的，最後重算去重。
    接受清冊：列上的＝捐給這個組織的。支付清冊：這個組織＝捐款者，列上的受捐者對得上站上組織才記成對方的捐款。"""
    d = rec.payload
    direction = d["direction"]
    summary = d.get("summary", {})
    rows = d.get("rows", [])
    lst, _ = AnnualDonorList.objects.update_or_create(
        organization=org, url=d["url"][:1000],
        defaults={
            "year": d["year"], "direction": direction, "title": (d.get("title") or "")[:200],
            "found_on": (d.get("found_on") or "")[:1000], "file_format": (d.get("format") or "")[:10],
            "scanned": bool(d.get("scanned")), "source_name": source_name,
            "review_note": (d.get("review_note") or "")[:300],
            **{k: summary.get(k, 0) for k in (
                "total_rows", "total_amount", "small_individual_count", "small_individual_amount",
                "anonymous_rows", "anonymous_amount", "government_rows", "government_amount", "threshold",
            )},
        },
    )
    old_orgs = set(lst.donations.values_list("organization_id", flat=True))
    lst.donations.all().delete()
    if d.get("reader"):
        # 清冊網址的站別讀法認定這份檔屬於這個組織（LK-124，例：玉山文教與玉山志工共用一頁，官網爬蟲把文教的清冊記在志工名下）：
        # 別的組織名下的同一份檔拿掉，同一份清冊不會記成兩個組織捐的
        wrong = AnnualDonorList.objects.filter(url=lst.url).exclude(organization=org)
        old_orgs |= set(Donation.objects.filter(annual_list__in=wrong).values_list("organization_id", flat=True))
        old_orgs |= set(wrong.values_list("organization_id", flat=True))
        Donation.objects.filter(annual_list__in=wrong).delete()
        wrong.delete()
    label = lst.source_label
    donations: list[Donation] = []
    unmatched: list[dict] = []
    if direction == AnnualDonorList.Direction.RECEIVE:
        donors = _donors_for(rows)
        for r in rows:
            donor = donors.get(donor_names.identity_key(r["name"])[:200])
            donations.append(Donation(
                organization=org, donor=donor, donor_name=donor_names.normalize(r["name"])[:200], amount=r["amount"],
                year=lst.year, annual_list=lst, source_name=label, source_url=lst.url,
            ))
    else:
        giver = _donors_for([{"name": org.name, "kind": donor_names.classify(org.name)}]).get(
            donor_names.identity_key(org.name)[:200]
        )
        matcher = org_matcher()
        recipients = Organization.objects.in_bulk(
            {hit[0] for r in rows if (hit := matcher.match(r["name"]))} - {org.ubn}, field_name="ubn"
        )
        for r in rows:
            hit = matcher.match(r["name"])
            recipient = recipients.get(hit[0]) if hit else None
            if recipient is None:
                unmatched.append({"name": r["name"], "amount": r["amount"]})
                continue
            donations.append(Donation(
                organization=recipient, donor=giver, donor_name=org.name[:200], amount=r["amount"],
                year=lst.year, annual_list=lst, source_name=label, source_url=lst.url,
            ))
    Donation.objects.bulk_create(donations, batch_size=500)
    lst.kept_rows = len(donations)
    lst.unmatched = unmatched[:500]
    lst.save(update_fields=["kept_rows", "unmatched", "updated_at"])
    affected = old_orgs | {x.organization_id for x in donations}
    annual_lists.mark_duplicates(affected)
    others = Organization.objects.filter(id__in=affected - {org.id}).values_list("ubn", flat=True)
    if others:
        recompute_ubns(set(others))  # 支付清冊的受捐組織：「有資料」可能變了


def _apply_monthly_donations(rec: CrawlRecord, org: Organization, source_name: str) -> None:
    """組織每月公開徵信（LK-118）：一個月整份取代——先刪這個組織這個來源這個月的舊捐款再寫新的，最後重算去重。
    爬蟲只送來對得到站上組織或企業名冊的法人列（個人在爬蟲端就丟了）；日期是該月最後一天、標成只有月份。"""
    d = rec.payload
    on = _date(d.get("donated_on"))
    rows = [r for r in d.get("rows", []) if r.get("name") and r.get("kind") in (Donor.Kind.COMPANY, Donor.Kind.GROUP)]
    donors = _donors_for(rows)
    for r in rows:  # 名冊對到唯一統編的企業：捐款人還沒有統編就補上（LK-39 的 ESG 靠統編連）
        donor = donors.get(donor_names.identity_key(r["name"])[:200])
        if donor and not donor.ubn and r.get("ubn") and r.get("matched") == "registry":
            donor.ubn = r["ubn"]
            donor.save(update_fields=["ubn"])
    Donation.objects.filter(organization=org, source_name=source_name, month_only=True, donated_on=on).delete()
    Donation.objects.bulk_create(
        [
            Donation(
                organization=org, donor=donors.get(donor_names.identity_key(r["name"])[:200]),
                donor_name=donor_names.normalize(r["name"])[:200], amount=r.get("amount") or 0, donated_on=on,
                month_only=True, source_name=source_name, source_url=rec.source_url,
            )
            for r in rows
        ],
        batch_size=500,
    )
    annual_lists.mark_duplicates({org.id})


REG_FIELDS = ("reg_no", "category", "name", "case_type", "posted_on")


def _apply_court_registration(rec: CrawlRecord, org: Organization | None, source_name: str) -> None:
    """同一筆＝法院＋登記案號；管理員指定過組織的不改組織。內頁沒讀到的不拿空值蓋掉已讀到的。"""
    d = rec.payload
    values = {f: d.get(f) or "" for f in REG_FIELDS}
    values["name"] = values["name"][:200]
    values["posted_on"] = _date(d.get("posted_on"))
    values.update(source_name=source_name, source_url=rec.source_url)
    if d.get("detail_fetched"):
        values.update(
            registered_on=_date(d.get("registered_on")), property_total=d.get("property_total"),
            change_items=list(d.get("change_items") or []), detail_fetched=True,
        )
    reg, created = CourtRegistration.objects.get_or_create(
        court=d["court"][:50], case_no=d["case_no"][:80], defaults={**values, "organization": org},
    )
    if not created:
        for k, v in values.items():
            setattr(reg, k, v)
        if not reg.org_manual and org is not None:
            reg.organization = org
        reg.save()


CARE_EVAL_FIELDS = ("seq", "grade", "recheck", "recheck_passed", "note", "city", "authority", "file_url")


def _apply_care_evaluation(rec: CrawlRecord, org: Organization | None, source_name: str) -> None:
    """兒少安置機構評鑑（LK-174）：同一筆＝年度＋機構名稱；管理員指定過組織的不改組織。只寫這張表，不碰裁罰與揭露指數。"""
    d = rec.payload
    values = {f: d.get(f) for f in CARE_EVAL_FIELDS}
    for f, size in (("note", 100), ("city", 10), ("authority", 50), ("file_url", 500)):
        values[f] = (values[f] or "")[:size]
    values.update(source_name=source_name, source_url=rec.source_url)
    ev, created = CareEvaluation.objects.get_or_create(
        year=d["year"], name=d["name"][:200], defaults={**values, "organization": org},
    )
    if not created:
        for k, v in values.items():
            setattr(ev, k, v)
        if not ev.org_manual:
            ev.organization = org
        ev.save()
