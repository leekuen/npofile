"""組織理念（LK-54）：組織頁頂端與推薦卡（LK-52）要顯示的那一段「這個組織在做什麼」，唯一出處。

只顯示兩種（LK-97）：
1. 管理員在後台改過的（OrgMission.locked）
2. 交給 Claude 整理過的（summary_method=claude；名冊宗旨、台灣公益資訊中心會員頁、組織官網都一樣）
程式只取原文第一句的（first_sentence）不顯示：常斷在半句、混進小標題；等下次有 Claude 額度整理過才出現。
都沒有回 None。"""

from __future__ import annotations

from collections.abc import Iterable

from .models import Organization, OrgMission


def _origin_label(m: OrgMission) -> str:
    if m.locked:
        # 申請收錄核准時寫入的組織介紹（LK-222）：管理員核對過，出處標「組織提供」
        return "組織提供" if m.source_name == "組織提供" else "本站整理"
    if m.origin == OrgMission.Origin.REGISTRY and m.source_name:
        return m.source_name
    return m.get_origin_display()


def _from_site(m: OrgMission) -> dict:
    return {
        "summary": m.summary,
        "intro": [line for line in (m.intro or "").splitlines() if line.strip()],
        "text": m.text,
        "origin": "manual" if m.locked else m.origin,
        "origin_label": _origin_label(m),
        "source_name": m.source_name,
        "source_url": m.source_url,
        "summary_method": m.summary_method,
        # 一句話是本站用 AI 整理的（不是管理員寫的），前台要標「由本站用 AI 整理」
        "summarized_by_site": m.summary_method != OrgMission.Method.MANUAL,
        "fetched_on": m.fetched_on.isoformat() if m.fetched_on else None,
    }


def shown(mission: OrgMission | None) -> bool:
    """這一筆理念能不能上前台（LK-97）：管理員改過的，或 Claude 整理過、有一句話的。"""
    if mission is None:
        return False
    return mission.locked or (mission.summary_method == OrgMission.Method.CLAUDE and bool(mission.summary.strip()))


def pick(mission: OrgMission | None) -> dict | None:
    return _from_site(mission) if shown(mission) else None


def for_org(org: Organization) -> dict | None:
    """組織頁用。"""
    try:
        mission = org.mission
    except OrgMission.DoesNotExist:
        mission = None
    return pick(mission)


def summaries(org_ids: Iterable[int]) -> dict[int, dict]:
    """推薦卡（LK-52）一次拿多個組織：{組織 id: 同 for_org 的內容}；沒有理念的組織不在裡面。一個查詢。"""
    missions = OrgMission.objects.filter(organization_id__in=list(org_ids))
    return {m.organization_id: _from_site(m) for m in missions if shown(m)}
