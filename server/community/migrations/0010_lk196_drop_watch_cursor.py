# LK-196：拆除關注組織功能（LK-187）。WatchCursor 只是排程比對用的內部書籤（非個人資料），
# 使用者 2026-12-03 同意直接刪掉；Follow／FollowSetting／WatchEvent／WatchDelivery 現有筆數皆 0，
# 使用者同意這幾個表留著不動（不寫砍表的 migration），所以這裡只刪 WatchCursor。

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('community', '0009_lk193_org_claim'),
    ]

    operations = [
        migrations.DeleteModel(
            name='WatchCursor',
        ),
    ]
