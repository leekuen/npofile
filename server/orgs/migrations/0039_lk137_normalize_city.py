"""LK-137：組織所在縣市的舊名一次改成現行縣市（台→臺、改制前的縣與縣轄市併入現行縣市）。

對照表照 crawler/npofile_crawler/city.py 抄一份凍結在這裡（之後爬蟲的表再改，這支 migration 的行為不跟著變；
測試會比對兩邊一致）。只改得出不同結果的列；不認得的名稱不動。
"""

from django.db import migrations

# 管理員手動鎖過 city（locked_fields 含 city）的組織要不要也改：預設照改（只是舊名→新名，不換縣市）。
# 條件確認若決定「不動」，改成 False。鎖定欄位本身不動。
INCLUDE_LOCKED = True

_MERGED_INTO = {
    "新北市": ("臺北縣", "板橋市", "三重市", "中和市", "永和市", "新莊市", "新店市", "土城市", "蘆洲市",
             "樹林市", "汐止市"),
    "桃園市": ("桃園縣", "中壢市", "平鎮市", "八德市", "楊梅市", "蘆竹市",
             "大溪鎮", "龜山鄉", "龍潭鄉", "大園鄉", "觀音鄉", "新屋鄉", "復興鄉"),
    "臺中市": ("臺中縣", "豐原市", "太平市", "大里市"),
    "臺南市": ("臺南縣", "新營市", "永康市"),
    "高雄市": ("高雄縣", "鳳山市"),
    "新竹縣": ("竹北市",),
    "苗栗縣": ("苗栗市", "頭份市"),
    "彰化縣": ("彰化市", "員林市"),
    "南投縣": ("南投市",),
    "雲林縣": ("斗六市",),
    "嘉義縣": ("太保市", "朴子市"),
    "屏東縣": ("屏東市",),
    "宜蘭縣": ("宜蘭市",),
    "花蓮縣": ("花蓮市",),
    "臺東縣": ("臺東市",),
    "澎湖縣": ("馬公市",),
}
ALIASES = {old: county for county, olds in _MERGED_INTO.items() for old in olds}


def _normalize(name):
    value = "".join((name or "").split()).replace("台", "臺")
    return ALIASES.get(value, value)


def normalize_cities(apps, schema_editor):
    Organization = apps.get_model("orgs", "Organization")
    cities = Organization.objects.exclude(city="").values_list("city", flat=True).distinct()
    for old in list(cities):
        new = _normalize(old)
        if new == old:
            continue
        qs = Organization.objects.filter(city=old)
        if not INCLUDE_LOCKED:  # JSONField 的 contains 在 SQLite 不能用，逐筆看
            locked = [pk for pk, f in qs.values_list("pk", "locked_fields") if "city" in (f or [])]
            qs = qs.exclude(pk__in=locked)
        qs.update(city=new)


class Migration(migrations.Migration):

    dependencies = [
        ("orgs", "0038_lk132_procedural_penalties_minor"),
    ]

    operations = [
        migrations.RunPython(normalize_cities, migrations.RunPython.noop),
    ]
