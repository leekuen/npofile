"""AI 初判的佇列與執行（LK-277）。

什麼時候排：
- 回報或提交「建立當下」（backend 容器）建一筆排隊中的初判（requested=False）；只收上線之後新進的，既有的不會有這一筆，
  排程也不回頭撈（〈條件確認〉第 2 列）。
- 管理員按「請 Claude 初判」：同一筆改成 requested=True、排回佇列（也當重新初判）。
- 跑不跑由排程容器決定（Claude 金鑰只在那裡，backend 看不到，見 compose.yaml 的 x-ai-env）：
  設了 ANTHROPIC_API_KEY 就連自動建的一起跑；只有 CLAUDE_CODE_OAUTH_TOKEN（訂閱權杖）只跑管理員按過的（〈條件確認〉第 1 列）。
- 「希望下架」「圖片有誤」、沒對到組織的回報不初判。組織提交要等每分鐘的讀取讀完才會被撈到。

排程 triage_submissions 每 5 分鐘撈一筆：先標「初判中」再做（兩輪不會搶到同一筆），每天最多 TRIAGE_MAX_PER_DAY 筆
（台北時間 0 點歸零，超過的留到隔天）。暫時性的失敗最多試 2 次，之後標失敗，回報與提交照舊人工處理。
"""

from __future__ import annotations

import logging
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from community.models import DataReport, OrgSubmission, SubmissionTriage
from crawling.models import CrawlRecord
from crawling.org_submissions import safe_client
from npofile import ai
from orgs.models import FinancialYear, OrgDocument, OrgMission

from . import claude, fetch, validate

log = logging.getLogger(__name__)

SKIP_KINDS = (DataReport.Kind.REMOVE, DataReport.Kind.IMAGE)
SUBMISSION_DONE = (OrgSubmission.Status.READ, OrgSubmission.Status.NOTHING, OrgSubmission.Status.FAILED)
MAX_ATTEMPTS = 2
STUCK_GRACE = timedelta(minutes=5)


# ── 排進佇列 ──────────────────────────────────────────────

def auto_enabled() -> bool:
    """送出後自動跑：只有設了 API 金鑰時（訂閱權杖不自動跑）。只在排程容器判斷才準。"""
    return bool(settings.ANTHROPIC_API_KEY)


def can_run() -> bool:
    """排程容器有沒有 Claude 金鑰。"""
    return ai.has_credentials()


def eligible(target) -> tuple[bool, str]:
    if isinstance(target, DataReport):
        if target.kind in SKIP_KINDS:
            return False, f"「{target.get_kind_display()}」照舊人工處理，不初判"
        if not target.organization_id:
            return False, "這筆回報沒有對到組織，不初判"
    return True, ""


def enqueue(target, requested: bool = True) -> tuple[SubmissionTriage | None, str]:
    """排進佇列（也當「重新初判」）；requested＝管理員按的。回傳（初判, 不能排的原因）。"""
    ok, why = eligible(target)
    if not ok:
        return None, why
    key = {"report": target} if isinstance(target, DataReport) else {"submission": target}
    with transaction.atomic():
        triage, created = SubmissionTriage.objects.select_for_update().get_or_create(
            **key, defaults={"requested": requested})
        if not created and not requested:
            return triage, ""  # 自動建立只做第一次
        if triage.status == SubmissionTriage.Status.RUNNING:
            return triage, "正在初判中，等它跑完"
        if triage.status == SubmissionTriage.Status.APPLIED:
            return triage, "已經照建議套用過，不再初判"
        triage.status = SubmissionTriage.Status.QUEUED
        triage.requested = triage.requested or requested
        triage.attempts = 0
        triage.error = ""
        triage.save(update_fields=["status", "requested", "attempts", "error"])
    return triage, ""


def on_created(sender, instance, created, **kwargs):
    """回報、提交建立當下建一筆排隊中的初判（跑不跑由排程容器看金鑰決定）。出錯不能讓前台送出失敗。"""
    if not created:
        return
    try:
        enqueue(instance, requested=False)
    except Exception:  # pragma: no cover
        log.exception("triage: enqueue failed for %s #%s", sender.__name__, instance.pk)


def connect() -> None:
    from django.db.models.signals import post_save

    post_save.connect(on_created, sender=DataReport, dispatch_uid="triage_report_created")
    post_save.connect(on_created, sender=OrgSubmission, dispatch_uid="triage_submission_created")


# ── 每天上限 ──────────────────────────────────────────────

def day_start(now: datetime | None = None) -> datetime:
    local = timezone.localtime(now or timezone.now())  # TIME_ZONE＝Asia/Taipei
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def today_count(now: datetime | None = None) -> int:
    """今天（台北時間）開始過的初判次數：自動與按鈕都算、失敗也算、重新初判再算一次（〈數字口徑〉）。"""
    start = day_start(now)
    n = 0
    for starts in SubmissionTriage.objects.filter(started_at__gte=start).values_list("run_starts", flat=True):
        n += sum(1 for s in starts or [] if datetime.fromisoformat(s) >= start)
    return n


# ── 撈一筆來跑 ────────────────────────────────────────────

def recover_stuck(now: datetime | None = None) -> int:
    """「初判中」超過逾時＋5 分鐘還沒結束（容器重啟、程序被砍）：試過 2 次就標失敗，否則排回去。"""
    now = now or timezone.now()
    limit = now - timedelta(seconds=settings.TRIAGE_TIMEOUT) - STUCK_GRACE
    n = 0
    for t in SubmissionTriage.objects.filter(status=SubmissionTriage.Status.RUNNING, started_at__lt=limit):
        _fail(t, "初判中斷（超過時間沒有結束）", retry=True)
        n += 1
    return n


def ready_q() -> Q:
    # 管理員已勾「處理完了」的回報不自動初判（按過按鈕的照跑）
    report_q = Q(report__isnull=False) & (Q(report__handled=False) | Q(requested=True))
    q = report_q | Q(submission__status__in=SUBMISSION_DONE)
    if not auto_enabled():  # 只有訂閱權杖：只跑管理員按過的
        q &= Q(requested=True)
    return q


def claim(now: datetime | None = None) -> SubmissionTriage | None:
    now = now or timezone.now()
    if today_count(now) >= settings.TRIAGE_MAX_PER_DAY:
        return None
    with transaction.atomic():
        t = (SubmissionTriage.objects.select_for_update(skip_locked=True, of=("self",))
             .filter(ready_q(), status=SubmissionTriage.Status.QUEUED).order_by("queued_at").first())
        if t is None:
            return None
        t.status = SubmissionTriage.Status.RUNNING
        t.started_at = now
        t.finished_at = None
        t.attempts += 1
        t.run_starts = [*(t.run_starts or []), now.isoformat()]
        t.save(update_fields=["status", "started_at", "finished_at", "attempts", "run_starts"])
    return t


def _fail(t: SubmissionTriage, message: str, retry: bool) -> None:
    t.status = (SubmissionTriage.Status.QUEUED if retry and t.attempts < MAX_ATTEMPTS
                else SubmissionTriage.Status.FAILED)
    t.error = message[:500]
    t.finished_at = timezone.now()
    t.save(update_fields=["status", "error", "finished_at"])


def run_next(runner=None, client_factory=None) -> SubmissionTriage | None:
    """排程每輪呼叫一次：回收卡住的、撈一筆、跑完。"""
    recover_stuck()
    if not auto_enabled():
        # 只有訂閱權杖：自動建的初判當場收掉，之後設了 API 金鑰也不會回頭補跑（〈條件確認〉第 2 列）
        SubmissionTriage.objects.filter(status=SubmissionTriage.Status.QUEUED, requested=False).delete()
    if not can_run():
        return None
    # 上一輪還在跑（單筆最久 TRIAGE_TIMEOUT 秒，排程每 5 分鐘起一次）：這輪不再開，同時只跑一個 Claude
    if SubmissionTriage.objects.filter(status=SubmissionTriage.Status.RUNNING).exists():
        return None
    t = claim()
    if t is None:
        return None
    try:
        run_one(t, runner=runner, client_factory=client_factory)
    except claude.TriageError as exc:
        _fail(t, str(exc), exc.retry)
    except Exception as exc:
        log.exception("triage #%s failed", t.pk)
        _fail(t, f"{type(exc).__name__}: {exc}", retry=True)
    return t


# ── 一筆初判 ──────────────────────────────────────────────

def submission_records(sub: OrgSubmission):
    """這筆提交產生、還在待審核的 CrawlRecord（審核備註開頭是「組織提供 #<pk>（」，見 org_submissions._review_note）。"""
    return CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING, ubn=sub.organization.ubn,
                                      review_note__startswith=f"組織提供 #{sub.pk}（")


def state(org, sub: OrgSubmission | None) -> dict:
    """驗證與提示詞要用的站上現況（不含任何個資）。"""
    docs = {d.pk: {"year": d.year, "kind": d.kind, "title": d.title, "url": d.url, "source_name": d.source_name,
                   "also_report": d.also_report}
            for d in OrgDocument.objects.filter(organization=org)}
    fins = dict(FinancialYear.objects.filter(organization=org).values_list("year", "source_name"))
    records = {}
    if sub is not None:
        for r in submission_records(sub):
            p = r.payload or {}
            records[r.pk] = {"kind": r.kind, "year": p.get("year"), "doc_kind": p.get("doc_kind"),
                             "url": p.get("url") or p.get("document_url"), "title": (p.get("title") or p.get("document_title") or "")[:120]}
    return {"docs": docs, "fins": fins, "records": records,
            "mission": OrgMission.objects.filter(organization=org).exists()}


def record_figures(org, url: str) -> dict | None:
    """這份檔已經讀過數字（LK-214 的 CrawlRecord(kind=financial)）：沿用那份數字。"""
    rec = (CrawlRecord.objects.filter(kind=CrawlRecord.Kind.FINANCIAL, ubn=org.ubn, payload__document_url=url)
           .exclude(status=CrawlRecord.Status.REJECTED).order_by("-pk").first())
    if rec is None:
        return None
    p = rec.payload or {}
    return {"year": p.get("year"), **{k: p.get(k) for k in validate.FIGURE_FIELDS}}


def _task(t: SubmissionTriage) -> tuple[str, dict]:
    if t.report_id:
        r = t.report
        return ("有人在組織頁按「資料有誤？」送了一筆回報。判斷回報說的對不對、站上要不要補或改。"
                "也從登記官網找本站還沒有的近 5 年報告一起建議。",
                {"report": {"kind": r.get_kind_display(), "message": r.message}})  # 不送聯絡方式
    s = t.submission
    return ("組織承辦人在工具包貼了一個報告網址（下面 submission）。判斷讀到的每份檔該怎麼歸類、要不要掛、要不要建財務年度；"
            "這筆提交產生的待審核資料（pending_records）哪些該核准、哪些該退回。也從登記官網找本站還沒有的近 5 年報告一起建議。",
            {"submission": {"kind": s.get_kind_display(), "year_roc": s.year, "url": s.url, "note": s.note,
                            "read_result": s.result}})


def run_one(t: SubmissionTriage, runner=None, client_factory=None) -> SubmissionTriage:
    org = t.organization
    sub = t.submission if t.submission_id else None
    st = state(org, sub)
    task, target_data = _task(t)
    command = ai.claude_cli("triage")
    if command is None:
        raise claude.TriageError("沒有設 Claude 金鑰或找不到 claude 指令", retry=False)
    with tempfile.TemporaryDirectory(prefix="npofile-triage-") as tmp:
        folder = Path(tmp)
        with (client_factory or safe_client)() as client:
            col = fetch.gather(folder, org, client, report_message=t.report.message if t.report_id else None,
                               submission_url=sub.url if sub else None,
                               known_urls={d["url"] for d in st["docs"].values()})
        files = col.files
        for f in files:
            if f.get("path"):
                f["record_figures"] = record_figures(org, f["url"])
        readable = [f for f in files if f.get("path")]
        if not readable:
            reasons = "；".join([f"{f['url']}：{f['error']}" for f in files][:5] + col.problems) or "沒有可讀的網址"
            raise claude.TriageError(f"沒有讀得到的檔（{reasons}）"[:500], retry=False)
        data = {
            **target_data,
            "organization": {
                "ubn": org.ubn, "name": org.name, "org_type": org.org_type, "website": org.website,
                "phone": org.phone, "contact_address": org.contact_address, "has_mission": st["mission"],
                "locked_fields": org.locked_fields or [],
            },
            "existing_documents": [{"id": i, **{k: d[k] for k in ("year", "kind", "title", "url", "source_name",
                                                                   "also_report")}}
                                   for i, d in st["docs"].items()],
            "existing_financial_years": [{"year": y, "source": s} for y, s in sorted(st["fins"].items())],
            "pending_records": [{"id": i, **r} for i, r in st["records"].items()],
            "files": [{"no": f["no"], "path": f["path"], "url": f["url"], "found_on": f["found_on"],
                       "title": f["title"], "kind": f["kind"], "origin": f["origin"],
                       "year_on_site": f.get("year_hint"),
                       **({"already_read_figures": f["record_figures"]} if f.get("record_figures") else {})}
                      for f in readable],
            "unreadable": [{"url": f["url"], "why": f["error"]} for f in files if not f.get("path")],
        }
        prompt = claude.build_prompt(task, data)
        raw = claude.run(command, settings.TRIAGE_MODEL, settings.TRIAGE_TIMEOUT, folder,
                         [f["path"] for f in readable], prompt, runner=runner)
    finish(t, org, files, st, raw)
    return t


def _clean_classes(raw: dict, files: list[dict]) -> dict[int, dict]:
    nos = {f["no"] for f in files if f.get("path")}
    out: dict[int, dict] = {}
    for c in raw.get("files") or []:
        if not isinstance(c, dict) or c.get("no") not in nos or c["no"] in out:
            continue
        c = dict(c)
        if c.get("category") not in validate.CATEGORIES:
            c["category"] = "unknown"
        if c["category"] == "donor_list":  # 捐款人名冊：不存片段與數字
            c["quote"], c["figures"] = "", None
        c["quote"] = (c.get("quote") or "")[:200]
        c["ubn_in_file"] = (c.get("ubn_in_file") or "")[:20]
        c["name_in_file"] = (c.get("name_in_file") or "")[:200]
        out[c["no"]] = c
    return out


def finish(t: SubmissionTriage, org, files: list[dict], st: dict, raw: dict) -> None:
    classes = _clean_classes(raw, files)
    ctx = validate.Context(org, files, classes, mission_exists=st["mission"],
                           doc_urls={d["url"] for d in st["docs"].values()}, fin_years=set(st["fins"]),
                           docs=st["docs"], records=st["records"])
    ok, held = validate.split([a for a in raw.get("actions") or [] if isinstance(a, dict)], ctx)
    figures = []
    for f in files:
        c = classes.get(f["no"]) or {}
        fig = f.get("record_figures") or c.get("figures")
        if fig and c.get("category") != "donor_list":
            figures.append({"file_no": f["no"], "year": fig.get("year") or c.get("year_roc"),
                            "figures": {k: fig.get(k) for k in validate.FIGURE_FIELDS if fig.get(k) is not None},
                            "checks": validate.sum_checks(fig), "from_record": bool(f.get("record_figures"))})
    stored = []
    for f in files:
        c = classes.get(f["no"]) or {}
        ident_ok, ident_why = validate.identity(f, c, org) if f.get("path") else (False, "")
        stored.append({
            "no": f["no"], "url": f["url"], "found_on": f["found_on"], "title": f["title"], "kind": f["kind"],
            "origin": f["origin"], "chain_ok": f["chain_ok"], "from_site": f["from_site"], "error": f["error"],
            "ident": f["ident"], "ident_ok": ident_ok, "ident_why": ident_why,
            "category": c.get("category", ""), "year_roc": c.get("year_roc"), "quote": c.get("quote", ""),
        })
    verdict = raw.get("verdict") if raw.get("verdict") in ("fill", "skip", "human") else "human"
    t.verdict = verdict
    t.reason = (raw.get("reason") or "")[:3000]
    if raw.get("injection_suspected"):
        t.reason = f"⚠ 疑似藏指令：{(raw.get('injection_detail') or '')[:300]}\n{t.reason}"
    t.files, t.figures, t.actions_ok, t.actions_held = stored, figures, ok, held
    t.note_draft = (raw.get("note_draft") or "")[:300]
    t.injection_suspected = bool(raw.get("injection_suspected"))
    t.model = settings.TRIAGE_MODEL
    t.status = SubmissionTriage.Status.DONE
    t.error = ""
    t.finished_at = timezone.now()
    t.save()
