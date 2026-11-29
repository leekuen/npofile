"""對不上組織、對象本來就不在收錄範圍的裁罰與企業捐贈：自動退回並寫明類別（LK-64）。

只看「統編空白、管理員沒指定組織、還在待審核」的；資料不刪，之後站上真的有同名組織時 `rematch_pending` 會拿回來。
"""

from __future__ import annotations

import re

from django.utils import timezone

from .models import CrawlRecord

NOTE_PREFIX = "自動退回（非收錄）："
KINDS = ("penalty", "gift")

COMMUNITY_RE = re.compile(r"社區發展[協恊]會$")
# 有法人字樣的是收錄對象（私立學校財團法人、醫療財團法人也算）；工會、公會、協會、學會是人民團體（「某某股份有限公司企業工會」不是公司）；
# 「委託」＝政府委託民間團體經營，該對給受託團體
KEEP_RE = re.compile(r"(?:財團|社團)法人|基金會|工會|公會|協會|學會|委託|勞動合作社")
RULES: tuple[tuple[str, re.Pattern], ...] = (
    ("參選人", re.compile(r"參選人|候選人")),
    ("公立學校", re.compile(
        r"^(?:國立|市立|縣立|..[縣市]立)"
        r"|^..[縣市].{1,3}[區鄉鎮市].*(?:國民小學|國民中學|國民中小學|高級中學|國小|國中)"
        r"|401專戶"
    )),
    ("政府機關與專戶", re.compile(
        r"縣政府|市政府|區公所|鄉公所|鎮公所|市公所|消防|警察局|警政署|國軍|榮譽國民之家|退除役官兵|"
        r"衛生福利部.*(?:之家|醫院|專戶)|榮民總醫院|^行政院|^內政部|^教育部|^交通部|^經濟部|^運動部|"
        r"專戶|博物館|美術館|籌備處"
    )),
    ("農會、漁會與合作社", re.compile(r"(?:農會|漁會|合作社|合作社聯合社)$")),
    ("公司行號", re.compile(r"股份有限公司|有限公司|\(股\)公司|（股）公司")),
)


def record_name(rec: CrawlRecord) -> str:
    d = rec.payload or {}
    return (d.get("org_name") if rec.kind == "penalty" else d.get("recipient")) or ""


def category(name: str) -> str | None:
    """名稱屬於哪一類非收錄對象；是收錄對象或看不出來回 None。"""
    name = re.sub(r"\s+", "", name or "")
    if not name:
        return None
    if COMMUNITY_RE.search(name):
        return "社區發展協會（財政部名冊沒有統編）"
    if KEEP_RE.search(name):
        return None
    for label, rx in RULES:
        if rx.search(name):
            return label
    return None


def candidates():
    return CrawlRecord.objects.filter(
        kind__in=KINDS, status=CrawlRecord.Status.PENDING, ubn="", organization__isnull=True,
    )


def reject(records, dry_run: bool = False) -> dict[str, int]:
    """把非收錄對象標成已退回；回傳 {類別: 筆數}。企業捐贈給政黨的（party）留給管理員，不在這裡處理。"""
    counts: dict[str, int] = {}
    hits: list[CrawlRecord] = []
    now = timezone.now()
    for rec in records:
        if rec.ubn or rec.organization_id or rec.status != CrawlRecord.Status.PENDING or rec.kind not in KINDS:
            continue
        if rec.kind == "gift" and (rec.payload or {}).get("party"):
            continue
        label = category(record_name(rec))
        if label is None:
            continue
        counts[label] = counts.get(label, 0) + 1
        rec.status = CrawlRecord.Status.REJECTED
        rec.review_note = (NOTE_PREFIX + label)[:300]
        rec.reviewed_at = now
        hits.append(rec)
    if hits and not dry_run:
        CrawlRecord.objects.bulk_update(hits, ["status", "review_note", "reviewed_at"], batch_size=500)
    return counts


def reject_pending(dry_run: bool = False) -> dict[str, int]:
    return reject(candidates().iterator(chunk_size=500), dry_run=dry_run)
