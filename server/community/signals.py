"""申請收錄（LK-220～224）的共用訊號：審核程式（LK-222）送出，通知（LK-223）與上架後補資料（LK-224）接收。

    org_application_approved.send(sender=OrgApplication, application=app, organization=org, created=bool)
        created=False 表示核准時統編已在站上、只連過去沒有新建。
    org_application_rejected.send(sender=OrgApplication, application=app)

接收端出錯不能讓審核動作失敗：自己 try/except 並記 log。
"""

from django.dispatch import Signal

org_application_approved = Signal()
org_application_rejected = Signal()
