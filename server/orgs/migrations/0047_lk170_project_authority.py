"""LK-170：勸募活動加「核准機關」（空白＝衛福部；地方社會局核准的寫機關名稱）。

順便補社團法人國際人道建築與教育協會（88198702）的官網：協會成果報告寫明公開徵信刊在 taiwanreyhanlicentre.com，
站上原本沒有官網。只在官網空白、管理員沒鎖官網時填；組織不在站上（測試資料庫）就略過。"""

from django.db import migrations, models

ORG_WEBSITES = {"88198702": "https://taiwanreyhanlicentre.com/"}


def fill_websites(apps, schema_editor):
    Organization = apps.get_model("orgs", "Organization")
    for ubn, url in ORG_WEBSITES.items():
        org = Organization.objects.filter(ubn=ubn).first()
        if org is None or org.website or "website" in (org.locked_fields or []):
            continue
        org.website = url
        org.save(update_fields=["website"])


class Migration(migrations.Migration):

    dependencies = [
        ('orgs', '0046_lk169_website_cleanup'),
    ]

    operations = [
        migrations.AddField(
            model_name='project',
            name='authority',
            field=models.CharField(blank=True, help_text='空白＝衛生福利部；地方核准的寫社會局名稱', max_length=50, verbose_name='核准機關'),
        ),
        migrations.RunPython(fill_websites, migrations.RunPython.noop),
    ]
