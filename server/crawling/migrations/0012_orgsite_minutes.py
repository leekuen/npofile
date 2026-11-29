from django.db import migrations


def orgsite_minutes(apps, schema_editor):
    # 組織官網整份名單一晚爬不完（prod 2026-11-29 跑了約 6 小時，擋到白天的新聞）：沒設過上限的改成 120 分鐘，
    # 目標本來就是最久沒爬的先，隔天接著爬（LK-60）。管理員在後台改過的不動
    CrawlerSource = apps.get_model("crawling", "CrawlerSource")
    CrawlerSource.objects.filter(key="orgsite", max_minutes=0).update(max_minutes=120)


class Migration(migrations.Migration):

    dependencies = [
        ("crawling", "0011_mission_kind"),
    ]

    operations = [
        migrations.RunPython(orgsite_minutes, migrations.RunPython.noop),
    ]
