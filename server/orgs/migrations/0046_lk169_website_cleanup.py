"""LK-169：既有官網照新規則重整——一格多網址只留第一個、第三方名錄頁清空（之後由多來源補官網重新找）。

只動這兩種；管理員改過官網的（locked_fields）不動。官網變了的，「官網無法自動讀取」標記（LK-146）清掉，
等爬到新網址再判斷（bulk_update 不會觸發 crawling 的 post_save，這裡自己清）。"""

from django.db import migrations


def clean_websites(apps, schema_editor):
    from npofile_crawler.website import SEPARATOR_RE, clean, is_directory

    Organization = apps.get_model("orgs", "Organization")
    OrgSiteCheck = apps.get_model("crawling", "OrgSiteCheck")
    changed = []
    qs = Organization.objects.exclude(website="").only("id", "ubn", "website", "locked_fields")
    for org in qs.iterator(chunk_size=2000):
        old = org.website.strip()
        if "website" in (org.locked_fields or []) or not (
                (old.lower().startswith("http") and SEPARATOR_RE.search(old)) or is_directory(old if "://" in old else f"http://{old}")):
            continue
        new = clean(old)
        if new != org.website:
            org.website = new
            changed.append(org)
    Organization.objects.bulk_update(changed, ["website"], batch_size=500)
    OrgSiteCheck.objects.filter(ubn__in=[o.ubn for o in changed]).update(unreadable="", unreadable_at=None)


class Migration(migrations.Migration):
    dependencies = [("orgs", "0045_lk166_drop_empty_lists"), ("crawling", "0022_lk146_orgsite_unreadable")]

    operations = [migrations.RunPython(clean_websites, migrations.RunPython.noop)]
