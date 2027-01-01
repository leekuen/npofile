"""上架前的自動檢查，加上「跟站上已有的資料比」（LK-323）：程式讀的財報跟同一年的勸募金額、同一年已有的數字差太多，留給管理員看。

讀報告時模型已經回答過範圍與期間（npofile_crawler.financials.coverage），這裡是第二道，不靠模型、只用站上的資料。
只看程式讀出來的（AI、文字、影像辨識）；管理員輸入的、政府公開決算不看。命中只是留待審核，不自動退回：
勸募活動常常跨年，募到的錢不一定都記在同一年的收入裡，光看金額不能斷定報告是錯的。
"""

from __future__ import annotations

from collections import defaultdict

from npofile_crawler import orgsite

from orgs.models import AnnualFundraising, FinancialYear, Project

from .checks import METHOD_RANK, READ_BY_PROGRAM, close, fmt, nothing_to_show, record_problems
from .models import CrawlRecord


def batch_problems(records: list[CrawlRecord]) -> list[list[str]]:
    """一批紀錄各自的問題（順序跟 records 一樣），空清單＝可以直接上架。"""
    ubns = {r.ubn for r in records if _read_by_program(r)}
    annual, activities = _fundraising(ubns)
    have = _numbers_on_site(ubns)
    out: list[list[str]] = [[] for _ in records]
    # 照收到的先後比，先收到的當基準（這張表預設新的在前，不能照傳進來的順序）
    for i, r in sorted(enumerate(records), key=lambda pair: pair[1].pk or 0):
        problems = record_problems(r.kind, r.payload)
        if _read_by_program(r) and not nothing_to_show(problems):
            key = (r.ubn, r.payload.get("year"))
            problems += _fundraising_problems(r.payload, annual.get(key, 0), activities[r.ubn])
            problems += _conflict_problems(r.payload, have.get(key))
            if not problems:
                have[key] = r.payload  # 同一批後面同一年的，也要跟這一份比
        out[i] = problems
    return out


def _read_by_program(r: CrawlRecord) -> bool:
    return r.kind == CrawlRecord.Kind.FINANCIAL and bool(r.ubn) and (r.payload or {}).get("method") in READ_BY_PROGRAM


def _fundraising(ubns: set[str]) -> tuple[dict[tuple[str, int], int], dict[str, set[int]]]:
    """（{(統編, 年度): 那一年公益勸募實收}, {統編: 各個勸募活動、各年度的實收}）。同一年有兩個來源時取大的。"""
    annual: dict[tuple[str, int], int] = {}
    amounts: dict[str, set[int]] = defaultdict(set)
    if not ubns:
        return annual, amounts
    for ubn, year, raised in AnnualFundraising.objects.filter(organization__ubn__in=ubns, raised__gt=0).values_list(
            "organization__ubn", "year", "raised"):
        annual[(ubn, year)] = max(raised, annual.get((ubn, year), 0))
        amounts[ubn].add(raised)
    for ubn, raised in Project.objects.filter(organization__ubn__in=ubns, channel=Project.Channel.PERMIT, raised__gt=0).values_list(
            "organization__ubn", "raised"):
        amounts[ubn].add(raised)
    return annual, amounts


def _numbers_on_site(ubns: set[str]) -> dict[tuple[str, int], dict]:
    """站上已有的年度財務；鎖定的不列（本來就不會被覆蓋）。"""
    if not ubns:
        return {}
    rows = FinancialYear.objects.filter(organization__ubn__in=ubns, locked=False).values(
        "organization__ubn", "year", "method", "document_url", "total_revenue", "total_expenses")
    return {(row["organization__ubn"], row["year"]): row for row in rows}


def _amount(p: dict, field: str) -> int | None:
    v = p.get(field)
    return v if isinstance(v, int) else None  # 不是整數的，record_problems 已經列出來


def _fundraising_problems(p: dict, annual: int, amounts: set[int]) -> list[str]:
    revenue = _amount(p, "total_revenue")
    if not revenue or revenue < 0:
        return []
    if annual > revenue * 1.05 + 10_000:
        return [f"同一年公益勸募實收 {fmt(annual)}，比這份報告的總收入 {fmt(revenue)} 還多，可能是單一據點或專案的報告"]
    if _amount(p, "total_assets") is None:
        for raised in sorted(amounts):
            if abs(revenue - raised) <= max(2, raised * 0.001):
                return [f"總收入 {fmt(revenue)} 幾乎等於勸募活動募到的 {fmt(raised)}，又沒有資產，可能是那個活動的收支報告"]
    return []


def _conflict_problems(p: dict, have: dict | None) -> list[str]:
    """同一年已有另一份報告的數字、可信度一樣、又差很多：後讀的不一定對，不直接蓋掉。"""
    if have is None or METHOD_RANK.get(have.get("method"), 0) != METHOD_RANK[p["method"]]:
        return []
    if orgsite.canonical_url(have.get("document_url") or "") == orgsite.canonical_url(p.get("document_url") or ""):
        return []
    for field in ("total_revenue", "total_expenses"):
        old, new = _amount(have, field), _amount(p, field)
        if old is not None and new is not None and not close(old, new, ratio=0.05):
            label = FinancialYear._meta.get_field(field).verbose_name
            return [f"這一年已有另一份報告的數字，{label} {fmt(old)}，這份是 {fmt(new)}，請看哪一份才是整個組織的"]
    return []
