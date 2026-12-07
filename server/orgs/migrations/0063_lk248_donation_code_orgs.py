"""LK-248：只在財政部電子發票捐贈碼清單上、組織表沒有的統編，補建成組織（一次補齊現有的）。

之後每月抓捐贈碼清單（crawl einvoice_codes）時也會補新的；規則見 orgs/donation_code_orgs.py。
本機與測試資料庫沒有捐贈碼就什麼都不做；只加不刪、可重跑（已有的統編不動）。
分類與揭露層級：部署時 classify_orgs、每天 recompute_scores 會算到。
"""

from django.db import migrations


def forward(apps, schema_editor):
    from orgs import donation_code_orgs

    donation_code_orgs.add(apps.get_model("orgs", "DonationCode"), apps.get_model("orgs", "Organization"))


class Migration(migrations.Migration):
    dependencies = [("orgs", "0062_lk246_aliases_tahr")]

    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
