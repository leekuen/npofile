"""重讀財報細項（LK-215）：近 5 年讀得到報告、卻沒有任何支出分類的年度，用 Claude 重讀一次原始報告。

為什麼要重讀：自律聯盟的報告原本只用影像辨識讀合計（讀不到細項）；官網的報告讀過一次就不再讀（省費用）。
讀「每 100 元」要的支出分類（業務／行政／募款，或人事／辦公／活動業務）只能靠重讀補上。

- 管理員改過（鎖定）、政府公開決算、管理員輸入的年度不動；同一份報告重讀過就不再讀。
- 讀出的數字照原來的來源進資料流程（自動對帳、對不上的留審核佇列）：Claude 讀的可信度不低於影像辨識，
  通過對帳就整列換成重讀的結果。
- 一次最多讀 limit 份（照用量付費），沒讀的下次接著讀。
- 網站規則檔不准程式打開的不讀、不算份數，印出來請人工看（LK-329）。
"""

from __future__ import annotations

import logging
from collections import defaultdict

from django.conf import settings
from npofile_crawler import financials, orgsite, twnpos
from npofile_crawler.http import PoliteClient
from npofile_crawler.items import Item

from orgs import period
from orgs.models import FinancialYear

from . import orgsite_targets
from .ingest import record_source_name, run_source
from .models import CrawlerSource, CrawlRecord

log = logging.getLogger(__name__)

SPLIT_FIELDS = ("program_expenses", "admin_expenses", "fundraising_expenses",
                "personnel_expenses", "office_expenses", "activity_expenses")
SKIP_METHODS = (FinancialYear.Method.OFFICIAL, FinancialYear.Method.MANUAL)


def targets(ubns: list[str] | None = None):
    """要重讀的年度：近 5 年、有報告連結、沒鎖定、不是政府決算或管理員輸入、六個支出分類都是空的、還沒重讀過。"""
    qs = (FinancialYear.objects.filter(year__gte=period.since_roc_year(), locked=False)
          .exclude(document_url="").exclude(method__in=SKIP_METHODS)
          .filter(**{f"{f}__isnull": True for f in SPLIT_FIELDS})
          .select_related("organization").order_by("-year", "organization__ubn"))
    if ubns:
        qs = qs.filter(organization__ubn__in=ubns)
    done = set(CrawlRecord.objects.filter(kind=CrawlRecord.Kind.FINANCIAL, payload__reread=True)
               .values_list("payload__document_url", flat=True))
    return [fy for fy in qs if fy.document_url not in done]


def _external_id(source: CrawlerSource, fy: FinancialYear) -> str:
    """沿用原本那筆的來源編號：自律聯盟靠它判斷「這份收過了」，重讀後每晚不會再下載一次。"""
    rec = (CrawlRecord.objects.filter(source=source, kind=CrawlRecord.Kind.FINANCIAL, ubn=fy.organization.ubn,
                                      payload__document_url=fy.document_url).order_by("-id").first())
    return rec.external_id if rec else str(fy.year)


def reread(extractor, limit: int | None = None, ubns: list[str] | None = None, client=None, out=print) -> dict:
    """回傳 {"read": 讀了幾份, "found": 有讀出數字的份數, "runs": [CrawlRun…]}。"""
    # 年度財務記的是來源的「記錄名稱」（例：官網爬的記「組織官網」），不一定等於來源名稱
    sources = {s.name: s for s in CrawlerSource.objects.all()}
    sources.update({record_source_name(s): s for s in sources.values()})
    items: dict[str, list[Item]] = defaultdict(list)
    read = found = 0
    own = client is None
    client = client or PoliteClient(min_interval=settings.CRAWLER_MIN_INTERVAL)
    robots = orgsite._RobotsByHost(client)
    try:
        for fy in targets(ubns):
            if limit is not None and read >= limit:
                break
            source = sources.get(fy.source_name)
            if source is None:
                continue
            label = f"{fy.organization.ubn} {fy.year} {fy.document_title}"
            if not robots.file_allowed(fy.document_url):
                out(f"{orgsite_targets.robots_note(robots, fy.document_url)}：{label}")
                continue
            read += 1
            pdf = orgsite.download_pdf(client, fy.document_url)
            name = orgsite_targets.org_name(fy.organization.ubn)
            data = extractor(pdf, fy.year, fy.document_title, name) if pdf else None
            if pdf and financials.outcome(extractor, data) == financials.PARTIAL:  # LK-323：站上這筆可能也是錯的，印出來讓人看
                out(f"範圍或期間不合（{financials.reason(extractor)}），這次先不動：{label}")
                continue
            if not data or data.get("year") != fy.year:  # 讀不到、或讀到別的年度：這次先不動
                out(f"讀不到：{label}")
                continue
            found += 1
            payload = {**data, "document_url": fy.document_url, "document_title": fy.document_title, "reread": True}
            if source.key == "twnpos":
                payload["parser"] = twnpos.PARSER_VERSION
            items[source.key].append(Item("financial", fy.organization.ubn, payload,
                                          source_url=fy.document_url, external_id=_external_id(source, fy)))
            out(f"讀到：{label}")
    finally:
        if own:
            client.close()
    runs = [run_source(CrawlerSource.objects.get(key=key), items=rows) for key, rows in items.items()]
    return {"read": read, "found": found, "runs": runs}
