"""LK-142：寫入整理好的簡稱清單（orgs/alias_seed.py），並從已核准的官網理念原文補「（以下簡稱 X）」的 X。

只加不刪、可重跑：已經有同名別名的不動；資料庫裡沒有的統編跳過（本機與測試資料庫）。
"""

from django.db import migrations


def seed(apps, schema_editor):
    from orgs.alias_seed import SEED
    from orgs.aliases import from_mission

    Organization = apps.get_model("orgs", "Organization")
    OrgAlias = apps.get_model("orgs", "OrgAlias")
    OrgMission = apps.get_model("orgs", "OrgMission")

    ids = dict(Organization.objects.filter(ubn__in={u for u, _, _ in SEED}).values_list("ubn", "id"))
    for ubn, name, url in SEED:
        if ubn in ids:
            OrgAlias.objects.get_or_create(
                organization_id=ids[ubn], name=name, defaults={"source": "curated", "source_url": url[:500]}
            )
    for m in OrgMission.objects.filter(text__contains="簡稱").select_related("organization"):
        for name in from_mission(m.text, m.organization.name):
            OrgAlias.objects.get_or_create(organization_id=m.organization_id, name=name[:50], defaults={"source": "mission"})


class Migration(migrations.Migration):
    dependencies = [("orgs", "0040_lk142_org_alias")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
