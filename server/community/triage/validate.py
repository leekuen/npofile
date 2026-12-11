"""AI 初判的伺服器驗證（LK-277）：Claude 的建議只是建議，每一個動作都由這裡重驗，過了才給一鍵套用。

動作只有五種（白名單）：填基本欄位、掛報告文件、建財務年度、修文件年度或種類、退回組織提供的審核項。
沒過的降成「只列建議」並寫原因。套用當下（apply.py）會再驗一次，因為初判完到按下去之間資料可能變了。
"""

from __future__ import annotations

import re

from npofile_crawler.financials import REVENUE_FIELDS

from orgs import period

# 每份檔的歸類（固定 schema 的 enum）
CATEGORIES = {
    "annual_financial": "全會年度財報",
    "project_fund": "勸募專案收支報表",
    "work": "工作／成果報告",
    "annual": "年報",
    "combined": "財報＋成果合訂本",
    "donor_list": "捐款人名冊",
    "partial_year": "不滿一年的報表",
    "not_report": "不是報告",
    "unknown": "看不出來",
}
# 歸類 → 掛成哪一種文件、要不要勾合訂本；不在這裡的不給掛
# 勸募專案收支報告不算全會財報，歸成果報告（使用者 12/10 的取捨規則）
DOC_KIND = {
    "annual_financial": ("financial", False),
    "combined": ("financial", True),
    "project_fund": ("work", False),
    "work": ("work", False),
    "annual": ("annual", False),
}
# 可以建財務年度的歸類（全會、滿一年）
FINANCIAL_CATEGORIES = ("annual_financial", "combined")

# 填基本欄位：初判可以建議的欄位 → Organization 欄位（mission 另外處理）
FIELD_LABELS = {
    "website": "官網",
    "phone": "電話",
    "contact_address": "聯絡地址",
    "org_type": "團體類型",
    "mission": "成立宗旨",
}
FIELD_MAX = {"website": 500, "phone": 50, "contact_address": 300, "org_type": 50, "mission": 2000}

# 「修文件年度或種類」只動這些來源的文件；政府來源（社家署等）的不動
EDITABLE_DOC_SOURCES = ("組織官網", "組織提供", "")

FIGURE_FIELDS = (
    "total_revenue", "contributions", "government_grants", "program_service_revenue", "investment_income",
    "other_revenue", "total_expenses", "program_expenses", "admin_expenses", "fundraising_expenses",
    "personnel_expenses", "office_expenses", "activity_expenses", "surplus", "total_assets",
    "total_liabilities", "net_assets",
)
TOLERANCE = 1  # 元：四捨五入的差

_SPACE_RE = re.compile(r"\s+")


def norm(text: str) -> str:
    """比對用：去空白、台換臺。"""
    return _SPACE_RE.sub("", text or "").replace("台", "臺")


def sum_checks(fig: dict) -> list[dict]:
    """三條加總，回傳每條的結果：{"name", "ok"（True／False／None＝驗不了）, "detail"}。"""

    def v(k):
        x = fig.get(k)
        return x if isinstance(x, int) and not isinstance(x, bool) else None

    out = []
    parts = [v(k) for k in REVENUE_FIELDS[1:]]
    given = [p for p in parts if p is not None]
    total = v("total_revenue")
    if total is None or len(given) < 2:
        out.append({"name": "收入各項加總＝收入合計", "ok": None, "detail": "缺欄位，驗不了"})
    else:
        s = sum(given)
        out.append({"name": "收入各項加總＝收入合計", "ok": abs(s - total) <= TOLERANCE,
                    "detail": f"{s:,} ／ {total:,}"})
    rev, exp, sur = v("total_revenue"), v("total_expenses"), v("surplus")
    if None in (rev, exp, sur):
        out.append({"name": "收入－支出＝本期餘絀", "ok": None, "detail": "缺欄位，驗不了"})
    else:
        out.append({"name": "收入－支出＝本期餘絀", "ok": abs(rev - exp - sur) <= TOLERANCE,
                    "detail": f"{rev - exp:,} ／ {sur:,}"})
    a, l, n = v("total_assets"), v("total_liabilities"), v("net_assets")
    if None in (a, l, n):
        out.append({"name": "資產－負債＝淨值", "ok": None, "detail": "缺欄位，驗不了"})
    else:
        out.append({"name": "資產－負債＝淨值", "ok": abs(a - l - n) <= TOLERANCE, "detail": f"{a - l:,} ／ {n:,}"})
    return out


def figures_ok(fig: dict) -> tuple[bool, str]:
    """至少收支那條驗得到，而且驗得到的全部對得上。"""
    checks = sum_checks(fig)
    if checks[1]["ok"] is None:
        return False, "收入、支出、本期餘絀缺一，收支那條驗不了"
    bad = [c["name"] for c in checks if c["ok"] is False]
    if bad:
        return False, "加總對不上：" + "、".join(bad)
    return True, ""


def identity(file: dict, cls: dict | None, org) -> tuple[bool, str]:
    """這份檔是不是這個組織的。伺服器讀得到文字就由伺服器判；掃描檔（沒有文字層）只在檔案是從登記官網連出去、
    而且 Claude 讀到的統編或登記名稱吻合時才算（開發備註〈身分檢查〉）。"""
    ident = file.get("ident")
    if ident == "match":
        return True, ""
    if ident == "other_ubn":
        return False, f"檔裡寫的是別的統編（{'、'.join(file.get('other_ubns') or [])}），這份不掛"
    if ident == "no_match":
        return False, "檔裡找不到這個組織的統編或跟登記名稱完全相同的名稱"
    # no_text：掃描檔
    cls = cls or {}
    said_ubn = (cls.get("ubn_in_file") or "").strip()
    if said_ubn and said_ubn != org.ubn:
        return False, f"檔裡寫的是別的統編（{said_ubn}），這份不掛"
    said_name = norm(cls.get("name_in_file") or "")
    if not file.get("from_site"):
        return False, "掃描檔（伺服器讀不到文字），而且不是從登記官網連出去的，要人工確認是這個組織的"
    if said_ubn == org.ubn or (said_name and said_name == norm(org.name)):
        return True, ""
    return False, "掃描檔（伺服器讀不到文字），Claude 也沒讀到這個組織的統編或登記名稱"


class Context:
    """驗證要用的現況：組織、讀到的檔、Claude 對每份檔的歸類、站上已有的東西。"""

    def __init__(self, org, files: list[dict], classes: dict[int, dict], *, mission_exists: bool,
                 doc_urls: set[str], fin_years: set[int], docs: dict[int, dict], records: dict[int, dict]):
        self.org = org
        self.files = {f["no"]: f for f in files}
        self.classes = classes
        self.mission_exists = mission_exists
        self.doc_urls = doc_urls
        self.fin_years = fin_years
        self.docs = docs  # 站上已有的文件：id → {"year", "kind", "source_name", "title", "url"}
        self.records = records  # 這筆提交產生、還在待審核的 CrawlRecord：id → {"kind", "url", "year"}
        self.since = period.since_roc_year()
        self.this_year = period.today().year - 1911

    def file_text(self) -> str:
        return norm(" ".join(f.get("text") or "" for f in self.files.values()))


def _file(ctx: Context, action: dict) -> tuple[dict | None, dict | None, str]:
    no = action.get("file_no")
    f = ctx.files.get(no) if isinstance(no, int) else None
    if f is None:
        return None, None, "引用的檔號不在這次讀到的檔案清單裡"
    if f.get("error"):
        return None, None, f"檔案 {no} 讀不到"
    return f, ctx.classes.get(no) or {}, ""


def check(action: dict, ctx: Context) -> tuple[dict | None, str]:
    """驗一個動作。過了回（整理過、只留伺服器認的欄位的動作, ""），沒過回（None, 原因）。"""
    kind = action.get("type")
    org = ctx.org
    if kind == "set_field":
        field = action.get("field")
        value = (action.get("value") or "").strip()
        if field not in FIELD_LABELS or not value:
            return None, "欄位不在可以填的範圍"
        if len(value) > FIELD_MAX[field]:
            return None, "內容太長"
        f, cls, why = _file(ctx, action)
        if f is None:
            return None, why
        ok, why = identity(f, cls, org)
        if not ok:
            return None, why
        if field == "mission":
            if ctx.mission_exists:
                return None, "站上已經有成立宗旨，不覆蓋"
            if norm(value) not in norm(f.get("text") or ""):
                return None, "宗旨在讀到的檔裡找不到原文"
        else:
            if field in (org.locked_fields or []):
                return None, f"{FIELD_LABELS[field]}被管理員鎖定，不改"
            if getattr(org, field):
                return None, f"站上已經有{FIELD_LABELS[field]}，不覆蓋"
            if field == "website":
                return None, "組織原本沒登記官網，「填官網」只列建議、要人工確認"
            if norm(value) not in norm(f.get("text") or ""):
                return None, f"{FIELD_LABELS[field]}在讀到的檔裡找不到原文"
        return {"type": "set_field", "field": field, "value": value, "file_no": f["no"],
                "label": f"填{FIELD_LABELS[field]}：{value[:60]}"}, ""

    if kind == "add_document":
        f, cls, why = _file(ctx, action)
        if f is None:
            return None, why
        cat = cls.get("category")
        if cat == "donor_list":
            return None, "捐款人名冊不收"
        if cat not in DOC_KIND:
            return None, f"這份歸類是「{CATEGORIES.get(cat, '看不出來')}」，不掛"
        if not f.get("chain_ok"):
            return None, "這份檔不是從登記官網或送件網址那一頁連出去的"
        ok, why = identity(f, cls, org)
        if not ok:
            return None, why
        year = cls.get("year_roc")
        if not isinstance(year, int) or year < ctx.since or (ctx.this_year and year > ctx.this_year):
            return None, "年度看不出來或不在近 5 年"
        if f["url"] in ctx.doc_urls:
            return None, "站上已經有這份"
        doc_kind, also = DOC_KIND[cat]
        title = (f.get("title") or "")[:200] or f"{year}年度報告"
        label = {"financial": "財務報告", "annual": "年報", "work": "工作／成果報告"}[doc_kind]
        return {"type": "add_document", "file_no": f["no"], "url": f["url"], "found_on": f.get("found_on") or "",
                "title": title, "year": year, "doc_kind": doc_kind, "also_report": also,
                "origin": f.get("origin") or "",
                "label": f"掛 {year} 年{label}{'（合訂本，財報與成果報告都算）' if also else ''}：{title[:60]}"}, ""

    if kind == "add_financial":
        f, cls, why = _file(ctx, action)
        if f is None:
            return None, why
        cat = cls.get("category")
        if cat == "partial_year":
            return None, "不滿一年的報表不建財務年度"
        if cat == "project_fund":
            return None, "勸募專案收支報表不是全會財報，不建財務年度"
        if cat not in FINANCIAL_CATEGORIES:
            return None, f"這份歸類是「{CATEGORIES.get(cat, '看不出來')}」，不建財務年度"
        ok, why = identity(f, cls, org)
        if not ok:
            return None, why
        fig = f.get("record_figures") or cls.get("figures") or {}
        year = fig.get("year") or cls.get("year_roc")
        if not isinstance(year, int) or year < ctx.since:
            return None, "年度看不出來或不在近 5 年"
        if year in ctx.fin_years:
            return None, f"站上已經有 {year} 年的財務年度，不覆蓋"
        ok, why = figures_ok(fig)
        if not ok:
            return None, why + "；只掛文件、不填數字"
        figures = {k: fig[k] for k in FIGURE_FIELDS if isinstance(fig.get(k), int) and not isinstance(fig.get(k), bool)}
        note = (action.get("note") or "")[:300]
        return {"type": "add_financial", "file_no": f["no"], "year": year, "figures": figures, "url": f["url"],
                "title": (f.get("title") or "")[:200], "note": note,
                "label": f"建 {year} 年財務年度（收入 {figures.get('total_revenue', 0):,}、支出 {figures.get('total_expenses', 0):,}）"}, ""

    if kind == "fix_document":
        doc_id = action.get("document_id")
        doc = ctx.docs.get(doc_id) if isinstance(doc_id, int) else None
        if doc is None:
            return None, "這份文件不是這個組織在站上的文件"
        if doc["source_name"] not in EDITABLE_DOC_SOURCES:
            return None, f"這份文件來源是「{doc['source_name']}」（政府），不改"
        year, doc_kind = action.get("year"), action.get("doc_kind")
        if doc_kind not in ("financial", "annual", "work") or not isinstance(year, int) or year < 50:
            return None, "年度或種類不對"
        if (year, doc_kind) == (doc["year"], doc["kind"]):
            return None, "跟站上一樣，不用改"
        return {"type": "fix_document", "document_id": doc_id, "year": year, "doc_kind": doc_kind,
                "label": f"把「{doc['title'][:40]}」改成 {year} 年"
                         f"{ {'financial': '財務報告', 'annual': '年報', 'work': '工作／成果報告'}[doc_kind]}"}, ""

    if kind == "reject_record":
        rec_id = action.get("record_id")
        rec = ctx.records.get(rec_id) if isinstance(rec_id, int) else None
        if rec is None:
            return None, "不是這筆提交產生、還在待審核的資料"
        return {"type": "reject_record", "record_id": rec_id,
                "label": f"退回審核項 #{rec_id}（{rec.get('title') or rec.get('url') or ''}）"[:120]}, ""

    return None, "不在可以套用的動作範圍"


def split(actions: list[dict], ctx: Context) -> tuple[list[dict], list[dict]]:
    """把 Claude 建議的動作分成可套用、只列建議兩堆。同一個目標（同一份檔、同一年、同一欄）只留第一個。"""
    ok, held, seen = [], [], set()
    for a in actions[:30]:
        good, why = check(a, ctx)
        if good is not None:
            key = (good["type"], good.get("url") or good.get("field") or good.get("document_id")
                   or good.get("record_id"), good.get("year"))
            if key in seen:
                continue
            seen.add(key)
            good["id"] = len(ok)
            ok.append(good)
        else:
            held.append({"type": a.get("type") or "", "label": _held_label(a, ctx), "why": why})
    return ok, held


def _held_label(a: dict, ctx: Context) -> str:
    kind = a.get("type")
    f = ctx.files.get(a.get("file_no")) if isinstance(a.get("file_no"), int) else None
    name = (f.get("title") or f.get("url")) if f else ""
    if kind == "set_field":
        return f"填{FIELD_LABELS.get(a.get('field'), a.get('field') or '欄位')}：{(a.get('value') or '')[:60]}"
    if kind == "add_document":
        return f"掛報告文件：{name[:80]}"
    if kind == "add_financial":
        return f"建財務年度：{name[:80]}"
    if kind == "fix_document":
        return f"修文件 #{a.get('document_id')} 的年度或種類"
    if kind == "reject_record":
        return f"退回審核項 #{a.get('record_id')}"
    return (a.get("note") or "其他建議")[:120]
