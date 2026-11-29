"""LK-61：剛開站，抓到的資料一律直接上架（官網報告、AI 讀的財報、集資頁也是），有問題再回頭處理。"""

from django.db import migrations, models


def all_auto(apps, schema_editor):
    apps.get_model("crawling", "CrawlerSource").objects.update(auto_approve=True)


class Migration(migrations.Migration):
    dependencies = [("crawling", "0011_mission_kind")]

    operations = [
        migrations.AlterField(
            model_name="crawlersource",
            name="auto_approve",
            field=models.BooleanField(
                default=True,
                help_text="勾選（預設）：抓到就直接上架；程式或 AI 讀的數字先自動對帳，對不上的才進待審核。"
                "不勾：全部先進待審核清單，管理員核准後才上架。",
                verbose_name="自動上架",
            ),
        ),
        migrations.RunPython(all_auto, migrations.RunPython.noop),
    ]
