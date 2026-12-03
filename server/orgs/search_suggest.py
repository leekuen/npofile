"""搜尋找不到時的「你可能在找」（LK-204）：放寬比對，最多 5 筆。只在查資料庫零結果時由前台另外問一次。

放寬的方式（都用比對寫法 name_key，見 orgs/name_key.py）：
- 統編：8 碼查無 → 只差一碼（某一位打錯）或相鄰兩碼打反的統編；4～7 碼 → 統編裡任何位置含這串數字。
- 名稱：先去掉「社團法人／財團法人／中華民國／臺灣／縣市」這類開頭與「協會／基金會…」這類結尾，剩下的叫核心字；
  再把查詢拆成片段：英數一個字一段；中文在通稱（法人類別、國名、縣市、協會基金會…）處斷開，剩下 2 字一段、3 字以上拆相鄰兩字。
  名稱含核心字、或有別名被核心字整個包住（打「台灣兒童家扶基金會」→ 別名「家扶」）的排最前；
  其餘看含幾個片段，至少要含六成（3 段以上至少 2 段）才列。
排序：分數高的先，同分照查資料庫預設（有資料、揭露層級、近 5 年公開募款、名稱）。

只在零結果時跑一次：片段最多 8 個，十萬筆整表掃描，量過見 tickets/LK-204〈開發備註〉。
"""

import math
import re

from django.db.models import Case, IntegerField, Q, Value, When

from .models import OrgAlias, Organization
from .name_key import fold_width, name_key
from .name_search import CITIES, PREFIXES, digits_of, one_slot_ubns

LIMIT = 5
MAX_FRAGMENTS = 8

# 名稱開頭的通稱：沿用搜尋排序的前綴（法人類別＋國名＋縣市＋私立），長的先比
_HEADS = sorted((p for p in PREFIXES if p), key=len, reverse=True)
# 名稱結尾的組織形式，長的先比
_TAILS = sorted(
    (
        "基金會", "協會", "學會", "促進會", "協進會", "研究會", "聯誼會", "總會", "聯合會", "公會", "工會",
        "聯盟", "教會", "宮", "廟", "寺", "堂",
    ),
    key=len,
    reverse=True,
)
# 名稱中間出現也拿掉的法人類別
_ANYWHERE = ("財團法人", "社團法人", "中華民國")
# 拆片段時當成斷點的通稱：這些字太常見，留著會讓「協會」「臺北」這種片段把不相干的組織拉進來
_STOP = re.compile(
    "|".join(
        sorted(
            {*(t for t in _TAILS if len(t) >= 2), *_ANYWHERE, "臺灣省", "臺灣", "中華", "社會福利",
             *(c + suffix for c in CITIES for suffix in ("縣", "市", ""))},
            key=len,
            reverse=True,
        )
    )
)
_SPLIT = re.compile(r"[^0-9A-Za-z㐀-鿿豈-﫿+#&]+")
_RUNS = re.compile(r"[0-9A-Za-z+#&]+|[^0-9A-Za-z+#&]+")


def core_of(text: str) -> str:
    """去掉法人類別、國名縣市開頭與組織形式結尾後的核心字（比對寫法）；整串只是通稱（「協會」「臺北市」）回空字串。"""
    key = name_key(text)
    if key in _TAILS or key in _HEADS:
        return ""
    for word in _ANYWHERE:
        key = key.replace(word, "")
    for head in _HEADS:
        if key.startswith(head) and len(key) > len(head):
            key = key[len(head):]
            break
    for tail in _TAILS:
        if key.endswith(tail) and len(key) > len(tail):
            key = key[: -len(tail)]
            break
    return key


def fragments(q: str) -> list[str]:
    """查詢拆成片段：先依空白標點切段、每段再分英數與中文；英數 2 字以上一段，中文在通稱處斷開後 2 字一段、3 字以上拆相鄰兩字。"""
    out: list[str] = []
    for part in _SPLIT.split(fold_width(q).replace("台", "臺")):
        for run in _RUNS.findall(part):
            if run[0].isascii():
                if len(run) >= 2:
                    out.append(run.upper())
                continue
            # 中文段：通稱（法人類別、國名、縣市、協會基金會…）出現在哪都拿掉、在那裡斷開，只拆剩下的字
            for piece in _STOP.split(run):
                if len(piece) == 2:
                    out.append(piece)
                elif len(piece) > 2:
                    out.extend(piece[i : i + 2] for i in range(len(piece) - 1))
    seen = list(dict.fromkeys(out))
    if len(seen) > MAX_FRAGMENTS:  # 太長就平均挑 8 段，不讓查詢變重
        step = len(seen) / MAX_FRAGMENTS
        seen = [seen[int(i * step)] for i in range(MAX_FRAGMENTS)]
    return seen


def _ubn_q(digits: str) -> Q | None:
    if len(digits) == 8:
        swaps = [
            digits[:i] + digits[i + 1] + digits[i] + digits[i + 2 :] for i in range(7) if digits[i] != digits[i + 1]
        ]
        return Q(ubn__in=one_slot_ubns(digits, skip=1) + swaps)
    if 4 <= len(digits) <= 7:
        return Q(ubn__contains=digits)
    return None


def suggest(q: str) -> list[Organization]:
    q = q.strip()
    if not q:
        return []
    order = ("-has_data", "-disclosure_level", "-public_raised_5y", "name")
    digits = digits_of(q)
    if digits:
        cond = _ubn_q(digits)
        return list(Organization.objects.filter(cond).order_by(*order)[:LIMIT]) if cond is not None else []

    frags = fragments(q)
    core = core_of(q)
    if not frags and len(core) < 2:
        return []
    n = len(frags)
    need = 1 if n <= 1 else max(2, math.ceil(n * 0.6))
    strong = Q()
    if len(core) >= 2:
        # 有別名被核心字整個包住（別名至少 2 字）：打「台灣兒童家扶基金會」→ 別名「家扶」。別名表只有幾百筆，直接在這裡比
        inside = [org_id for org_id, key in OrgAlias.objects.values_list("organization_id", "name_key") if len(key) >= 2 and key in core]
        strong = Q(name_key__contains=core)
        if inside:
            strong |= Q(pk__in=inside)
    frag_q = Q()
    for f in frags:
        frag_q |= Q(name_key__contains=f)
    cond = strong | frag_q
    if not cond:
        return []
    score = sum(
        (Case(When(Q(name_key__contains=f), then=Value(1)), default=Value(0), output_field=IntegerField()) for f in frags),
        Value(0),
    )
    bonus = Case(When(strong, then=Value(n + 1)), default=Value(0), output_field=IntegerField()) if strong else Value(0)
    qs = (
        Organization.objects.filter(cond)
        .annotate(_score=score + bonus)
        .filter(_score__gte=need)
        .order_by("-_score", *order)
    )
    return list(qs[:LIMIT])
