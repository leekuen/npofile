"""教育部全國教保資訊網「裁罰紀錄查詢」：地方政府處分的幼兒園、教保服務中心（LK-349）。

ASP.NET 表單：查詢頁 → 送出園名關鍵字 → 一頁 10 家、按「下一頁」翻 → 每家再讀明細（同一個連線才讀得到）。
列表上看不出哪家有新處分，所以每次都整份重讀：2027-01-01 實測 5 個關鍵字共 91 家、171 筆，約 120 個請求，一週一次。
主機漏送中繼憑證，由 extra_certs 補；ap 子站的 robots.txt 回的是一般網頁（視為沒有限制），資料宣告頁沒有禁止自動讀取。
任何一頁讀不出來、被擋（403、429）就停，不繞過；已讀到的照存。

只收「罰機構」的：明細「負責人/行為人」欄寫「負責人：」的。「行為人：」（老師、保育員）不收；
寫「負責人」但依據是教保服務人員條例第 40 條、第 46 條第 2 項（只罰個人）的也不收。
姓名不存：那一欄只看是哪一種，其餘文字裡若出現同一個姓名換成○○○。

**用「處分時園名」對組織**：委託經營的園所會換承辦單位，用現在的園名會把前一手的處分算到新承辦單位頭上。
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date

from bs4 import BeautifulSoup

from .child_welfare import authority, parent_name, scrub
from .grants import OrgMatcher
from .http import PoliteClient
from .items import Item
from .labor import operator_name

KEY = "moe_preschool"
SOURCE_NAME = "教育部全國教保資訊網 幼兒園裁罰紀錄"
SEARCH_URL = "https://ap.ece.moe.edu.tw/webecems/punishSearch.aspx"
DETAIL_URL = "https://ap.ece.moe.edu.tw/webecems/dtl/punish_view.aspx?sch={sch}"
KEYWORDS = ("基金會", "法人", "協會", "非營利", "委託")
MAX_PAGES = 100  # 防呆：翻頁失效時不要一直翻（2027-01-01 最多的關鍵字不到 10 頁）

DETAIL_RE = re.compile(r"punish_view\.aspx\?sch=([A-Za-z0-9+/=%]+)")
SLASH_DATE_RE = re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})")
ROLE_RE = re.compile(r"(負責人|行為人)：(.*)", re.S)
# 教保服務人員條例只罰個人的條文
PERSON_ONLY_RE = re.compile(r"教保服務人員條例第(?:40條|46條第2項)")
AMENDED_RE = re.compile(r"[（(][\d/]+修正公布[）)]")
FINE_RE = re.compile(r"罰鍰：([\d,]+)元")
TRUST_PAREN_RE = re.compile(r"[（(][^（）()]*(?:委託|辦理)[^（）()]*[）)]$")
OPERATOR_RE = re.compile(r"[（(]委託([^（）()]+?)(?:辦理|經營)[）)]$")  # 受託的也有學校（「財團法人實踐大學」），labor 的規則認不到
DETAIL_HEADERS = ["處分日期", "處分時園名", "裁處文號", "處分依據", "違反之規定", "負責人/行為人", "處分內容"]


@dataclass(frozen=True)
class School:
    name: str
    city: str
    area: str
    sch: str  # 明細頁的參數：每次查詢都不同，只在同一個連線有效


@dataclass(frozen=True)
class Row:
    """一筆罰機構的處分。沒有負責人姓名。"""
    city: str
    decided_on: date
    name: str  # 處分時園名
    document_no: str
    basis: str  # 「幼兒教育及照顧法第52條第6款」
    violated: str  # 「第43條第3項-費用超收」
    detail: str  # 「幼兒園收費超過備查數額及項目。」
    penalty: str  # 「罰鍰：36,000元」「停止招生：2022/11/10~2023/01/31」


class PageChanged(RuntimeError):
    """頁面跟認得的不一樣（改版或被擋）：停下來等人看。訊息不放頁面內容。"""


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


# ── 列表 ─────────────────────────────────────────────────────────────


def form_fields(soup: BeautifulSoup) -> dict[str, str]:
    fields = {i["name"]: i.get("value", "") for i in soup.select("input[type=hidden]") if i.get("name")}
    if "__VIEWSTATE" not in fields:
        raise PageChanged("教保資訊網的裁罰查詢頁沒有表單（網站改版或被擋）")
    return fields


def schools(soup: BeautifulSoup) -> list[School]:
    out = []
    for link in soup.select("a[id^=GridView1_lbView_]"):
        i = link["id"].rsplit("_", 1)[1]
        cells = [soup.select_one(f"#GridView1_lbl{f}_{i}") for f in ("SchName", "City", "Area")]
        m = DETAIL_RE.search(link.get("onclick", ""))
        if m is None or any(c is None for c in cells):
            raise PageChanged("教保資訊網的裁罰列表讀不出園名或明細連結（網站可能改版）")
        out.append(School(*(_squash(c.get_text()) for c in cells), sch=m.group(1)))
    return out


def search(client: PoliteClient, keyword: str) -> Iterator[list[School]]:
    """一個關鍵字的每一頁。一筆都沒有、或翻頁翻不動就報錯。"""
    form = {"ddlKey": "school_name", "txtKeyNameS": keyword, "ddlCityS": "", "ddlAreaS": ""}
    soup = BeautifulSoup(client.get(SEARCH_URL).text, "html.parser")
    action = {"btnSearch": "搜尋"}
    previous: list[tuple[str, str, str]] = []
    for _ in range(MAX_PAGES):
        soup = BeautifulSoup(client.post(SEARCH_URL, data={**form_fields(soup), **form, **action}).text, "html.parser")
        found = schools(soup)
        names = [(s.name, s.city, s.area) for s in found]
        if not found or names == previous:
            raise PageChanged(f"教保資訊網查「{keyword}」讀不到結果或翻不了頁（網站改版或被擋）")
        yield found
        previous = names
        following = soup.select_one("#PageControl1_lbNextPage")
        if following is None:
            raise PageChanged("教保資訊網的裁罰列表找不到「下一頁」（網站可能改版）")
        if not following.get("href"):
            return
        action = {"__EVENTTARGET": "PageControl1$lbNextPage", "__EVENTARGUMENT": ""}
    raise PageChanged(f"教保資訊網查「{keyword}」超過 {MAX_PAGES} 頁（翻頁可能失效）")


# ── 明細 ─────────────────────────────────────────────────────────────


def parse_detail(html: str, city: str) -> list[Row]:
    """明細頁 → 罰機構的處分（罰個人的略過）。任何一格讀不出來就報錯。"""
    table = BeautifulSoup(html, "html.parser").select_one("table#GridView1")
    trs = table.find_all("tr") if table is not None else []
    if len(trs) < 2 or [_squash(th.get_text()) for th in trs[0].find_all("th")] != DETAIL_HEADERS:
        raise PageChanged("教保資訊網的裁罰明細表格跟認得的不一樣（網站改版或被擋）")
    out = []
    for tr in trs[1:]:
        cells = [td.get_text("\n", strip=True) for td in tr.find_all("td")]
        if len(cells) != len(DETAIL_HEADERS):
            raise PageChanged("教保資訊網的裁罰明細少了欄位（網站可能改版）")
        role = ROLE_RE.fullmatch(cells[5])
        basis = _squash(AMENDED_RE.sub("", _squash(cells[3])))
        if role is None:
            raise PageChanged("教保資訊網的裁罰明細分不出罰機構還是罰個人（網站可能改版）")
        if role.group(1) == "行為人" or PERSON_ONLY_RE.search(basis):
            continue
        day = SLASH_DATE_RE.fullmatch(cells[0])
        violated, _, detail = cells[4].partition("\n")
        name, document_no, penalty = _squash(cells[1]), _squash(cells[2]), _squash(cells[6])
        if day is None or not (name and document_no and basis and violated and penalty):
            raise PageChanged("教保資訊網的裁罰明細有一格是空的或日期讀不出（網站可能改版）")
        persons = [p for p in re.split(r"[、,，/／；;（）()\s]+", role.group(2)) if len(p) >= 2]
        detail = scrub(_squash(detail), persons)
        out.append(Row(city.replace("台", "臺"), date(*map(int, day.groups())), scrub(name, persons), document_no,
                       basis, _squash(violated), detail, penalty))
    return out


# ── 對組織 ───────────────────────────────────────────────────────────


def match(matcher: OrgMatcher, name: str) -> str:
    """處分時園名 → 統編；對不到回空字串。
    園所自己在站上有頁面的掛園所；沒有的掛「附設」前面的法人，或括號裡寫的受託法人。
    括號寫了受託單位、站上卻只有「沒寫受託單位的同一個園」時不掛：分不出是哪一手。"""
    hit = matcher.match(name)
    if hit and TRUST_PAREN_RE.search(name):
        bare = matcher.match(TRUST_PAREN_RE.sub("", name))
        if bare and bare[0] == hit[0]:
            hit = None
    operator = m.group(1) if (m := OPERATOR_RE.search(name)) else operator_name(name)
    for other in (operator, parent_name(name)):
        if hit is None and other:
            hit = matcher.match(other)
    return hit[0] if hit else ""


# ── 轉成資料 ─────────────────────────────────────────────────────────


def external_id(row: Row) -> str:
    """縣市、日期、文號、園名、依據、違反條文。罰鍰與說明不算在內：來源更正時更新同一筆。"""
    key = "|".join((row.city, row.decided_on.isoformat(), row.document_no, row.name, row.basis, row.violated))
    return f"{KEY}-{hashlib.sha256(key.encode()).hexdigest()[:24]}"


def to_item(row: Row, ubn: str) -> Item:
    article, _, topic = row.violated.partition("-")
    content = row.detail or topic or "違反教保服務法令"
    fine = FINE_RE.fullmatch(row.penalty)
    if not fine:  # 停止招生、減少招收人數這類，不是罰錢的
        content = f"{row.penalty.replace('~', '～')}。{content}"
    return Item(
        kind="penalty",
        ubn=ubn,
        external_id=external_id(row),
        source_url=SEARCH_URL,  # 明細網址離開那次查詢就失效
        data={
            "category": "preschool",
            "org_name": row.name,
            "county": row.city,
            "authority": authority(row.city),
            "decided_on": row.decided_on,
            "document_no": row.document_no,
            "law": f"{row.basis}（違反{article}{f'：{topic}' if topic else ''}）",
            "content": content,
            "fine_text": f"罰鍰新臺幣 {fine.group(1)} 元" if fine else "",
            "reason": f"受處分機構（處分當時的園名）：{row.name}",
        },
    )


def fetch(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = (),
          listed: list[int] | None = None) -> Iterator[Item]:
    """每個關鍵字查一次、每家讀一次明細（同一家會被好幾個關鍵字查到）。limit 算的是讀幾家明細；listed[0] 記列表有幾家。"""
    matcher = OrgMatcher(orgs)
    read: set[tuple[str, str, str]] = set()
    sent: set[str] = set()
    for keyword in KEYWORDS:
        for page in search(client, keyword):
            for school in page:
                if (key := (school.name, school.city, school.area)) in read:
                    continue
                if limit is not None and len(read) >= limit:
                    return
                read.add(key)
                if listed is not None:
                    listed[0] += 1
                for row in parse_detail(client.get(DETAIL_URL.format(sch=school.sch)).text, school.city):
                    item = to_item(row, match(matcher, row.name))
                    if item.external_id not in sent:
                        sent.add(item.external_id)
                        yield item
