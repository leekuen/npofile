"""Claude 呼叫的共用判斷（LK-160）。

正式站用 `ANTHROPIC_API_KEY`（Anthropic Console 建的服務用金鑰，照用量付費）；`CLAUDE_CODE_OAUTH_TOKEN`（個人訂閱權杖）
只留給本機開發。`claude -p` 兩種都吃，環境裡兩個都有時 Claude Code 用 API 金鑰。
兩個都沒設：回 None，呼叫端照舊跳過 AI 步驟。
"""

from __future__ import annotations

import logging
import shutil

from django.conf import settings

log = logging.getLogger(__name__)


def has_credentials() -> bool:
    """有沒有設任何一種 Claude 金鑰。"""
    return bool(settings.ANTHROPIC_API_KEY or settings.CLAUDE_CODE_OAUTH_TOKEN)


def claude_cli(task: str) -> str | None:
    """`claude -p` 要用的指令完整路徑；沒設金鑰或找不到指令回 None（找不到時記一行警告，task 是記錄用的名稱）。"""
    if not has_credentials():
        return None
    command = shutil.which(settings.FINANCIAL_EXTRACT_CLI)
    if command is None:
        log.warning("%s: 設了 ANTHROPIC_API_KEY 或 CLAUDE_CODE_OAUTH_TOKEN，但找不到 %s 指令", task,
                    settings.FINANCIAL_EXTRACT_CLI)
    return command
