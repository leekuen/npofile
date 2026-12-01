"""只收 http/https 的網址欄位（LK-154）。

組織官網、資料來源這類網址會在組織頁變成可點的連結，所以寫進資料庫時就只收 http:// 或 https://；
沒寫協定的網域補 https://；其他協定（javascript:、data:、ftp: …）改存空字串，不擋整筆寫入（爬蟲批次寫入不會因一個怪網址失敗）。
- 後台表單：驗證器只認 http/https，填錯會直接顯示錯誤。
- save()／bulk_create()：pre_save 把不合格的值清成空字串。
（bulk_update()／QuerySet.update() 不經過 pre_save；前台 TextLink 另有一道把關。）
"""

from urllib.parse import urlsplit

from django.core.validators import URLValidator
from django.db import models

SCHEMES = ("http", "https")


def is_http_url(value: str | None) -> bool:
    """是不是 http/https 開頭、有網域的完整網址。"""
    text = (value or "").strip()
    if not text or any(ord(c) < 0x20 or ord(c) == 0x7F for c in text):
        return False
    try:
        parts = urlsplit(text)
    except ValueError:
        return False
    return parts.scheme.lower() in SCHEMES and bool(parts.netloc)


def http_url_or_blank(value: str | None) -> str:
    """合格就原樣；沒寫協定的網域（例：www.example.org/x）補 https://，不讓舊資料在存檔時被清掉；其他協定清成空字串。"""
    text = (value or "").strip()
    if is_http_url(text):
        return text
    host = text.split("/", 1)[0]
    if text and "://" not in text and ":" not in host and "." in host and not text.startswith(("/", "\\")):
        fixed = "https://" + text
        if is_http_url(fixed):
            return fixed
    return ""


class HttpURLField(models.URLField):
    default_validators = [URLValidator(schemes=list(SCHEMES))]

    def pre_save(self, model_instance, add):
        value = super().pre_save(model_instance, add)
        if value and not is_http_url(value):
            value = http_url_or_blank(value)
            setattr(model_instance, self.attname, value)
        return value
