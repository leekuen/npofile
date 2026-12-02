"""LK-124：清冊網址可以指定站別讀法；LK-111 起始清單裡通用讀法讀不到的 10 家（玉山志工與玉山文教共用一頁，兩家都設）先設好。"""

from django.db import migrations, models

from orgs.models import READER_CHOICES

SEED = {
    "25689722": "taishin",  # 台新銀行公益慈善
    "97991371": "cyff_charity",  # 張榮發慈善
    "04138604": "cathay",  # 國泰世華銀行文教
    "01051934": "fubon",  # 富邦慈善
    "00985768": "cyff",  # 張榮發基金會
    "38529164": "kindom",  # 冠德玉山教育
    "00598215": "linfangyue",  # 臺北市林芳郁教授醫學教育衛生
    "97978975": "happynet",  # 金鴻兒童文教
    "73677401": "uni_president",  # 統一企業社會福利慈善
    "01033134": "esun",  # 玉山文教
    "94997324": "esun",  # 玉山志工（同一頁；設了才不會把文教的檔也收進來）
}


def seed(apps, schema_editor):
    DonorListUrl = apps.get_model("orgs", "DonorListUrl")
    for ubn, reader in SEED.items():
        DonorListUrl.objects.filter(organization__ubn=ubn, reader="").update(reader=reader)


class Migration(migrations.Migration):
    dependencies = [("orgs", "0048_lk170_project_authority")]

    operations = [
        migrations.AddField(
            model_name="donorlisturl",
            name="reader",
            field=models.CharField(
                blank=True, choices=READER_CHOICES, max_length=30, verbose_name="讀法",
                help_text="通用讀法找不到清冊或看不出接受／支付的網站，選該站的專屬讀法（LK-124）；空白＝通用讀法",
            ),
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
