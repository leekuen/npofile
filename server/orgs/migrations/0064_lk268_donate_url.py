"""LK-268：組織加「捐款頁」網址；有填時前台「去官網捐款」連這裡，沒填退回官網。"""

from django.db import migrations

import orgs.fields


class Migration(migrations.Migration):
    dependencies = [("orgs", "0063_lk248_donation_code_orgs")]

    operations = [
        migrations.AddField(
            model_name="organization",
            name="donate_url",
            field=orgs.fields.HttpURLField(
                blank=True, help_text="有填時「去官網捐款」按鈕連到這裡；沒填就連官網。", max_length=500, verbose_name="捐款頁"
            ),
        ),
    ]
