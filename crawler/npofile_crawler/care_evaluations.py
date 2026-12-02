"""衛福部兒少安置及教養機構評鑑結果（LK-174）。

兒少權益法第 84 條：主管機關定期（約每 3 年）評鑑兒少安置及教養機構並公布結果（優、甲、乙、丙、丁）。
等第只當參考資訊顯示在組織頁：不是裁罰、不進揭露指數（使用者 2026-12-02 確認）。

- 107 年度：政府資料開放平臺 146692「社福機構評鑑資料」裡的兒少安置機構 CSV（cp950，113 筆），
  等第欄會帶「丙(複評通過)」「丁(複評不通過)」「優(106年臺北市自行辦理)」這種括號說明。
- 111 年度起：衛福部「公告」欄的「X年度兒童及少年安置及教養機構聯合評鑑結果」，附一覽表 PDF
  （序號、主管機關、機構名稱、評鑑等第；機構名稱太長會折成兩行）。111 年度 86 家。
- 新年度：每次讀衛福部公告列表前幾頁，標題對得上的公告照 111 年度的讀法讀 PDF，不用改程式。
  2026-12-02 讀到第 60 頁（約 5 年）只有 111 年度一份結果公告。

名單只有機構名稱、沒有統編：照 OrgMatcher（名稱完全相同且唯一；「X附設Y」歸給上層 X）。對不上的統編空白，
後端照存、後台列得出來、管理員可手動指定。
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from .grants import OrgMatcher
from .http import PoliteClient
from .items import Item

KEY = "mohw_care_eval"
SOURCE_NAME = "衛生福利部兒少安置及教養機構評鑑結果"
SITE = "https://www.mohw.gov.tw"
LIST_URL = SITE + "/lp-18-1-{page}-20.html"  # 衛福部「公告」，一頁 20 則，新到舊
LIST_PAGES = 10  # 約兩年的公告；評鑑約 3 年一次，每月查一次一定看得到新的一份
CSV_107 = ("https://www.opendata.mohw.gov.tw/dataset/opendata/sfaa/146692/"
           "%E5%85%92%E5%B0%91%E5%AE%89%E7%BD%AE%E6%A9%9F%E6%A7%8B%E8%A9%95%E9%91%91%E8%B3%87%E6%96%99.csv")
DATASET_107 = "https://data.gov.tw/dataset/146692"
# 已知的結果公告（列表已經翻過去的舊公告不必每次翻回去找）：年度 → 公告頁
KNOWN_NOTICES = {111: SITE + "/cp-18-78203-1.html"}

GRADES = "優甲乙丙丁"
GRADE_RE = re.compile(r"^\s*([優甲乙丙丁])\s*(?:[(（]([^)）]*)[)）])?\s*$")
NOTICE_RE = re.compile(r'href="([^"]*/cp-18-\d+-1\.html)"[^>]*title="[^"]*?(\d{3})\s*年度兒童及少年安置及教養機構聯合評鑑結果')
PDF_RE = re.compile(r'href="([^"]*/dl-\d+-[0-9a-f-]+\.html)"[^>]*title="[^"]*評鑑結果[^"]*\.pdf')


@dataclass
class Row:
    year: int  # 民國年度
    seq: int  # 來源上的序號
    name: str
    grade: str  # 優甲乙丙丁
    recheck: bool | None = None  # 有沒有複評；來源沒寫是 None
    recheck_passed: bool | None = None
    note: str = ""  # 等第後面括號裡複評以外的說明（例：106年臺北市自行辦理）
    city: str = ""
    authority: str = ""  # 主管機關（111 起的一覽表才有）


def parse_grade(text: str) -> tuple[str, bool | None, bool | None, str]:
    """「丙(複評通過)」→（丙, True, True, ""）；「優(106年臺北市自行辦理)」→（優, None, None, "106年臺北市自行辦理"）。
    讀不出等第丟 ValueError（來源格式變了，要人看）。"""
    m = GRADE_RE.match(text or "")
    if not m:
        raise ValueError(f"讀不出評鑑等第：{text!r}")
    grade, extra = m.group(1), (m.group(2) or "").strip()
    if extra in ("複評通過", "複評不通過"):
        return grade, True, extra == "複評通過", ""
    return grade, None, None, extra


def parse_csv(raw: bytes, year: int = 107) -> list[Row]:
    """107 年度開放資料 CSV（cp950）：編號、機構名稱、機構所在縣市、107年評鑑結果、合格效期或週期。"""
    text = raw.decode("cp950", errors="replace").lstrip("﻿")
    rows = list(csv.reader(io.StringIO(text)))
    head = [h.strip() for h in rows[0]]
    try:
        i_seq, i_name, i_city = head.index("編號"), head.index("機構名稱"), head.index("機構所在縣市")
        i_grade = next(i for i, h in enumerate(head) if "評鑑結果" in h)
    except (ValueError, StopIteration) as exc:
        raise RuntimeError(f"評鑑 CSV 欄位變了：{head}") from exc
    out = []
    for r in rows[1:]:
        if not r or not r[i_name].strip():
            continue
        grade, recheck, passed, note = parse_grade(r[i_grade])
        out.append(Row(year=year, seq=int(r[i_seq]), name=r[i_name].strip(), grade=grade, recheck=recheck,
                       recheck_passed=passed, note=note, city=r[i_city].strip()))
    return out


# 一覽表 PDF 的欄位界線（pt，A4 直式；111 年度實測：序號 x≈35–48、主管機關 59–182、機構名稱 194–491、等第 529）
COL_AUTHORITY, COL_NAME, COL_GRADE = 55, 190, 500


def parse_pdf(data: bytes, year: int, start: int = 1) -> list[Row]:
    """一覽表 PDF → 每列一筆。逐字取座標：等第欄每個字是一列的中心，序號、主管機關、機構名稱的字
    歸到垂直距離最近的那一列（名稱折成兩行時上下各一行，仍是那列最近）。
    序號要從 start 起連續、每列都要有名稱，不然當成版面變了（寧可整份失敗，不存讀歪的等第）。"""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTChar, LTContainer

    def chars(node):
        for child in node:
            if isinstance(child, LTChar):
                yield child
            elif isinstance(child, LTContainer):
                yield from chars(child)

    out: list[Row] = []
    for page in extract_pages(io.BytesIO(data)):
        cs = [c for c in chars(page) if c.get_text().strip()]
        centers = sorted(((c.y0 + c.y1) / 2 for c in cs if c.x0 >= COL_GRADE and c.get_text() in GRADES), reverse=True)
        if not centers:
            continue
        cells: list[dict[str, list[LTChar]]] = [{"seq": [], "authority": [], "name": [], "grade": []} for _ in centers]
        for c in cs:
            y = (c.y0 + c.y1) / 2
            if y > centers[0] + 20:  # 表頭（標題、欄名）
                continue
            i = min(range(len(centers)), key=lambda k: abs(centers[k] - y))
            col = ("seq" if c.x0 < COL_AUTHORITY else "authority" if c.x0 < COL_NAME
                   else "name" if c.x0 < COL_GRADE else "grade")
            cells[i][col].append(c)
        for cell in cells:
            seq, name = _join(cell["seq"]), _join(cell["name"])
            if not seq.isdigit() or not name:
                raise RuntimeError(f"評鑑一覽表讀不出序號或名稱：{seq!r} {name!r}（PDF 版面可能變了）")
            grade, recheck, passed, note = parse_grade(_join(cell["grade"]))
            out.append(Row(year=year, seq=int(seq), name=name, grade=grade, recheck=recheck,
                           recheck_passed=passed, note=note, authority=_join(cell["authority"])))
    out.sort(key=lambda r: r.seq)
    seqs = [r.seq for r in out]
    if not out or seqs != list(range(start, start + len(out))):
        raise RuntimeError(f"評鑑一覽表序號不連續（共 {len(out)} 列）：PDF 版面可能變了")
    return out


def _join(cs) -> str:
    """同一格的字照行（上到下）、行內照 x 排好接起來。"""
    lines: list[list] = []
    for c in sorted(cs, key=lambda c: -c.y1):
        if lines and abs(lines[-1][0].y1 - c.y1) < 3:
            lines[-1].append(c)
        else:
            lines.append([c])
    return "".join("".join(ch.get_text() for ch in sorted(line, key=lambda c: c.x0)) for line in lines).strip()


def notices(html: str) -> dict[int, str]:
    """公告列表頁 → {民國年度: 結果公告頁網址}。"""
    found: dict[int, str] = {}
    for url, year in NOTICE_RE.findall(html):
        found.setdefault(int(year), url if url.startswith("http") else SITE + url)
    return found


def pdf_link(html: str) -> str:
    m = PDF_RE.search(html)
    if not m:
        raise RuntimeError("評鑑結果公告頁找不到一覽表 PDF（網站可能改版）")
    url = m.group(1)
    return url if url.startswith("http") else SITE + url


ATTACH_RE = re.compile(r"附設|附屬")


def match(matcher: OrgMatcher, name: str) -> str:
    """機構名稱 → 統編；對不上回空字串。整個名稱先比（自己就是財團法人的機構，例：更生團契桃園市私立少年之家），
    再拿「附設／附屬」前面那段比（OrgMatcher 的附設規則只認基金會、協會、教會這類結尾，
    「財團法人基督教更生團契附設…」「財團法人天主教德來會附設…」對不到）。一樣要完全相同且唯一，不做模糊比對。
    「委託／承辦」的公設民營機構不歸給承辦的法人（機構不是它的），留給管理員判斷。"""
    if hit := matcher.match(name):
        return hit[0]
    for m in ATTACH_RE.finditer(name):
        if hit := matcher.match(name[:m.start()]):
            return hit[0]
    return ""


def to_item(row: Row, matcher: OrgMatcher, source_url: str, file_url: str) -> Item:
    return Item(
        kind="care_eval",
        ubn=match(matcher, row.name),
        external_id=f"{row.year}-{row.seq}",
        source_url=source_url,
        data={
            "year": row.year, "seq": row.seq, "name": row.name, "grade": row.grade,
            "recheck": row.recheck, "recheck_passed": row.recheck_passed, "note": row.note,
            "city": row.city, "authority": row.authority, "file_url": file_url,
        },
    )


def fetch(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = (),
          listed: list[int] | None = None) -> Iterator[Item]:
    """107 年度 CSV＋公告列表找到的每一份結果一覽表。limit 算的是 Item 數；listed[0] 記讀到幾份結果公告。"""
    matcher = OrgMatcher(orgs)
    found = dict(KNOWN_NOTICES)
    for page in range(1, LIST_PAGES + 1):
        for year, url in notices(client.get(LIST_URL.format(page=page)).text).items():
            found.setdefault(year, url)
    if listed is not None:
        listed[0] += len(found) + 1

    def items() -> Iterator[Item]:
        for row in parse_csv(client.get(CSV_107).content):
            yield to_item(row, matcher, DATASET_107, CSV_107)
        for year in sorted(found):
            file_url = pdf_link(client.get(found[year]).text)
            for row in parse_pdf(client.get(file_url).content, year):
                yield to_item(row, matcher, found[year], file_url)

    for count, item in enumerate(items()):
        if limit is not None and count >= limit:
            return
        yield item
