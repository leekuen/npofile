"""LK-121：官網欄位整理——「http://null」、email、沒寫 http 的網域。

衛福部團體頁沒填網址時連結是 http://null（約 95 家），被當成官網存進來；有些名冊在網址欄填 email。
整理成能連的首頁網址，整理不出來的清空（之後由多來源補官網重新找）。"""

from django.db import migrations


def clean_websites(apps, schema_editor):
    from npofile_crawler.website import clean

    Organization = apps.get_model("orgs", "Organization")
    changed = []
    for org in Organization.objects.exclude(website="").only("id", "website").iterator(chunk_size=2000):
        new = clean(org.website)
        if new != org.website:
            org.website = new
            changed.append(org)
    Organization.objects.bulk_update(changed, ["website"], batch_size=500)


class Migration(migrations.Migration):
    dependencies = [("orgs", "0030_penalty_subsidy_stop")]

    operations = [migrations.RunPython(clean_websites, migrations.RunPython.noop)]
