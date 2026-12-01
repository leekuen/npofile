"""名稱搜尋把「台」「臺」當同一個字（LK-136）。

做法：查詢字跟資料庫裡的名稱都先把「台」換成「臺」再比對（SQL 的 REPLACE，SQLite 與 PostgreSQL 都有）。
名稱搜尋本來就是 `%關鍵字%` 的整表比對、用不到索引，多一個 REPLACE 不多掃一次表；
混寫的名稱（「臺北市台灣同鄉會」）也找得到。不另存正規化欄位：免 migration、免回填，
也不用顧爬蟲 bulk_create 跳過 save() 的路徑。
"""

from django.db.models import Exists, F, OuterRef, Q, QuerySet, Value
from django.db.models.functions import Replace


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


def matched_aliases(names, q: str, org_name: str) -> list[str]:
    """結果卡「又稱：…」要顯示的別名：名稱本身沒含 q、是靠別名找到的才顯示（最多 2 個）。"""
    key = fold(q).lower()
    if not key or key in fold(org_name).lower():
        return []
    return [n for n in names if key in fold(n).lower()][:2]
