"""銀行捐贈揭露（LK-112）：後台清單 → 爬蟲參數，跑完把每家結果寫進執行紀錄。"""

from __future__ import annotations

import logging

from django.conf import settings
from npofile_crawler import bank_gifts

from npofile import ai

from .models import BankDisclosurePage

log = logging.getLogger(__name__)


def pages() -> list[dict]:
    """勾了啟用、有網址、有讀法的銀行。"""
    rows = (BankDisclosurePage.objects.filter(enabled=True).exclude(url="").exclude(parser="")
            .order_by("bank").values("bank", "ubn", "url", "parser"))
    return list(rows)


def reader():
    """讀不成表格的頁用 `claude -p`（正式站用 ANTHROPIC_API_KEY，本機可用 CLAUDE_CODE_OAUTH_TOKEN，LK-160）；
    兩個都沒設或沒裝 Claude Code 回 None，那幾家記成跳過。"""
    command = ai.claude_cli("bank_donations")
    if command is None:
        return None
    return bank_gifts.ClaudeCodeReader(command, model=settings.MISSION_SUMMARY_MODEL)


def options() -> dict:
    page_list = pages()
    needs_claude = any(p["parser"] == "claude" for p in page_list)
    return {"bank_pages": page_list, "bank_reader": reader() if needs_claude else None, "bank_stats": bank_gifts.Stats()}


def run_note(values: dict) -> str:
    stats = values.get("bank_stats")
    if stats is None:
        return ""
    parts = [f"讀了 {stats.fetched_banks} 家、收 {stats.rows} 筆"]
    dropped = [(stats.dropped_political, "政黨／參選人"), (stats.dropped_foreign, "外國團體"),
               (stats.dropped_other_section, "非公益團體段")]
    if any(n for n, _ in dropped):
        parts.append("不收 " + "、".join(f"{label} {n} 筆" for n, label in dropped if n))
    parts.extend(stats.skipped)
    return "；".join(parts)
