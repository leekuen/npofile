"""政策性捐助（LK-144）：銀行依政策固定捐給信用保證基金這類受贈單位的錢。

是真的公開紀錄，組織頁、企業頁照常列出；只是不算一般公益捐款，「捐款企業」排行預設不算（可切換納入），
企業頁總額也不含、另外寫出金額。名單是 Organization.policy_funding，管理員在後台組織頁勾選增減；
下面是起點（migration 0040 勾上），之後新增受贈單位不必改程式。
"""

from __future__ import annotations

from django.db.models import Q

# 統一編號 → 名稱（名稱只是給人看的註記）
SEED = {
    "04125988": "財團法人中小企業信用保證基金",
    "01008389": "財團法人海外信用保證基金",
    "14103317": "財團法人農業信用保證基金",
}

LABEL = "政策性捐助"


def q(prefix: str = "") -> Q:
    """捐款（Donation）是捐給政策性捐助受贈單位的。prefix 例："donations__"。"""
    return Q(**{f"{prefix}organization__policy_funding": True})


def general_q(prefix: str = "") -> Q:
    """一般捐款（不是政策性捐助）。用正向條件而不是 ~q()：跨關聯的否定會變成子查詢，聚合時算錯。"""
    return Q(**{f"{prefix}organization__policy_funding": False})
