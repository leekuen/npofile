"""一起夢想兩個來源的參數：機構頁（510_agencies，LK-270）要知道站上哪些組織缺團體類型、缺介紹；
月報（510_reports，LK-271）要知道站上有哪些組織。"""

from __future__ import annotations

from orgs import mission as org_mission
from orgs.models import Organization, OrgMission, RegistryEntry

from . import mission_targets
from .models import CrawlerSource


def agency_orgs() -> dict[str, dict]:
    """{統編: {名稱, 缺不缺團體類型, 缺不缺介紹}}。缺介紹＝前台現在沒有介紹（或就是從一起夢想補的，內容改了要跟著換），
    而且主管機關名冊沒有宗旨（官方的優先，由官網宗旨來源整理）。"""
    registry = set(RegistryEntry.objects.exclude(purpose="").exclude(organization=None).values_list("organization_id", flat=True))
    keep = {m.organization_id for m in OrgMission.objects.all().iterator()
            if org_mission.shown(m) and (m.locked or m.origin != OrgMission.Origin.FIVE_TEN)}
    rows = Organization.objects.values_list("id", "ubn", "name", "org_type").iterator(chunk_size=5000)
    return {ubn: {"name": name, "needs_type": not org_type.strip(), "needs_mission": pk not in registry and pk not in keep}
            for pk, ubn, name, org_type in rows}


def options(source: CrawlerSource) -> dict:
    return {"agency_orgs": agency_orgs(), "summarizer": mission_targets.summarizer(),
            "mission_seen": mission_targets.seen(source, with_claude=True), "unmatched": []}


def report_options() -> dict:
    """月報（LK-271）：站上全部組織的名稱（沒帶統編的機構用名稱對）；since_date、have、listed 由 ingest 給。"""
    return {"report_orgs": dict(Organization.objects.values_list("ubn", "name").iterator(chunk_size=5000)), "unmatched": []}
