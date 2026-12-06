from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('orgs', '0060_lk240_registry_group_type_county'),
    ]

    operations = [
        migrations.AddField(
            model_name='organization',
            name='wikidata_qid',
            field=models.CharField(blank=True, editable=False, max_length=20, verbose_name='Wikidata 項目'),
        ),
    ]
