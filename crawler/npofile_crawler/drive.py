"""Google 雲端硬碟：用官方下載服務（Drive API）下載公開檔案、列公開資料夾。

雲端硬碟的規則檔准看分享頁（/file/d/<編號>/view），不准 /uc、/open、/embeddedfolderview 與 drive.usercontent.google.com，
所以下載和列資料夾改走 Google 給程式用的服務。只讀「知道連結的任何人」都能看的檔，不登入任何帳號。

金鑰放環境變數 GOOGLE_DRIVE_API_KEY（使用者自己在 Google 後台開）：
- 沒設：照舊用原本的網址下載（使用者 2026-12-26 決定），呼叫端用 used_old_way() 記一筆，執行紀錄看得到。
- 設了：只走官方服務。失敗時不改用舊網址，原因寫進執行紀錄。

失敗分三種：
- 這份檔不行（不公開、已刪除、太大、Google 不給下載）：跟以前下載不到一樣。
- 這份檔暫時不行（這份檔的下載次數用完、連不上、伺服器出錯）：is_later() 是真的，呼叫端不能記成「處理過」。
- 服務不能用（金鑰無效、服務沒啟用、額度用完）：這個 client 之後不再呼叫，沒讀到的都算「下次再試」。
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field

import httpx

from .http import PoliteClient, ResponseTooLarge

log = logging.getLogger(__name__)

KEY_ENV = "GOOGLE_DRIVE_API_KEY"
API = "https://www.googleapis.com/drive/v3/files"
QUOTA_WAITS = (5, 30)  # 額度以每分鐘計：等幾秒再試，都試過還是不行就停
MAX_STRANGE = 3  # 連續幾份連不上、或回的不是官方服務的錯誤格式（例：偵測到自動查詢的網頁），就當成服務不能用
MAX_LIST_PAGES = 20  # 一個資料夾最多翻幾頁（每頁 1,000 個檔）
GOOGLE_TYPES = "application/vnd.google-apps."  # Google 自己的格式（文件、試算表、資料夾、捷徑），沒有檔案內容可以下載
SHORTCUT = GOOGLE_TYPES + "shortcut"

# 這份檔的下載次數被別人用完了，隔天就好
FILE_QUOTA = {"downloadQuotaExceeded", "sharingRateLimitExceeded"}
# 這份檔 Google 不給下載：擁有者關掉下載、被標成有害、Google 自己的格式
FILE_REFUSED = {"cannotDownloadFile", "cannotDownloadAbusiveFile", "fileNotDownloadable", "insufficientFilePermissions"}
BUSY = {"rateLimitExceeded", "userRateLimitExceeded"}
NO_QUOTA = {"dailyLimitExceeded", "quotaExceeded"}
BAD_KEY = {"API_KEY_INVALID", "keyInvalid", "keyExpired"}
BLOCKED_KEY = {"accessNotConfigured", "SERVICE_DISABLED", "API_KEY_SERVICE_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED",
               "API_KEY_HTTP_REFERRER_BLOCKED", "ipRefererBlocked"}


def api_key() -> str:
    return os.environ.get(KEY_ENV, "").strip()


@dataclass
class Usage:
    """一個 client（一次執行）用雲端硬碟的情形，寫進執行紀錄。"""

    downloaded: int = 0
    old_way: int = 0  # 沒設金鑰，用原本的網址
    missing: int = 0  # 不公開或已刪除
    refused: int = 0  # 太大、Google 不給下載
    empty_folders: int = 0
    later: set[str] = field(default_factory=set)  # 下次再試的檔案或資料夾編號
    reason: str = ""  # 下次再試的原因（最後一個）
    stopped: bool = False  # 服務不能用，之後不再呼叫
    strange: int = 0  # 連續幾份失敗得莫名其妙


def usage(client: PoliteClient) -> Usage:
    return client.__dict__.setdefault("drive_usage", Usage())


def used_old_way(client: PoliteClient) -> None:
    usage(client).old_way += 1


def is_later(client: PoliteClient, file_id: str | None) -> bool:
    """這份檔（或資料夾）是暫時讀不到：不能記成「處理過」，下次要再試。"""
    return file_id in usage(client).later


def note(client: PoliteClient) -> str:
    """執行紀錄的一句話；這次沒碰到雲端硬碟回空字串。"""
    u = getattr(client, "__dict__", {}).get("drive_usage") or Usage()  # 只讀，不在 client 上加東西
    parts = [text for n, text in (
        (u.downloaded, f"下載 {u.downloaded} 份"),
        (u.missing, f"不公開或已刪除 {u.missing}"),
        (u.refused, f"太大或 Google 不給下載 {u.refused}"),
        (u.empty_folders, f"資料夾裡沒有檔案 {u.empty_folders}"),
        (u.later, f"下次再試 {len(u.later)}（{u.reason}{'，這次先停' if u.stopped else ''}）"),
    ) if n]
    if u.old_way:
        parts.append(f"沒設金鑰，用舊方式讀 {u.old_way} 次")
    return "雲端硬碟：" + "、".join(parts) if parts else ""


def _reasons(resp: httpx.Response) -> set[str]:
    """錯誤回應裡的原因代碼；不是 JSON（例：Google 的「偵測到自動查詢」網頁）回空的。"""
    try:
        error = resp.json()["error"]
        rows = [*(error.get("errors") or []), *(error.get("details") or [])]
        return {row["reason"] for row in rows if row.get("reason")}
    except Exception:
        return set()


def _too_automated(resp: httpx.Response) -> bool:
    """Google 的「偵測到自動查詢」擋頁（2026-12-26 實測）：下載太密時整台電腦的下載都被擋，查資訊照常。"""
    try:
        return "automated queries" in resp.text
    except Exception:
        return False


def _call(client: PoliteClient, file_id: str, url: str, **kwargs) -> httpx.Response | None:
    """呼叫官方服務。失敗回 None，種類記在 usage(client)。

    金鑰放標頭、不放網址（網址會寫進紀錄）；不跟轉址，免得標頭被帶到別的主機。"""
    u = usage(client)
    if u.stopped:
        u.later.add(file_id)
        return None

    def later(reason: str, stop: bool = False) -> None:
        u.later.add(file_id)
        u.reason, u.stopped = reason, stop
        if stop:
            log.warning("drive: 這次不再使用雲端硬碟（%s）", reason)
        else:
            log.info("drive: %s 下次再試（%s）", file_id, reason)

    def strange(reason: str) -> None:
        u.strange += 1
        later(reason, stop=u.strange >= MAX_STRANGE)

    waits = iter(QUOTA_WAITS)
    while True:
        try:
            resp = client.get(url, headers={"x-goog-api-key": api_key()}, follow_redirects=False, **kwargs)
        except ResponseTooLarge:
            u.refused += 1
            u.strange = 0
            log.info("drive: %s 太大", file_id)
            return None
        except httpx.HTTPStatusError as exc:
            status, why = exc.response.status_code, _reasons(exc.response)
            if why & FILE_QUOTA:
                later("這份檔的下載次數暫時用完")
            elif status == 429 or why & BUSY:
                if (wait := next(waits, None)) is not None:
                    time.sleep(wait)
                    continue
                later("額度用完", stop=True)
            elif why & NO_QUOTA:
                later("額度用完", stop=True)
            elif why & BLOCKED_KEY:
                later("服務沒啟用，或金鑰限制不允許", stop=True)
            elif why & BAD_KEY:
                later("金鑰無效", stop=True)
            elif status == 404:
                u.missing += 1
                u.strange = 0
                log.info("drive: %s 不公開或已刪除", file_id)
            elif why & FILE_REFUSED:
                u.refused += 1
                u.strange = 0
                log.info("drive: %s Google 不給下載（%s）", file_id, "、".join(sorted(why)))
            elif why:
                # 有寫原因、只是我們不認得：多半是那份檔的設定。不算進連續次數，免得同一個組織的幾份檔每晚擋住後面的
                u.strange = 0
                later(f"HTTP {status} {'、'.join(sorted(why))}")
            else:
                strange("Google 認為自動下載太多，暫時不給下載" if _too_automated(exc.response) else f"HTTP {status}")
            return None
        except httpx.HTTPError as exc:  # 連不上、逾時
            strange(type(exc).__name__)
            return None
        u.strange = 0
        u.later.discard(file_id)
        return resp


def fetch_file(client: PoliteClient, file_id: str, max_bytes: int) -> httpx.Response | None:
    """下載一份公開檔案；下載不到回 None。"""
    resp = _call(client, file_id, f"{API}/{file_id}", params={"alt": "media", "supportsAllDrives": "true"},
                 max_bytes=max_bytes)
    if resp is not None:
        usage(client).downloaded += 1
    return resp


def list_folder(client: PoliteClient, folder_id: str) -> list[tuple[str, str]] | None:
    """公開資料夾裡的檔案 [(檔案編號, 檔名)]，照檔名排；捷徑換成它指到的檔。讀不到回 None。"""
    files: list[tuple[str, str]] = []
    params = {"q": f"'{folder_id}' in parents and trashed = false", "orderBy": "name", "pageSize": "1000",
              "fields": "nextPageToken,files(id,name,mimeType,shortcutDetails)",
              "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
    for _ in range(MAX_LIST_PAGES):
        resp = _call(client, folder_id, API, params=params)
        if resp is None:
            return None
        data = resp.json()
        for f in data.get("files") or []:
            file_id, kind = f["id"], f.get("mimeType", "")
            if kind == SHORTCUT:
                target = f.get("shortcutDetails") or {}
                file_id, kind = target.get("targetId"), target.get("targetMimeType", "")
            if file_id and not kind.startswith(GOOGLE_TYPES):
                files.append((file_id, f["name"]))
        if not (token := data.get("nextPageToken")):
            break
        params = {**params, "pageToken": token}
    if not files:
        usage(client).empty_folders += 1
    return files
