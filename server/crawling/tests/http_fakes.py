"""測試共用的假連線例外：跟真的連線丟一樣的例外（沒有規則檔是 404，不是隨便一個例外；LK-338）。"""

from types import SimpleNamespace

import httpx


def http_error(url, status=404):
    req = httpx.Request("GET", url)
    return httpx.HTTPStatusError(str(status), request=req, response=httpx.Response(status, request=req))


def no_rules_client():
    """什麼網站都沒有規則檔（404）的假連線；下載另外換掉。"""
    def get(url, **kwargs):
        raise http_error(url)

    return SimpleNamespace(get=get, close=lambda: None)
