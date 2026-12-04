"""搜尋用的「比對寫法」（LK-204）：名稱與別名存一份去掉空白、連字號、標點，全形英數改半形、英文轉大寫、台換成臺的寫法。

搜「One forty」「oneforty」「ONE-FORTY」都對得到「One-Forty」；搜「OverBlue」對得到「社團法人ＯｖｅｒＢｌｕｅ陪伴憂鬱者協會」
（名冊裡有一千多個名稱用全形英數）。查詢字用 `name_key()` 轉成同一種寫法，再跟資料庫的 `name_key` 欄位比。

資料庫那份是 GeneratedField（資料庫自己算、寫入時就存好）：爬蟲 bulk_create、update() 都不經 save()，
存成一般欄位會漏更新。PostgreSQL 用 TRANSLATE 一次換完；SQLite（測試）沒有 TRANSLATE，改成一層層 REPLACE。
兩邊跟 Python 這份用同一張對照表，結果一樣。

不去掉的符號：+ # & *（「C++」「C#」「H&M」本身有意義）。
"""

from django.db.models import Func, Value

FULL = (
    "".join(chr(c) for c in range(0xFF10, 0xFF1A))  # ０～９
    + "".join(chr(c) for c in range(0xFF21, 0xFF3B))  # Ａ～Ｚ
    + "".join(chr(c) for c in range(0xFF41, 0xFF5B))  # ａ～ｚ
    + "台"
)
HALF = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz臺"
# 比對時直接拿掉的字：空白、各種連字號與點、逗號頓號、括號引號、冒號分號、斜線、底線、驚嘆號問號、波浪號
DROP = (
    " 　\t"
    "-－‐‑‒–—―"
    "‧·・•.．﹒。"
    ",，、"
    "()（）〈〉《》「」『』【】〔〕﹝﹞[]｛｝{}"
    "'＇’‘\"＂“”"
    ":：;；"
    "/／\\＼"
    "_＿"
    "!！?？"
    "~～"
)
assert len(FULL) == len(HALF) and not set(FULL) & set(DROP)

_TABLE = str.maketrans(FULL, HALF, DROP)


def name_key(text: str) -> str:
    """名稱或查詢字的比對寫法（跟資料庫 name_key 欄位同一套）。"""
    return text.translate(_TABLE).upper()


def fold_width(text: str) -> str:
    """只換全形英數與台，不拿掉標點（拆片段時要留著分隔）。"""
    return text.translate(str.maketrans(FULL, HALF))


class NameKey(Func):
    """資料庫端的 name_key()；只用在 GeneratedField（遷移時編譯一次），不在查詢裡逐筆算。"""

    function = "UPPER"
    arity = 1

    def as_postgresql(self, compiler, connection, **extra_context):
        # TRANSLATE：from 比 to 長的那段字元直接刪掉
        inner = Func(*self.source_expressions, Value(FULL + DROP), Value(HALF), function="TRANSLATE")
        return Func(inner, function="UPPER").as_sql(compiler, connection)

    def as_sqlite(self, compiler, connection, **extra_context):
        expr = self.source_expressions[0]
        for src, dst in [*zip(FULL, HALF), *((c, "") for c in DROP)]:
            expr = Func(expr, Value(src), Value(dst), function="REPLACE")
        return Func(expr, function="UPPER").as_sql(compiler, connection)
