from django.db import migrations

UBN = "40934105"  # 財團法人台南市私立荷園社會福利慈善事業基金會附設弘能家園
OLD_SITE = "http://www.hvtainan.org.tw/index.php"
SITE = "https://hvtainan.org.tw/"
DONATE = "https://hvtainan.oen.tw/"


def forwards(apps, schema_editor):
    """LK-353：官網還是舊站連結、沒有捐款頁。已被改成別的值就不動；查無此組織（空資料庫）什麼都不做。"""
    Organization = apps.get_model("orgs", "Organization")
    org = Organization.objects.filter(ubn=UBN).first()
    if org is None:
        return
    fields = []
    if org.website.startswith(OLD_SITE):
        org.website = SITE
        # 衛福部團體頁登記的還是舊連結，記成管理員改過，每晚爬蟲才不會改回去
        org.locked_fields = sorted({*(org.locked_fields or []), "website"})
        fields += ["website", "locked_fields"]
    if not org.donate_url:
        org.donate_url = DONATE
        fields.append("donate_url")
    if fields:
        org.save(update_fields=fields)


class Migration(migrations.Migration):
    dependencies = [("orgs", "0070_agency_report")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
