"""後台登入失敗鎖定（LK-150）。

同一個帳號 15 分鐘內登入失敗 5 次，就先鎖 15 分鐘——鎖住期間密碼對了也不放行。
鍵用「帳號」不用 IP：/admin/ 前面是 Cloudflare 與 nginx，IP 不可靠；而且猜密碼的人換 IP 很容易。
紀錄存資料庫（不放快取），快取被別的流量擠掉時鎖定照樣有效。
"""

from datetime import timedelta

from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import AdminLoginAttempt

MAX_FAILURES = 5
WINDOW = timedelta(minutes=15)
KEEP = timedelta(days=90)
LOCKED_MESSAGE = "登入失敗太多次，請 15 分鐘後再試。"


def client_ip(request) -> str:
    """Cloudflare 會覆寫 CF-Connecting-IP，訪客偽造不了；沒有這個標頭（本機、測試）才退回 REMOTE_ADDR。"""
    if request is None:
        return ""
    return (request.META.get("HTTP_CF_CONNECTING_IP") or request.META.get("REMOTE_ADDR") or "")[:64]


def _key(username: str) -> str:
    return (username or "").strip().lower()[:254]


def is_locked(username: str, now=None) -> bool:
    """最近 15 分鐘內、上一次成功之後的失敗次數到 5 次就鎖。"""
    now = now or timezone.now()
    recent = AdminLoginAttempt.objects.filter(username=_key(username), created_at__gte=now - WINDOW)
    last_ok = recent.filter(success=True).order_by("-created_at").values_list("created_at", flat=True).first()
    failures = recent.filter(success=False)
    if last_ok:
        failures = failures.filter(created_at__gt=last_ok)
    return failures.count() >= MAX_FAILURES


def record(username: str, request, success: bool) -> None:
    AdminLoginAttempt.objects.create(username=_key(username), ip=client_ip(request), success=success)
    if not success:
        AdminLoginAttempt.objects.filter(created_at__lt=timezone.now() - KEEP).delete()


class LockingAdminAuthenticationForm(AdminAuthenticationForm):
    def clean(self):
        username = self.data.get("username", "")
        if is_locked(username):
            record(username, self.request, success=False)
            raise ValidationError(LOCKED_MESSAGE, code="locked")
        try:
            cleaned = super().clean()
        except ValidationError:
            record(username, self.request, success=False)
            raise
        record(username, self.request, success=True)
        return cleaned
