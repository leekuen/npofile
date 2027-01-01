"""重讀被「自動略過：報告裡沒有讀到任何數字」的財報（LK-280）。

LK-61 起，一個數字都沒讀到的財報整筆退回，連報告連結一起丟掉；LK-280 改成有報告檔就照常上架（只有連結）。
這裡把之前被略過的補回來，順便用新規則再讀一次：

1. 自律聯盟（twnpos）的報告：重新下載，用影像辨識新規則（單字接回科目名稱）讀。
2. 還是讀不到、而且給了 extractor（Claude）：交給 Claude 讀。
3. 都讀不到，或網站規則檔不准程式打開（LK-329）：只留報告連結。
4. Claude 讀到、但不是整個組織整年的財報（LK-323：據點、單一勸募、期中、預算）：連結也不留——留了那一年會被算成
   有公開財報。記進「未採用報告」，之後不再讀。

結果照原本的來源進資料流程（自動對帳、對不上的留審核佇列；可信度較低的不蓋過已有的數字），最後重算揭露層級。
同一份報告只處理一次：之後已經有同一份的新紀錄（不是被略過的）就跳過。
例外：讀規則改版（RULE）時，之前重讀卻只留了連結的再讀一次（第一版不認得「受贈收入」「收益合計」）；
加了 Claude（ai=True）時，只留連結、還沒給 Claude 讀過的也再讀一次。處理過就記 reread_ai，之後不再挑：
true＝Claude 讀過（不重複花額度），false＝檔案下載不到或規則檔不准，沒有檔可讀（LK-340）。
這次暫時讀不到的（雲端硬碟、規則檔）不寫紀錄，下次再試。
"""

from __future__ import annotations

import logging
from collections import defaultdict

from django.conf import settings
from django.db.models import Q
from npofile_crawler import drive, financials, orgsite, twnpos
from npofile_crawler.http import PoliteClient
from npofile_crawler.items import Item

from . import orgsite_targets
from .checks import NOTHING_READ
from .ingest import run_source
from .models import CrawlerSource, CrawlRecord, ReportReadAttempt

log = logging.getLogger(__name__)

SKIPPED_NOTE = f"自動略過：{NOTHING_READ}"
HOW_LABELS = {"ocr": "新規則讀到", "ai": "Claude 讀到", "link": "只留連結", "partial": "範圍或期間不合，不採用"}
# 重讀用的讀規則版本：1＝單字接回科目；2＝加認「受贈收入」「捐贈」「收益合計／費損合計」（LK-280）
RULE = 2
NUMBER_KEYS = ("contributions", "total_revenue", "total_expenses")


def targets(ubns: list[str] | None = None, ai: bool = False) -> list[CrawlRecord]:
    """被略過、有報告連結、之後沒有同一份新紀錄的財報；同一份只留最新的一筆。"""
    skipped = Q(status=CrawlRecord.Status.REJECTED, review_note=SKIPPED_NOTE)
    # 之前重讀只留了連結、用的是舊版讀規則：可以再讀一次
    retry = Q(payload__reread_rule__isnull=True) | Q(payload__reread_rule__lt=RULE)
    if ai:  # 這次有 Claude：之前處理時沒有 Claude 的也算（reread_ai 是 false 的處理過了，不算）
        retry |= Q(payload__reread_ai__isnull=True)
    link_only = Q(payload__reread_skipped=True, **{f"payload__{k}": None for k in NUMBER_KEYS}) & retry
    qs = (CrawlRecord.objects.filter(skipped | link_only, kind=CrawlRecord.Kind.FINANCIAL)
          .exclude(ubn="").select_related("source").order_by("-id"))
    if ubns:
        qs = qs.filter(ubn__in=ubns)
    seen: set[tuple] = set()
    partial = set(ReportReadAttempt.objects.filter(result=ReportReadAttempt.Result.PARTIAL).values_list("ubn", "url"))
    out = []
    for r in qs:
        url = (r.payload or {}).get("document_url") or ""
        key = (r.source_id, r.ubn, r.external_id, url)
        if not url or key in seen or (r.ubn, orgsite.canonical_url(url)) in partial:
            continue
        seen.add(key)
        # 同一份之後有更新的紀錄（讀到數字、或已用新版規則重讀過）：不用再讀
        newer = (CrawlRecord.objects.filter(source_id=r.source_id, kind=CrawlRecord.Kind.FINANCIAL, ubn=r.ubn,
                                            external_id=r.external_id, id__gt=r.id)
                 .exclude(skipped))
        if not newer.exists():
            out.append(r)
    return out


def _ocr_values(pdf: bytes) -> dict | None:
    """自律聯盟報告用新規則讀；讀不到捐款收入回 None。欄位與 twnpos.fetch 一致。"""
    v = twnpos.parse_report(pdf)
    if v["donation"] is None:
        return None
    return {
        "contributions": v["donation"], "total_revenue": v["income_total"], "total_expenses": v["expense_total"],
        "method": {"文字": "text", "影像辨識": "ocr"}.get(v["method"], "text"),
        "notes": "掃描檔用影像辨識讀出，可能有誤" if v["method"] == "影像辨識" else "",
        "parser": twnpos.PARSER_VERSION,
    }


def reread(limit: int | None = None, ubns: list[str] | None = None, extractor=None, client=None,
           out=print) -> dict:
    """回傳 {"total": 對象份數, "done": 處理份數, "ocr": 新規則讀出, "ai": Claude 讀出, "link": 只留連結,
    "partial": 範圍或期間不合, "later": 雲端硬碟暫時下載不到、下次再讀, "runs": [...]}。"""
    todo = targets(ubns, ai=extractor is not None)
    items: dict[str, list[Item]] = defaultdict(list)
    stats = {"total": len(todo), "done": 0, "ocr": 0, "ai": 0, "link": 0, "partial": 0, "later": 0}
    own = client is None
    client = client or PoliteClient(min_interval=settings.CRAWLER_MIN_INTERVAL)
    robots = orgsite._RobotsByHost(client)
    try:
        for r in todo:
            if limit is not None and stats["done"] >= limit:
                break
            payload = {k: v for k, v in r.payload.items() if k not in ("reread_rule", "reread_ai")}
            for k in NUMBER_KEYS:  # 上一次重讀可能留了 Claude 以外的欄位：這次重來
                payload[k] = None
            url, year = payload["document_url"], payload.get("year")
            label = f"{r.ubn} {year} {payload.get('document_title', '')}"
            # 不是自律聯盟、也沒有 Claude 可讀的，下載了也讀不出東西：直接只留連結
            need = r.source.key == "twnpos" or extractor is not None
            if need and robots.error(url) is not None:  # 整筆留到下次，不標成處理過（LK-338）
                out(f"{orgsite.ROBOTS_UNREAD}：{label}")
                continue
            pdf = orgsite.download_pdf(client, url) if need and robots.file_allowed(url) else None
            if pdf is None and drive.is_later(client, orgsite.drive_id(url)):
                stats["later"] += 1  # 不留紀錄，下次還會挑到（LK-337）
                out(f"雲端硬碟暫時下載不到，下次再讀：{label}")
                continue
            stats["done"] += 1  # 留到下次的不算，不然有份數上限時每次都卡在同幾份
            data, how = None, "link"
            if pdf is None and extractor is not None:
                # 沒有檔可讀也要記：不記的話內容跟原本那筆一樣，入庫會跳過，下次又挑到同一份（LK-340）
                payload["reread_ai"] = False
            if pdf and r.source.key == "twnpos":
                data = _ocr_values(pdf)
                how = "ocr" if data else how
            if data is None and pdf and extractor is not None:
                payload["reread_ai"] = True  # 給 Claude 讀過了：讀不到下次也不再花額度
                got = extractor(pdf, year, payload.get("document_title", ""), orgsite_targets.org_name(r.ubn))
                if financials.outcome(extractor, got) == financials.PARTIAL:
                    orgsite_targets.record_read(r.ubn, orgsite.canonical_url(url), financials.PARTIAL, financials.reason(extractor))
                    stats["partial"] += 1
                    out(f"{HOW_LABELS['partial']}（{financials.reason(extractor)}）：{label}")
                    continue
                if got and got.get("year") == year:
                    data, how = got, "ai"
            stats[how] += 1
            payload.update(data or {})
            payload["reread_skipped"] = True  # 內容跟被略過的那筆不同，入庫才不會當成收過的同一筆
            payload["reread_rule"] = RULE
            items[r.source.key].append(Item("financial", r.ubn, payload, source_url=r.source_url,
                                            external_id=r.external_id))
            out(f"{HOW_LABELS[how]}：{label}")
    finally:
        if own:
            client.close()
    stats["runs"] = [run_source(CrawlerSource.objects.get(key=key), items=rows) for key, rows in items.items()]
    return stats
