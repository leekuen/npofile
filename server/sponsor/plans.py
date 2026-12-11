"""贊助方案（LK-295）：前台送方案代號，這裡對到 Portaly 的方案編號。

方案編號不是秘密；Portaly 的方案屬於商家，測試金鑰與正式金鑰共用同一組，換正式金鑰不用改這裡。
順序就是贊助頁的排列（使用者 2026-12-12 定的「定錨」：單次 100 → 每月 100 → 自訂金額）。
"""

from dataclasses import dataclass

CUSTOM_MIN = 50  # 自訂金額下限（元，整數）
CUSTOM_MAX = 100_000  # 自訂金額上限


@dataclass(frozen=True)
class Plan:
    key: str
    portaly_id: str
    name: str
    amount: int | None  # None＝金額由贊助者自訂
    monthly: bool


PLANS = {
    p.key: p
    for p in (
        Plan("server", "X5040bvCdQl2KKUB8wKg", "贊助 NPOFile 伺服器營運", 100, False),
        Plan("monthly", "LgSJ07iQ5fg6Y7dGyvGO", "贊助每月人工維運 NPOFile", 100, True),
        Plan("custom", "DviHt5L9RuDfpAmct0cn", "單次贊助 NPOFile", None, False),
    )
}

PLAN_CHOICES = [(p.key, p.name) for p in PLANS.values()]
