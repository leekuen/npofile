"""臺北市政府社會局「基金會公開資料查詢」：社福財團法人依《財團法人法》第 25 條公開的報告與清冊（LK-236）。

臺北市社會局主管的社會福利慈善財團法人，把送備查的工作報告、財務報表、接受／支付捐贈名單清冊放在這個平台公開。
平台背後的公開 JSON（2026-12-06 實測，不用登入、沒有驗證碼；robots.txt 不存在）：
- `GET /Foundation/Find/GetFoundationList?Keyword=&Type=&Area=` → Data：全部基金會（FoundationID 例 N20164、名稱；沒有統編）
- `GET /Foundation/Find/GetFoundationDetail?FoundationID=…` → Data：許可文號、許可日期、設立基金、登記財產、
  FoundationReport[]（FileName「N20006_114_RT05_<GUID>.pdf」、Report「114年度_收支餘絀表」）
- `GET /Foundation/Find/Download?FileName=…&Report=…` → PDF（前台用 POST 表單送同樣兩個欄位；GET 一樣拿得到，
  所以這個網址就是檔案的固定連結，前台直接連過去）

收什麼（使用者 2026-12-06 確認）：
- RT03 工作報告 → 報告文件（工作報告）
- RT05 收支餘絀表＋RT04 資產負債表 → 同一年度合成一份財務報告（文件連到收支餘絀表），兩個檔接成一份 PDF 請 Claude 讀數字
  （沿用官網財報的讀法與每次上限）；同年度有 RT09 會計師稽核報告就把那年的財務標成經會計師查核
- RT10 接受補助捐贈名單清冊、RT11 支付獎助捐贈名單清冊 → 年度清冊（沿用 LK-48 的讀檔與分類）
- 工作計畫（RT01）、經費預算（RT02）、監察人報告（RT08）不收：不是成果或決算；淨值變動表、現金流量表不另外收
- 每家的許可文號、許可日期、設立基金、登記財產 → 主管機關名冊（對不到組織的也存，等管理員指定）；董事長姓名、電話不存

名稱跟站上組織名稱正規化後完全相同而且唯一才連（同政府補助的 OrgMatcher；只對到上層法人附設單位的不算）。
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from datetime import date
from urllib.parse import urlencode

from . import annual_donors, financials, orgsite
from .grants import OrgMatcher
from .http import PoliteClient
from .items import Item, roc_date

log = logging.getLogger(__name__)

SOURCE_NAME = "臺北市政府社會局 基金會公開資料查詢"
AUTHORITY = "臺北市政府社會局"
BASE = "https://welfare.gov.taipei"
PAGE = BASE + "/Foundation/Find"
LIST_API = PAGE + "/GetFoundationList"
DETAIL_API = PAGE + "/GetFoundationDetail"
DOWNLOAD = PAGE + "/Download"

WORK, BALANCE, ACTIVITY, AUDIT, RECEIVE_LIST, PAY_LIST = "RT03", "RT04", "RT05", "RT09", "RT10", "RT11"
LIST_DIRECTIONS = {RECEIVE_LIST: annual_donors.RECEIVE, PAY_LIST: annual_donors.PAY}
FILE_RE = re.compile(r"^[A-Za-z]\d+_(\d{2,3})_(RT\d{2})_", re.I)
REPORT_YEAR_RE = re.compile(r"^(\d{2,3})年度_?(.*)$")
MAX_FILE_BYTES = 40 * 1024 * 1024


def file_url(file_name: str, report: str) -> str:
    """一份檔案的固定網址（GET 跟前台的 POST 表單拿到的是同一個檔）。"""
    return f"{DOWNLOAD}?{urlencode({'FileName': file_name, 'Report': report})}"


def parse_report(entry: dict) -> tuple[int, str, str, str] | None:
    """FoundationReport 的一筆 → （民國年度, RT 代碼, 報表名稱, 網址）；檔名看不懂回 None。"""
    name, report = (entry.get("FileName") or "").strip(), (entry.get("Report") or "").strip()
    m = FILE_RE.match(name)
    if not m or not report:
        return None
    title = report
    if rm := REPORT_YEAR_RE.match(report):
        title = rm.group(2) or report
    return int(m.group(1)), m.group(2).upper(), title, file_url(name, report)


def registry_item(detail: dict, ubn: str, today: date) -> Item:
    """許可文號、許可日期、設立基金、登記財產 → 主管機關名冊（對不到組織 ubn 是空的）。董事長姓名、電話、地址不存。"""
    founded = roc_date(detail.get("RegisteredDate") or "")
    return Item(
        "registry", ubn,
        {"authority": AUTHORITY, "name": (detail.get("FoundationName") or "").strip(),
         "permit_no": (detail.get("RegisteredNo") or "").strip(),
         "founded_on": founded.isoformat() if founded else "",
         "permitted_assets": _int(detail.get("RegisteredFoundation")),
         "registered_assets": _int(detail.get("RegisteredAssets")),
         "data_date": today.isoformat()},
        source_url=PAGE, external_id=detail["FoundationID"],
    )


def _int(value) -> int | None:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def document_id(fid: str, year: int, code: str) -> str:
    return f"{fid}-{year}-{code}"


def financial_id(fid: str, year: int) -> str:
    return f"{fid}-{year}-financial"


def merge_pdfs(parts: list[bytes]) -> bytes:
    """收支餘絀表、資產負債表兩個檔接成一份，一次讀完；只有一份就原樣回傳。"""
    if len(parts) == 1:
        return parts[0]
    import pypdfium2 as pdfium

    out = pdfium.PdfDocument.new()
    for part in parts:
        out.import_pages(pdfium.PdfDocument(part))
    buf = io.BytesIO()
    out.save(buf)
    return buf.getvalue()


# 清冊內容的年度（平台標的「年度」不可靠，2026-12-06 實測：林公家祠「116年度」支付清冊列的是 115.11 的捐款；
# 十里杉林「116年度」、關天師「115年度」是同一份 114 年的檔重傳）
ROC_DATE_RE = re.compile(r"(?<!\d)(1[01]\d)[./-](?:0?[1-9]|1[0-2])[./-](?:0?[1-9]|[12]\d|3[01])(?!\d)")
AD_DATE_RE = re.compile(r"(?<!\d)(20[1-3]\d)[./-]?(?:0[1-9]|1[0-2])[./-]?(?:0[1-9]|[12]\d|3[01])(?!\d)")
HEADING_YEAR_RE = re.compile(r"(?<!\d)(1[01]\d)\s*年")
# 內容年度最多比平台標的早幾年才採用（再早多半是讀錯，照平台標的）
MAX_YEAR_LAG = 2


def content_year(text: str, label_year: int) -> int:
    """清冊的年度：列上日期最多的那一年（民國或西元日期），沒有日期看開頭標題寫的「NNN 年」，都沒有用平台標的年度。
    比平台標的晚、或早超過 MAX_YEAR_LAG 年的不採用。"""
    years = [int(y) for y in ROC_DATE_RE.findall(text)] + [int(y) - 1911 for y in AD_DATE_RE.findall(text)]
    if not years and (m := HEADING_YEAR_RE.search(text[:500])):
        years = [int(m.group(1))]
    if years:
        best = max(set(years), key=years.count)
        if label_year - MAX_YEAR_LAG <= best <= label_year:
            return best
    return label_year


def pdf_text(content: bytes, max_pages: int = 5) -> str:
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(content)
        return "\n".join(doc[i].get_textpage().get_text_range() for i in range(min(len(doc), max_pages)))
    except Exception:  # 不是 PDF、壞檔：看不出年度就用平台標的
        return ""


def _list_items(client: PoliteClient, ubn: str, fid: str, foundation: str, year: int, code: str, report: str,
                url: str, seen_hashes: set[str]) -> list[Item]:
    """一份清冊 → annual_list（欄位同 moe_foundations.to_items）。下載失敗、讀不了回空的；掃描檔照樣回傳（只記有這份）。
    同一份檔（內容完全相同）在別的年度已收過就不再收（seen_hashes，會把這份加進去）。"""
    try:
        resp = client.get(url, max_bytes=MAX_FILE_BYTES)
    except Exception as exc:
        log.info("tpe_foundations: download %s failed: %s", url, exc)
        return []
    digest = hashlib.sha256(resp.content).hexdigest()
    if digest in seen_hashes:
        log.info("tpe_foundations: %s %s is the same file as one already collected", foundation, report)
        return []
    seen_hashes.add(digest)
    parsed = annual_donors.parse("list.pdf", resp.content, resp.headers.get("content-type", ""))
    if parsed is None:
        return []
    data_year = content_year(pdf_text(resp.content), year)
    direction = LIST_DIRECTIONS[code]
    title = f"{foundation} {data_year} 年度{report}"
    items = []
    # 一份檔裡接受、支付兩段接著放的拆成兩份；第一份用這個檔的編號（下次就知道收過，不再下載）
    for i, (final, rows) in enumerate(annual_donors.by_direction(parsed, direction)):
        summary = annual_donors.summarize(final, rows)
        sig = signature(fid, data_year, final, rows)
        if sig and sig in seen_hashes:
            # 不同的檔、同一份清冊（林公家祠 115 年支付清冊傳了兩版，列的受捐者與金額都一樣）：只收一份
            log.info("tpe_foundations: %s %s lists the same rows as one already collected", foundation, report)
            continue
        if sig:
            seen_hashes.add(sig)
        item_url = url if final == direction else f"{url}#{final}"
        items.append(Item(
            "annual_list", ubn,
            {"year": data_year, "direction": final, "title": title[:200], "url": item_url, "found_on": PAGE,
             "format": parsed.format, "scanned": parsed.scanned, "sha256": digest, "signature": sig,
             "platform_year": year, **summary},
            source_url=item_url, external_id=document_id(fid, year, code) + ("" if i == 0 else f"-{final}"),
        ))
    return items


def signature(fid: str, year: int, direction: str, rows: list) -> str:
    """一份清冊的內容指紋：同一家、同年度、同方向、逐列名稱與金額都一樣就是同一份；沒有列（掃描檔、「無」）回空字串。"""
    if not rows:
        return ""
    body = "|".join(f"{r.name}:{r.amount}" for r in sorted(rows, key=lambda r: (r.name, r.amount)))
    return f"{fid}-{year}-{direction}-" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:24]


def _read_financial(client: PoliteClient, ubn: str, fid: str, foundation: str, year: int,
                    files: dict[str, tuple[str, str]], extractor, since_roc: int | None,
                    on_read: Callable[..., None] | None, stats: dict | None) -> Item | None:
    """收支餘絀表＋資產負債表接成一份 PDF 讀數字；跟官網財報同一套規則（orgsite._read_doc）：
    讀過沒讀出數字 → on_read(統編, 網址, "empty")、不是整個基金會整年的 → on_read(統編, 網址, "partial", 原因)（LK-323），
    之後不再讀；下載失敗、讀取出錯、名額用完 → 下次再試。"""
    doc_url = (files.get(ACTIVITY) or files[BALANCE])[1]
    parts = []
    for code in (ACTIVITY, BALANCE):
        if code in files:
            pdf = orgsite.download_pdf(client, files[code][1])
            if pdf is None:
                if stats is not None:
                    stats["download_failed"] += 1
                return None
            parts.append(pdf)
    title = f"{foundation} {year} 年度收支餘絀表、資產負債表"
    data = extractor(merge_pdfs(parts), year, title, foundation)
    result = financials.outcome(extractor, data)
    if result == financials.QUOTA:
        return None
    if stats is not None:
        stats["read"] += 1
    if result == financials.ERROR:
        if stats is not None:
            stats["error"] += 1
        return None
    if result == financials.PARTIAL:
        if stats is not None:
            stats["partial"] += 1
        if on_read is not None:
            on_read(ubn, doc_url, financials.PARTIAL, financials.reason(extractor))
        return None
    read_year = (data or {}).pop("year", None) or year
    if not data or not (year - MAX_YEAR_LAG <= read_year <= year) or (since_roc is not None and read_year < since_roc):
        # 報表上的年度比平台標的晚、或早太多：多半讀錯，不收（寧可留空，不把別年的數字記到這一年）
        if stats is not None:
            stats["empty"] += 1
        if on_read is not None:
            on_read(ubn, doc_url, financials.EMPTY)
        return None
    if stats is not None:
        stats["found"] += 1
    if AUDIT in files:
        data["audited"] = True  # 平台上同年度有會計師稽核報告
    return Item(
        "financial", ubn,
        {"year": read_year, **data, "document_url": doc_url, "document_title": title[:200]},
        source_url=PAGE, external_id=financial_id(fid, year),
    )


def list_foundations(client: PoliteClient) -> list[dict]:
    return client.get(LIST_API, params={"Keyword": "", "Type": "", "Area": ""}).json().get("Data") or []


def fetch(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
          orgs: Iterable[tuple[str, str]] = (), have: Iterable[str] = (), listed: list[int] | None = None,
          extractor=None, on_read: Callable[..., None] | None = None, read_stats: dict | None = None,
          empty_docs: Iterable[str] = (), skipped_docs: list[int] | None = None, have_hashes: Iterable[str] = (),
          today: date | None = None) -> Iterator[Item]:
    """每家基金會查一次明細：名冊每家都產出；對到組織的再收近 5 年（since_roc 起）的報告文件、清冊與財務數字。

    have：已收過的來源編號（清冊、財務數字），不再下載；報告文件與名冊不用下載檔，每次照樣產出（內容沒變不會重存）。
    extractor：讀報告數字的 financials.ClaudeExtractor／ClaudeCodeExtractor（沒設是 None：財務只留報告文件，
    跳過的份數加在 skipped_docs[0]）。empty_docs：讀過不採用的網址（沒讀出數字、範圍或期間不合），不再讀。limit 算的是下載的檔數（清冊＋財報）。
    listed[0]：平台列了幾家（給 crawl 判斷網站改版）。
    have_hashes：已收過的清冊檔內容雜湊與內容指紋（signature）：平台上同一份檔重傳到別的年度、
    或同一份清冊傳了兩個版本的，不再收第二份。"""
    matcher = OrgMatcher(orgs)
    done, empty, hashes = set(have), set(empty_docs), set(have_hashes)
    today = today or date.today()
    rows = list_foundations(client)
    if listed is not None:
        listed[0] = len(rows)
    downloaded = 0
    unmatched = 0
    for row in rows:
        fid = (row.get("FoundationID") or "").strip()
        if not fid:
            continue
        detail = client.get(DETAIL_API, params={"FoundationID": fid}).json().get("Data") or {}
        if not detail.get("FoundationID"):
            continue
        name = (detail.get("FoundationName") or row.get("FoundationName") or "").strip()
        hit = matcher.match(name)
        ubn = hit[0] if hit and not hit[1] else ""  # 只對到上層法人的附設單位不算
        yield registry_item(detail, ubn, today)
        if not ubn:
            unmatched += 1
            continue
        by_year: dict[int, dict[str, tuple[str, str]]] = defaultdict(dict)
        for entry in detail.get("FoundationReport") or []:
            got = parse_report(entry)
            if got is None:
                continue
            year, code, title, url = got
            if since_roc is not None and year < since_roc:
                continue
            by_year[year][code] = (title, url)
        # 舊年度先：同一份檔重傳到較新年度時，留下的是原本那一年
        for year, files in sorted(by_year.items()):
            if WORK in files:
                yield Item("document", ubn,
                           {"year": year, "doc_kind": "work", "title": f"{year} 年度工作報告（{AUTHORITY}公開）",
                            "url": files[WORK][1], "found_on": PAGE},
                           source_url=PAGE, external_id=document_id(fid, year, WORK))
            if ACTIVITY in files or BALANCE in files:
                doc_url = (files.get(ACTIVITY) or files[BALANCE])[1]
                yield Item("document", ubn,
                           {"year": year, "doc_kind": "financial",
                            "title": f"{year} 年度財務報表（收支餘絀表、資產負債表，{AUTHORITY}公開）",
                            "url": doc_url, "found_on": PAGE},
                           source_url=PAGE, external_id=financial_id(fid, year) + "-doc")
                if financial_id(fid, year) not in done and doc_url not in empty:
                    if extractor is None:
                        if skipped_docs is not None:
                            skipped_docs[0] += 1
                    elif not financials.exhausted(extractor) and (limit is None or downloaded < limit):
                        downloaded += 1
                        item = _read_financial(client, ubn, fid, name, year, files, extractor, since_roc,
                                               on_read, read_stats)
                        if item is not None:
                            yield item
            for code in (RECEIVE_LIST, PAY_LIST):
                if code not in files or document_id(fid, year, code) in done:
                    continue
                if limit is not None and downloaded >= limit:
                    continue
                downloaded += 1
                yield from _list_items(client, ubn, fid, name, year, code, files[code][0], files[code][1], hashes)
    if unmatched:
        log.info("tpe_foundations: %d foundations not matched to an organization", unmatched)
