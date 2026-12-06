from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('orgs', '0059_lk224_alias_former_name'),
    ]

    operations = [
        migrations.AddField(
            model_name='organization',
            name='wikidata_qid',
            field=models.CharField(blank=True, editable=False, max_length=20, verbose_name='Wikidata 項目'),
        ),
    ]
