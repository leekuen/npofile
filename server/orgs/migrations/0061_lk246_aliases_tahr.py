"""LK-246：後台搜尋紀錄裡搜不到的幾個常用叫法補別名，並補建台灣人權促進會。

- 別名（照 LK-142 規則：一個叫法只對到一家、附出處）：RE-THINK、DFC 臺灣、台權會。
  搜尋比對用 name_key（去空白標點、轉大寫），所以「RE-THINK」也接得住「Rethink」「Re-think」。
- 台灣人權促進會（20094899）：財政部非營利資料集與營業稅籍都沒有它，只在財政部電子發票捐贈碼清單（愛心碼 1984）上。
  只有捐贈碼清單真的有這個統編時才建（正式站）；本機與測試資料庫沒有就跳過。
  同樣只在捐贈碼清單上的其他統編另開票處理，不在這裡一次補。

只加不刪、可重跑：已經有的組織與同名別名不動。
"""

from django.db import migrations

TAHR = "20094899"
EINVOICE_NAME = "財政部電子發票受捐贈機關或團體捐贈碼清單"
EINVOICE_URL = "https://data.gov.tw/dataset/31868"

# (統編, 別名, 出處網址)
ALIASES = [
    # 社團法人台灣重新思考環境教育協會：官網標題「RE-THINK 重新思考」
    ("72157711", "RE-THINK", "https://rethinktw.org/category/aboutus"),
    # 社團法人臺灣童心創意行動協會：媒體報導稱「DFC 臺灣」（官網 dfctaiwan.org 目前轉到短網址，不當出處）
    ("26398814", "DFC 臺灣", "https://www.thenewslens.com/article/124422"),
    # 社團法人台灣人權促進會：捐贈碼清單上的簡稱
    (TAHR, "台權會", EINVOICE_URL),
]


def forward(apps, schema_editor):
    Organization = apps.get_model("orgs", "Organization")
    OrgAlias = apps.get_model("orgs", "OrgAlias")
    DonationCode = apps.get_model("orgs", "DonationCode")

    code = DonationCode.objects.filter(ubn=TAHR).first()
    if code is not None and not Organization.objects.filter(ubn=TAHR).exists():
        Organization.objects.create(
            ubn=TAHR,
            name=code.registered_name[:200],
            city=(code.county or "")[:10],
            status="active",
            source_links=[{"name": EINVOICE_NAME, "url": EINVOICE_URL}],
        )

    ids = dict(Organization.objects.filter(ubn__in={u for u, _, _ in ALIASES}).values_list("ubn", "id"))
    for ubn, name, url in ALIASES:
        if ubn in ids:
            OrgAlias.objects.get_or_create(
                organization_id=ids[ubn], name=name, defaults={"source": "curated", "source_url": url}
            )


class Migration(migrations.Migration):
    dependencies = [("orgs", "0060_lk240_registry_group_type_county")]

    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
