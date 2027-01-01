"""公開唯讀 API v1 的 OpenAPI 3.1 規格（LK-176），手寫成 Python dict（不另裝套件）。

欄位跟 views.py 的實際輸出由 orgs/tests/test_api_v1.py 比對：每個回應物件的鍵要跟這裡的 properties 完全一樣。
改端點或欄位要兩邊一起改；v1 只加不刪。
"""

from __future__ import annotations

from django.conf import settings

VERSION = "1.1.0"  # LK-256：DonorDetail 加 total_orgs、organizations_url；受贈組織只回前 10


def _t(kind: str, nullable: bool) -> str | list[str]:
    return [kind, "null"] if nullable else kind


def string(desc: str, example=None, *, nullable=False, fmt: str | None = None, enum=None) -> dict:
    out: dict = {"type": _t("string", nullable), "description": desc}
    if fmt:
        out["format"] = fmt
    if enum:
        out["enum"] = [*enum, *([None] if nullable else [])]
    if example is not None:
        out["examples"] = [example]
    return out


def integer(desc: str, example=None, *, nullable=False) -> dict:
    out: dict = {"type": _t("integer", nullable), "description": desc}
    if example is not None:
        out["examples"] = [example]
    return out


def number(desc: str, example=None, *, nullable=False) -> dict:
    out: dict = {"type": _t("number", nullable), "description": desc}
    if example is not None:
        out["examples"] = [example]
    return out


def boolean(desc: str) -> dict:
    return {"type": "boolean", "description": desc}


def array(items: dict, desc: str) -> dict:
    return {"type": "array", "description": desc, "items": items}


def obj(props: dict, desc: str = "", *, nullable=False) -> dict:
    out: dict = {"type": _t("object", nullable), "properties": props, "required": list(props)}
    if desc:
        out["description"] = desc
    return out


def ref(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


def nullable_ref(name: str, desc: str) -> dict:
    return {"description": desc, "oneOf": [ref(name), {"type": "null"}]}


URL = "https://npofile.com"
STATUS = ("active", "cancelled", "revoked", "closed")
KINDS = ("company", "group")

CODE_LABEL = obj({"code": string("分類代碼", "welfare"), "label": string("分類名稱", "社會福利")})

SCHEMAS: dict[str, dict] = {
    "Meta": obj(
        {
            "data_date": string("資料日期（台北時間）。組織相關端點是該組織資料最後更新日，其餘是最近一次完成抓取的日期。", "2026-12-02", fmt="date"),
            "source_url": string("本站對應的網頁，引用時請連回這裡", f"{URL}/orgs/52628812", fmt="uri"),
            "license": string("授權（本站整理的部分）；原始政府資料依《政府資料開放授權條款－第 1 版》", "CC BY 4.0"),
            "license_url": string("授權條款網址", "https://creativecommons.org/licenses/by/4.0/deed.zh-hant", fmt="uri"),
            "attribution": string("引用時請註明的出處文字", "資料來源：非營利檔案 NPOFile"),
        },
        "每個成功回應都有：資料日期、本站網址、授權與出處。",
    ),
    "Error": obj(
        {
            "error": {
                "type": "object",
                "required": ["code", "message"],
                "properties": {
                    "code": string("錯誤代碼，程式請依這個判斷", "not_found",
                                   enum=("bad_request", "not_found", "method_not_allowed", "rate_limited", "unavailable")),
                    "message": string("給人看的中文說明", "查無統一編號 12345678 的組織。"),
                    "moved_to": integer("（只有捐款人已被合併時才有）合併後的捐款人編號", 123),
                },
            }
        }
    ),
    "OrgBrief": obj(
        {
            "ubn": string("統一編號（8 碼）", "52628812"),
            "name": string("組織名稱", "財團法人台灣兒童暨家庭扶助基金會"),
            "url": string("本站組織頁", f"{URL}/orgs/52628812", fmt="uri"),
        }
    ),
    "PrimaryField": obj(CODE_LABEL["properties"], "主要領域（第一個大類）；沒有分類是 null", nullable=True),
    "OrgListItem": obj(
        {
            "ubn": string("統一編號（8 碼）", "52628812"),
            "name": string("組織名稱", "財團法人台灣兒童暨家庭扶助基金會"),
            "county": string("所在縣市（可能是空字串）", "臺北市"),
            "org_type": string("團體類型", "財團法人"),
            "status": string("營運狀態代碼", "active", enum=STATUS),
            "status_label": string("營運狀態", "營運中"),
            "primary_field": ref("PrimaryField"),
            "disclosure_level": integer("揭露層級 0～4（4 為鑽石級）；只代表公開了多少資料，不是評價", 4),
            "public_raised_5y": integer("近 5 年公開募款實募金額（元）：勸募申報＋群眾集資，同一年度不重複算", 123456789),
            "url": string("本站組織頁", f"{URL}/orgs/52628812", fmt="uri"),
            "api_url": string("這個組織的 API 網址", f"{URL}/api/v1/orgs/52628812", fmt="uri"),
        }
    ),
    "PublicRaised": obj(
        {
            "total": integer("近 5 年公開募款（元）＝permit＋crowdfunding_counted", 123456789),
            "permit": integer("衛福部公益勸募申報的實募金額（元）", 120000000),
            "crowdfunding": integer("群眾集資募得（元），可能跟勸募重疊", 5000000),
            "crowdfunding_counted": integer("群眾集資算進 total 的部分（那一年還沒有勸募申報的才算）", 3456789),
        },
        "近 5 年公開募款的組成",
    ),
    "OrgDetail": obj(
        {
            "ubn": string("統一編號（8 碼）", "52628812"),
            "name": string("組織名稱", "財團法人台灣兒童暨家庭扶助基金會"),
            "org_type": string("團體類型", "財團法人"),
            "county": string("所在縣市", "臺北市"),
            "registered_address": string("登記地址", "臺北市信義區忠孝東路五段 482 號 4 樓"),
            "website": string("官網（沒有是空字串）", "https://www.ccf.org.tw/"),
            "purposes": string("勸募用途或宗旨（財政部、衛福部資料）", "兒童及家庭扶助"),
            "status": string("營運狀態代碼", "active", enum=STATUS),
            "status_label": string("營運狀態", "營運中"),
            "disclosure_level": integer("揭露層級 0～4（同組織頁）", 4),
            "disclosure_level_label": string("揭露層級名稱", "鑽石"),
            "summary": string("一句話摘要，跟組織頁「資料摘要」同一句", "財團法人台灣兒童暨家庭扶助基金會（統一編號 52628812，臺北市）：近 5 年公開募款 …。"),
            "since_roc_year": integer("「近 5 年」從民國哪一年起算", 111),
            "public_raised_5y": integer("近 5 年公開募款（元），同組織頁", 123456789),
            "public_raised": ref("PublicRaised"),
            "grants_5y_total": integer("近 5 年政府補助合計（元），同組織頁", 3000000),
            "penalty_count_5y": integer("直接顯示的裁罰筆數：任何時期的重大＋近 5 年的一般（輕微不算）", 1),
            "penalty_major_count": integer("其中重大的筆數", 0),
            "fields": array(
                obj({**CODE_LABEL["properties"], "subs": array(CODE_LABEL, "這個大類底下的小類")}),
                "服務領域（大類與小類）",
            ),
            "targets": array(CODE_LABEL, "服務對象"),
            "updated_at": string("組織資料最後更新時間", "2026-12-02T03:15:00+08:00", fmt="date-time"),
            "url": string("本站組織頁", f"{URL}/orgs/52628812", fmt="uri"),
            "markdown_url": string("同一頁的 Markdown 版（給 AI 讀）", f"{URL}/orgs/52628812/summary.md", fmt="uri"),
            "links": obj(
                {
                    "fundraising": string("公開募款", f"{URL}/api/v1/orgs/52628812/fundraising", fmt="uri"),
                    "penalties": string("裁罰", f"{URL}/api/v1/orgs/52628812/penalties", fmt="uri"),
                    "grants": string("政府補助", f"{URL}/api/v1/orgs/52628812/grants", fmt="uri"),
                    "donors": string("企業與團體捐款人", f"{URL}/api/v1/orgs/52628812/donors", fmt="uri"),
                },
                "這個組織其他資料的 API 網址",
            ),
        }
    ),
    "AnnualFundraising": obj(
        {
            "year": integer("年度（民國）", 113),
            "raised": integer("實募金額（元）", 30000000),
            "target": integer("預募金額（元）", 35000000),
            "achievement_rate": number("達成率（%）；沒有預募金額是 null", 85.7, nullable=True),
            "source_name": string("來源", "衛生福利部公益勸募管理系統"),
            "source_url": string("來源網址", "https://saw.mohw.gov.tw/"),
        }
    ),
    "FundraisingActivity": obj(
        {
            "name": string("勸募活動名稱", "113 年度兒童扶助勸募"),
            "permit_no": string("許可文號", "衛部救字第 1131361234 號"),
            "category": string("服務主題", "兒少福利"),
            "region": string("勸募地區", "全國"),
            "start_date": string("開始日期", "2024-01-01", nullable=True, fmt="date"),
            "end_date": string("結束日期", "2024-12-31", nullable=True, fmt="date"),
            "target": integer("預募金額（元）", 35000000, nullable=True),
            "raised": integer("實募金額（元）", 30000000, nullable=True),
            "result_filed_on": string("成果報告備查日", "2025-03-01", nullable=True, fmt="date"),
            "closed_filed_on": string("結案備查日", None, nullable=True, fmt="date"),
            "source_name": string("來源", "衛生福利部公益勸募管理系統"),
            "source_url": string("來源網址", "https://saw.mohw.gov.tw/"),
        }
    ),
    "FundraisingResponse": obj(
        {
            "meta": ref("Meta"),
            "organization": ref("OrgBrief"),
            "since_roc_year": integer("「近 5 年」從民國哪一年起算", 111),
            "summary": ref("PublicRaised"),
            "annual": array(ref("AnnualFundraising"), "近 5 年每年的勸募申報（新的在前）"),
            "activities": array(ref("FundraisingActivity"), "近 5 年的勸募活動（衛福部許可）；群眾集資專案不列，只算進 summary"),
        }
    ),
    "Penalty": obj(
        {
            "decided_on": string("處分日期", "2023-05-10", nullable=True, fmt="date"),
            "authority": string("處分機關", "臺北市政府勞動局"),
            "document_no": string("文號", "北市勞動字第 1120012345 號"),
            "category": string("類型代碼", "labor", enum=("fundraising", "labor", "environment", "procurement", "subsidy_stop", "child_welfare",
                                                               "long_term_care", "preschool")),
            "category_label": string("類型", "勞動法令"),
            "level": string("等級代碼（只回 major、general）", "general", enum=("major", "general")),
            "level_label": string("等級", "一般"),
            "level_note": string("重大紀錄的白話說明（一般多半是空字串）", ""),
            "law": string("違反法條", "勞動基準法第 24 條"),
            "content": string("處分內容", "罰鍰新臺幣 2 萬元"),
            "fine_text": string("罰鍰", "20,000 元"),
            "reason": string("處分理由", ""),
            "source_name": string("來源", "勞動部違反勞動法令事業單位查詢系統"),
            "source_url": string("來源網址", "https://announcement.mol.gov.tw/"),
        }
    ),
    "PenaltiesResponse": obj(
        {
            "meta": ref("Meta"),
            "organization": ref("OrgBrief"),
            "count": integer("筆數（同組織頁裁罰筆數）", 1),
            "major_count": integer("其中重大的筆數", 0),
            "results": array(ref("Penalty"), "組織頁直接顯示的裁罰：任何時期的重大＋近 5 年的一般，新的在前；輕微不回"),
        }
    ),
    "Grant": obj(
        {
            "year": integer("年度（民國）", 113),
            "quarter": integer("資料截至第幾季", 4),
            "agency": string("補助機關", "衛生福利部"),
            "county": string("所屬縣市", "臺北市"),
            "recipient": string("表上的受補助對象", "財團法人台灣兒童暨家庭扶助基金會"),
            "facility": string("附設單位（沒有是空字串）", ""),
            "purpose": string("補助事項或用途", "兒少保護服務方案"),
            "approved_on": string("核准日期", "2024-03-15", nullable=True, fmt="date"),
            "amount": integer("核定金額（元，含累積）", 1500000),
            "source_name": string("來源", "衛生福利部對民間團體補(捐)助"),
            "source_url": string("來源網址", "https://www.mohw.gov.tw/"),
        }
    ),
    "GrantsResponse": obj(
        {
            "meta": ref("Meta"),
            "organization": ref("OrgBrief"),
            "since_roc_year": integer("「近 5 年」從民國哪一年起算", 111),
            "count": integer("筆數", 2),
            "total": integer("合計（元），同組織頁政府補助", 3000000),
            "results": array(ref("Grant"), "近 5 年政府補助；兩個機關重複列出的同一筆只算一次"),
        }
    ),
    "OrgDonor": obj(
        {
            "donor_id": integer("捐款人編號", 123),
            "name": string("名稱", "台灣積體電路製造股份有限公司"),
            "kind": string("類型代碼", "company", enum=KINDS),
            "kind_label": string("類型", "企業"),
            "ubn": string("統一編號（查不到是空字串）", "22099131"),
            "total": integer("近 5 年捐給這個組織的合計（元），同組織頁", 5000000),
            "count": integer("筆數", 3),
            "sources": array(string("清冊名稱"), "金額出自哪幾種清冊"),
            "url": string("本站捐款企業頁", f"{URL}/donors/123", fmt="uri"),
            "api_url": string("這位捐款人的 API 網址", f"{URL}/api/v1/donors/123", fmt="uri"),
        }
    ),
    "OrgDonorsResponse": obj(
        {
            "meta": ref("Meta"),
            "organization": ref("OrgBrief"),
            "count": integer("總筆數", 45),
            "page": integer("目前頁數", 1),
            "page_size": integer("每頁筆數", 20),
            "total_pages": integer("總頁數", 3),
            "next": string("下一頁網址", None, nullable=True, fmt="uri"),
            "previous": string("上一頁網址", None, nullable=True, fmt="uri"),
            "results": array(ref("OrgDonor"), "企業與團體，依近 5 年金額由多到少；個人與匿名不回"),
        }
    ),
    "DonorListItem": obj(
        {
            "id": integer("捐款人編號", 123),
            "name": string("名稱", "台灣積體電路製造股份有限公司"),
            "kind": string("類型代碼", "company", enum=KINDS),
            "kind_label": string("類型", "企業"),
            "ubn": string("統一編號（查不到是空字串）", "22099131"),
            "total_5y": integer("近 5 年捐款合計（元），不含政策性捐助；同捐款企業排行", 50000000),
            "org_count": integer("捐給幾個組織", 12),
            "donation_count": integer("幾筆", 30),
            "active_year_count": integer("近 5 年有捐款的年數", 4),
            "last_donated_on": string("最近一筆有日期的捐款日", "2026-10-31", nullable=True, fmt="date"),
            "url": string("本站捐款企業頁", f"{URL}/donors/123", fmt="uri"),
            "api_url": string("這位捐款人的 API 網址", f"{URL}/api/v1/donors/123", fmt="uri"),
        }
    ),
    "DonorOrg": obj(
        {
            "ubn": string("受贈組織統一編號", "52628812"),
            "name": string("受贈組織名稱", "財團法人台灣兒童暨家庭扶助基金會"),
            "total": integer("近 5 年捐給它的合計（元）", 5000000),
            "count": integer("筆數", 3),
            "years": array(integer("民國年度"), "有捐款的年度"),
            "penalty_count": integer("受贈組織直接顯示的裁罰筆數（同組織頁）", 0),
            "penalty_major_count": integer("其中重大的筆數", 0),
            "policy": boolean("是政策性捐助受贈單位（例：信用保證基金），不算進 total_5y"),
            "url": string("本站組織頁", f"{URL}/orgs/52628812", fmt="uri"),
            "api_url": string("受贈組織的 API 網址", f"{URL}/api/v1/orgs/52628812", fmt="uri"),
        }
    ),
}

SCHEMAS["DonorDetail"] = obj(
    {
        **SCHEMAS["DonorListItem"]["properties"],
        "registered_name": string("商工登記名稱（沒有是空字串）", "台灣積體電路製造股份有限公司"),
        "since_roc_year": integer("「近 5 年」從民國哪一年起算", 111),
        "policy": {
            "description": "政策性捐助（不算在 total_5y）；沒有是 null",
            "oneOf": [obj({"total": integer("合計（元）", 1000000), "count": integer("筆數", 2)}), {"type": "null"}],
        },
        "organizations": array(ref("DonorOrg"), "捐給哪些組織（近 5 年，金額由多到少；政策性捐助排最後），只回前 10 個；完整名單看 organizations_url"),
        "total_orgs": integer("捐給幾個組織（含政策性捐助受贈單位）；超過 10 個時 organizations 只列前 10", 63),
        "organizations_url": string("完整受贈組織名單：本站捐款企業頁", f"{URL}/donors/123", fmt="uri"),
    }
)


def _page(item: str, desc: str) -> dict:
    return obj(
        {
            "meta": ref("Meta"),
            "count": integer("總筆數", 1234),
            "page": integer("目前頁數", 1),
            "page_size": integer("每頁筆數", 20),
            "total_pages": integer("總頁數", 62),
            "next": string("下一頁網址；最後一頁是 null", None, nullable=True, fmt="uri"),
            "previous": string("上一頁網址；第一頁是 null", None, nullable=True, fmt="uri"),
            "results": array(ref(item), desc),
        }
    )


COUNTED = obj({**CODE_LABEL["properties"], "count": integer("組織數", 1234)})

SCHEMAS.update({
    "OrgListResponse": _page("OrgListItem", "組織，有資料的在前、再依近 5 年公開募款由多到少"),
    "OrgDetailResponse": obj({"meta": ref("Meta"), "data": ref("OrgDetail")}),
    "DonorListResponse": _page("DonorListItem", "企業與團體，依近 5 年捐款合計由多到少"),
    "DonorDetailResponse": obj({"meta": ref("Meta"), "data": ref("DonorDetail")}),
    "TaxonomyResponse": obj({
        "meta": ref("Meta"),
        "data": obj({
            "fields": array(obj({**COUNTED["properties"], "subs": array(COUNTED, "小類")}), "服務領域大類"),
            "targets": array(COUNTED, "服務對象"),
        }),
    }),
    "StatsResponse": obj({
        "meta": ref("Meta"),
        "data": obj({
            "organizations": integer("收錄組織數（財政部名冊）", 102093),
            "with_data": integer("有任一種紀錄的組織數", 6726),
            "diamond": integer("鑽石級（揭露層級 4）組織數", 120),
            "with_fundraising": integer("近 5 年有公開募款紀錄的組織數", 2500),
            "since_roc_year": integer("「近 5 年」從民國哪一年起算", 111),
            "penalized_5y": integer("有直接顯示的裁罰（重大或近 5 年一般）的組織數", 300),
            "public_donors": integer("捐款企業與團體數（同 /donors 排行範圍）", 3163),
        }),
    }),
})


def _param(name: str, desc: str, schema: dict, where: str = "query", required: bool = False, example=None) -> dict:
    out = {"name": name, "in": where, "required": required, "description": desc, "schema": schema}
    if example is not None:
        out["example"] = example
    return out


PAGE = _param("page", "頁數（從 1 開始，每頁 20 筆）", {"type": "integer", "minimum": 1, "default": 1})
UBN = _param("ubn", "統一編號（8 碼數字）", {"type": "string", "pattern": r"^\d{8}$"}, "path", True, "52628812")


def _responses(schema: str, *, not_found=False, bad=True, donor=False) -> dict:
    err = {"content": {"application/json": {"schema": ref("Error")}}}
    out = {"200": {"description": "成功", "content": {"application/json": {"schema": ref(schema)}}}}
    if bad:
        out["400"] = {**err, "description": "參數錯誤"}
    if not_found:
        out["404"] = {**err, "description": "查無資料"}
    limits = "每個 IP 每分鐘 60、每天 5,000" + ("，捐款類另計每天 500" if donor else "")
    out["429"] = {**err, "description": f"超過限次（{limits}）；看 Retry-After 標頭幾秒後再試",
                  "headers": {"Retry-After": {"description": "幾秒後再試", "schema": {"type": "integer"}}}}
    out["503"] = {**err, "description": "服務暫時無法使用"}
    return out


def _op(op_id: str, summary: str, desc: str, schema: str, params: list | None = None, **kw) -> dict:
    return {"get": {"operationId": op_id, "summary": summary, "description": desc, "parameters": params or [],
                    "responses": _responses(schema, **kw)}}


PATHS = {
    "/api/v1/orgs": _op(
        "searchOrganizations", "搜尋組織",
        "用名稱、簡稱（例：家扶、世展）或統一編號找組織，每頁 20 筆。",
        "OrgListResponse",
        [
            _param("q", "名稱、簡稱或統一編號（不分台／臺）", {"type": "string", "maxLength": 100}, example="家扶"),
            _param("county", "縣市，例：臺北市（用「臺」）", {"type": "string"}, example="臺北市"),
            _param("category", "領域或服務對象代碼（見 /api/v1/taxonomy）", {"type": "string"}, example="welfare"),
            _param("level", "揭露層級 0～4", {"type": "integer", "minimum": 0, "maximum": 4}, example=4),
            PAGE,
        ],
    ),
    "/api/v1/orgs/{ubn}": _op(
        "getOrganization", "組織基本資料與摘要",
        "基本資料、一句話摘要（同組織頁）、近 5 年公開募款、裁罰筆數、資料日期、本站網址與 Markdown 版網址。",
        "OrgDetailResponse", [UBN], not_found=True,
    ),
    "/api/v1/orgs/{ubn}/fundraising": _op(
        "getOrganizationFundraising", "組織的公開募款",
        "近 5 年公益勸募申報（每年）與勸募活動，加上近 5 年公開募款的組成。",
        "FundraisingResponse", [UBN], not_found=True,
    ),
    "/api/v1/orgs/{ubn}/penalties": _op(
        "getOrganizationPenalties", "組織的裁罰紀錄",
        "組織頁直接顯示的裁罰：任何時期的重大＋近 5 年的一般。輕微的行政手續類不回。只收行政機關的處分，不含刑事案件與法院判決。",
        "PenaltiesResponse", [UBN], not_found=True,
    ),
    "/api/v1/orgs/{ubn}/grants": _op(
        "getOrganizationGrants", "組織的政府補助",
        "近 5 年各機關公開的補（捐）助核定案件。",
        "GrantsResponse", [UBN], not_found=True,
    ),
    "/api/v1/orgs/{ubn}/donors": _op(
        "getOrganizationDonors", "捐給組織的企業與團體",
        "近 5 年具名捐款的企業與團體，依金額由多到少，每頁 20 筆。政府機關不算捐款人，不在裡面。個人捐款人的姓名本站不公開，API 裡也沒有；名稱被清冊遮住的也不列。",
        "OrgDonorsResponse", [UBN, PAGE], not_found=True, donor=True,
    ),
    "/api/v1/donors": _op(
        "searchDonors", "搜尋捐款企業與團體",
        "範圍同本站「捐款企業」排行：近 5 年有捐款的企業與團體（不含政府機關、政策性捐助、名稱被清冊遮住的），依合計由多到少，每頁 20 筆。",
        "DonorListResponse",
        [
            _param("q", "名稱或統一編號", {"type": "string", "maxLength": 100}, example="台積電"),
            _param("kind", "類型：company（企業）、group（團體）", {"type": "string", "enum": list(KINDS)}, example="company"),
            PAGE,
        ],
        donor=True,
    ),
    "/api/v1/donors/{id}": _op(
        "getDonor", "捐款企業或團體",
        "基本資料、近 5 年合計、捐給哪些組織（只回前 10 個，total_orgs 是總數，完整名單看 organizations_url）。"
        "政府機關不算捐款人，編號回 404。已被合併的編號也回 404，error.moved_to 是合併後的編號。",
        "DonorDetailResponse",
        [_param("id", "捐款人編號（從 /api/v1/donors 或本站網址 /donors/<編號> 取得）", {"type": "integer"}, "path", True, 123)],
        not_found=True, donor=True,
    ),
    "/api/v1/taxonomy": _op(
        "getTaxonomy", "領域與服務對象分類", "分類代碼、名稱與各有幾個組織；category 參數用這裡的代碼。",
        "TaxonomyResponse", bad=False,
    ),
    "/api/v1/stats": _op("getStats", "全站統計", "收錄組織數、有資料的組織數、鑽石級、裁罰、捐款企業數。", "StatsResponse", bad=False),
}


def spec() -> dict:
    base = settings.SITE_URL.rstrip("/")
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "非營利檔案 NPOFile 公開 API",
            "version": VERSION,
            "summary": "台灣非營利組織的公開募款、裁罰、政府補助與企業捐款（唯讀）",
            "description": (
                "免申請、免金鑰，全部 GET、回 JSON（UTF-8）。限次：每個 IP 每分鐘 60 次、每天 5,000 次；"
                "捐款類（/orgs/{ubn}/donors、/donors、/donors/{id}）另計每天 500 次。超過回 429 並帶 Retry-After。"
                "不提供整批下載捐款資料；企業捐款明細請看各組織頁與捐款企業頁。v1 的欄位只加不刪；要刪會開 v2 並提前 3 個月在文件頁公告。"
                "個人捐款人與政府機關不在捐款人的 API 裡。引用時請註明「資料來源：非營利檔案 NPOFile」與資料日期，並連回 meta.source_url。"
            ),
            "license": {"name": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/deed.zh-hant"},
        },
        "externalDocs": {"description": "中文文件與範例", "url": f"{base}/developers"},
        "servers": [{"url": base}],
        "paths": PATHS,
        "components": {"schemas": SCHEMAS},
    }
