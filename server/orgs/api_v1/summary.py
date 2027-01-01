"""組織的一句話摘要（LK-176）：跟前台 web/lib/org-seo.ts 的 orgSummarySentence（LK-79）逐字同一套寫法。

輸入是組織頁 API（/api/orgs/<統編>）回應的形狀，只用其中幾個欄位：name、ubn、city、status、status_label、
public_raised.total、grants[].amount、has_data、penalty_count_5y、penalty_major_count、penalties[].category／shown、updated_at。
兩邊用同一份案例檔鎖住（server/orgs/tests/fixtures/org_summary_cases.json，前台 web/lib/org-seo.test.mts 也讀它）；
改寫法要兩邊一起改。
"""

from __future__ import annotations

from ..scoring import PENALTY_CATEGORY_ORDER

# 跟 web/lib/penalty-levels.ts 的 PENALTY_CATEGORIES 同一份（名稱也同 Penalty.Category 的中文）
PENALTY_CATEGORY_LABELS = {
    "labor": "勞動法令",
    "fundraising": "公益勸募",
    "environment": "環境保護",
    "procurement": "政府採購停權",
    "subsidy_stop": "社福補助停止",
    "child_welfare": "兒少權益",
    "long_term_care": "長期照顧",
    "preschool": "教保服務",
}


# 本站的裁罰來源有幾個（LK-183）：跟前台 web/lib/sources.ts 的 PENALTY_SOURCE_COUNT（DATA_SOURCES 標 penalty 的）同一個數，
# 加裁罰來源兩邊一起改；共用案例檔（org_summary_cases.json）會擋住兩邊不一致
PENALTY_SOURCE_COUNT = 9


def no_penalty_text(has_data: bool) -> str:
    """沒有直接顯示的裁罰時的說法（同前台 noPenaltyText）：查不到不等於沒有，寫查了幾個來源、不寫成斷言。"""
    if has_data:
        return f"本站查的 {PENALTY_SOURCE_COUNT} 個行政裁罰來源沒有近 5 年重大或一般紀錄"
    return f"本站查的 {PENALTY_SOURCE_COUNT} 個行政裁罰來源都沒有找到紀錄"


def money(value: int) -> str:
    return f"{value:,} 元"


def roc_date(iso: str | None) -> str:
    if not iso:
        return "—"
    y, m, d = (int(x) for x in iso[:10].split("-"))
    return f"{y - 1911}/{m:02d}/{d:02d}"


def penalty_level_text(count: int, major: int) -> str:
    general = max(0, count - major)
    parts = [f"重大 {major:,} 筆" if major > 0 else "", f"一般 {general:,} 筆" if general > 0 else ""]
    return "・".join(p for p in parts if p)


def shown_penalty_categories(penalties: list[dict]) -> list[str]:
    """直接顯示的裁罰有哪幾類：筆數多的在前，同筆數照 PENALTY_CATEGORY_ORDER（不認得的類別照前台 indexOf=-1 排最前）。"""
    counts: dict[str, int] = {}
    for p in penalties:
        if p.get("shown"):
            counts[p["category"]] = counts.get(p["category"], 0) + 1
    rank = {c: i for i, c in enumerate(PENALTY_CATEGORY_ORDER)}
    return sorted(counts, key=lambda c: (-counts[c], rank.get(c, -1)))


def penalty_category_text(categories: list[str]) -> str:
    known = [c for c in categories if c in PENALTY_CATEGORY_LABELS]
    if not known:
        return ""
    first = PENALTY_CATEGORY_LABELS[known[0]]
    return first if len(known) == 1 else f"{first}等 {len(known)} 類"


def penalty_text(org: dict) -> str:
    count = org["penalty_count_5y"]
    major = org["penalty_major_count"]
    if count <= 0:
        return no_penalty_text(bool(org.get("has_data")))
    category = penalty_category_text(shown_penalty_categories(org.get("penalties") or []))
    text = f"{penalty_level_text(count, major)}{f'（{category}）' if category else ''}"
    return f"裁罰紀錄{text}" if major > 0 else f"近 5 年裁罰紀錄{text}"


def summary_sentence(org: dict) -> str:
    city = org.get("city") or ""
    who = f"{org['name']}（統一編號 {org['ubn']}{f'，{city}' if city else ''}）"
    raised = org["public_raised"]["total"]
    grants = sum(g["amount"] for g in org.get("grants") or [])
    parts = [
        f"近 5 年公開募款 {money(raised)}" if raised > 0 else "近 5 年沒有公開募款紀錄",
        f"政府補助 {money(grants)}" if grants > 0 else None,
        penalty_text(org),
    ]
    status_label = org.get("status_label") or ""
    inactive = f"目前狀態為「{status_label}」；" if org.get("status") != "active" and status_label else ""
    return (
        f"{who}：{inactive}{'，'.join(p for p in parts if p)}。"
        f"資料截至民國 {roc_date(org.get('updated_at'))}，來源為衛福部公益勸募管理系統、財政部等政府公開資料。"
    )
