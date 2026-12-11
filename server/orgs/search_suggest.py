"""搜尋找不到時的「你可能在找」（LK-204）：放寬比對，最多 5 筆。只在查資料庫零結果時由前台另外問一次。

放寬的方式（都用比對寫法 name_key，見 orgs/name_key.py）：
- 統編：8 碼查無 → 只差一碼（某一位打錯）或相鄰兩碼打反的統編；4～7 碼 → 統編裡任何位置含這串數字。
- 名稱：先去掉「社團法人／財團法人／中華民國／臺灣／縣市」這類開頭與「協會／基金會…」這類結尾，剩下的叫核心字；
  再把查詢拆成片段：英數一個字一段；中文在通稱（法人類別、國名、縣市、協會基金會…）處斷開，剩下 2 字一段、3 字以上拆相鄰兩字。
  名稱含核心字、或有別名被核心字整個包住（打「台灣兒童家扶基金會」→ 別名「家扶」）的排最前；
  其餘看含幾個片段，至少要含六成（3 段以上至少 2 段）才列。
排序：分數高的先，同分照查資料庫預設（有資料、揭露層級、近 5 年公開募款、名稱）。

LK-274 另把「字序不同」「3 字錯中間一個同音字」也算明確（見 reordered、homophone_typo）。

只在零結果時跑一次：片段最多 8 個，十萬筆整表掃描，量過見 tickets/LK-204〈開發備註〉。
"""

import math
import re
from collections import Counter

from django.db.models import Case, IntegerField, Q, Value, When
from pypinyin import lazy_pinyin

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


def tail_of(text: str) -> str:
    """查詢結尾的組織形式（「中信基金會」→「基金會」）；整串只是通稱或沒有結尾回空字串（LK-246）。"""
    key = name_key(text)
    return next((t for t in _TAILS if key.endswith(t) and len(key) > len(t)), "")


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
        rows = list(Organization.objects.filter(cond).order_by(*order)[:LIMIT]) if cond is not None else []
        # 8 碼只差一碼／兩碼打反的算「明確」（LK-252）；4～7 碼是「統編裡含這串」，太寬
        for o in rows:
            o.confident = len(digits) == 8
        return rows

    frags = fragments(q)
    core = core_of(q)
    if not frags and len(core) < 2:
        return []
    n = len(frags)
    need = 1 if n <= 1 else max(2, math.ceil(n * 0.6))
    strong = Q()
    if len(core) >= 2:
        # 有別名被核心字整個包住（別名至少 2 字）：打「台灣兒童家扶基金會」→ 別名「家扶」。別名表只有幾百筆，直接在這裡比
        # 別名含整個核心字也算（LK-246）：打「中信基金會」→ 別名「中信慈善基金會」（全名「中國信託」不含「中信」兩字相連）
        inside = [
            org_id
            for org_id, key in OrgAlias.objects.values_list("organization_id", "name_key")
            if len(key) >= 2 and (key in core or core in key)
        ]
        strong = Q(name_key__contains=core)
        if inside:
            strong |= Q(pk__in=inside)
    typo = typo_q(q, core)
    frag_q = Q()
    for f in frags:
        frag_q |= Q(name_key__contains=f)
    cond = strong | typo | frag_q
    if not cond:
        return []
    score = sum(
        (Case(When(Q(name_key__contains=f), then=Value(1)), default=Value(0), output_field=IntegerField()) for f in frags),
        Value(0),
    )
    # 層級（LK-212）：0 含核心字或別名、1 錯一個字（typo_q）、2 只靠片段；片段那層要含六成片段才列
    whens = [When(strong, then=Value(0))] if strong else []
    if typo:
        whens.append(When(typo, then=Value(1)))
    tier = Case(*whens, default=Value(2), output_field=IntegerField()) if whens else Value(2, output_field=IntegerField())
    # 同一層裡，名稱結尾跟查詢的組織形式相同的先（LK-246）：「中信基金會」的基金會排在中信學校前面
    tail = tail_of(q)
    same_tail = (
        Case(When(name_key__endswith=tail, then=Value(1)), default=Value(0), output_field=IntegerField())
        if tail
        else Value(0, output_field=IntegerField())
    )
    qs = (
        Organization.objects.filter(cond)
        .annotate(_score=score, _tier=tier, _tail=same_tail)
        .filter(Q(_tier__lt=2) | Q(_score__gte=need))
        .order_by("_tier", "-_tail", "-_score", *order)
    )
    rows = list(qs[:LIMIT])
    # 含核心字、別名（第 0 層）的算「明確」，查資料庫零結果時直接當相近結果列出（LK-252）；只靠片段的不算。
    # 錯一個字（第 1 層）要核心字至少 4 個字才算：3 個字錯一個太寬（「伴侶盟」→「伴.盟」對到「夥伴聯盟」）
    for o in rows:
        o.confident = o._tier == 0 or (o._tier == 1 and (len(core) >= 4 or not _CJK.search(core)))
    # LK-274：另外兩種「夠像」也算明確——字序不同（防止動物虐待→防止虐待動物）、3 字錯中間一個同音字（報到者→報導者）。
    # 查詢沒寫「家長會」就不升名稱以家長會結尾的（搜「精誠中學」不列學生家長會；使用者 2026-12-11 確認）
    asked_parents = "家長會" in name_key(q)
    for o in rows:
        if o.confident or (o.name_key.endswith("家長會") and not asked_parents):
            continue
        o.confident = reordered(core, o.name_key) or homophone_typo(core, o.name)
    return rows


def reordered(core: str, key: str) -> bool:
    """字序不同（LK-274）：核心字至少 4 字、含中文，名稱（比對寫法）裡有一段不超過「核心字＋2」字長的連續字，
    把核心字的每個字都包住（不管順序，重複的字要出現一樣多次）。
    「防止動物虐待」→「防止虐待動物」、「社工實務發展」→「社會工作實務發展」算；
    「國際人權組織」→「國際移民人權保護組織」（隔太遠）、「浪宿中途之家」→「福音中途之家」（少字）不算。"""
    if len(core) < 4 or not _CJK.search(core):
        return False
    need = Counter(core)
    span = len(core) + 2
    return any(not need - Counter(key[i : i + span]) for i in range(max(1, len(key) - len(core) + 1)))


def homophone_typo(core: str, name: str) -> bool:
    """3 字核心字錯中間一個同音字（LK-274）：候選名稱的核心字（另去掉開頭「中華」）開頭就是「頭字＋同音字＋尾字」。
    同音看主要讀音、不看聲調（注音輸入選錯字）：「報到者」→「報導者」、「羅惠夫」→「羅慧夫」算；
    「五月天」→「五福天仙廟」、「菩薩心」→「菩提心」不同音不算。只認換字，不認多打或少打一個字。"""
    if len(core) != 3 or not all(_CJK.match(c) for c in core):
        return False
    other = core_of(name)
    if other.startswith("中華") and len(other) > 2 + 3:
        other = other[2:]
    if len(other) < 3 or other[0] != core[0] or other[2] != core[2] or other[1] == core[1]:
        return False
    return _reading(other[1]) == _reading(core[1])


def _reading(char: str) -> str:
    """一個字的主要讀音（拼音、不帶聲調）；查不到讀音的字回它自己。"""
    return lazy_pinyin(char)[0]


def confident_ids(q: str) -> list[int]:
    """查資料庫零結果時要直接列出的「相近結果」（LK-252）：suggest 裡算明確的那幾筆，照 suggest 的順序。"""
    return [o.pk for o in suggest(q) if getattr(o, "confident", False)]


# ── 錯字容忍（LK-212）────────────────────────────────────────────────
# 不用 PostgreSQL 的 pg_trgm：它比中文要看資料庫語系（本機 C 語系比不了中文、正式機 en_US 比得了，兩邊結果不同），
# 還要裝擴充。中文改用「核心字錯、多、少一個字」的正規表示式；英文名稱只有幾百個，拿出來算編輯距離。

MAX_TYPO_CORE = 10
_CJK = re.compile(r"[㐀-鿿豈-﫿]")


def typo_patterns(core: str) -> list[str]:
    """核心字（比對寫法）錯一個字的寫法，給正規表示式用：換掉一個字（報道者 → 報.者）、
    漏打一個字（癌症望 → 癌症.望）、多打一個字（4 字以上才拿掉一個字）。
    核心字要 3～10 字、含中文；2 個字錯一個太寬（「家服」→「家.」什麼都對得到），不做。"""
    if not (3 <= len(core) <= MAX_TYPO_CORE) or not _CJK.search(core):
        return []
    chars = [re.escape(c) for c in core]
    # 3 個字的核心字只換中間那個：換頭尾等於只比剩下兩個連著的字（「癌症望」→「癌症.」對到所有癌症基金會）
    swap_at = range(len(chars)) if len(chars) >= 4 else range(1, len(chars) - 1)
    out = ["".join(chars[:i] + ["."] + chars[i + 1 :]) for i in swap_at]
    out += ["".join(chars[:i] + ["."] + chars[i:]) for i in range(1, len(chars))]
    if len(chars) >= 4:
        out += ["".join(chars[:i] + chars[i + 1 :]) for i in range(len(chars))]
    return list(dict.fromkeys(out))


LATIN = re.compile(r"[A-Z0-9]+")
LATIN_CACHE_KEY = "search_suggest:latin_names:v1"
LATIN_CACHE_SECONDS = 3600


def _latin_names() -> list[tuple[int, str]]:
    """名稱或別名含 3 個以上英文字母的（組織 id, 名稱裡的英數連起來）。十萬筆裡只有幾百個，快取一小時。"""
    from django.core.cache import cache

    rows = cache.get(LATIN_CACHE_KEY)
    if rows is None:
        rows = []
        for org_id, key in [
            *Organization.objects.filter(name_key__regex=r"[A-Z]{3,}").values_list("pk", "name_key"),
            *OrgAlias.objects.filter(name_key__regex=r"[A-Z]{3,}").values_list("organization_id", "name_key"),
        ]:
            runs = LATIN.findall(key)
            rows.extend((org_id, r) for r in runs if len(r) >= 3)
            if len(runs) > 1:
                rows.append((org_id, "".join(runs)))
        cache.set(LATIN_CACHE_KEY, rows, LATIN_CACHE_SECONDS)
    return rows


def edit_distance(a: str, b: str, limit: int) -> int:
    """兩串字差幾個字（插入、刪除、換掉各算 1）；超過 limit 就提早回 limit + 1。"""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > limit:
            return limit + 1
        prev = cur
    return prev[-1]


def latin_typo_ids(q: str) -> list[int]:
    """英文名稱拼錯（One Fourty → One-Forty、Wold Vision → World Vision）：查詢的英數連起來，
    跟名稱或別名裡的英文比編輯距離。5～7 字容許差 1 個、8 字以上差 2 個；4 字以下不比（太短、誤判多）。"""
    key = "".join(LATIN.findall(name_key(q)))
    if len(key) < 5 or key.isdigit():
        return []
    limit = 1 if len(key) <= 7 else 2
    return sorted({org_id for org_id, word in _latin_names() if word != key and edit_distance(key, word, limit) <= limit})


def typo_q(q: str, core: str) -> Q:
    """錯一個字也對得到的組織條件；沒有可比的回空 Q()。"""
    cond = Q()
    if pats := typo_patterns(core):
        pattern = "|".join(pats)
        cond |= Q(name_key__regex=pattern) | Q(pk__in=OrgAlias.objects.filter(name_key__regex=pattern).values("organization_id"))
    if ids := latin_typo_ids(q):
        cond |= Q(pk__in=ids)
    return cond
