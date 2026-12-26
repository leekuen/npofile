"""資料來源有沒有連續失敗（LK-342）。後台〈爬蟲來源設定〉列表與每週的提醒信都用這一份，判斷只寫在這裡。

需要注意（needs_attention）＝啟用中，而且符合下面任一條：
- 連續失敗 MIN_STREAK 次以上，而且第一次失敗是前天或更早
  （每晚跑的來源到第 3 晚才成立；每週、每月才跑一次的第 2 次就成立，不用另外維護「誰多久跑一次」的對照表）。
- 跑過、但從來沒有成功過。
只看「失敗」的執行紀錄：執行中的不算，「成功但 0 筆」也不算。
"""

import re
from datetime import datetime, time, timedelta
from datetime import timezone as dt_timezone

from django.conf import settings
from django.core.mail import EmailMessage
from django.db.models import BooleanField, Case, Count, DateTimeField, IntegerField, OuterRef, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import CrawlerSource, CrawlRun

MIN_STREAK = 2
EPOCH = datetime(1970, 1, 1, tzinfo=dt_timezone.utc)

# 錯誤訊息 → 白話原因。由上往下比對，先對到的算（憑證過期的訊息裡也有 ConnectError，所以憑證排前面）。
REASONS = [
    (r"被中斷", "跑到一半被中斷（多半是主機重啟或更新）"),
    (r"certificate has expired", "對方網站的安全憑證過期了（要等對方換，我們這邊不用改）"),
    (r"CERTIFICATE_VERIFY_FAILED|SSL", "和對方網站的安全連線建立不起來（對方的憑證或設定有問題）"),
    (r"'429 |Too Many Requests|HTTP 429|對方要求放慢", "對方說我們的請求太頻繁，暫時不讓我們讀"),
    (r"'40[136] |Forbidden|Not Acceptable|Unauthorized", "對方拒絕我們讀取"),
    (r"'4(04|10) |Not Found", "要讀的網頁不見了（對方可能改了網址）"),
    (r"server error 5\d\d|'5\d\d |HTTP 5\d\d", "對方網站自己出錯或在維修"),
    (r"Timeout|timed out|逾時|ConnectError|找不到主機|RemoteProtocolError|ReadError", "連不上對方網站，或對方回應太慢"),
]
OTHER_REASON = "程式讀資料時出錯（要請工程師看執行紀錄）"


def plain_reason(error: str) -> str:
    for pattern, reason in REASONS:
        if re.search(pattern, error or ""):
            return reason
    return OTHER_REASON


def with_health(qs=None, now=None):
    """替每個來源加上 last_success_at、fail_streak、fail_since、last_error、needs_attention。"""
    qs = CrawlerSource.objects.all() if qs is None else qs
    today = timezone.localdate(now)
    cutoff = timezone.make_aware(datetime.combine(today - timedelta(days=1), time.min))  # 昨天 00:00；比它早＝前天或更早
    runs = CrawlRun.objects.filter(source=OuterRef("pk"))
    ok = runs.filter(status=CrawlRun.Status.SUCCESS).order_by("-started_at")
    qs = qs.annotate(last_success_at=Subquery(ok.values("started_at")[:1]))
    # 狀態只有執行中、完成、失敗三種，所以「最後一次成功之後的失敗」就是連續失敗；從沒成功過的就是全部的失敗
    since = Coalesce(OuterRef("last_success_at"), Value(EPOCH), output_field=DateTimeField())
    failed = runs.filter(status=CrawlRun.Status.FAILED, started_at__gt=since)
    count = failed.order_by().values("source").annotate(n=Count("pk")).values("n")
    qs = qs.annotate(
        fail_streak=Coalesce(Subquery(count, output_field=IntegerField()), 0),
        fail_since=Subquery(failed.order_by("started_at").values("started_at")[:1]),
        last_error=Subquery(failed.order_by("-started_at").values("error")[:1]),
    )
    return qs.annotate(needs_attention=Case(
        When(enabled=True, last_success_at__isnull=True, fail_streak__gte=1, then=Value(True)),
        When(enabled=True, fail_streak__gte=MIN_STREAK, fail_since__lt=cutoff, then=Value(True)),
        default=Value(False), output_field=BooleanField(),
    ))


def alerts(now=None) -> list:
    """需要注意的來源：失敗最久的排前面。"""
    return list(with_health(now=now).filter(needs_attention=True).order_by("fail_since", "key"))


def _day(value) -> str:
    return timezone.localtime(value).strftime("%Y-%m-%d")


def streak_text(source) -> str:
    """「連續失敗 21 次，從 2026-12-06 起；最後一次成功 2026-12-05」這一行，後台與信共用。"""
    if source.last_success_at is None:
        return f"跑過 {source.fail_streak} 次，從來沒有成功過"
    return f"連續失敗 {source.fail_streak} 次，從 {_day(source.fail_since)} 起；最後一次成功 {_day(source.last_success_at)}"


def alert_email(sources) -> EmailMessage:
    site = settings.SITE_URL.rstrip("/")
    lines = ["下面這些資料來源一直沒有抓成功，站上對應的資料目前沒有在更新。", ""]
    for i, s in enumerate(sources, 1):
        lines += [
            f"{i}. {s.name}",
            f"   {streak_text(s)}",
            f"   原因：{plain_reason(s.last_error)}",
            f"   執行紀錄：{site}/admin/crawling/crawlrun/?source__id__exact={s.pk}",
            "",
        ]
    lines += [
        f"全部來源的狀況：{site}/admin/crawling/crawlersource/",
        "",
        "這封信每週一早上檢查一次，有來源連續失敗才寄；還沒恢復的來源下週會再列一次。",
    ]
    return EmailMessage(
        subject=f"[NPOFile] 有 {len(sources)} 個資料來源一直沒抓成功",
        body="\n".join(lines),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=settings.REPORT_NOTIFY_EMAIL,
    )
