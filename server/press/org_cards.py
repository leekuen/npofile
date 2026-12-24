"""新聞稿內文的組織卡片（LK-315）：寫法檢查與組織名稱、標誌。

寫法（跟前台 web/lib/press.ts 的 parseOrgCards 同一個規則，要一起改）：

    [組織卡片]
    環境保護｜山和海的事
    72157711｜海邊的垃圾，誰來撿？｜號召大家清沙灘。
    [/組織卡片]
"""

import re

from orgs import logo
from orgs.models import Organization
from orgs.taxonomy import FIELDS

START = "[組織卡片]"
END = "[/組織卡片]"
# 只收公益大類（前台要有領域照片），「非公益類」不算
FIELD_LABELS = [c.label for c in FIELDS if c.code != "other"]

_UBN = re.compile(r"^[0-9]{8}$")
_LEGAL_PREFIX = re.compile(r"^(財團法人|社團法人)")


def _cells(line: str) -> list[str]:
    return [c.strip() for c in re.split(r"[｜|]", line)]


def _unpaired(lines: list[str]) -> list[str]:
    """開始行與結束行有沒有成對。"""
    inside = False
    for line in lines:
        if line == START:
            if inside:
                return [f"前一個 {START} 後面少了一行 {END}"]
            inside = True
        elif line == END:
            if not inside:
                return [f"{END} 前面沒有 {START}"]
            inside = False
    return [f"{START} 後面少了一行 {END}"] if inside else []


def check(body: str) -> tuple[list[str], list[str]]:
    """回傳（統編, 錯誤）。統編照出現順序、不重複；沒用卡片時兩個都是空的。"""
    lines = [x.strip() for x in (body or "").splitlines()]
    # 沒有成對就只說這件事：不然卡片後面的一般內文會每段都被說看不懂
    if unpaired := _unpaired(lines):
        return [], unpaired
    ubns: list[str] = []
    errors: list[str] = []
    inside = False
    field = ""  # 目前的領域名稱
    count = 0  # 目前領域已有幾家
    seen_fields: set[str] = set()
    seen_orgs: set[str] = set()

    def close_field():
        if field and not count:
            errors.append(f"「{field}」下面沒有組織")

    for line in lines:
        if line == START:
            inside, field, count, seen_fields = True, "", 0, set()
            continue
        if line == END:
            close_field()
            if not seen_fields:
                errors.append(f"{START} 裡面沒有領域")
            inside, field = False, ""
            continue
        if not inside or not line:
            continue
        cells = _cells(line)
        if _UBN.match(cells[0]):
            if len(cells) != 3 or not all(cells):
                errors.append(f"「{line}」要寫成：統編｜問題｜介紹")
                count += 1  # 這行已經報錯，不再多報「沒有組織」
                continue
            if not field:
                errors.append(f"「{line}」前面要先有一行領域，例如：環境保護｜山和海的事")
                continue
            count += 1
            if cells[0] in seen_orgs:
                errors.append(f"「{field}」裡 {cells[0]} 重複了")
                continue
            seen_orgs.add(cells[0])
            if cells[0] not in ubns:
                ubns.append(cells[0])
            continue
        if len(cells) != 2 or not all(cells):
            errors.append(f"「{line}」看不懂。領域寫成：環境保護｜山和海的事；組織寫成：統編｜問題｜介紹")
            continue
        close_field()
        field, count, seen_orgs = cells[0], 0, set()
        if field not in FIELD_LABELS:
            errors.append(f"「{field}」不是領域名稱，可以用：{'、'.join(FIELD_LABELS)}")
        elif field in seen_fields:
            errors.append(f"領域「{field}」重複了")
        seen_fields.add(field)
    return ubns, errors


def missing(ubns: list[str]) -> list[str]:
    """網站上查不到的統編。"""
    found = set(Organization.objects.filter(ubn__in=ubns).values_list("ubn", flat=True))
    return [u for u in ubns if u not in found]


def orgs(body: str) -> list[dict]:
    """卡片要的組織名稱（去掉開頭的法人別）與標誌；沒用卡片就不查資料庫。"""
    ubns, _ = check(body)
    if not ubns:
        return []
    rows = {o.ubn: o for o in logo.with_logo(Organization.objects.filter(ubn__in=ubns))}
    return [
        {"ubn": u, "name": _LEGAL_PREFIX.sub("", rows[u].name), "logo_url": logo.list_url(rows[u])}
        for u in ubns if u in rows
    ]
