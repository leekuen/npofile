"""衛福部社家署 CRC 資訊網「兒少法裁罰專區」：縣市政府依兒少權益法處分的兒少福利機構（LK-172）。

2024 年起各縣市公布姓名或名稱的兒少權益法裁罰都登錄在這裡（22 縣市一個入口）。只抓「對象是機構」的列表
（`target=componey`，網站原拼字；不帶 `dosearch=true` 列表是空的），每筆再讀詳情頁。
首次連線會 302 到 `?AspxAutoDetectCookieSupport=1` 並發 cookie：PoliteClient 跟著轉址、cookie 留在同一個 client，不用特別處理。

人名一律不存（LK-171／LK-172）：
- 詳情頁的「負責人」「行為人」欄不收；機構名稱裡夾帶的人名（「(負責人某某)」「某某即○○中心」「某某未立案托嬰中心」）切掉。
- 機構欄其實寫的是個人姓名（未立案收托的保母，「楊某某(托嬰中心稽查時尚無招牌)」）、或只寫「未立案托嬰中心」這種
  認不出是哪個機構的：整筆不收（等同行為人紀錄，票的邊界）。
- 事實摘要裡出現負責人、行為人姓名的，換成「○○○」。

排程：每天一次，只讀列表第 1 頁＋沒抓過的詳情；第 1 頁最舊的機構還沒收過時才往下翻（第一次會整份回補）。
2026-12-02 實測機構列表 184 筆（2 頁），robots.txt 404（沒有限制）。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from datetime import date

from bs4 import BeautifulSoup

from .grants import OrgMatcher
from .http import PoliteClient
from .items import Item

KEY = "sfaa_child_welfare"
SITE = "https://crc.sfaa.gov.tw"
LIST_PAGE = SITE + "/ChildYoungLaw/Sanction"
LIST_URL = LIST_PAGE + "?page={page}&pagesize={size}&target=componey&dosearch=true"
DETAIL_URL = SITE + "/ChildYoungLaw/Detail/{id}"
SOURCE_NAME = "衛生福利部社會及家庭署 兒少權益保障資訊網 兒少法裁罰專區"
PAGE_SIZE = 100
MAX_PAGES = 50  # 防呆：網站改版、總頁數讀錯時不要一直翻

DETAIL_ID_RE = re.compile(r"/ChildYoungLaw/Detail/(\d+)")
TOTAL_PAGES_RE = re.compile(r"共\s*(\d+)\s*頁")
DOT_DATE_RE = re.compile(r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})")

# 認得出是機構的字（名稱太短又沒有這些字的，多半是個人姓名）
INSTITUTION_RE = re.compile(
    r"托嬰|托育|中心|學園|育幼|家園|之家|機構|基金會|協會|法人|幼兒園|團契|教會|寶貝屋|課後照顧|安置|兒童之家|少年|兒童|家庭"
)
# 只寫類別、認不出是哪一家的名稱
GENERIC_RE = re.compile(r"^(?:未立案)?(?:兒童及少年福利機構|托嬰中心|兒少福利機構|課後照顧服務班及中心)?$")
VIOLATED_RE = re.compile(r"^((?:違反)?第.+?規定)(.*)$")
PAREN_RE = re.compile(r"[（(][^（）()]*[）)]")
MASK = "○○○"


def _text(node) -> str:
    return " ".join(node.get_text(" ", strip=True).split()) if node is not None else ""


def dot_date(text: str) -> date | None:
    """「2025.08.05」→ 2025-08-05；解析不了回 None。"""
    m = DOT_DATE_RE.search(text or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def authority(county: str) -> str:
    """「台南市」→「臺南市政府」、「花蓮縣」→「花蓮縣政府」。"""
    county = (county or "").strip().replace("台", "臺")
    return f"{county}政府" if county else ""


# ── 列表 ─────────────────────────────────────────────────────────────


def list_rows(html: str) -> list[tuple[str, str]]:
    """列表每一列的（詳情編號, 裁罰對象原文），照出現順序、去重。裁罰對象原文含人名，只拿來判斷要不要讀詳情，不存。"""
    soup = BeautifulSoup(html, "html.parser")
    rows: list[tuple[str, str]] = []
    for tr in soup.select("div.tr[role=row]"):
        link = tr.select_one("a[href*='/ChildYoungLaw/Detail/']")
        m = DETAIL_ID_RE.search(link.get("href", "")) if link is not None else None
        if m and m.group(1) not in {r[0] for r in rows}:
            rows.append((m.group(1), _text(tr.select_one("[data-th=裁罰對象]"))))
    return rows


def total_pages(html: str) -> int | None:
    """「第 1 頁，共 2 頁」→ 2；讀不到回 None。"""
    m = TOTAL_PAGES_RE.search(html)
    return int(m.group(1)) if m else None


# ── 詳情 ─────────────────────────────────────────────────────────────


def parse_detail(html: str, did: str) -> dict | None:
    """詳情頁 → 一筆原始資料（含負責人、行為人姓名，只給清人名用，不存）；讀不到裁罰對象回 None。"""
    soup = BeautifulSoup(html, "html.parser")
    rows: dict = {}
    for tr in soup.select("div.formTable div.tr"):
        head, cell = tr.select_one("[role=columnheader]"), tr.select_one("[role=cell]")
        if head is not None and cell is not None:
            rows[_text(head)] = cell
    target = rows.get("裁罰對象")
    if target is None:
        return None
    institution, persons, kinds = "", [], []
    for col in target.select("span.col"):
        title_node = col.select_one(".detailTitle")
        title = _text(title_node)
        if title_node is not None:
            title_node.extract()
        value = _text(col)
        kinds.append(title)
        if title in ("負責人", "行為人"):
            persons += [p for p in re.split(r"[、,，/／\s]+", value) if p and p != "無"]
        elif title == "兒童及少年福利機構" and not institution:
            institution = value
    # 「違反第84條第3項規定</br>經評鑑丙等或丁等…」：條號與法定說明之間是一個不成對的 </br>，各家解析器處理不同，改用「規定」切
    violated = re.sub(r"\s+", "", _text(rows.get("違法條文")))
    m = VIOLATED_RE.match(violated)
    violated_no, violated_desc = (m.group(1), m.group(2)) if m else (violated, "")
    return {
        "id": did,
        "decided_on": dot_date(_text(rows.get("裁罰日期"))),
        "county": _text(rows.get("縣市名稱")).replace("台", "臺"),
        "kinds": kinds,
        "institution": institution,
        "persons": persons,
        "basis": _text(rows.get("裁罰依據")),
        "violated": violated_no,
        "violated_desc": violated_desc,
        # 事實摘要格子裡還有「下載公告檔案」連結（檔名常含人名），只取摘要文字
        "summary": _text(summary.select_one(".textarea") or summary) if (summary := rows.get("事實摘要")) is not None else "",
    }


# 括號裡不是人名的註記
STATUS_WORDS = {"停業", "已停業", "歇業", "已歇業", "已更名", "更名", "未立案", "已立案", "無"}
# 機構名稱結尾的字：後面再接 2～3 個字（不是分校、分部）的，是夾帶的人名（「…托嬰中心(已更名)李某某」）
NAME_END_RE = re.compile(r"^(.*(?:托嬰中心|育幼院|學園|幼兒園|家園|之家|中心))([一-鿿]{2,3})$")
BRANCH_RE = re.compile(r"[校分部館區所]")


def persons_in_name(name: str) -> list[str]:
    """機構欄裡夾帶的人名：「(負責人尤某某)」「(柯某某)」這種括號，和名稱最後面接的姓名。"""
    found = [m.group(1) for m in re.finditer(r"負責人[：:]?\s*([一-鿿]{2,4})", name or "")]
    found += [x for x in re.findall(r"[（(]([一-鿿]{2,4})[）)]", name or "") if x not in STATUS_WORDS]
    bare = PAREN_RE.sub("", re.sub(r"\s+", "", name or ""))
    m = NAME_END_RE.match(bare)
    if m and not BRANCH_RE.search(m.group(2)):
        found.append(m.group(2))
    return found


def strip_parens(text: str) -> str:
    text = re.sub(r"\s+", "", text or "")
    while (stripped := PAREN_RE.sub("", text)) != text:
        text = stripped
    return text


def clean_name(raw: str, persons: Iterable[str] = ()) -> str:
    """機構欄 → 只剩機構名稱：去括號註記、去夾帶的人名與「即」（「某某即小樹苗教育中心」）、去空白。
    回傳空字串＝認不出是哪個機構（只有個人姓名、或只寫「未立案托嬰中心」），整筆不收。"""
    persons = [p for p in {*persons, *persons_in_name(raw)} if p]
    name = strip_parens(raw)
    for p in sorted(persons, key=len, reverse=True):
        name = name.replace(p, "")
    name = re.sub(r"^(?:未立案)?[即/／、]+", "", name).strip("/／、")
    if not name or GENERIC_RE.match(name) or not INSTITUTION_RE.search(name):
        return ""
    return name


def maybe_institution(list_text: str) -> bool:
    """列表上的「裁罰對象」（「機構 負責人」「機構//行為人」「姓名(托嬰中心稽查時尚無招牌)」）看起來可能是機構，才讀詳情。
    只寫個人姓名、或只寫「未立案托嬰中心」的不讀（反正不收），每天排程才不會一直重讀同一批。"""
    head = strip_parens((list_text or "").split("//")[0])
    head = re.sub(r"^(?:未立案)?[/／]", "", head)
    return bool(head) and not GENERIC_RE.match(head) and bool(INSTITUTION_RE.search(head))


def scrub(text: str, persons: Iterable[str]) -> str:
    """事實摘要裡的負責人、行為人姓名換成 ○○○（連後面的「女士」「先生」）。"""
    text = text or ""
    for p in sorted({p for p in persons if len(p) >= 2}, key=len, reverse=True):
        text = re.sub(re.escape(p) + r"(?:女士|先生|小姐)?", MASK, text)
    return text


def law_text(row: dict) -> str:
    """「兒童及少年福利與權益保障法第108條第1項（違反第84條第3項：經評鑑丙等或丁等，拒不遵從停辦或停辦屆滿未改）」。"""
    basis = row["basis"]
    violated = re.sub(r"^違反|規定$", "", row["violated"]).strip()
    detail = "：".join(x for x in (f"違反{violated}" if violated else "", row["violated_desc"]) if x)
    return (f"{basis}（{detail}）" if detail else basis)[:300]


def to_item(row: dict, name: str, ubn: str) -> Item:
    persons = [*row["persons"], *persons_in_name(row["institution"])]
    summary = scrub(row["summary"], persons)
    if summary in ("", "無"):
        summary = row["violated_desc"] or "違反兒少權益法"
    return Item(
        kind="penalty",
        ubn=ubn,
        external_id=f"{KEY}-{row['id']}",
        source_url=DETAIL_URL.format(id=row["id"]),
        data={
            "category": "child_welfare",
            "org_name": name,
            "county": row["county"],
            "authority": authority(row["county"]),
            "decided_on": row["decided_on"],
            "law": law_text(row),
            "content": summary,
        },
    )


def parent_name(name: str) -> str:
    """「財團法人基督教更生團契附設花蓮縣私立信望愛少年學園」→「財團法人基督教更生團契」：
    OrgMatcher 的附設規則只認「基金會、協會…」結尾的上層，兒少機構的母法人常是「團契」「教會」「育幼院」，這裡補一刀。"""
    m = re.match(r"^(.{4,}?)(?:附設|附屬)", name or "")
    return m.group(1) if m else ""


def match(matcher: OrgMatcher, name: str) -> str:
    """機構名稱 → 統編：整個名稱、OrgMatcher 的附設規則，再試「附設」前面的母法人；都對不到回空字串。"""
    hit = matcher.match(name)
    if hit is None and (parent := parent_name(name)):
        hit = matcher.match(parent)
    return hit[0] if hit else ""


def to_items(rows: Iterable[dict], matcher: OrgMatcher, dropped: list[int] | None = None) -> Iterator[Item]:
    """認得出機構的都收：對得上組織的帶統編，對不上的統編空白（進「對不上組織」）。認不出機構的（個人姓名）不收。"""
    for row in rows:
        name = clean_name(row["institution"], row["persons"])
        if not name:
            if dropped is not None:
                dropped[0] += 1
            continue
        yield to_item(row, name, match(matcher, name))


# ── 抓取 ─────────────────────────────────────────────────────────────


def new_ids(client: PoliteClient, have: set[str], listed: list[int] | None = None) -> list[str]:
    """讀列表：第 1 頁一定讀；這一頁最舊的那筆機構還沒收過（第一次回補、或上次被筆數上限切斷）才翻下一頁。
    回傳看起來是機構、還沒收過的詳情編號（新的在前）。"""
    wanted: list[str] = []
    page, pages = 1, 1
    while page <= min(pages, MAX_PAGES):
        html = client.get(LIST_URL.format(page=page, size=PAGE_SIZE)).text
        rows = list_rows(html)
        if page == 1 and not rows:
            raise RuntimeError("兒少法裁罰專區列表一筆都沒有（網站可能改版，或查詢參數失效）")
        if listed is not None:
            listed[0] += len(rows)
        pages = total_pages(html) or page
        candidates = [i for i, text in rows if maybe_institution(text)]
        wanted += [i for i in candidates if f"{KEY}-{i}" not in have and i not in wanted]
        if len(rows) < PAGE_SIZE or (candidates and f"{KEY}-{candidates[-1]}" in have):
            break
        page += 1
    return wanted


def fetch(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = (),
          have: set[str] | None = None, listed: list[int] | None = None,
          skipped: list[str] | None = None) -> Iterator[Item]:
    """have＝已收過的來源編號（不再讀詳情）；limit 算的是讀幾份詳情；skipped 記「認不出機構、不收」幾筆。"""
    have = have or set()
    ids = new_ids(client, have, listed)
    if limit is not None:
        ids = ids[:limit]
    matcher = OrgMatcher(orgs)
    dropped = [0]

    def rows() -> Iterator[dict]:
        for did in ids:
            row = parse_detail(client.get(DETAIL_URL.format(id=did)).text, did)
            if row is None:
                raise RuntimeError(f"兒少法裁罰詳情頁 {did} 讀不到裁罰對象（網站可能改版）")
            yield row

    yield from to_items(rows(), matcher, dropped)
    if skipped is not None and dropped[0]:
        skipped.append(f"機構欄是個人姓名或認不出機構 {dropped[0]} 筆（不收）")
