from django.db import migrations


def drop_junk(apps, schema_editor):
    """LK-87：官網抓到的公告／客服文字（反詐騙公告、商品退換貨說明）不是理念，刪掉；下次官網爬取再重找。
    管理員改過（locked）的不動。之後新抓的在爬蟲那邊就濾掉（mission.JUNK_RE）。"""
    from npofile_crawler.mission import JUNK_RE

    OrgMission = apps.get_model("orgs", "OrgMission")
    ids = [m.id for m in OrgMission.objects.filter(origin="website", locked=False).only("id", "text")
           if JUNK_RE.search(m.text)]
    OrgMission.objects.filter(id__in=ids).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("orgs", "0028_lk68_logo"),
    ]

    operations = [migrations.RunPython(drop_junk, migrations.RunPython.noop)]
