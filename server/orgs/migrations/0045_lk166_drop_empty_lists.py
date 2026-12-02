"""LK-166：清掉官網爬蟲誤收、一列都沒有的「清冊」。

1. 每月的清冊（雅文「2026年3月受贈/捐贈/政府補助清冊」）：LK-48 本來就不收每月徵信，但寫在「年」後面的月份
   之前沒被認出來。
2. 網頁形式、沒有清冊表格的頁（厚生、新希望、龍眼林…）：那一頁只是放清冊檔的連結，檔案另外收。

只刪 0 列、不是掃描檔、沒有掛任何捐款的那幾份（不影響捐款筆數與金額）；改好的爬蟲不會再收進來。
"""

import re

from django.db import migrations

# 同 crawler annual_donors.NOT_ANNUAL_RE 裡跟月份有關的部分（LK-166 版）；寫死在這裡，之後爬蟲再改也不影響這次清理
MONTHLY_RE = re.compile(r"(?<![\d至到~～\-–])\d{1,2}\s*月(?!\s*\d{1,2}\s*日)(?!份?\s*[至到~～\-–])|月份")


def drop_empty(apps, schema_editor):
    AnnualDonorList = apps.get_model("orgs", "AnnualDonorList")
    empty = AnnualDonorList.objects.filter(total_rows=0, scanned=False, donations__isnull=True, source_name="組織官網")
    ids = [
        lst.id for lst in empty
        if lst.file_format == "html" or MONTHLY_RE.search(re.sub(r"\s", "", lst.title))
    ]
    AnnualDonorList.objects.filter(id__in=ids).delete()


class Migration(migrations.Migration):
    dependencies = [("orgs", "0044_lk154_http_only_urls")]

    operations = [migrations.RunPython(drop_empty, migrations.RunPython.noop)]
