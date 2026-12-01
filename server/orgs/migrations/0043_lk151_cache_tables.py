from django.core.management import call_command
from django.db import migrations


def create_cache_tables(apps, schema_editor):
    # LK-151：限次（django_cache_ratelimit）與瀏覽去重（django_cache_pageviews）各一張快取表；已存在就略過
    call_command("createcachetable", database=schema_editor.connection.alias, verbosity=0)


class Migration(migrations.Migration):

    dependencies = [
        ("orgs", "0042_lk144_policy_funding_merge_candidates"),
    ]

    operations = [
        migrations.RunPython(create_cache_tables, migrations.RunPython.noop),
    ]
