"""LK-111 起始清單：2026-12-01 逐家找到清冊頁的資助型基金會（研究結果與找不到、被擋的見 tickets/LK-111 開發備註）。
組織用統編對；站上沒有這個統編的跳過。之後由管理員在後台維護。"""

import csv
from pathlib import Path

from django.db import migrations

SEED = Path(__file__).resolve().parent.parent / "data" / "lk111_donor_list_urls.csv"


def seed(apps, schema_editor):
    Organization = apps.get_model("orgs", "Organization")
    DonorListUrl = apps.get_model("orgs", "DonorListUrl")
    with SEED.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    orgs = {o.ubn: o for o in Organization.objects.filter(ubn__in=[r["ubn"] for r in rows])}
    for r in rows:
        org = orgs.get(r["ubn"])
        if org is not None:
            DonorListUrl.objects.get_or_create(organization=org, url=r["url"], defaults={"note": r["note"][:300]})


class Migration(migrations.Migration):
    dependencies = [("orgs", "0036_lk111_donor_list_urls")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
