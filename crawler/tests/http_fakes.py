"""測試共用的假連線例外：跟真的連線丟一樣的例外（沒有規則檔是 404，不是隨便一個例外；LK-338）。"""

import httpx


def http_error(url, status=404):
    req = httpx.Request("GET", url)
    return httpx.HTTPStatusError(str(status), request=req, response=httpx.Response(status, request=req))
