"""名稱搜尋把「台」「臺」當同一個字（LK-136）。

做法：查詢字跟資料庫裡的名稱都先把「台」換成「臺」再比對（SQL 的 REPLACE，SQLite 與 PostgreSQL 都有）。
名稱搜尋本來就是 `%關鍵字%` 的整表比對、用不到索引，多一個 REPLACE 不多掃一次表；
混寫的名稱（「臺北市台灣同鄉會」）也找得到。不另存正規化欄位：免 migration、免回填，
也不用顧爬蟲 bulk_create 跳過 save() 的路徑。
"""

import re
from itertools import product

from django.db.models import Case, Exists, F, IntegerField, OuterRef, Q, QuerySet, Value, When
from django.db.models.functions import Left, Replace, StrIndex, Upper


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


def _alias_rows(q: str):
    from .models import OrgAlias

    return (
        OrgAlias.objects.filter(organization=OuterRef("pk"))
        .alias(name_tai=Replace(F("name"), Value("台"), Value("臺")))
    )


def alias_contains(q: str) -> Exists:
    """組織有別名含 q（不分台臺、大小寫；LK-142）。搜「家扶」比對到別名「家扶基金會」也算。"""
    return Exists(_alias_rows(q).filter(name_tai__icontains=fold(q)))


def alias_exact(q: str) -> Exists:
    """組織有別名跟 q 完全相同（不分台臺、大小寫）：這種排在搜尋結果最前面（LK-142）。"""
    return Exists(_alias_rows(q).filter(name_tai__iexact=fold(q)))


# 名稱開頭的「前綴」，依序各最多一個：法人類別、國名、縣市、私立（「財團法人臺北市私立…」「社團法人中華民國…」）。
# 同 aliases._core_name 的概念，另加「中華民國」「臺灣」；名稱已先把台換成臺。
# 不讓同一類疊兩次：「臺中市臺中扶輪社」去掉「臺中市」後是「臺中扶輪社」，搜「扶輪」不算開頭符合。
_CITIES = ("臺北", "新北", "桃園", "臺中", "臺南", "高雄", "基隆", "新竹", "嘉義", "苗栗",
           "彰化", "南投", "雲林", "屏東", "宜蘭", "花蓮", "臺東", "澎湖", "金門", "連江")
PREFIXES = sorted({
    "".join(parts)
    for parts in product(
        ("", "財團法人", "社團法人"),
        ("", "中華民國", "臺灣省", "臺灣"),
        ("", *(c + suffix for c in _CITIES for suffix in ("", "縣", "市"))),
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


def match_rank(qs: QuerySet, q: str) -> QuerySet:
    """幫搜尋結果加 match_rank（符合程度）：完全符合（全名、別名或統編）＝0、
    名稱去掉前綴後開頭符合（或別名開頭符合）＝1、其他包含＝2。

    搜「家扶」：家扶基金會（別名）0、「臺中市家扶…」1、「皇家扶輪社」2——跨詞剛好連在一起的排後面，不隱藏（LK-46）。
    「開頭符合」的算法：名稱裡第一次出現關鍵字之前的那一段，剛好是 PREFIXES 其中一個。
    不用正規表示式：搜「協會」這種五萬筆的結果，每筆跑一次 regex 要多幾百毫秒；找位置加 IN 清單快得多。
    qs 要先用 alias_folded 加過 name，並 annotate 過 alias_exact。
    """
    from .models import OrgAlias

    key = fold(q)
    # 中文沒有大小寫：關鍵字裡沒有英文字母就直接比字，不必每筆名稱都轉大寫（搜「協會」五萬筆，省下上百毫秒）
    cased = key.upper() != key.lower()
    if cased:
        qs = qs.alias(_hit_at=StrIndex(Upper("name_tai"), Value(key.upper())))
        exact = Q(name_tai__iexact=key)
    else:
        qs = qs.alias(_hit_at=StrIndex("name_tai", Value(key)))
        exact = Q(name_tai=key)
    if re.fullmatch(r"\d{8}", q):
        exact |= Q(ubn=q)
    qs = qs.alias(_before=Left("name_tai", F("_hit_at") - 1))
    alias_head = OrgAlias.objects.alias(name_tai=Replace(F("name"), Value("台"), Value("臺"))).filter(
        name_tai__istartswith=key
    )
    return qs.annotate(
        match_rank=_RankCase(
            When(Q(alias_exact=True) | exact, then=Value(EXACT)),
            When(
                Q(_hit_at__gt=0, _before__in=PREFIXES) | Q(pk__in=alias_head.values("organization_id")),
                then=Value(PREFIX),
            ),
            default=Value(CONTAINS),
            output_field=IntegerField(),
        )
    )


def matched_aliases(names, q: str, org_name: str) -> list[str]:
    """結果卡「又稱：…」要顯示的別名：名稱本身沒含 q、是靠別名找到的才顯示（最多 2 個）。"""
    key = fold(q).lower()
    if not key or key in fold(org_name).lower():
        return []
    return [n for n in names if key in fold(n).lower()][:2]
