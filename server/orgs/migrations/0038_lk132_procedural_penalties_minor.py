"""LK-132：職保加保／退保手續、投保薪資申報（第 12／17 條）的勞動裁罰改判輕微，已存的紀錄重算一次（管理員指定的不動）。"""

from django.db import migrations


def reclassify(apps, schema_editor):
    from orgs import penalty_levels

    penalty_levels.reclassify(apps.get_model("orgs", "Penalty"))


class Migration(migrations.Migration):

    dependencies = [
        ("orgs", "0037_lk111_seed_donor_list_urls"),
    ]

    operations = [
        migrations.RunPython(reclassify, migrations.RunPython.noop),
    ]
