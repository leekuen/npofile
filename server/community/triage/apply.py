"""「照建議套用」（LK-277）：只有管理員按了才寫入；一個交易內寫完，雙擊不會寫兩次。

- 鎖住那筆初判，狀態不是「完成」就不做。
- 只認初判當下伺服器驗過的動作（actions_ok 的編號）；套用當下再驗一次站上現況（空白才填、不覆蓋），
  初判完到按下去之間被別人補了的就跳過並說明。
- 寫法照 data-fixes 慣例：欄位寫了加進 locked_fields；文件走 crawling.ingest._apply_document；
  財務 FinancialYear(method=MANUAL, locked=True)；這筆提交自己的待審核資料同步標核准或退回（審核佇列才一致）。
- 寫完重算那個組織的揭露層級；回報的話處理備註空白就帶草稿、勾「處理完了」。
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from npofile_crawler.mission import first_sentence

from community.models import SubmissionTriage
from crawling.ingest import _apply_document, recompute_ubns
from crawling.models import CrawlRecord
from orgs.models import FinancialYear, OrgDocument, OrgMission
from orgs.signals import suspend_scoring

from . import service, validate

GOV_FREE = validate.EDITABLE_DOC_SOURCES


class NotApplicable(Exception):
    pass


def _source_name(action: dict) -> str:
    return "組織提供" if action.get("origin") == "submission" else "組織官網"


def _mark_records(records, status: str, user, note: str, before: dict) -> None:
    now = timezone.now()
    for r in records:
        before["records"][str(r.pk)] = r.status
        r.status, r.reviewed_at, r.reviewed_by = status, now, user
        r.review_note = f"{r.review_note}；{note}"[:300]
        r.save(update_fields=["status", "reviewed_at", "reviewed_by", "review_note"])


def apply(triage_id: int, chosen: set[int], user) -> tuple[list[str], list[str]]:
    """套用選到的動作；回傳（做了什麼, 跳過什麼與原因）。狀態不對丟 NotApplicable。"""
    with transaction.atomic(), suspend_scoring():
        t = SubmissionTriage.objects.select_for_update(of=("self",)).select_related(
            "report__organization", "submission__organization").get(pk=triage_id)
        if t.status != SubmissionTriage.Status.DONE:
            raise NotApplicable(f"這筆初判現在是「{t.get_status_display()}」，不能套用")
        org = type(t.organization).objects.select_for_update().get(pk=t.organization.pk)
        sub = t.submission if t.submission_id else None
        pending = list(service.submission_records(sub)) if sub else []
        done: list[str] = []
        skipped: list[str] = []
        before = {"fields": {}, "mission": None, "documents_created": [], "documents_changed": {},
                  "financial_created": [], "records": {}}
        org_fields: list[str] = []
        for a in t.actions_ok:
            if a.get("id") not in chosen:
                continue
            why = _apply_one(a, t, org, sub, pending, user, before, org_fields)
            (skipped if why else done).append(f"{a['label']}" + (f"：{why}" if why else ""))
        if org_fields:
            org.locked_fields = sorted(set(org.locked_fields or []) | set(org_fields))
            org.save(update_fields=[*org_fields, "locked_fields", "updated_at"])
        before["done"], before["skipped"] = done, skipped
        t.status = SubmissionTriage.Status.APPLIED
        t.applied_by, t.applied_at, t.before = user, timezone.now(), before
        t.save(update_fields=["status", "applied_by", "applied_at", "before"])
        if t.report_id:
            r = t.report
            r.handled = True
            if not r.handled_note:
                r.handled_note = handled_note(t, done, skipped, chosen)
            r.save(update_fields=["handled", "handled_note"])
    if done:
        recompute_ubns({org.ubn})
    return done, skipped


def handled_note(t, done: list[str], skipped: list[str], chosen: set[int]) -> str:
    """回報的處理備註：Claude 的建議全部照做了才用它的草稿；有沒套用的（伺服器擋下、沒勾、套用時跳過），
    草稿會講到沒發生的事，改由伺服器照實際做了什麼來寫（管理員可以再改）。"""
    untouched = [a["label"] for a in t.actions_ok if a.get("id") not in chosen]
    held = [h["label"] for h in t.actions_held]
    if t.note_draft and not (skipped or untouched or held):
        return t.note_draft[:300]
    parts = []
    if done:
        parts.append("AI 初判套用：" + "；".join(done))
    rest = skipped + untouched + held
    if rest:
        parts.append("沒套用（人工處理）：" + "；".join(rest))
    return "。".join(parts)[:300] or t.note_draft[:300]


def _apply_one(a: dict, t, org, sub, pending, user, before, org_fields) -> str:
    """套用一個動作；成功回空字串，跳過回原因。"""
    kind = a["type"]
    if kind == "set_field":
        field, value = a["field"], a["value"]
        if field == "mission":
            if OrgMission.objects.filter(organization=org).exists():
                return "站上已經有成立宗旨，沒改"
            url = next((f["url"] for f in t.files if f["no"] == a.get("file_no")), "")
            OrgMission.objects.create(
                organization=org, text=value, summary=first_sentence(value), origin=OrgMission.Origin.WEBSITE,
                summary_method=OrgMission.Method.FIRST_SENTENCE, source_name="組織官網", source_url=url[:1000],
                fetched_on=timezone.localdate(), locked=True,
            )
            before["mission"] = "created"
            return ""
        if field in (org.locked_fields or []) or getattr(org, field):
            return f"站上已經有{validate.FIELD_LABELS[field]}或被鎖定，沒改"
        if field == "website":
            return "官網只列建議"  # 驗證時已擋，這裡再擋一次
        before["fields"][field] = getattr(org, field)
        setattr(org, field, value)
        org_fields.append(field)
        return ""

    if kind == "add_document":
        if OrgDocument.objects.filter(organization=org, url=a["url"]).exists():
            return "站上已經有這份，沒改"
        _apply_document({"url": a["url"], "doc_kind": a["doc_kind"], "title": a["title"], "year": a["year"],
                         "found_on": a.get("found_on") or ""}, org, _source_name(a))
        doc = OrgDocument.objects.filter(organization=org, url=a["url"]).first()
        if doc is not None:
            if a.get("also_report") and not doc.also_report:
                doc.also_report = True
                doc.save(update_fields=["also_report"])
            before["documents_created"].append(doc.pk)
        mine = [r for r in pending if r.kind == CrawlRecord.Kind.DOCUMENT and (r.payload or {}).get("url") == a["url"]]
        _mark_records(mine, CrawlRecord.Status.APPROVED, user, "AI 初判照建議套用", before)
        return ""

    if kind == "add_financial":
        if FinancialYear.objects.filter(organization=org, year=a["year"]).exists():
            return f"站上已經有 {a['year']} 年的財務年度，沒改"
        fy = FinancialYear.objects.create(
            organization=org, year=a["year"], **a["figures"], document_url=a["url"][:1000],
            document_title=(a.get("title") or "")[:200], method=FinancialYear.Method.MANUAL, locked=True,
            notes=(a.get("note") or "")[:300], source_name=_source_name(a),
        )
        before["financial_created"].append(fy.pk)
        mine = [r for r in pending if r.kind == CrawlRecord.Kind.FINANCIAL
                and (r.payload or {}).get("document_url") == a["url"]]
        _mark_records(mine, CrawlRecord.Status.APPROVED, user, "AI 初判照建議套用（數字由管理員確認）", before)
        return ""

    if kind == "fix_document":
        doc = OrgDocument.objects.filter(organization=org, pk=a["document_id"]).first()
        if doc is None:
            return "這份文件已經不在了"
        if doc.source_name not in GOV_FREE:
            return "政府來源的文件不改"
        before["documents_changed"][str(doc.pk)] = {"year": doc.year, "kind": doc.kind}
        doc.year, doc.kind = a["year"], a["doc_kind"]
        doc.save(update_fields=["year", "kind"])
        return ""

    if kind == "reject_record":
        mine = [r for r in pending if r.pk == a["record_id"]]
        if not mine:
            return "這筆審核項已經不是待審核"
        _mark_records(mine, CrawlRecord.Status.REJECTED, user, "AI 初判建議退回", before)
        return ""
    return "不認得的動作"
