from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("orgs", "0064_lk268_donate_url")]

    operations = [
        migrations.AddField(
            model_name="annualdonorlist",
            name="review_note",
            field=models.CharField(
                blank=True, max_length=300, verbose_name="需要人工檢查",
                help_text="解析結果不合理（例：單筆金額超過上限）時整份不入帳，這裡寫原因（LK-282）。",
            ),
        ),
    ]
