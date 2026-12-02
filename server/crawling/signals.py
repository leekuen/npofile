"""組織官網換了或清空（管理員修改、爬蟲補官網），舊網址的「官網無法自動讀取」標記就不算數（LK-169）。"""

from django.db.models.signals import post_save
from django.dispatch import receiver

from orgs.models import Organization

from .models import OrgSiteCheck


@receiver(post_save, sender=Organization)
def _website_changed(sender, instance, created=False, raw=False, update_fields=None, **kwargs):
    if raw or created or (update_fields is not None and "website" not in update_fields):
        return
    # OrgSiteCheck.website 是爬的當下存的網址：跟現在的不同＝官網換過了
    (OrgSiteCheck.objects.filter(ubn=instance.ubn).exclude(unreadable="")
     .exclude(website=instance.website[:500]).update(unreadable="", unreadable_at=None))
