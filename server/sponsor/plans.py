"""贊助方案（LK-295）：前台送方案代號，這裡對到 Portaly 的方案編號。

方案編號不是秘密；Portaly 的方案屬於商家，測試金鑰與正式金鑰共用同一組，換正式金鑰不用改這裡。
順序就是贊助頁的排列。2026-12-17 使用者決定改成跟 Portaly 傳送門贊助頁（portaly.cc/npofile/support）一致：
一杯咖啡 100 → 資料守護者 200 → 年度夥伴 1,200（都是單次），再加每月 100（Portaly Payment 審核要至少一個訂閱方案）。
自訂金額方案已在 Portaly 封存，不再提供。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    key: str
    portaly_id: str
    name: str
    amount: int
    monthly: bool


PLANS = {
    p.key: p
    for p in (
        Plan("coffee", "X5040bvCdQl2KKUB8wKg", "一杯咖啡", 100, False),
        Plan("guardian", "P56d0O8kYMzpkSMAZ4lS", "資料守護者", 200, False),
        Plan("annual", "d7sWF5IOvalzdqfsPaEv", "年度夥伴", 1200, False),
        Plan("monthly", "LgSJ07iQ5fg6Y7dGyvGO", "每月守護", 100, True),
    )
}

PLAN_CHOICES = [(p.key, p.name) for p in PLANS.values()]
