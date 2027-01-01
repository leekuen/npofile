"""受裁罰紀錄分級（LK-57）：重大／一般／輕微，和重大紀錄的白話狀況說明。

只用規則、不用 Claude；規則改了跑 `manage.py reclassify_penalties`（migrate 時也跑一次），管理員指定過的不動。
新來源、新類別沒對到任何一條的算「一般」。這裡只吃純文字欄位，不 import models（models.Penalty.save 會呼叫這裡）。
"""

from __future__ import annotations

import re
from datetime import date

MAJOR, GENERAL, MINOR = "major", "general", "minor"

# 公益勸募：符合任一條就是重大。(狀況說明, 比對哪一欄, 規則)；都比對完，說明依序用「、」接起來（不寫代表人姓名）。
# content＝處分內容、text＝處分內容＋理由。廢止／撤銷只看處分內容：理由裡提到「之前被廢止」的是後續的罰鍰，另有說明。
FUNDRAISING_MAJOR = (
    ("涉及刑事案件", "text", r"侵占|侵吞|詐欺|羈押|洗錢"),
    ("服務對象受害、被命令停辦", "text", r"停辦|剝奪服務對象|傷害服務對象|虐待"),
    ("勸募許可被廢止", "content", r"廢止.{0,50}勸募|勸募許可.{0,15}廢止|予以廢止"),
    ("勸募許可被撤銷", "content", r"撤銷.{0,50}勸募|勸募許可.{0,15}撤銷|予以撤銷"),
    ("許可被廢止後沒有回報善款返還", "text", r"未函復.{0,10}返還|迄未.{0,6}返還"),
    ("被制止後仍持續募款", "text", r"制止"),
    ("未經許可募款", "text", r"未經許可"),
    ("交不出財務資料／公開資料不實", "text", r"資料不實|內容不實|無法提供.{0,10}財務|規避.{0,10}查核"),
)

# 勞動：員工權益規定（工資、工時、例假休假、職業安全衛生、性別平等工作、性騷擾防治、最低工資）→ 一般，不看金額。
# 勞基法只排除第 70 條（沒訂工作規則）與第 80 條（拒絕檢查），其他條文都是勞動條件。
LABOR_RIGHTS = re.compile(r"職業安全衛生|性別平等工作|性別工作平等|性騷擾|最低工資")
LABOR_STANDARDS = re.compile(r"(?:勞動基準法|勞基法)第\s*(\d+)\s*條")
LABOR_STANDARDS_ADMIN = {70, 80}
LABOR_LATE_FEE = re.compile(r"^\s*加徵滯納金")  # 勞退（第 19 條）與職保的滯納金
# LK-132：職保加保／退保手續（第 12 條）、投保薪資申報（第 17 條）是行政手續疏失 → 輕微，不看金額。
# 只有這兩條才算；和員工權益法條一起被罰的，前面就判一般了。
LABOR_PROCEDURAL = re.compile(r"勞工職業災害保險及保護法第\s*(?:12|17)\s*條")
LAW_SPLIT = re.compile(r"[、，,；;]|暨")
LABOR_GENERAL_FROM = 20_000
ENVIRONMENT_GENERAL_FROM = 100_000

AMOUNT = re.compile(r"([\d,]+(?:\.\d+)?)\s*(萬)?\s*元")
ROC_DATE = re.compile(r"(\d{2,3})/(\d{1,2})/(\d{1,2})")
SUSPENSION = re.compile(r"停權\s*(\d+)\s*(年|個月|月)")


def amount(fine_text: str) -> int | None:
    """罰鍰欄位裡最大的一筆金額（「罰鍰新臺幣 20,000 元」「4萬元」）；寫不出數字就 None。"""
    found = []
    for num, wan in AMOUNT.findall(fine_text or ""):
        try:
            v = float(num.replace(",", ""))
        except ValueError:
            continue
        found.append(int(v * 10_000) if wan else int(v))
    return max(found) if found else None


def labor_law(content: str) -> str:
    """勞動部資料的違反法條寫在處分內容「；」前面（「加徵滯納金：勞工退休金條例第19條第1項；…」）。"""
    if "；" not in (content or ""):
        return ""
    head = content.split("；", 1)[0]
    return LABOR_LATE_FEE.sub("", head).lstrip("：: ").strip()[:300]


def _labor_rights(law: str) -> bool:
    if LABOR_RIGHTS.search(law):
        return True
    return any(int(n) not in LABOR_STANDARDS_ADMIN for n in LABOR_STANDARDS.findall(law))


def _labor_procedural_only(law: str) -> bool:
    parts = [x for x in LAW_SPLIT.split(law) if x.strip()]
    return bool(parts) and all(LABOR_PROCEDURAL.search(x) for x in parts)


def _roc(m: re.Match) -> date | None:
    try:
        return date(int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def suspension_note(content: str) -> str:
    """政府採購停權：「停權 3年（113/06/06～116/06/05）」→「政府採購停權 3 年（至 2027-06-05）」。"""
    m = SUSPENSION.search(content or "")
    if not m:
        return "政府採購停權"
    unit = "年" if m.group(2) == "年" else "個月"
    note = f"政府採購停權 {m.group(1)} {unit}"
    dates = [d for d in (_roc(x) for x in ROC_DATE.finditer(content[m.end():m.end() + 40])) if d]
    return f"{note}（至 {dates[-1].isoformat()}）" if dates else note


SUBSIDY_STOP = re.compile(r"停止補助：([^；]+)")


def subsidy_stop_note(content: str) -> str:
    """社福補助停止：「停止補助：薪資未全額給付；停止補助期間 115/01/01～116/12/31」→「薪資未全額給付，被停止政府補助（至 2027-12-31）」。"""
    m = SUBSIDY_STOP.search(content or "")
    note = f"{m.group(1).strip()}，被停止政府補助" if m else "被停止政府補助"
    dates = [d for d in (_roc(x) for x in ROC_DATE.finditer(content or "")) if d]
    return f"{note}（至 {dates[-1].isoformat()}）" if dates else note


# 兒少權益（LK-172）：依處分條號分級。第 107 條（虐待、妨害身心健康、未通報、提供不安全設施）、
# 第 108 條第 2 項（廢止設立許可）、處分內容寫到「停辦」→ 重大；其餘（第 105、108 條第 1 項、第 97 條…）一般。
# 第 84 條第 3 項的法定說明本身就有「拒不遵從停辦或停辦屆滿未改」（評鑑丙丁等未改善），不算命令停辦，比對前先拿掉。
CHILD_ARTICLE = re.compile(r"權益保障法第\s*(\d+)\s*條(?:第\s*(\d+)\s*項)?")
CHILD_EVAL_PHRASE = re.compile(r"拒不遵從停辦或停辦屆滿未改(?:善)?")
CHILD_VIOLATION = re.compile(r"：([^）]+)）")


def child_welfare_level(content: str, reason: str, law: str) -> tuple[str, str]:
    m = CHILD_ARTICLE.search(law or "")
    article, para = (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)
    detail = CHILD_VIOLATION.search(law or "")
    what = detail.group(1).strip() if detail else ""
    if article == 107:
        return MAJOR, f"{what or '虐待、妨害兒少身心健康或設施不安全'}（兒少權益法第 107 條）"
    if article == 108 and para == 2:
        return MAJOR, "兒少福利機構被廢止設立許可"
    if "停辦" in CHILD_EVAL_PHRASE.sub("", f"{content}\n{reason}"):
        return MAJOR, "兒少福利機構被命令停辦"
    return GENERAL, ""


# 長期照顧（LK-350）：只看條號。第 44 條（沒有適當照顧與保護、傷害或侵害服務對象權益）→ 重大；
# 第 23 條（沒有許可就設立、擴充、遷移）與其他 → 一般。
# 說明只講法條管的事：名冊的事由常照抄整條條文（「遺棄、身心虐待、歧視…」），看不出是哪一種，不能寫成虐待。
LTC_ARTICLE_44 = re.compile(r"第\s*44\s*條")


def long_term_care_level(law: str) -> tuple[str, str]:
    if LTC_ARTICLE_44.search(law or ""):
        return MAJOR, "沒有妥善照顧或保護服務對象（長期照顧服務法第 44 條）"
    return GENERAL, ""


# 教保服務（LK-349）：來源的說明是固定句子，寫到「不當對待」→ 重大；超收、收費、用人、師生比與其他 → 一般
def preschool_level(content: str) -> tuple[str, str]:
    if "不當對待" in (content or ""):
        return MAJOR, "園所人員不當對待幼兒"
    return GENERAL, ""


def fundraising_notes(content: str, reason: str) -> list[str]:
    text = f"{content}\n{reason}"
    return [label for label, field, rx in FUNDRAISING_MAJOR if re.search(rx, content if field == "content" else text)]


def classify(category: str, content: str = "", reason: str = "", fine_text: str = "", law: str = "") -> tuple[str, str]:
    """回傳 (等級, 狀況說明)。狀況說明只有重大才有；判斷不出來就空字串，前台只標「重大」。"""
    content, reason, fine_text, law = content or "", reason or "", fine_text or "", law or ""
    if category == "procurement":
        return MAJOR, suspension_note(content)
    if category == "subsidy_stop":  # LK-67：薪資未全額給付、薪資回捐被停止補助，一律重大
        return MAJOR, subsidy_stop_note(content)
    if category == "child_welfare":
        return child_welfare_level(content, reason, law)
    if category == "long_term_care":
        return long_term_care_level(law)
    if category == "preschool":
        return preschool_level(content)
    if category == "fundraising":
        notes = fundraising_notes(content, reason)
        return (MAJOR, "、".join(notes)) if notes else (GENERAL, "")
    if category == "labor":
        if LABOR_LATE_FEE.search(content):
            return MINOR, ""
        law = law or labor_law(content)
        if _labor_rights(law):
            return GENERAL, ""
        if _labor_procedural_only(law):
            return MINOR, ""
        fine = amount(fine_text)
        return (MINOR, "") if fine is not None and fine < LABOR_GENERAL_FROM else (GENERAL, "")
    if category == "environment":
        fine = amount(fine_text)
        return (MINOR, "") if fine is not None and fine < ENVIRONMENT_GENERAL_FROM else (GENERAL, "")
    return GENERAL, ""


def reclassify(penalty_model, batch: int = 1000) -> dict[str, int]:
    """整批重算（維護指令與 migration 共用，所以吃 model 類別、不呼叫 save）：管理員指定的只更新狀況說明。
    回傳改了幾筆與各等級筆數。"""
    changed, counts = 0, {MAJOR: 0, GENERAL: 0, MINOR: 0}
    pending = []
    fields = ("id", "category", "content", "reason", "fine_text", "law", "level", "level_source", "level_note")
    for p in penalty_model.objects.only(*fields).iterator(chunk_size=batch):
        before = (p.law, p.level, p.level_note)
        if p.category == "labor" and not p.law:
            p.law = labor_law(p.content)
        level, note = classify(p.category, p.content, p.reason, p.fine_text, p.law)
        if p.level_source != "admin":
            p.level = level
        p.level_note = note if p.level == MAJOR else ""
        counts[p.level] = counts.get(p.level, 0) + 1
        if (p.law, p.level, p.level_note) != before:
            pending.append(p)
            changed += 1
        if len(pending) >= batch:
            penalty_model.objects.bulk_update(pending, ["law", "level", "level_note"])
            pending = []
    if pending:
        penalty_model.objects.bulk_update(pending, ["law", "level", "level_note"])
    return {"changed": changed, **counts}
