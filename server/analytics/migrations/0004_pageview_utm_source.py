from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('analytics', '0003_location'),
    ]

    operations = [
        migrations.AddField(
            model_name='pageview',
            name='utm_source',
            field=models.CharField(blank=True, max_length=40, verbose_name='utm 來源'),
        ),
    ]
