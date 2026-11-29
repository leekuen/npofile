"""做了什麼（LK-59）：組織頁「做了什麼」分頁的服務計畫與成果數字，唯一出處。

只回管理員核准過（才會進資料表）、沒隱藏的。成果數字同一個指標有好幾個時間：取最新那筆當大字，
兩個以上有時間的才給 series（前台畫小折線）。最多 MAX_METRICS 個指標。"""

from __future__ import annotations

from .models import Organization

MAX_METRICS = 8


def _metric(rows: list) -> dict:
    latest = max(rows, key=lambda m: (m.as_of, m.id))  # 沒寫時間的（""）排最舊
    dated = sorted((m for m in rows if m.as_of), key=lambda m: m.as_of)
    return {
        "label": latest.label,
        "value": latest.value,
        "value_text": latest.value_text,
        "unit": latest.unit,
        "as_of": latest.as_of,
        "quote": latest.quote,
        "source_url": latest.source_url,
        "series": [{"as_of": m.as_of, "value": m.value, "value_text": m.value_text} for m in dated] if len(dated) >= 2 else [],
    }


def for_org(org: Organization) -> dict | None:
    groups: dict[str, list] = {}
    for m in org.metrics.filter(hidden=False).order_by("position", "id"):
        groups.setdefault(m.label, []).append(m)
    metrics = [_metric(rows) for rows in list(groups.values())[:MAX_METRICS]]
    programs = [
        {"name": p.name, "description": p.description, "audience": p.audience, "region": p.region, "source_url": p.source_url}
        for p in org.programs.filter(hidden=False).order_by("position", "id")
    ]
    if not metrics and not programs:
        return None
    fetched = [d for d in list(org.metrics.values_list("fetched_on", flat=True)) + list(org.programs.values_list("fetched_on", flat=True)) if d]
    return {"metrics": metrics, "programs": programs, "fetched_on": max(fetched).isoformat() if fetched else None}
