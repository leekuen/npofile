"""名稱搜尋把「台」「臺」當同一個字（LK-136）。

做法：查詢字跟資料庫裡的名稱都先把「台」換成「臺」再比對（SQL 的 REPLACE，SQLite 與 PostgreSQL 都有）。
名稱搜尋本來就是 `%關鍵字%` 的整表比對、用不到索引，多一個 REPLACE 不多掃一次表；
混寫的名稱（「臺北市台灣同鄉會」）也找得到。不另存正規化欄位：免 migration、免回填，
也不用顧爬蟲 bulk_create 跳過 save() 的路徑。
"""

from django.db.models import F, Q, QuerySet, Value
from django.db.models.functions import Replace


def fold(text: str) -> str:
    return text.replace("台", "臺")


def alias_folded(qs: QuerySet, *fields: str) -> QuerySet:
    """幫每個欄位加一個 `<欄位>_tai` 別名（台換成臺），只用在篩選、不進 SELECT。"""
    return qs.alias(**{f"{f}_tai": Replace(F(f), Value("台"), Value("臺")) for f in fields})


def contains(field: str, q: str) -> Q:
    """`<欄位>` 含 q（不分台臺、不分大小寫）；queryset 要先用 alias_folded 加過這個欄位。"""
    return Q(**{f"{field}_tai__icontains": fold(q)})
