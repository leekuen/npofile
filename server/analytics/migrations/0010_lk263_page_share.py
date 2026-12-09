# LK-263：關鍵動作多一種「分享按鈕」（分享視窗的 LINE、FB、Messenger、Threads、X、複製連結）

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('analytics', '0009_lk255_claim_source_unlock_click'),
    ]

    operations = [
        migrations.AlterField(
            model_name='actionevent',
            name='kind',
            field=models.CharField(choices=[('tab', '切換分頁'), ('donate', '去官網捐款'), ('outbound', '其他外連'), ('share', '分享推薦小卡'), ('search_click', '搜尋結果點擊'), ('rescue_click', '點了「你可能在找」'), ('unlock_click', '點同議題資助者解鎖'), ('page_share', '分享按鈕')], max_length=12, verbose_name='動作'),
        ),
    ]
