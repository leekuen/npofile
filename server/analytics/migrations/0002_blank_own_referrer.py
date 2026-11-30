"""LK-94 上線後發現：站內來源被記成外站（Django 在代理後面看到的 Host 是內部名稱）。把已存的本站網域來源清空。"""

from django.db import migrations


def blank_own(apps, schema_editor):
    from analytics.tracking import own_hosts

    PageView = apps.get_model("analytics", "PageView")
    hosts = own_hosts()
    for host in PageView.objects.exclude(referrer_host="").values_list("referrer_host", flat=True).distinct():
        if host in hosts or any(host.endswith("." + h) for h in hosts):
            PageView.objects.filter(referrer_host=host).update(referrer_host="")


class Migration(migrations.Migration):
    dependencies = [("analytics", "0001_initial")]
    operations = [migrations.RunPython(blank_own, migrations.RunPython.noop)]
