from django.db import migrations


def drop_meta(apps, schema_editor):
    """LK-65：已整理的介紹裡「原文未說明服務地區」這類寫給整理的人看的小句拿掉（之後新整理的在爬蟲那邊就濾掉）。"""
    from npofile_crawler.mission import META_RE, drop_meta as clean

    OrgMission = apps.get_model("orgs", "OrgMission")
    changed = []
    for m in OrgMission.objects.filter(intro__contains="原文").only("id", "intro"):
        if not META_RE.search(m.intro):
            continue
        m.intro = "\n".join(x for x in (clean(line) for line in m.intro.splitlines()) if x)
        changed.append(m)
    OrgMission.objects.bulk_update(changed, ["intro"], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ("orgs", "0026_mission_intro"),
    ]

    operations = [migrations.RunPython(drop_meta, migrations.RunPython.noop)]
