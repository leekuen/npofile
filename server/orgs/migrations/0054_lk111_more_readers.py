"""LK-111 補做：LK-124 留下要另寫版面規則的 6 家加上站別讀法（董氏、中華景康、金融聯合徵信中心、信義公益、高雄銀行、微風），
讀法選項跟著爬蟲 READERS 更新，並把這 6 家的清冊網址設好讀法（已經手動設過讀法的不動）。"""

from django.db import migrations, models

from orgs.models import READER_CHOICES

SEED = {
    "14104483": "jtf",  # 董氏
    "00965952": "ckf",  # 中華景康藥學
    "00999340": "jcic",  # 金融聯合徵信中心
    "42307349": "sinyi",  # 信義公益
    "10211187": "bok",  # 高雄銀行社會福利慈善
    "26393557": "breeze",  # 微風慈善
}


def seed(apps, schema_editor):
    DonorListUrl = apps.get_model("orgs", "DonorListUrl")
    for ubn, reader in SEED.items():
        DonorListUrl.objects.filter(organization__ubn=ubn, reader="").update(reader=reader)


class Migration(migrations.Migration):
    dependencies = [("orgs", "0053_lk172_penalty_child_welfare")]

    operations = [
        migrations.AlterField(
            model_name="donorlisturl",
            name="reader",
            field=models.CharField(
                blank=True, choices=READER_CHOICES, max_length=30, verbose_name="讀法",
                help_text="通用讀法找不到清冊或看不出接受／支付的網站，選該站的專屬讀法（LK-124）；空白＝通用讀法",
            ),
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
