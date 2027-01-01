"""一起夢想代募款的月報（LK-271）：組織頁「經一起夢想募得」要的內容，唯一出處。

合計看最近 12 份報告，捐款、填補、支出各自只加有讀到金額的月份，並附幾個月有資料；讀不出來的不當 0。
只給近 5 年的（跟募款分頁其他區塊一樣），隱藏的月份不算。這些錢不進公開募款，scoring、stats 都不要拿來加。"""

from __future__ import annotations

from . import period
from .models import AgencyReport, Organization

RECENT = 12


def _month(r: AgencyReport) -> dict:
    return {"year": r.year - 1911, "month": r.month}


def _total(rows: list[AgencyReport], field: str) -> dict:
    values = [v for r in rows if (v := getattr(r, field)) is not None]
    return {"amount": sum(values), "months": len(values)}


def for_org(org: Organization) -> dict | None:
    rows = list(AgencyReport.visible().filter(organization=org, year__gte=period.since_roc_year() + 1911).order_by("-year", "-month"))
    if not rows:
        return None
    recent = rows[:RECENT]
    return {
        "source_name": rows[0].source_name,
        "recent": {
            "reports": len(recent), "since": _month(recent[-1]), "until": _month(recent[0]),
            **{f: _total(recent, f) for f in ("raised", "topped_up", "spent")},
        },
        "months": [
            {**_month(r), "raised": r.raised, "topped_up": r.topped_up, "spent": r.spent, "balance": r.balance,
             "total_balance": r.total_balance, "url": r.url}
            for r in rows
        ],
    }
