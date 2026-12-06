# LK-234：補刪 LK-187（關注組織）遺留的四張表。
# LK-196 拆功能時拿掉了 model，但當時使用者同意留表、不寫砍表 migration（0010 只刪了 WatchCursor），
# 導致 makemigrations 一直想產生刪表操作。2026-12-06 唯讀查 prod：四個表筆數皆 0。
# 先刪 WatchDelivery（有外鍵指向 WatchEvent），表上的 UniqueConstraint 隨表一起消失。

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('community', '0011_lk221_org_application'),
    ]

    operations = [
        migrations.DeleteModel(name='WatchDelivery'),
        migrations.DeleteModel(name='WatchEvent'),
        migrations.DeleteModel(name='Follow'),
        migrations.DeleteModel(name='FollowSetting'),
    ]
