"""名稱搜尋把「台」「臺」當同一個字（LK-136）。

做法：查詢字跟資料庫裡的名稱都先把「台」換成「臺」再比對（SQL 的 REPLACE，SQLite 與 PostgreSQL 都有）。
名稱搜尋本來就是 `%關鍵字%` 的整表比對、用不到索引，多一個 REPLACE 不多掃一次表；
混寫的名稱（「臺北市台灣同鄉會」）也找得到。不另存正規化欄位：免 migration、免回填，
也不用顧爬蟲 bulk_create 跳過 save() 的路徑。

LK-204 起組織名稱與別名改比對 `name_key` 欄位（資料庫自己算的「比對寫法」，見 orgs/name_key.py）：
另外忽略空白、連字號、標點，全形英數當半形、不分大小寫。上面的 alias_folded／contains 留給捐款企業搜尋用。
統編打 4～7 碼也找（`ubn_q`）：4～6 碼比開頭，7 碼是「少打一碼」（任一位置補一個數字剛好是某個統編）。
"""

import re
from itertools import product

from django.db.models import Case, Exists, F, IntegerField, OuterRef, Q, QuerySet, Value, When
from django.db.models.functions import Left, Replace, StrIndex

from .name_key import name_key


MAX_QUERY = 100


def query_of(params) -> str:
    """網址上的搜尋字 q：去頭尾空白、最多 100 字（LK-151：每次搜尋都整表比對，太長的字只是拖慢）。"""
    return params.get("q", "").strip()[:MAX_QUERY]


def fold(text: str) -> str:
    return text.replace("台", "臺")


def alias_folded(qs: QuerySet, *fields: str) -> QuerySet:
    """幫每個欄位加一個 `<欄位>_tai` 別名（台換成臺），只用在篩選、不進 SELECT。"""
    return qs.alias(**{f"{f}_tai": Replace(F(f), Value("台"), Value("臺")) for f in fields})


def contains(field: str, q: str) -> Q:
    """`<欄位>` 含 q（不分台臺、不分大小寫）；queryset 要先用 alias_folded 加過這個欄位。"""
    return Q(**{f"{field}_tai__icontains": fold(q)})


def digits_of(q: str) -> str:
    """查詢字是不是統編：拿掉空白與連字號後全是數字就回那串數字，否則空字串（「9480 0552」「9480-0552」也算）。"""
    d = re.sub(r"[\s\-－]", "", q)
    return d if d.isascii() and d.isdigit() else ""


def ubn_q(q: str) -> Q | None:
    """統編比對（LK-204）：8 碼完全相同；7 碼＝少打一碼（任一位置補一個數字就是這個統編）；4～6 碼比開頭。其他 None。"""
    d = digits_of(q)
    if len(d) == 8:
        return Q(ubn=d)
    if len(d) == 7:
        return Q(ubn__in=one_slot_ubns(d, skip=0))
    if 4 <= len(d) <= 6:
        return Q(ubn__startswith=d)
    return None


def one_slot_ubns(d: str, skip: int) -> list[str]:
    """只差一位的所有 8 碼統編：skip=0 是 7 碼任一位置補一個數字（少打一碼，最多 80 個），
    skip=1 是 8 碼任一位換成別的數字（打錯一碼，72 個）。列出來用 ubn IN (…) 走唯一索引；
    十萬筆整表跑 regex 或「開頭＋結尾」比對都要幾百毫秒。"""
    out = {d[:i] + c + d[i + skip :] for i in range(len(d) + 1 - skip) for c in "0123456789"}
    out.discard(d)
    return sorted(out)


def _alias_rows():
    from .models import OrgAlias

    return OrgAlias.objects.filter(organization=OuterRef("pk"))


def alias_contains(q: str) -> Exists:
    """組織有別名含 q（比對寫法；LK-142、LK-204）。搜「家扶」比對到別名「家扶基金會」也算。"""
    return Exists(_alias_rows().filter(name_key__contains=name_key(q)))


def alias_exact(q: str) -> Exists:
    """組織有別名跟 q 完全相同（比對寫法）：這種排在搜尋結果最前面（LK-142）。"""
    return Exists(_alias_rows().filter(name_key=name_key(q)))


# 總會全名（比對寫法）至少幾個字才讓名稱以它開頭的組織繼承別名（LK-217）：太短的會把不相干的組織算成分支。
MIN_PARENT_KEY = 6


def branch_of_alias(q: str) -> Q:
    """名稱開頭就是某個「有別名含 q 的組織」全名、而且比它長的組織（分事務所、支會、辦事處；LK-217）。

    搜「家扶」：總會「財團法人臺灣兒童暨家庭扶助基金會」有別名「家扶」，
    「財團法人臺灣兒童暨家庭扶助基金會臺中市北區分事務所」就算有這個別名。
    總會全名在名稱中間的（「○○市政府社會局委託財團法人伊甸…辦理」）不算——那是政府委託經營的機構。
    每次搜尋從別名表（百來筆）查出對到的總會全名，不另存「上層組織」欄位。對不到任何總會回空條件。

    先把分支的 id 查出來（全站約八十筆）再用 pk IN (…) 併進搜尋條件：把「開頭是…」直接 OR 進整表比對，
    PostgreSQL 會放棄原本的查詢計畫，搜「協會」這種五萬筆的結果從 3 秒拖到 18 秒。"""
    from .models import Organization, OrgAlias

    key = name_key(q)
    if not key:
        return Q(pk__in=[])
    parents = {
        p
        for p in OrgAlias.objects.filter(name_key__contains=key).values_list("organization__name_key", flat=True)
        if p and len(p) >= MIN_PARENT_KEY
    }
    if not parents:
        return Q(pk__in=[])
    starts = Q()
    for p in parents:
        starts |= Q(name_key__startswith=p)
    ids = Organization.objects.filter(starts).exclude(name_key__in=parents).values_list("pk", flat=True)
    return Q(pk__in=list(ids))


# 通稱同義詞（LK-274）：查詢含左邊的簡寫時，名稱含右邊全稱的組織也算完全符合。只給查資料庫用，公開 API v1 不展開。
# 2026-12-11 使用者逐組確認（家數是當時正式站複本「名稱含全稱、不含簡寫」多出的組織數）。
# 不收：漸凍人→肌萎縮（漸凍人是 ALS，名稱裡的「肌萎縮症」是另一群病）、聾人→聽障（聾人社群自己區分這兩個詞）。
SYNONYMS: dict[str, tuple[str, ...]] = {
    "腦麻": ("腦性麻痺",),  # 14 家
    "唐寶寶": ("唐氏症",),  # 25
    "罕病": ("罕見疾病",),  # 5
    "身障": ("身心障礙", "殘障"),  # 282＋45（殘障是舊稱，使用者確認也列）
    "搜救犬": ("搜索犬",),  # 1：中華民國救難搜索犬協會
    "視障": ("視覺障礙",),  # 4
    "聽障": ("聽覺障礙",),  # 1
    "智障": ("智能障礙",),  # 2
    "精障": ("精神障礙",),  # 1
    "早療": ("早期療育",),  # 5
    "家暴": ("家庭暴力",),  # 2
    "長照": ("長期照顧",),  # 137
    "自閉兒": ("自閉症",),  # 31
    "器捐": ("器官捐贈",),  # 3
    "性平": ("性別平等",),  # 4
    "脊損": ("脊髓損傷",),  # 30
}
MAX_VARIANTS = 8


def synonym_keys(q: str) -> list[str]:
    """查詢含同義詞表的簡寫時，把簡寫換成全稱的寫法（比對寫法、不含原查詢本身）；沒有簡寫回空清單（LK-274）。
    一個查詢含好幾個簡寫時每種換法都列，最多 8 種。"""
    key = name_key(q)
    keys = [key]
    for short, fulls in SYNONYMS.items():
        if short in key:
            keys += [k.replace(short, f) for k in keys if short in k for f in fulls]
    return list(dict.fromkeys(keys[1 : MAX_VARIANTS + 1]))


def _name_or_alias(text: str, synonyms: bool) -> Q:
    """名稱或別名含 text（比對寫法）；synonyms=True 時簡寫換成全稱的寫法也算（LK-274）。"""
    cond = Q(name_key__contains=name_key(text)) | alias_contains(text) | branch_of_alias(text)
    for k in synonym_keys(text) if synonyms else ():
        cond |= Q(name_key__contains=k) | alias_contains(k)
    return cond


MAX_WORDS = 5


def words_of(q: str) -> list[str]:
    """用空白（含全形空白）分開的詞，拿掉標點後還有字的才算，最多 5 個（LK-212）。只有一個詞回空清單。"""
    words = [w for w in re.split(r"\s+", q.strip()) if name_key(w)]
    return words[:MAX_WORDS] if len(words) >= 2 else []


# 英中黏字（LK-298）：英文字母（含全形）和中文字直接相連的交界。數字不切（「1919食物銀行」「3D列印」的 3D 不拆）。
_LATIN = "A-Za-zＡ-Ｚａ-ｚ"
_CJK = "\u3400-\u9fff\uf900-\ufaff"
MIXED = re.compile(f"(?<=[{_LATIN}])(?=[{_CJK}])|(?<=[{_CJK}])(?=[{_LATIN}])")
# 只剩這些泛稱時不退回「只用中文段」：「ABC基金會」找不到就是找不到，不能列出全部基金會。
GENERIC = ("財團法人", "社團法人", "中華民國", "臺灣", "基金會", "協會", "學會", "協進會", "促進會")


def split_mixed(q: str, synonyms: bool = False) -> tuple[Q, list[str]]:
    """原查詢找不到任何組織、而且有英中黏字時（「Apa中華民國保護動物協會」），回（額外的比對條件, 排序用的中文段）；
    其他情況回（空條件, []），原本找得到的查詢完全不受影響。

    先試切開後的每一段都要出現（同 LK-212 多詞）；還是沒有就只用中文段（英文縮寫常常不在名稱裡、也還沒建別名），
    中文段拿掉泛稱後不到 2 個字就不退回。"""
    from .models import Organization

    none = Q(pk__in=[]), []
    if not MIXED.search(q) or Organization.objects.filter(_match(q, synonyms)).exists():
        return none
    words = [w for w in MIXED.sub(" ", q).split() if name_key(w)][:MAX_WORDS]
    chinese = [w for w in words if re.search(f"[{_CJK}]", w) and not re.search(f"[{_LATIN}]", w)]
    every = Q()
    for w in words:
        every &= _name_or_alias(w, synonyms)
    if words and Organization.objects.filter(every).exists():
        return every, chinese
    rest = name_key("".join(chinese))
    for g in GENERIC:
        rest = rest.replace(g, "")
    if len(rest) < 2:
        return none
    fallback = Q()
    for w in chinese:
        fallback &= _name_or_alias(w, synonyms)
    return fallback, chinese


def _match(q: str, synonyms: bool) -> Q:
    """整串、多詞（LK-212）、統編三種比對。"""
    key = name_key(q)
    cond = _name_or_alias(q, synonyms) if key else Q(pk__in=[])
    if not digits_of(q) and (words := words_of(q)):  # 「9480 0552」是統編，不拆詞
        every = Q()
        for w in words:
            every &= _name_or_alias(w, synonyms)
        cond |= every
    if (by_ubn := ubn_q(q)) is not None:
        cond |= by_ubn
    return cond


def search(qs: QuerySet, q: str, synonyms: bool = False) -> QuerySet:
    """組織搜尋（查資料庫與公開 API 共用）：名稱或別名含 q（比對寫法），或統編符合 ubn_q；加上 alias_exact 註記。
    q 拿掉標點後什麼都不剩（例：只打「-」）就不比名稱。

    多個詞（LK-212）：用空白分開的每個詞都出現在名稱或別名裡也算，不必連在一起、不管順序——
    「家扶 臺中」找得到「臺中市…家扶…」。整串黏起來包含的（「世界 展望」→ 世界展望）照舊算。

    分支繼承總會的別名（LK-217，見 branch_of_alias）：「家扶 臺中」找得到「…家庭扶助基金會臺中市北區分事務所」。
    靠繼承的別名對到的排在「其他包含」那層（match_rank 不認繼承的別名）。

    synonyms=True（查資料庫才開，LK-274）：查詢或其中一個詞含同義詞表的簡寫時，換成全稱的寫法也算（見 SYNONYMS）。

    英中黏字（LK-298，見 split_mixed）：整串找不到任何組織時才切開比對。"""
    cond = _match(q, synonyms) | split_mixed(q, synonyms)[0]
    return qs.filter(cond).annotate(alias_exact=alias_exact(q))


# 名稱開頭的「前綴」，依序各最多一個：法人類別、國名、縣市、私立（「財團法人臺北市私立…」「社團法人中華民國…」）。
# 同 aliases._core_name 的概念，另加「中華民國」「臺灣」；名稱已先把台換成臺。
# 不讓同一類疊兩次：「臺中市臺中扶輪社」去掉「臺中市」後是「臺中扶輪社」，搜「扶輪」不算開頭符合。
CITIES = ("臺北", "新北", "桃園", "臺中", "臺南", "高雄", "基隆", "新竹", "嘉義", "苗栗",
           "彰化", "南投", "雲林", "屏東", "宜蘭", "花蓮", "臺東", "澎湖", "金門", "連江")
PREFIXES = sorted({
    "".join(parts)
    for parts in product(
        ("", "財團法人", "社團法人"),
        ("", "中華民國", "臺灣省", "臺灣"),
        ("", *(c + suffix for c in CITIES for suffix in ("", "縣", "市"))),
        ("", "私立"),
    )
})

# 符合程度（LK-185）：數字小的排前面
EXACT, PREFIX, CONTAINS = 0, 1, 2


class _RankCase(Case):
    """不進 GROUP BY 的 Case。列表另有裁罰筆數的 Count（scoring.with_penalty_count），Django 會把其他註記都塞進 GROUP BY；
    這個值只看組織自己的欄位，PostgreSQL 依主鍵分組時本來就能直接算。塞進去的話整個查詢計畫會改走主鍵索引逐筆讀，
    搜「家扶」這種只有幾筆結果的也慢上一截。"""

    def get_group_by_cols(self):
        return []


def match_rank(qs: QuerySet, q: str, synonyms: bool = False) -> QuerySet:
    """幫搜尋結果加 match_rank（符合程度）：完全符合（全名、別名或 8 碼統編）＝0、
    名稱去掉前綴後開頭符合（或別名開頭符合、統編打了 4～7 碼對到）＝1、其他包含＝2。

    搜「家扶」：家扶基金會（別名）0、「臺中市家扶…」1、「皇家扶輪社」2——跨詞剛好連在一起的排後面，不隱藏（LK-46）。
    「開頭符合」的算法：名稱（比對寫法）裡第一次出現關鍵字之前的那一段，剛好是 PREFIXES 其中一個。
    不用正規表示式：搜「協會」這種五萬筆的結果，每筆跑一次 regex 要多幾百毫秒；找位置加 IN 清單快得多。
    比對寫法已經是大寫、去標點，不必每筆再轉大寫（LK-204）。qs 要先過 search()。
    synonyms=True（LK-274）：簡寫換成全稱的寫法也照同樣規則算（搜「腦麻」：「財團法人腦性麻痺基金會」算開頭符合）。
    """
    from .models import OrgAlias

    keys = [name_key(q), *(synonym_keys(q) if synonyms else ())]
    # 靠切開英中黏字才找到的（LK-298）：中文段也拿來算符合程度
    chinese = split_mixed(q, synonyms)[1]
    keys += [name_key(w) for w in chinese]
    exact = Q(name_key__in=keys)
    for w in chinese:
        exact |= Q(alias_exact(w))
    alias_head = Q()
    head = Q()
    for i, key in enumerate(keys):
        qs = qs.alias(**{f"_hit_at{i}": StrIndex("name_key", Value(key))})
        qs = qs.alias(**{f"_before{i}": Left("name_key", F(f"_hit_at{i}") - 1)})
        head |= Q(**{f"_hit_at{i}__gt": 0, f"_before{i}__in": PREFIXES})
        alias_head |= Q(name_key__startswith=key)
    head |= Q(pk__in=OrgAlias.objects.filter(alias_head).values("organization_id"))
    d = digits_of(q)
    if len(d) == 8:
        exact |= Q(ubn=d)
    elif (by_ubn := ubn_q(q)) is not None:
        head |= by_ubn
    return qs.annotate(
        match_rank=_RankCase(
            When(Q(alias_exact=True) | exact, then=Value(EXACT)),
            When(head, then=Value(PREFIX)),
            default=Value(CONTAINS),
            output_field=IntegerField(),
        )
    )


def matched_aliases(names, q: str, org_name: str) -> list[str]:
    """結果卡「又稱：…」要顯示的別名：名稱本身沒含 q、是靠別名找到的才顯示（最多 2 個）。比對寫法同搜尋（LK-204）。"""
    key = name_key(q)
    if not key or key in name_key(org_name):
        return []
    return [n for n in names if key in name_key(n)][:2]
