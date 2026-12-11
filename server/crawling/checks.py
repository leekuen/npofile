"""上架前的自動檢查（LK-61）：程式或 AI 從報告讀出來的數字，先自己對一次帳，對不上的才留給管理員看。

規則故意寫得寬：報告本身常有四捨五入、業務外收支、只列部分明細，只擋「明顯讀錯」的。
回傳空清單＝沒問題，可以直接上架；有內容＝每一條是一個看得懂的原因，寫進審核備註。
"""

from __future__ import annotations

from django.utils import timezone

REVENUE_LINES = ("contributions", "government_grants", "program_service_revenue", "investment_income", "other_revenue")
EXPENSE_LINES = ("program_expenses", "admin_expenses", "fundraising_expenses")
NATURE_LINES = ("personnel_expenses", "office_expenses", "activity_expenses")  # 按費用性質分類（LK-215）
NON_NEGATIVE = ("total_revenue", *REVENUE_LINES, "total_expenses", *EXPENSE_LINES, *NATURE_LINES,
                "total_assets", "total_liabilities")
NUMBER_FIELDS = (*NON_NEGATIVE, "surplus", "net_assets")
NOTHING_READ = "報告裡沒有讀到任何數字"  # 這種不用人看：直接略過（退回），不留在佇列
MAX_AMOUNT = 100_000_000_000  # 1000 億：台灣最大的財團法人一年收入也遠低於此，超過多半是單位讀錯（千元當元等）


def _close(a: int, b: int, ratio: float = 0.03, floor: int = 10_000) -> bool:
    return abs(a - b) <= max(abs(a), abs(b)) * ratio + floor


def _fmt(n: int) -> str:
    return f"{n:,}"


def financial_problems(p: dict) -> list[str]:
    roc_now = timezone.localdate().year - 1911
    problems: list[str] = []
    year = p.get("year")
    if not isinstance(year, int) or not (80 <= year <= roc_now):
        problems.append(f"年度「{year}」不合理")
    values = {f: p.get(f) for f in NUMBER_FIELDS}
    if all(v is None for v in values.values()):
        problems.append(NOTHING_READ)
        return problems
    for f, v in values.items():
        if v is not None and not isinstance(v, int):
            problems.append(f"{f} 不是整數：{v!r}")
            return problems
    for f in NON_NEGATIVE:
        if (values[f] or 0) < 0:
            problems.append(f"{f} 是負數（{_fmt(values[f])}）")
    for f, v in values.items():
        if v is not None and abs(v) > MAX_AMOUNT:
            problems.append(f"{f} 超過 1000 億（{_fmt(v)}），多半是單位讀錯")

    def lines_over_total(total_key: str, lines: tuple[str, ...], label: str) -> None:
        total = values[total_key]
        parts = [values[f] for f in lines if values[f] is not None]
        if total is not None and parts and sum(parts) > total * 1.03 + 10_000:
            problems.append(f"{label}明細加起來 {_fmt(sum(parts))} 比合計 {_fmt(total)} 還多")

    lines_over_total("total_revenue", REVENUE_LINES, "收入")
    lines_over_total("total_expenses", EXPENSE_LINES, "支出")
    lines_over_total("total_expenses", NATURE_LINES, "支出（人事、辦公、活動業務）")
    rev, exp, sur = values["total_revenue"], values["total_expenses"], values["surplus"]
    if None not in (rev, exp, sur) and not _close(rev - exp, sur, ratio=0.05):
        problems.append(f"收入 {_fmt(rev)} − 支出 {_fmt(exp)} 跟餘絀 {_fmt(sur)} 對不上")
    assets, liab, net = values["total_assets"], values["total_liabilities"], values["net_assets"]
    if None not in (assets, liab, net) and not _close(assets - liab, net):
        problems.append(f"資產 {_fmt(assets)} − 負債 {_fmt(liab)} 跟淨資產 {_fmt(net)} 對不上")
    return problems


def mission_problems(p: dict) -> list[str]:
    text, summary = (p.get("text") or "").strip(), (p.get("summary") or "").strip()
    problems = []
    if len(text) < 10:
        problems.append("宗旨原文太短")
    if not summary:
        problems.append("沒有一句話介紹")
    return problems


def document_problems(p: dict) -> list[str]:
    """官網和別的組織共用、看不出這份報告是哪一家的（LK-283）：留給管理員，核准就掛給這筆的組織、不是就退回。"""
    if p.get("shared_site"):
        return [f"官網和{p['shared_site']}共用，看不出這份報告是哪一家的"]
    return []


CHECKS = {"financial": financial_problems, "mission": mission_problems, "document": document_problems}


def nothing_to_show(problems: list[str]) -> bool:
    return problems == [NOTHING_READ]


def record_problems(kind: str, payload: dict) -> list[str]:
    check = CHECKS.get(kind)
    return check(payload) if check else []
