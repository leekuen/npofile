"""LK-176：公開唯讀 API v1。

鎖住：每個端點的欄位名（跟 openapi.json 一致）、沒有個人捐款人、數字跟站上同一個函式、限次（第 61 次 429）、
CORS 只在 v1、錯誤格式。
"""

import json
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.cache import caches
from django.db import OperationalError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from npofile.ratelimit import PublicApiThrottle, V1DayThrottle, V1DonorDayThrottle
from orgs.api_v1 import openapi
from orgs.api_v1.summary import summary_sentence
from orgs.models import (
    AnnualFundraising, Donation, Donor, Grant, OrgAlias, OrgCategory, Organization, Penalty, Project,
)

UBN = "72818419"
VISITOR = {"HTTP_CF_CONNECTING_IP": "203.0.113.50"}
CASES = Path(__file__).parent / "fixtures" / "org_summary_cases.json"

# 欄位清單寫死在這裡：v1 只加不刪。要加欄位就在這裡、openapi.py、views.py 三處一起加；拿掉任何一個這裡會紅。
LOCKED_FIELDS = {
    "Meta": {"data_date", "source_url", "license", "license_url", "attribution"},
    "OrgListItem": {
        "ubn", "name", "county", "org_type", "status", "status_label", "primary_field", "disclosure_level",
        "public_raised_5y", "url", "api_url",
    },
    "OrgDetail": {
        "ubn", "name", "org_type", "county", "registered_address", "website", "purposes", "status", "status_label",
        "disclosure_level", "disclosure_level_label", "summary", "since_roc_year", "public_raised_5y", "public_raised",
        "grants_5y_total", "penalty_count_5y", "penalty_major_count", "fields", "targets", "updated_at", "url",
        "markdown_url", "links",
    },
    "FundraisingResponse": {"meta", "organization", "since_roc_year", "summary", "annual", "activities"},
    "AnnualFundraising": {"year", "raised", "target", "achievement_rate", "source_name", "source_url"},
    "FundraisingActivity": {
        "name", "permit_no", "category", "region", "start_date", "end_date", "target", "raised", "result_filed_on",
        "closed_filed_on", "source_name", "source_url",
    },
    "PenaltiesResponse": {"meta", "organization", "count", "major_count", "results"},
    "Penalty": {
        "decided_on", "authority", "document_no", "category", "category_label", "level", "level_label", "level_note",
        "law", "content", "fine_text", "reason", "source_name", "source_url",
    },
    "GrantsResponse": {"meta", "organization", "since_roc_year", "count", "total", "results"},
    "Grant": {
        "year", "quarter", "agency", "county", "recipient", "facility", "purpose", "approved_on", "amount",
        "source_name", "source_url",
    },
    "OrgDonorsResponse": {"meta", "organization", "count", "page", "page_size", "total_pages", "next", "previous", "results"},
    "OrgDonor": {"donor_id", "name", "kind", "kind_label", "ubn", "total", "count", "sources", "url", "api_url"},
    "DonorListItem": {
        "id", "name", "kind", "kind_label", "ubn", "total_5y", "org_count", "donation_count", "active_year_count",
        "last_donated_on", "url", "api_url",
    },
    "DonorOrg": {"ubn", "name", "total", "count", "years", "penalty_count", "penalty_major_count", "policy", "url", "api_url"},
    "OrgListResponse": {"meta", "count", "page", "page_size", "total_pages", "next", "previous", "results"},
    "DonorListResponse": {"meta", "count", "page", "page_size", "total_pages", "next", "previous", "results"},
    "OrgDetailResponse": {"meta", "data"},
    "DonorDetailResponse": {"meta", "data"},
    "TaxonomyResponse": {"meta", "data"},
    "StatsResponse": {"meta", "data"},
}
LOCKED_FIELDS["DonorDetail"] = LOCKED_FIELDS["DonorListItem"] | {
    "registered_name", "since_roc_year", "policy", "organizations", "total_orgs", "organizations_url",
}

SCHEMAS = openapi.SCHEMAS


def resolve(schema: dict) -> dict:
    if "$ref" in schema:
        return SCHEMAS[schema["$ref"].rsplit("/", 1)[1]]
    return schema


def check_shape(test: TestCase, schema: dict, value, where: str):
    """回應的每一層物件，鍵要跟 openapi 的 properties 完全一樣（多一個、少一個都紅）。"""
    schema = resolve(schema)
    if "oneOf" in schema:
        if value is None:
            return
        schema = resolve(next(s for s in schema["oneOf"] if s.get("type") != "null"))
    if value is None:
        types = schema.get("type")
        test.assertTrue(isinstance(types, list) and "null" in types, f"{where} 不該是 null")
        return
    if "properties" in schema:
        test.assertIsInstance(value, dict, where)
        test.assertEqual(set(value), set(schema["properties"]), where)
        for k, sub in schema["properties"].items():
            check_shape(test, sub, value[k], f"{where}.{k}")
    elif schema.get("type") == "array":
        test.assertIsInstance(value, list, where)
        for i, item in enumerate(value):
            check_shape(test, schema["items"], item, f"{where}[{i}]")


def clear_caches():
    for alias in settings.CACHES:
        caches[alias].clear()


def roc_now() -> int:
    return date.today().year - 1911


class Fixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        y = roc_now()
        cls.org = Organization.objects.create(
            ubn=UBN, name="財團法人台灣兒童暨家庭扶助基金會", city="臺中市", org_type="財團法人",
            registered_address="臺中市西區", representative="負責人甲", phone="04-1234", purposes="兒童扶助",
        )
        OrgAlias.objects.create(organization=cls.org, name="家扶")
        OrgCategory.objects.create(organization=cls.org, code="welfare", source="admin")
        OrgCategory.objects.create(organization=cls.org, code="welfare.family", source="admin")
        AnnualFundraising.objects.create(organization=cls.org, year=y - 1, raised=3_000_000, target=4_000_000,
                                         source_name="衛生福利部公益勸募管理系統")
        AnnualFundraising.objects.create(organization=cls.org, year=y - 7, raised=999, target=0)
        cls.activity = Project.objects.create(organization=cls.org, name="兒童扶助勸募", raised=3_000_000,
                                              permit_no="衛部救字第1號", start_date=date(y + 1911 - 1, 1, 1))
        Project.objects.create(organization=cls.org, name="集資專案", raised=500_000, channel=Project.Channel.CROWDFUNDING,
                               start_date=date(y + 1911, 2, 1))
        Grant.objects.create(organization=cls.org, external_id="g1", year=y - 1, agency="衛福部", recipient=cls.org.name,
                             purpose="兒少保護", amount=1_500_000, source_name="衛福部")
        Grant.objects.create(organization=cls.org, external_id="g2", year=y - 1, agency="勞動部", recipient=cls.org.name,
                             purpose="兒少保護", amount=1_500_000, source_name="勞動部")
        today = date.today()
        Penalty.objects.create(organization=cls.org, decided_on=today - timedelta(days=30), content="一般近期",
                               category="labor", level=Penalty.Level.GENERAL, level_source="admin")
        Penalty.objects.create(organization=cls.org, decided_on=today - timedelta(days=365 * 8), content="重大很久以前",
                               category="fundraising", level=Penalty.Level.MAJOR, level_source="admin")
        Penalty.objects.create(organization=cls.org, decided_on=today - timedelta(days=365 * 6), content="一般很久以前",
                               level=Penalty.Level.GENERAL, level_source="admin")
        Penalty.objects.create(organization=cls.org, decided_on=today, content="輕微", level=Penalty.Level.MINOR, level_source="admin")
        cls.company = Donor.objects.create(name="甲科技股份有限公司", kind=Donor.Kind.COMPANY, ubn="22099131")
        cls.group = Donor.objects.create(name="乙扶輪社", kind=Donor.Kind.GROUP)
        cls.person = Donor.objects.create(name="王大明", kind=Donor.Kind.INDIVIDUAL)
        cls.hidden = Donor.objects.create(name="丙公司", kind=Donor.Kind.COMPANY, hidden=True)
        on = today - timedelta(days=10)
        Donation.objects.create(organization=cls.org, donor=cls.company, amount=800_000, donated_on=on)
        Donation.objects.create(organization=cls.org, donor=cls.group, amount=200_000, donated_on=on)
        Donation.objects.create(organization=cls.org, donor=cls.person, amount=300_000, donated_on=on)
        Donation.objects.create(organization=cls.org, donor=cls.hidden, amount=100_000, donated_on=on)
        Donation.objects.create(organization=cls.org, donor_name="陳小華", amount=150_000, donated_on=on)
        Organization.objects.create(ubn="12345678", name="社團法人另一個協會", city="臺北市")
        from orgs import scoring

        scoring.recompute()

    def setUp(self):
        clear_caches()
        self.c = APIClient()

    def get(self, path, **kw):
        return self.c.get(path, **kw)


class FieldLockTests(Fixture):
    def test_openapi_schemas_match_locked_fields(self):
        for name, fields in LOCKED_FIELDS.items():
            self.assertEqual(set(SCHEMAS[name]["properties"]), fields, name)

    def test_every_endpoint_matches_openapi(self):
        spec = self.get("/api/v1/openapi.json").json()
        donor = self.company.id
        urls = {
            "/api/v1/orgs": "/api/v1/orgs?q=家扶",
            "/api/v1/orgs/{ubn}": f"/api/v1/orgs/{UBN}",
            "/api/v1/orgs/{ubn}/fundraising": f"/api/v1/orgs/{UBN}/fundraising",
            "/api/v1/orgs/{ubn}/penalties": f"/api/v1/orgs/{UBN}/penalties",
            "/api/v1/orgs/{ubn}/grants": f"/api/v1/orgs/{UBN}/grants",
            "/api/v1/orgs/{ubn}/donors": f"/api/v1/orgs/{UBN}/donors",
            "/api/v1/donors": "/api/v1/donors",
            "/api/v1/donors/{id}": f"/api/v1/donors/{donor}",
            "/api/v1/taxonomy": "/api/v1/taxonomy",
            "/api/v1/stats": "/api/v1/stats",
        }
        self.assertEqual(set(spec["paths"]), set(urls))
        for template, url in urls.items():
            r = self.get(url)
            self.assertEqual(r.status_code, 200, url)
            schema = spec["paths"][template]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
            body = r.json()
            check_shape(self, schema, body, url)
            # 每一個非空的清單至少要有一筆，欄位才真的被檢查到
            if "results" in body:
                self.assertTrue(body["results"], url)

    def test_openapi_basics(self):
        spec = self.get("/api/v1/openapi.json").json()
        self.assertEqual(spec["openapi"], "3.1.0")
        self.assertTrue(spec["servers"][0]["url"].startswith("http"))
        for path, ops in spec["paths"].items():
            self.assertEqual(set(ops), {"get"}, path)


class NumbersTests(Fixture):
    def test_summary_and_raised_same_as_org_page(self):
        site = self.get(f"/api/orgs/{UBN}").json()
        v1 = self.get(f"/api/v1/orgs/{UBN}").json()["data"]
        self.assertEqual(v1["summary"], summary_sentence(site))
        self.assertEqual(v1["public_raised_5y"], site["public_raised"]["total"])
        self.assertEqual(v1["public_raised"], site["public_raised"])
        self.assertEqual(v1["penalty_count_5y"], site["penalty_count_5y"])
        self.assertEqual(v1["penalty_major_count"], site["penalty_major_count"])
        self.assertEqual(v1["grants_5y_total"], sum(g["amount"] for g in site["grants"]))
        self.assertEqual(v1["disclosure_level"], site["levels"]["level"])
        # 勸募 300 萬（集資那年已有申報，不重複算）＋今年集資 50 萬；補助兩個機關同一筆只算一次
        self.assertIn("近 5 年公開募款 3,500,000 元，政府補助 1,500,000 元，裁罰紀錄重大 1 筆・一般 1 筆", v1["summary"])
        self.assertTrue(v1["markdown_url"].endswith(f"/orgs/{UBN}/summary.md"))
        self.assertEqual(self.get(f"/api/v1/orgs/{UBN}").json()["meta"]["source_url"], v1["url"])

    def test_summary_cases_shared_with_frontend(self):
        for case in json.loads(CASES.read_text(encoding="utf-8")):
            self.assertEqual(summary_sentence(case["org"]), case["expected"], case["name"])

    def test_list_raised_and_level_same_as_site_list(self):
        site = {o["ubn"]: o for o in self.get("/api/orgs").json()["results"]}
        for o in self.get("/api/v1/orgs").json()["results"]:
            self.assertEqual(o["public_raised_5y"], site[o["ubn"]]["public_raised_5y"])
            self.assertEqual(o["disclosure_level"], site[o["ubn"]]["disclosure_level"])

    def test_penalties_only_shown(self):
        body = self.get(f"/api/v1/orgs/{UBN}/penalties").json()
        self.assertEqual([p["content"] for p in body["results"]], ["一般近期", "重大很久以前"])
        self.assertEqual((body["count"], body["major_count"]), (2, 1))

    def test_fundraising_and_grants(self):
        f = self.get(f"/api/v1/orgs/{UBN}/fundraising").json()
        self.assertEqual([a["year"] for a in f["annual"]], [roc_now() - 1])
        self.assertEqual([a["name"] for a in f["activities"]], ["兒童扶助勸募"])  # 集資專案不列
        self.assertEqual(f["summary"]["total"], 3_500_000)
        g = self.get(f"/api/v1/orgs/{UBN}/grants").json()
        self.assertEqual((g["count"], g["total"]), (1, 1_500_000))

    def test_stats_same_as_site(self):
        site = self.get("/api/stats").json()
        v1 = self.get("/api/v1/stats").json()["data"]
        for k in ("organizations", "with_data", "diamond", "with_fundraising", "since_roc_year", "penalized_5y"):
            self.assertEqual(v1[k], site[k], k)
        self.assertEqual(v1["public_donors"], self.get("/api/donors").json()["count"])

    def test_donor_totals_same_as_site(self):
        site = self.get(f"/api/donors/{self.company.id}").json()
        v1 = self.get(f"/api/v1/donors/{self.company.id}").json()["data"]
        self.assertEqual(v1["total_5y"], site["total"])
        self.assertEqual([o["ubn"] for o in v1["organizations"]], [o["ubn"] for o in site["organizations"]])
        self.assertEqual(v1["organizations"][0]["penalty_count"], 2)
        self.assertEqual(v1["organizations"][0]["penalty_major_count"], site["organizations"][0]["penalty_major_count"])

    def test_donor_detail_only_top_10_orgs(self):
        """LK-256：/donors/<id> 受贈組織只回前 10（同 MCP get_donor），附總數與企業頁網址；前台企業頁照舊完整。"""
        big = Donor.objects.create(name="大方股份有限公司", kind=Donor.Kind.COMPANY)
        on = date.today() - timedelta(days=5)
        for i in range(12):
            o = Organization.objects.create(ubn=f"3000{i:04d}", name=f"受贈基金會{i}")
            Donation.objects.create(organization=o, donor=big, amount=1000 * (i + 1), donated_on=on)
        v1 = self.get(f"/api/v1/donors/{big.id}").json()["data"]
        self.assertEqual(len(v1["organizations"]), 10)
        self.assertEqual(v1["total_orgs"], 12)
        self.assertTrue(v1["organizations_url"].endswith(f"/donors/{big.id}"))
        self.assertEqual(v1["organizations"][0]["ubn"], "30000011")  # 金額最多的在前
        site = self.get(f"/api/donors/{big.id}").json()
        self.assertEqual(len(site["organizations"]), 12)
        self.assertEqual([o["ubn"] for o in v1["organizations"]], [o["ubn"] for o in site["organizations"]][:10])
        small = self.get(f"/api/v1/donors/{self.company.id}").json()["data"]
        self.assertEqual(small["total_orgs"], len(small["organizations"]))

    def test_search_by_alias_ubn_and_filters(self):
        self.assertEqual(self.get("/api/v1/orgs?q=家扶").json()["results"][0]["ubn"], UBN)
        self.assertEqual(self.get(f"/api/v1/orgs?q={UBN}").json()["count"], 1)
        self.assertEqual(self.get("/api/v1/orgs?county=臺北市").json()["count"], 1)
        self.assertEqual(self.get("/api/v1/orgs?category=welfare.family").json()["count"], 1)
        row = self.get("/api/v1/orgs?category=welfare").json()["results"][0]
        self.assertEqual(row["primary_field"], {"code": "welfare", "label": "社會福利"})


class NoIndividualTests(Fixture):
    def test_org_donors_only_companies_and_groups(self):
        body = self.get(f"/api/v1/orgs/{UBN}/donors").json()
        self.assertEqual([(d["name"], d["kind"]) for d in body["results"]],
                         [("甲科技股份有限公司", "company"), ("乙扶輪社", "group")])
        text = json.dumps(body, ensure_ascii=False)
        for name in ("王大明", "陳小華", "丙公司", "individual"):
            self.assertNotIn(name, text)

    def test_no_individual_anywhere(self):
        for url in ("/api/v1/donors", "/api/v1/donors?q=王大明", f"/api/v1/orgs/{UBN}", "/api/v1/stats",
                    f"/api/v1/donors/{self.company.id}"):
            text = self.get(url).content.decode()
            self.assertNotIn("王大明", text, url)
            self.assertNotIn("陳小華", text, url)
        self.assertEqual(self.get("/api/v1/donors?q=王大明").json()["count"], 0)
        self.assertEqual(self.get(f"/api/v1/donors/{self.person.id}").status_code, 404)
        self.assertEqual(self.get(f"/api/v1/donors/{self.hidden.id}").status_code, 404)
        r = self.get("/api/v1/donors?kind=individual")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "bad_request")

    def test_detail_has_no_contact_or_admin_fields(self):
        data = self.get(f"/api/v1/orgs/{UBN}").json()["data"]
        for key in ("representative", "phone", "contact_address", "locked_fields", "individual_donors", "donations"):
            self.assertNotIn(key, data)


class ErrorTests(Fixture):
    def assert_error(self, url, status, code):
        r = self.get(url)
        self.assertEqual(r.status_code, status, url)
        self.assertEqual(set(r.json()), {"error"}, url)
        self.assertEqual(r.json()["error"]["code"], code, url)
        self.assertTrue(r.json()["error"]["message"], url)
        return r

    def test_404_and_400(self):
        self.assert_error("/api/v1/orgs/99999999", 404, "not_found")
        self.assert_error("/api/v1/orgs/99999999/donors", 404, "not_found")
        self.assert_error("/api/v1/orgs/abc", 400, "bad_request")
        self.assert_error("/api/v1/orgs?level=9", 400, "bad_request")
        self.assert_error("/api/v1/orgs?category=nope", 400, "bad_request")
        self.assert_error("/api/v1/orgs?page=0", 400, "bad_request")
        self.assert_error("/api/v1/donors/abc", 400, "bad_request")
        self.assert_error("/api/v1/donors/999999", 404, "not_found")
        self.assert_error("/api/v1/nothing/here", 404, "not_found")

    def test_page_past_end_is_empty(self):
        body = self.get("/api/v1/orgs?page=5").json()
        self.assertEqual(body["results"], [])
        self.assertIsNone(body["next"])

    def test_write_methods_rejected(self):
        r = self.c.post("/api/v1/orgs", {})
        self.assertEqual(r.status_code, 405)
        self.assertEqual(r.json()["error"]["code"], "method_not_allowed")

    def test_database_down_is_503(self):
        with mock.patch("orgs.api_v1.views.stats_data", side_effect=OperationalError("down")):
            r = self.assert_error("/api/v1/stats", 503, "unavailable")
        self.assertEqual(r["Retry-After"], "60")
        self.assertEqual(r["Cache-Control"], "no-store")


class HeaderTests(Fixture):
    def test_cors_only_on_v1(self):
        origin = {"HTTP_ORIGIN": "https://example.com"}
        r = self.get("/api/v1/stats", **origin)
        self.assertEqual(r["Access-Control-Allow-Origin"], "*")
        self.assertIn("GET", r["Access-Control-Allow-Methods"])
        self.assertNotIn("Access-Control-Allow-Credentials", r)
        for url in ("/api/stats", "/api/orgs", f"/api/orgs/{UBN}"):
            self.assertNotIn("Access-Control-Allow-Origin", self.get(url, **origin), url)

    def test_preflight(self):
        r = self.c.options("/api/v1/stats", HTTP_ORIGIN="https://example.com", HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r["Access-Control-Allow-Origin"], "*")

    def test_cache_and_no_cookie(self):
        self.c.cookies["sessionid"] = "whatever"
        r = self.get("/api/v1/stats")
        self.assertEqual(r["Cache-Control"], "public, max-age=600")
        self.assertFalse(r.cookies)

    def test_meta(self):
        meta = self.get("/api/v1/donors").json()["meta"]
        self.assertEqual(meta["attribution"], "資料來源：非營利檔案 NPOFile")
        self.assertEqual(meta["license"], "CC BY 4.0")
        self.assertRegex(meta["data_date"], r"^\d{4}-\d{2}-\d{2}$")


class RateLimitTests(Fixture):
    def test_61st_request_is_429_with_retry_after(self):
        codes = []
        last = None
        for i in range(61):
            last = self.get("/api/v1/stats", HTTP_X_FORWARDED_FOR=f"10.0.0.{i}", **VISITOR)
            codes.append(last.status_code)
        self.assertEqual(codes[:60], [200] * 60)
        self.assertEqual(codes[60], 429)
        self.assertTrue(int(last["Retry-After"]) > 0)
        self.assertEqual(last.json()["error"]["code"], "rate_limited")
        self.assertEqual(last["Access-Control-Allow-Origin"], "*")
        # 換一個真實 IP 不受影響
        self.assertEqual(self.get("/api/v1/stats", HTTP_CF_CONNECTING_IP="198.51.100.9").status_code, 200)

    def test_ratelimit_headers(self):
        r = self.get("/api/v1/stats", **VISITOR)
        self.assertEqual(r["X-RateLimit-Limit"], "60")
        self.assertEqual(r["X-RateLimit-Remaining"], "59")
        self.assertTrue(0 < int(r["X-RateLimit-Reset"]) <= 60)
        self.assertEqual(r["X-RateLimit-Limit-Day"], "5000")
        self.assertEqual(r["X-RateLimit-Remaining-Day"], "4999")

    @mock.patch.object(V1DayThrottle, "THROTTLE_RATES", {**settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "v1_day": "3/day"})
    def test_daily_limit(self):
        codes = [self.get("/api/v1/stats", **VISITOR).status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])

    def test_site_ssr_not_limited(self):
        # 沒有 CF-Connecting-IP＝站內（Next 伺服器端），不算進 v1 限次
        self.assertEqual({self.get("/api/v1/stats").status_code for _ in range(65)}, {200})

    def test_donor_endpoints_have_own_daily_limit(self):
        """LK-256：捐款類三支另計每天上限（正式 500），三支共用一個額度；其他 v1 端點不受影響。"""
        r = self.get("/api/v1/donors", **VISITOR)
        self.assertEqual(r["X-RateLimit-Limit-Donors-Day"], "500")
        self.assertEqual(r["X-RateLimit-Remaining-Donors-Day"], "499")
        self.assertEqual(r["X-RateLimit-Limit-Day"], "5000")
        self.assertNotIn("X-RateLimit-Limit-Donors-Day", self.get("/api/v1/stats", **VISITOR))
        self.assertIn("X-RateLimit-Remaining-Donors-Day", r["Access-Control-Expose-Headers"])

    @mock.patch.object(
        V1DonorDayThrottle, "THROTTLE_RATES", {**settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "v1_donor_day": "3/day"}
    )
    def test_donor_daily_limit_blocks_only_donor_endpoints(self):
        codes = [
            self.get("/api/v1/donors", **VISITOR).status_code,
            self.get(f"/api/v1/orgs/{UBN}/donors", **VISITOR).status_code,
            self.get(f"/api/v1/donors/{self.company.id}", **VISITOR).status_code,
        ]
        self.assertEqual(codes, [200, 200, 200])
        for url in ("/api/v1/donors", f"/api/v1/orgs/{UBN}/donors", f"/api/v1/donors/{self.company.id}"):
            blocked = self.get(url, **VISITOR)
            self.assertEqual(blocked.status_code, 429, url)
            self.assertEqual(blocked.json()["error"]["code"], "rate_limited")
            self.assertIn("不提供整批下載", blocked.json()["error"]["message"])
            self.assertNotIn("開放資料", blocked.json()["error"]["message"])
            self.assertTrue(int(blocked["Retry-After"]) > 0)
        # 其他端點、別的 IP、站內 SSR 都照常
        for url in ("/api/v1/stats", f"/api/v1/orgs/{UBN}", f"/api/v1/orgs/{UBN}/grants", "/api/v1/taxonomy"):
            self.assertEqual(self.get(url, **VISITOR).status_code, 200, url)
        self.assertEqual(self.get("/api/v1/donors", HTTP_CF_CONNECTING_IP="198.51.100.9").status_code, 200)
        self.assertEqual({self.get("/api/v1/donors").status_code for _ in range(5)}, {200})
        # 前台的捐款企業介面共用同一個額度（LK-386），改打那兩支也一樣擋；站內（前台產生頁面）不算
        for url in ("/api/donors", f"/api/donors/{self.company.id}"):
            self.assertEqual(self.get(url, **VISITOR).status_code, 429, url)
            self.assertEqual({self.get(url).status_code for _ in range(5)}, {200}, url)

    @mock.patch.object(
        V1DonorDayThrottle, "THROTTLE_RATES", {**settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "v1_donor_day": "3/day"}
    )
    def test_site_donor_api_shares_daily_limit(self):
        """LK-386：前台的捐款企業排行與明細合計，算進 v1 捐款類同一個每日額度。"""
        detail = f"/api/donors/{self.company.id}"
        codes = [self.get(url, **VISITOR).status_code for url in ("/api/donors", detail, "/api/v1/donors", detail, "/api/donors")]
        self.assertEqual(codes, [200, 200, 200, 429, 429])
        self.assertEqual(self.get(detail, HTTP_CF_CONNECTING_IP="198.51.100.9").status_code, 200)  # 別的訪客照常
        # 判斷有沒有這一頁、組織頁、搜尋都不算捐款類
        self.assertEqual(self.get(f"{detail}/exists", **VISITOR).status_code, 204)
        self.assertEqual(self.get(f"/api/orgs/{UBN}", **VISITOR).status_code, 200)

    @override_settings(INTERNAL_API_TOKEN="secret")
    @mock.patch.object(
        V1DonorDayThrottle, "THROTTLE_RATES", {**settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "v1_donor_day": "3/day"}
    )
    def test_site_pages_do_not_use_up_donor_limit(self):
        """前台產生頁面時帶站內密鑰（就算也帶著訪客 IP）：不計次，一般人看網頁不受影響。"""
        url = f"/api/donors/{self.company.id}"
        codes = {self.get(url, HTTP_X_INTERNAL_TOKEN="secret", **VISITOR).status_code for _ in range(6)}
        self.assertEqual(codes, {200})
        self.assertEqual([self.get(url, HTTP_X_INTERNAL_TOKEN="wrong", **VISITOR).status_code for _ in range(4)], [200, 200, 200, 429])

    @mock.patch.object(
        PublicApiThrottle, "THROTTLE_RATES", {**settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "api": "2/min"}
    )
    def test_site_donor_api_keeps_minute_limit(self):
        for url in ("/api/donors", f"/api/donors/{self.company.id}"):
            caches["ratelimit"].clear()
            self.assertEqual([self.get(url, **VISITOR).status_code for _ in range(3)], [200, 200, 429], url)

    def test_v1_does_not_use_up_site_api_quota(self):
        for _ in range(61):
            self.get("/api/v1/stats", **VISITOR)
        # 前台用的 /api/* 是另一組（每分鐘 120），v1 用完不影響
        self.assertEqual(self.get("/api/stats", **VISITOR).status_code, 200)


DOCS = Path(settings.BASE_DIR).parent / "web" / "lib" / "api-docs.json"


class DocsPageTests(SimpleTestCase):
    """/developers 文件頁（web/lib/api-docs.json）跟 openapi.json 一致：端點、參數、回應範例的欄位。"""

    def test_docs_match_openapi(self):
        if not DOCS.exists():
            self.skipTest("這份程式碼沒有前台（web/）")
        docs = json.loads(DOCS.read_text(encoding="utf-8"))["endpoints"]
        spec = openapi.spec()
        self.assertEqual([e["path"] for e in docs], list(spec["paths"]))
        for e in docs:
            op = spec["paths"][e["path"]]["get"]
            names = [p["name"] for p in op["parameters"]]
            self.assertEqual([p["name"] for p in e["params"]], names, e["id"])
            self.assertLessEqual(set(e["example"]["query"]), set(names), e["id"])
            schema = op["responses"]["200"]["content"]["application/json"]["schema"]
            check_shape(self, schema, e["response"], e["id"])

    def test_penalties_say_what_is_not_included(self):
        """LK-348：查不到裁罰不等於沒有刑事案件，裁罰端點的說明在規格與文件頁都要寫範圍。"""
        path = "/api/v1/orgs/{ubn}/penalties"
        self.assertIn("不含刑事案件與法院判決", openapi.spec()["paths"][path]["get"]["description"])
        if DOCS.exists():
            docs = {e["path"]: e for e in json.loads(DOCS.read_text(encoding="utf-8"))["endpoints"]}
            self.assertIn("不含刑事案件與法院判決", docs[path]["purpose"])
