"""AI 初判前，伺服器自己把要給 Claude 讀的檔抓好（LK-277）。Claude 只讀這裡放進暫存資料夾的檔，不能上網。

要讀的：回報內文裡的網址（最多 3 個；回報的 page_url 是本站頁面，不抓）、組織提交的網址、組織登記的官網（近 5 年、
同站最多 5 頁，找本站還沒有的報告）。每個請求（含轉址）都經過 org_submissions.check_public，內網位址一律不發。
先看網站的規則檔（LK-329）：組織送的那一個網址照開；回報貼的、從頁面再找到的，不准程式打開的就不開、寫明請人工看。
每份檔記下「從哪一頁連過來」，伺服器驗證「掛報告文件」時要看它是不是從登記官網或送件網址那一頁連出去。
身分檢查也在這裡做：檔有文字層就由伺服器找統編與登記名稱（validate.identity 用）。
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from django.conf import settings
from npofile_crawler import drive, orgsite
from npofile_crawler.http import PoliteClient

from crawling import site_watch
from crawling.org_submissions import UnsafeURL, check_public
from crawling.orgsite_targets import robots_note
from orgs import period

from .validate import norm

log = logging.getLogger(__name__)

MAX_REPORT_URLS = 3
MAX_PAGES = 5
TEXT_LIMIT = 60_000  # 一份檔最多留多少字（給伺服器比對；Claude 讀的是檔本身）
PDF_TEXT_PAGES = 40
URL_RE = re.compile(r"https?://[^\s<>\"'（）()【】「」，。、；]+", re.I)
OTHER_UBN_RE = re.compile(r"(?:統一編號|統編|扣繳(?:單位)?(?:統一)?編號)[^\d]{0,12}(\d{8})")


def report_urls(message: str) -> list[str]:
    """回報內文裡的網址（最多 3 個），本站自己的頁面不算。"""
    own = (urlparse(settings.SITE_URL).hostname or "").lower()
    out: list[str] = []
    for url in URL_RE.findall(message or ""):
        url = url.rstrip(".,;:!?)")
        host = (urlparse(url).hostname or "").lower()
        if not host or (own and (host == own or host.endswith("." + own))):
            continue
        if url not in out:
            out.append(url)
        if len(out) >= MAX_REPORT_URLS:
            break
    return out


def pdf_text(pdf: bytes) -> str:
    """PDF 的文字層（前 40 頁）；掃描檔回空字串。"""
    try:
        import pypdfium2 as pdfium
    except ImportError:  # pragma: no cover
        return ""
    try:
        doc = pdfium.PdfDocument(pdf)
    except Exception:
        return ""
    parts: list[str] = []
    try:
        for i in range(min(len(doc), PDF_TEXT_PAGES)):
            page = doc[i]
            parts.append(page.get_textpage().get_text_range())
            if sum(map(len, parts)) > TEXT_LIMIT:
                break
    except Exception:
        pass
    finally:
        doc.close()
    return "".join(parts)[:TEXT_LIMIT]


def page_text(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
        tag.decompose()
    title = " ".join((soup.title.get_text(" ") if soup.title else "").split())
    text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
    return title[:200], text[:TEXT_LIMIT]


def identify(text: str, org) -> tuple[str, list[str]]:
    """match：有這個組織的統編或完全相同的登記名稱；other_ubn：只寫了別的統編；no_match：有文字但都沒有；no_text：掃描檔。"""
    flat = norm(text)
    if len(flat) < 100:
        return "no_text", []
    if org.ubn in flat or norm(org.name) in flat:
        return "match", []
    others = sorted({u for u in OTHER_UBN_RE.findall(flat) if u != org.ubn})
    return ("other_ubn", others) if others else ("no_match", [])


def download_pdf(client: PoliteClient, url: str) -> bytes | None:
    body = orgsite.download_pdf(client, url)
    if body is None and not drive.api_key() and (file_id := orgsite.drive_id(url)):
        # 沒設金鑰時，雲端硬碟大檔會先給病毒掃描確認頁：改用直接下載網址（LK-277）。官方服務沒有這一頁（LK-337）
        try:
            resp = client.get(f"https://drive.usercontent.google.com/download?id={file_id}&confirm=t",
                              max_bytes=orgsite.MAX_PDF_BYTES)
            body = resp.content if resp.content.startswith(b"%PDF") else None
        except Exception as exc:
            log.info("triage: drive download failed %s (%s)", url, exc)
    return body


class Collector:
    """把檔一份一份放進暫存資料夾的 files/，同時記下給後台與驗證用的檔案清單。"""

    def __init__(self, folder: Path, org, client: PoliteClient, max_files: int, known_urls: set[str]):
        self.dir = folder / "files"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.org = org
        self.client = client
        self.robots = orgsite._RobotsByHost(client)
        self.max_files = max_files
        self.known = known_urls  # 本站已有的文件網址：官網找到的不再列
        self.files: list[dict] = []
        self.seen: set[str] = set()
        self.problems: list[str] = []

    @property
    def full(self) -> bool:
        return len([f for f in self.files if not f.get("error")]) >= self.max_files

    def _entry(self, url: str, found_on: str, title: str, origin: str) -> dict:
        website = site_watch.public_website(self.org)
        from_site = bool(website) and (orgsite._same_org_site(found_on or url, website)
                                       or orgsite._same_org_site(url, website))
        return {"no": len(self.files) + 1, "url": url, "found_on": found_on, "title": title[:200], "origin": origin,
                "from_site": from_site, "chain_ok": from_site or origin == "submission",
                "path": "", "kind": "", "ident": "", "other_ubns": [], "error": "", "text": ""}

    def add_doc(self, d: orgsite.DocLink, origin: str) -> None:
        if d.url in self.seen or self.full or d.is_donor_list:
            return
        self.seen.add(d.url)
        entry = self._entry(d.url, d.found_on, d.title, origin)
        entry["year_hint"] = d.year
        if not self.robots.file_allowed(d.read_url):
            entry["error"] = robots_note(self.robots, d.read_url)
        elif d.is_file:
            body = download_pdf(self.client, d.read_url)
            if body is None:
                entry["error"] = "讀不到（下載失敗、不是 PDF 或超過 20 MB）"
            else:
                self._save(entry, body, "pdf", pdf_text(body))
        else:
            self._page(entry, d.url)
        self.files.append(entry)

    def add_url(self, url: str, origin: str, found_on: str = "") -> str | None:
        """一個網址本身（回報貼的、組織送的）：檔案就下載，網頁就存文字。回傳最後的網址（網頁）或 None。"""
        if url in self.seen or self.full:
            return None
        self.seen.add(url)
        entry = self._entry(url, found_on or url, "", origin)
        try:
            check_public(url)
        except UnsafeURL as exc:
            entry["error"] = f"讀不到：{exc}"
            self.files.append(entry)
            return None
        if origin == "submission":  # 組織送來請我們看的那一個網址照開
            self.robots.pasted.add(url)
        final = None
        if not self.robots.file_allowed(url):
            entry["error"] = robots_note(self.robots, url)
        elif orgsite.is_document_url(url):
            body = download_pdf(self.client, url)
            if body is None:
                entry["error"] = "讀不到（下載失敗、不是 PDF 或超過 20 MB）"
            else:
                self._save(entry, body, "pdf", pdf_text(body))
        else:
            final = self._page(entry, url)
        if final and origin == "submission":  # 轉址後的同一頁，找報告時還要再開一次
            self.robots.pasted.add(final)
        self.files.append(entry)
        return final

    def _page(self, entry: dict, url: str) -> str | None:
        try:
            resp = self.client.get(url)
        except Exception as exc:  # 含 check_public 在轉址時擋下的
            reason = str(exc) if isinstance(exc, UnsafeURL) or "內部網路" in str(exc) else type(exc).__name__
            entry["error"] = f"讀不到：{reason}"[:200]
            return None
        if orgsite.CHALLENGE_RE.search(resp.text[:5000]):
            entry["error"] = "讀不到：網站要機器人驗證"
            return None
        title, text = page_text(resp.text)
        entry["title"] = entry["title"] or title
        self._save(entry, text.encode("utf-8"), "txt", text)
        return str(resp.url)

    def _save(self, entry: dict, body: bytes, ext: str, text: str) -> None:
        name = f"{entry['no']:02d}.{ext}"
        (self.dir / name).write_bytes(body)
        entry["path"] = f"files/{name}"
        entry["kind"] = "PDF" if ext == "pdf" else "網頁文字"
        entry["text"] = text
        entry["ident"], entry["other_ubns"] = identify(text, self.org)


def gather(folder: Path, org, client: PoliteClient, *, report_message: str | None = None,
           submission_url: str | None = None, known_urls: set[str] | None = None) -> Collector:
    """照順序抓：回報貼的網址或組織送的網址 →（網頁的話）那頁連出去的報告 → 登記官網上本站還沒有的報告。"""
    col = Collector(folder, org, client, settings.TRIAGE_MAX_FILES, known_urls or set())
    since = period.since_roc_year()
    starts: list[tuple[str, str]] = []
    if submission_url:
        starts.append((submission_url, "submission"))
    for url in report_urls(report_message or ""):
        starts.append((url, "report"))
    for url, origin in starts:
        page = col.add_url(url, origin)
        # 網頁：從那頁出發找報告（同站最多 5 頁）。回報貼的網頁不在登記官網時也找，讓 Claude 判斷、列成建議；
        # 能不能一鍵套用由 validate 看來源鏈（chain_ok）決定
        if page:
            try:
                docs = orgsite.discover(client, page, since, max_pages=MAX_PAGES, robots=col.robots)
            except Exception as exc:
                col.problems.append(f"{url} 找報告失敗：{type(exc).__name__}")
                docs = []
            for d in docs:
                col.add_doc(d, origin)
    if org.website and not col.full and not site_watch.is_held(org):  # 官網疑似換人的不去找報告（LK-317）
        try:
            check_public(org.website)
            docs = orgsite.discover(client, org.website, since, max_pages=MAX_PAGES, robots=col.robots)
        except Exception as exc:
            col.problems.append(f"登記官網讀不到：{type(exc).__name__}")
            docs = []
        for d in orgsite.pick_for_extraction(docs) + docs:  # 財報優先
            if d.url not in col.known:
                col.add_doc(d, "website")
    return col
