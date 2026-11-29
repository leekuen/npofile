"""經費怎麼花（LK-53）：每個年度「每 100 元花在哪」，口徑只寫在這裡（tickets/LK-53〈數字口徑〉）。

兩個來源：
1. 財報（年度財務 FinancialYear，LK-17／LK-25）：整個組織一年的支出。
   服務＝業務／服務支出；行政＝行政管理支出；募款＝募款支出；其他＝總支出減掉前面三類有列出的
   （銷售成本、附屬作業組織、其他支出這類）。衛福部決算表本來就不分列募款支出 → 募款標「未分列」。
2. 勸募活動（衛福部活動頁「財物所得用途」）：只有勸募來的錢。同一年（活動開始的年度）所有活動加總；
   服務＝各類事業支出＋重大災害支出；募款＝勸募活動必要支出；勸募不分列行政。

同一年兩個來源都有 → 用財報。分母一律是那個來源的總支出；總支出讀不到、是 0、或服務支出讀不到 → 那一年不顯示。
只呈現、不評分。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from . import period
from .models import FinancialYear, Organization, Project

PARTS = (
    ("service", "服務"),
    ("admin", "行政"),
    ("fundraising", "募款"),
    ("other", "其他"),
)
PART_HINTS = {
    "service": "直接用在服務與宗旨業務",
    "admin": "行政管理",
    "fundraising": "募款成本",
    "other": "銷售成本、附屬機構等其他支出",
}
MACHINE_READ = {FinancialYear.Method.AI, FinancialYear.Method.OCR}
FINANCIAL, FUNDRAISING = "financial", "fundraising"


@dataclass
class YearSpending:
    year: int
    source: str
    source_label: str
    total: int
    amounts: dict[str, int | None]
    method: str = ""
    machine_read: bool = False
    document_url: str = ""
    document_title: str = ""
    project_count: int = 0
    links: list[str] = field(default_factory=list)

    def per100(self) -> dict[str, int]:
        """各類 ÷ 總支出 × 100，最大餘數法讓加起來剛好 100（未分列、0 元的不算一類）。"""
        known = {k: v for k, v in self.amounts.items() if v}
        raw = {k: v * 100 / self.total for k, v in known.items()}
        out = {k: int(r) for k, r in raw.items()}
        for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[: 100 - sum(out.values())]:
            out[k] += 1
        return out

    def line(self) -> str:
        """推薦卡（LK-52）的一行，例：「每 100 元：服務 78／行政 15／募款 7（112 年財報）」。"""
        p = self.per100()
        parts = "／".join(f"{label} {p[k]}" for k, label in PARTS if p.get(k))
        prefix = "勸募所得每 100 元" if self.source == FUNDRAISING else "每 100 元"
        return f"{prefix}：{parts}（{self.year} 年{self.source_label}）"

    def as_dict(self) -> dict:
        p = self.per100()
        return {
            "year": self.year,
            "source": self.source,
            "source_label": self.source_label,
            "total": self.total,
            "parts": [
                {"key": k, "label": label, "hint": PART_HINTS[k], "amount": self.amounts.get(k), "per100": p.get(k, 0)}
                for k, label in PARTS
                if self.amounts.get(k)
            ],
            "unlisted": [PART_HINTS[k] for k, _ in PARTS if k != "other" and self.amounts.get(k) is None],
            "method": self.method,
            "machine_read": self.machine_read,
            "document_url": self.document_url,
            "document_title": self.document_title,
            "project_count": self.project_count,
            "line": self.line(),
        }


def from_financial(fy: FinancialYear) -> YearSpending | None:
    total, service = fy.total_expenses, fy.program_expenses
    if not total or total <= 0 or service is None:
        return None
    amounts = {"service": service, "admin": fy.admin_expenses, "fundraising": fy.fundraising_expenses}
    listed = sum(v for v in amounts.values() if v)
    if listed > total:  # 分類加起來比總支出還多：數字對不起來，不顯示
        return None
    amounts["other"] = total - listed
    return YearSpending(
        year=fy.year, source=FINANCIAL,
        source_label="決算" if fy.method == FinancialYear.Method.OFFICIAL else "財報",
        total=total, amounts=amounts, method=fy.method, machine_read=fy.method in MACHINE_READ,
        document_url=fy.document_url, document_title=fy.document_title,
    )


def from_projects(year: int, projects) -> YearSpending | None:
    total = sum(p.expense_total for p in projects)
    if total <= 0:
        return None
    service = sum(p.expense_service or 0 for p in projects)
    necessary = sum(p.expense_necessary or 0 for p in projects)
    amounts = {"service": service, "admin": None, "fundraising": necessary,
               "other": max(total - service - necessary, 0)}
    return YearSpending(
        year=year, source=FUNDRAISING, source_label="勸募活動", total=total, amounts=amounts,
        project_count=len(projects), links=[p.source_url for p in projects if p.source_url],
    )


def by_year(org: Organization) -> list[YearSpending]:
    """近 5 年每一年一筆，新的在前。用 org.financials／org.projects（有 prefetch 就用 prefetch 的）。"""
    return _years(org.projects.all(), org.financials.all())


def _years(projects, financials) -> list[YearSpending]:
    since = period.since_roc_year()
    result: dict[int, YearSpending] = {}
    grouped = defaultdict(list)
    for p in projects:
        if p.expense_total and p.period_year is not None and p.period_year >= since:
            grouped[p.period_year].append(p)
    for year, rows in grouped.items():
        if (s := from_projects(year, rows)) is not None:
            result[year] = s
    for fy in financials:
        if fy.year >= since and (s := from_financial(fy)) is not None:
            result[fy.year] = s  # 財報優先
    return [result[y] for y in sorted(result, reverse=True)]


def card_line(org: Organization) -> str | None:
    """推薦卡用：最近一年的一行摘要；沒有資料回 None（卡片寫「尚無資料」）。"""
    years = by_year(org)
    return years[0].line() if years else None


def card_lines(org_ids: Iterable[int]) -> dict[int, str]:
    """推薦卡一次拿多個組織（LK-52）：{組織 id: 同 card_line}；沒有資料的組織不在裡面。兩個查詢。"""
    ids = list(org_ids)
    since = period.since_roc_year()
    projects, financials = defaultdict(list), defaultdict(list)
    for p in Project.objects.filter(organization_id__in=ids, expense_total__gt=0, period_year__gte=since):
        projects[p.organization_id].append(p)
    for fy in FinancialYear.objects.filter(organization_id__in=ids, year__gte=since):
        financials[fy.organization_id].append(fy)
    out = {}
    for i in ids:
        if years := _years(projects[i], financials[i]):
            out[i] = years[0].line()
    return out
