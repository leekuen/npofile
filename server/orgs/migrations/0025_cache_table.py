from django.core.management import call_command
from django.db import migrations


def create_cache_table(apps, schema_editor):
    # settings.CACHES 改用資料庫快取（LK-56）：跑 migrate 的地方（本機、docker 進入點、deploy.sh）都會建好表；已存在就略過
    call_command("createcachetable", database=schema_editor.connection.alias, verbosity=0)


class Migration(migrations.Migration):

    dependencies = [
        ("orgs", "0024_penalty_levels"),
    ]

    operations = [
        migrations.RunPython(create_cache_table, migrations.RunPython.noop),
    ]
