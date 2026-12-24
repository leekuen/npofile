"""組織別名（LK-142）：捐款人習慣打簡稱（家扶、世展、TFT），搜尋要連別名一起比對。

別名的來源（OrgAlias.Source）：
- 整理清單：agent 依近 5 年公開募款前段＋媒體常見稱呼整理、附出處，資料遷移寫入（清單在 alias_seed.py）。
- 官網自稱：組織理念原文裡「財團法人○○基金會（以下簡稱 X）」的 X，排除「本會」這種通稱。
- 管理員新增：後台組織頁的「別名」區塊、流量統計頁〈搜不到的字〉的「設為別名」。
- 每週 AI 判讀：排程 review_search_terms 判讀搜不到的字後建的（LK-316，analytics/search_terms/）。
"""

import re

# 通稱：抽到這些不當別名（「以下簡稱本會」）
GENERIC = {
    "協會", "基金會", "學會", "促進會", "聯盟", "中心", "教會", "公會", "總會", "分會", "工會", "團體", "法人",
    "財團法人", "社團法人", "本組織", "該會", "我們",
}
# 「（以下簡稱 X）」「，簡稱「X」」「英文簡稱 X」「簡稱為 X」
_ALIAS = re.compile(r"(以下)?(?:英文)?簡稱(?:為|是)?[\s:：]*[「『〝“\"']*\s*([^」』〞”\"'，,。；;、：:\s（()）]{2,20})")
_LEGAL_PREFIX = re.compile(r"^(財團法人|社團法人)")
# 往前看多遠找組織自己的名稱（中間常夾一段英文名）
_LOOKBACK = 100


def _is_generic(alias: str) -> bool:
    return alias.startswith("本") or alias in GENERIC


_CITY = re.compile(r"^(臺北|新北|桃園|臺中|臺南|高雄|基隆|新竹|嘉義|苗栗|彰化|南投|雲林|屏東|宜蘭|花蓮|臺東|澎湖|金門|連江)[縣市]?")


def _core_name(org_name: str) -> str:
    """去掉法人類別、縣市與「私立」：「財團法人台東縣私立牧心智能發展中心」→「牧心智能發展中心」。"""
    core = _LEGAL_PREFIX.sub("", org_name).replace("台", "臺")
    return _CITY.sub("", core).removeprefix("私立")


def from_mission(text: str, org_name: str) -> list[str]:
    """理念原文裡組織的自稱簡稱，依出現順序、去重。

    「簡稱」前面 100 字內要出現組織自己的名稱（去掉法人類別與縣市）才算——連「以下簡稱」也一樣，
    擋掉「成立「莿桐書屋」（以下簡稱書屋）」「既不在山上、且不在市區（簡稱非山非市）」這種在講別的東西的。
    簡稱後面空一格又接中文（「簡稱 DFC 學習法」）表示簡稱只抓到一半，也不收。"""
    out: list[str] = []
    text = text or ""
    core = _core_name(org_name)
    for m in _ALIAS.finditer(text):
        alias = m.group(2).strip()
        if core not in text[max(0, m.start() - _LOOKBACK):m.start()].replace("台", "臺"):
            continue
        if re.match(r"\s+[一-鿿]", text[m.end():]):
            continue
        if len(alias) >= 2 and not _is_generic(alias) and alias not in out and alias != org_name:
            out.append(alias)
    return out


def sync_from_mission(org, text: str) -> int:
    """把理念原文抽到的簡稱補成別名（只加不刪；已經有同名別名的不動）。回傳新增幾個。"""
    from .models import OrgAlias

    added = 0
    for alias in from_mission(text, org.name):
        _, created = OrgAlias.objects.get_or_create(
            organization=org, name=alias[:50], defaults={"source": OrgAlias.Source.MISSION}
        )
        added += created
    return added


def create_alias(org, name: str, source: str, source_url: str = ""):
    """建一筆別名，回（別名或 None, 不能建的原因）。後台「設為別名」（LK-298）與每週 AI 判讀（LK-316）共用。"""
    from django.core.exceptions import ValidationError

    from .models import OrgAlias
    from .name_key import name_key

    name = name.strip()
    if not name_key(name):
        return None, "這個關鍵字拿掉空白與標點後沒有字。"
    if OrgAlias.objects.filter(organization=org, name_key=name_key(name)).exists():
        return None, f"{org.name}已經有別名「{name}」。"
    alias = OrgAlias(organization=org, name=name, source=source, source_url=source_url.strip())
    try:
        alias.full_clean()
    except ValidationError as e:
        return None, " ".join(e.messages)
    alias.save()
    return alias, ""
