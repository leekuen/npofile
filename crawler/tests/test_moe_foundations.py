"""教育部「教育基金會資訊網」的年度清冊（LK-110）：照前台順序拿檔、只收公開／部份公開、名稱對組織、已收過的不再下載。"""

import unittest
from pathlib import Path

import httpx

from npofile_crawler import moe_foundations as moe

FX = Path(__file__).parent / "fixtures"
RECEIVE_PDF = (FX / "moe_receive_scsb_113.pdf").read_bytes()  # 上海商銀文教基金會 113 年接受清冊（2 列，企業與基金會）
PAY_PDF = (FX / "moe_pay_lingtung_113.pdf").read_bytes()  # 嶺東文教基金會 113 年支付清冊（大多是學生獎助學金）

SCSB = "財團法人上海商業儲蓄銀行文教基金會"
LINGTUNG = "財團法人嶺東文教基金會"
SECRET = "財團法人不公開範例文教基金會"
EMPTY = "財團法人沒填範例文教基金會"
STRANGER = "財團法人站上沒有的文教基金會"
ORGS = [("11111111", SCSB), ("22222222", LINGTUNG), ("33333333", SECRET), ("44444444", EMPTY)]


def entry(data_id, condition):
    return {"dataId": data_id, "year": 114, "publicCondition": condition}


LIST_114 = [
    {"foundationName": SCSB, "acceptSubsidy": entry("scsb-acc", 1), "grantsPayment": entry("scsb-pay", 1)},
    {"foundationName": LINGTUNG, "acceptSubsidy": entry("lt-acc", 3), "grantsPayment": entry("lt-pay", 3)},
    {"foundationName": SECRET, "acceptSubsidy": entry("sec-acc", 2), "grantsPayment": entry("sec-pay", 2)},
    {"foundationName": EMPTY, "acceptSubsidy": entry("empty-acc", None), "grantsPayment": None},
    {"foundationName": STRANGER, "acceptSubsidy": entry("str-acc", 1), "grantsPayment": None},
]
DETAILS = {
    "scsb-acc": {"publicMethod": ["5", "2", "3"], "fileHash": "f-scsb-acc",
                 "fileName": f"{SCSB}_113年接受補助、捐贈名單清冊.pdf"},
    "scsb-pay": {"publicMethod": ["2"], "offcialWebsite": "http://scsbfund.org.tw/"},  # 只寫官網：沒有檔
    "lt-acc": {"publicMethod": ["5"]},
    "lt-pay": {"publicMethod": ["3"], "fileHash": "f-lt-pay", "fileName": f"{LINGTUNG}_113年支付獎助、捐贈名單清冊.pdf"},
}
FILES = {"f-scsb-acc": RECEIVE_PDF, "f-lt-pay": PAY_PDF}


def NO_SLEEP(_seconds):
    pass


class Resp:
    def __init__(self, json=None, content=b"", ctype="application/json"):
        self._json = json
        self.content = content
        self.headers = {"content-type": ctype}

    def json(self):
        return self._json


class FakePlatform:
    """照平台的行為：沒先開清單頁（沒有工作階段）或沒帶 axios 標頭，明細與下載回 400。"""

    def __init__(self, years=(114,)):
        self.years = list(years)
        self.session = False
        self.calls = []

    def get(self, url, params=None, headers=None):
        hash_ = (params or {}).get("hash")
        self.calls.append((url.replace(moe.BASE, ""), hash_))
        if url == moe.PAGE:
            self.session = True
            return Resp(ctype="text/html")
        if url == moe.YEARS_API:
            return Resp(self.years)
        if not self.session or (headers or {}).get("X-Requested-With") != "XMLHttpRequest":
            raise RuntimeError("400 Bad Request")
        if url.endswith("/Detail"):
            return Resp(DETAILS[hash_])
        if url.endswith("/File"):
            return Resp(content=FILES[hash_], ctype="application/pdf")
        return Resp(LIST_114)

    def hashes(self):
        return {h for _, h in self.calls if h}


class FetchTests(unittest.TestCase):
    def test_public_lists_are_read_and_matched_by_name(self):
        client = FakePlatform()
        items = list(moe.fetch(client, orgs=ORGS, sleep=NO_SLEEP, recheck_days=1))
        self.assertEqual(client.calls[0], ("/PublicData/DonationData", None))  # 先開清單頁拿工作階段
        got = {(i.ubn, i.data["direction"]): i for i in items}
        self.assertEqual(set(got), {("11111111", "receive"), ("22222222", "pay")})
        acc = got[("11111111", "receive")]
        self.assertEqual(acc.kind, "annual_list")
        self.assertEqual(acc.data["year"], 113)  # 114 年平台放的是 113 年的清冊（看檔名）
        self.assertEqual(acc.data["url"], moe.PAGE + "#114-receive")
        self.assertEqual(acc.data["title"], f"{SCSB}_113年接受補助、捐贈名單清冊")
        self.assertEqual([(r["name"], r["kind"]) for r in acc.data["rows"]],
                         [("上海商業儲蓄銀行股份有限公司", "company"), ("財團法人徐增壽文教基金會", "group")])
        self.assertEqual(acc.external_id, f"114-receive-{SCSB}")

    def test_not_public_and_unfilled_are_never_downloaded(self):
        client = FakePlatform()
        list(moe.fetch(client, orgs=ORGS, sleep=NO_SLEEP, recheck_days=1))
        touched = client.hashes()
        self.assertFalse(touched & {"sec-acc", "sec-pay", "empty-acc"})  # 不公開、沒填：連明細都不查
        self.assertNotIn("str-acc", touched)  # 對不到站上組織：不查
        self.assertEqual(touched, {"scsb-acc", "scsb-pay", "f-scsb-acc", "lt-acc", "lt-pay", "f-lt-pay"})

    def test_pay_list_drops_individual_scholarships(self):
        items = list(moe.fetch(FakePlatform(), orgs=ORGS, sleep=NO_SLEEP, recheck_days=1))
        pay = next(i for i in items if i.data["direction"] == "pay").data
        names = [r["name"] for r in pay["rows"]]
        self.assertTrue(names and all(r["kind"] in ("group", "company") for r in pay["rows"]), names)
        s = pay["summary"]
        self.assertEqual((s["total_rows"], s["small_individual_count"]), (11, 10))  # 學生只留人數與金額，不留姓名

    def test_have_and_since_roc_skip_requests(self):
        client = FakePlatform(years=(114, 110))
        have = {f"114-receive-{SCSB}", f"114-pay-{LINGTUNG}"}
        items = list(moe.fetch(client, orgs=ORGS, have=have, since_roc=112, sleep=NO_SLEEP, recheck_days=1))
        self.assertEqual(items, [])
        self.assertNotIn("f-scsb-acc", client.hashes())
        self.assertNotIn(("/PublicData/DonationData/110", None), client.calls)  # 110 平台年度＝109 年清冊，太舊

    def test_limit_counts_lists(self):
        client = FakePlatform()
        list(moe.fetch(client, orgs=ORGS, limit=1, sleep=NO_SLEEP, recheck_days=1))
        self.assertEqual(client.hashes(), {"scsb-acc", "f-scsb-acc"})

    def test_too_many_requests_waits_then_stops(self):
        """平台回 429：照 Retry-After 等過再試；一直擋就停在這裡（已抓到的照給），不當成整個來源失敗。"""
        client = FakePlatform()
        original = client.get
        waits = []

        def get(url, params=None, headers=None):
            if url.endswith("/Detail"):
                req = httpx.Request("GET", url)
                raise httpx.HTTPStatusError("429", request=req, response=httpx.Response(429, headers={"Retry-After": "30"}, request=req))
            return original(url, params=params, headers=headers)

        client.get = get
        items = list(moe.fetch(client, orgs=ORGS, sleep=waits.append, recheck_days=1))
        self.assertEqual(items, [])
        self.assertEqual([w for w in waits if w >= 30], [30.0] * moe.RETRIES_429)
        self.assertIn(moe.INTERVAL, waits)  # 每個請求至少隔 3 秒

    def test_not_yet_collected_lists_are_checked_once_a_week(self):
        """還沒收到檔的清冊依編號分 7 組、每晚只查一組：一週 7 晚下來每份剛好查一次（使用者 2026-12-01）。"""
        ids = [moe.external_id(114, d, n) for n, d in ((SCSB, "receive"), (SCSB, "pay"), (LINGTUNG, "receive"), (LINGTUNG, "pay"))]
        per_night = []
        for day in range(7):
            client = FakePlatform()
            list(moe.fetch(client, orgs=ORGS, sleep=NO_SLEEP, weekday=day))
            per_night.append(client.hashes() & {"scsb-acc", "scsb-pay", "lt-acc", "lt-pay"})
            self.assertEqual(len(per_night[-1]), sum(moe.due(i, day) for i in ids))
        flat = [h for night in per_night for h in night]
        self.assertEqual(sorted(flat), ["lt-acc", "lt-pay", "scsb-acc", "scsb-pay"])  # 每份一週查一次，不重複

    def test_data_year(self):
        self.assertEqual(moe.data_year("X_113年接受補助、捐贈名單清冊.pdf", 114), 113)
        self.assertEqual(moe.data_year("清冊.pdf", 114), 113)


if __name__ == "__main__":
    unittest.main()
