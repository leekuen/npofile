from news import gifts as news_gifts
from news import services as news_services
from updates import services as updates_services
from rest_framework import serializers

from . import agency_reports, category_api, company_esg, donor_rules, name_search, period, policy_funding, scoring, spending
from . import impact as org_impact
from . import logo as org_logo
from . import mission as org_mission

from .models import (
    AnnualFundraising,
    CareEvaluation,
    ControlYuanCase,
    CourtRegistration,
    Donation,
    DonationCode,
    Donor,
    FinancialYear,
    Grant,
    OrgAlias,
    OrgDocument,
    Organization,
    Penalty,
    Project,
    RegistryEntry,
)

RECENT_DONATIONS = 50
DONOR_DETAIL_DONATIONS = 200


class OrganizationListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display")
    penalty_count_5y = serializers.IntegerField()
    penalty_major_count = serializers.IntegerField()
    tags = serializers.SerializerMethodField()
    latest_revenue = serializers.SerializerMethodField()
    # 標誌縮圖網址（LK-68）；沒有是 null。查詢要先過 orgs.logo.with_logo
    logo_url = serializers.SerializerMethodField()
    # 靠別名找到的才有：結果卡名稱下方的「又稱：家扶」（LK-142）；沒搜尋或名稱本身就含關鍵字是 []
    matched_aliases = serializers.SerializerMethodField()

    class Meta:
        model = Organization
        fields = (
            "ubn", "name", "org_type", "city", "status", "status_label", "disclosure_level", "penalty_count_5y",
            "penalty_major_count", "public_raised_5y", "tags", "latest_revenue", "logo_url", "matched_aliases",
        )

    def get_matched_aliases(self, obj):
        request = self.context.get("request")
        q = name_search.query_of(request.query_params) if request else ""
        if not q:
            return []
        return name_search.matched_aliases([a.name for a in obj.aliases.all()], q, obj.name)

    def get_logo_url(self, obj):
        return org_logo.list_url(obj)

    def get_latest_revenue(self, obj):
        year = getattr(obj, "fin_year", None)
        return {"year": year, "total_revenue": obj.fin_revenue} if year is not None else None

    def get_tags(self, obj):
        return category_api.short_tags(obj)


class AnnualSerializer(serializers.ModelSerializer):
    achievement_rate = serializers.SerializerMethodField()

    class Meta:
        model = AnnualFundraising
        fields = ("year", "raised", "target", "achievement_rate", "source_name", "source_url")

    def get_achievement_rate(self, obj):
        if not obj.target:
            return None
        return round(obj.raised * 100 / obj.target, 1)


class FinancialYearSerializer(serializers.ModelSerializer):
    program_expense_ratio = serializers.IntegerField(read_only=True)

    class Meta:
        model = FinancialYear
        fields = (
            "year", "total_revenue", "contributions", "government_grants", "program_service_revenue",
            "investment_income", "other_revenue", "total_expenses", "program_expenses", "admin_expenses",
            "fundraising_expenses", "surplus", "total_assets", "total_liabilities", "net_assets",
            "program_expense_ratio", "audited", "method", "document_url", "document_title",
        )


class OrgDocumentSerializer(serializers.ModelSerializer):
    kind_label = serializers.SerializerMethodField()

    def get_kind_label(self, obj):
        return "財務報告＋工作報告" if obj.also_report else obj.get_kind_display()  # 合訂本（LK-122）

    class Meta:
        model = OrgDocument
        fields = ("id", "year", "kind", "kind_label", "title", "url", "found_on", "series", "month")


class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = (
            "id", "external_id", "name", "category", "start_date", "end_date", "target", "raised", "permit_no", "authority", "region",
            "result_filed_on", "closed_filed_on", "description", "source_name", "source_url",
            "channel", "monthly_raised", "backers",
            "result_due_on", "result_done", "result_late", "closed_due_on", "closed_done", "closed_late",
        )


class PenaltySerializer(serializers.ModelSerializer):
    # 類別存在資料表（LK-36）：fundraising 公益勸募／labor 勞動法令／environment 環境保護／procurement 政府採購停權／subsidy_stop 社福補助停止（LK-67）／child_welfare 兒少權益（LK-172）／long_term_care 長期照顧（LK-350）／preschool 教保服務（LK-349）
    # 等級（LK-57）：major／general／minor；shown＝組織頁直接顯示（任何時期重大＋近 5 年一般），其餘收在「其他紀錄」
    shown = serializers.SerializerMethodField()

    class Meta:
        model = Penalty
        fields = (
            "id", "decided_on", "authority", "document_no", "content", "fine_text", "reason", "source_name", "source_url",
            "category", "law", "level", "level_note", "shown",
        )

    def get_shown(self, obj):
        if obj.level == Penalty.Level.MAJOR:
            return True
        return obj.level == Penalty.Level.GENERAL and obj.decided_on is not None and obj.decided_on >= scoring.five_years_ago()


class ControlYuanCaseSerializer(serializers.ModelSerializer):
    """監察院案件（LK-173）：管理員核准、上架中的才給。不是裁罰；主詞是監察院、對象是被糾正機關（主管機關）。
    mention＝summary（案由寫到這間機構）｜body（只在案文，前台標「調查報告提及」）。"""

    case_type_label = serializers.CharField(source="get_case_type_display")
    event_category_label = serializers.CharField(source="get_event_category_display")

    class Meta:
        model = ControlYuanCase
        fields = (
            "id", "case_no", "case_type", "case_type_label", "decided_on", "respondent", "event_category",
            "event_category_label", "facility_name", "mention", "pdf_url", "page_url",
        )


class GrantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Grant
        fields = (
            "id", "year", "quarter", "agency", "county", "recipient", "facility", "purpose", "approved_on", "amount",
            "source_name", "source_url",
        )


def distinct_grants(grants):
    """同一筆補助被兩個部會的表都列出來（例：勞發署跟就業安定基金，LK-30 條件確認）時只留一筆：
    名稱＋事項＋核准日＋金額（同一年度）全同、而且來自不同來源的，留先出現的那個來源。
    同一個來源裡全同的兩行是真的兩筆（例：分兩次核定），不合併。"""
    first_source: dict[tuple, str] = {}
    kept = []
    for g in grants:
        key = (g.year, "".join(g.recipient.split()).replace("臺", "台"), "".join(g.purpose.split()), g.approved_on, g.amount)
        src = first_source.setdefault(key, g.source_name)
        if src == g.source_name:
            kept.append(g)
    return kept


class CourtRegistrationSerializer(serializers.ModelSerializer):
    """法院登記公告（LK-31）：法院公開的資料，只有組織層級的欄位（董監事姓名不存，也就不會出現）。"""

    case_label = serializers.CharField(source="get_case_type_display")
    category_label = serializers.CharField(source="get_category_display")

    class Meta:
        model = CourtRegistration
        fields = (
            "id", "posted_on", "registered_on", "court", "case_no", "reg_no", "category", "category_label",
            "case_type", "case_label", "property_total", "change_items", "source_name", "source_url",
        )


class CareEvaluationSerializer(serializers.ModelSerializer):
    """兒少安置機構評鑑（LK-174）：主管機關公告的等第，只當參考資訊（不是裁罰、不影響揭露指數）。
    name 是評鑑名單上的機構名稱（附設機構跟組織名稱不同）。"""

    grade_label = serializers.CharField(source="get_grade_display")

    class Meta:
        model = CareEvaluation
        fields = (
            "year", "name", "grade", "grade_label", "recheck", "recheck_passed", "note", "authority",
            "source_name", "source_url", "file_url",
        )


def court_dissolution(regs: list) -> dict | None:
    """最新一筆是解散或清算終結登記 → 頁首標示用的日期、法院；否則 None。regs 要已照新到舊排好。"""
    latest = regs[0] if regs else None
    if latest is None or latest.case_type not in CourtRegistration.DISSOLVED_TYPES:
        return None
    return {
        "posted_on": latest.posted_on, "registered_on": latest.registered_on, "court": latest.court,
        "case_type": latest.case_type, "case_label": latest.get_case_type_display(), "source_url": latest.source_url,
    }


class DonationSerializer(serializers.ModelSerializer):
    donor_name = serializers.CharField(source="public_donor_name")
    donor_id = serializers.SerializerMethodField()
    donor_kind = serializers.SerializerMethodField()

    purpose = serializers.SerializerMethodField()

    class Meta:
        model = Donation
        fields = ("id", "donor_name", "donor_id", "donor_kind", "amount", "amount_note", "donated_on", "year", "month_only", "purpose",
                  "source_name", "source_url")

    def get_purpose(self, obj):
        return donor_rules.clean_purpose(obj.purpose)

    def get_donor_id(self, obj):
        return obj.donor_id if obj.donor_id and obj.donor.is_public else None

    def get_donor_kind(self, obj):
        if donor_rules.has_account_number(obj.donor.name if obj.donor_id else obj.donor_name):
            return None  # 顯示成「匿名」的列不掛類型（LK-286）
        return obj.donor.kind if obj.donor_id else ("individual" if obj.donor_name.strip() else None)


class RegistryEntrySerializer(serializers.ModelSerializer):
    """主管機關名冊（LK-32）：全是政府公開資料；名冊上的個人姓名與聯絡方式本來就沒存。"""

    class Meta:
        model = RegistryEntry
        fields = (
            "authority", "registry_name", "permit_no", "founded_on", "registered_assets", "status",
            "service_targets", "business_category", "religion", "registration", "group_type", "data_date", "source_name",
            "source_url",
        )


class DonationCodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = DonationCode
        fields = ("code", "short_name", "source_name", "source_url")


class OrganizationDetailSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display")
    penalty_count_5y = serializers.IntegerField()
    penalty_major_count = serializers.IntegerField()
    levels = serializers.SerializerMethodField()
    public_raised = serializers.SerializerMethodField()
    annual_records = AnnualSerializer(many=True)
    financials = FinancialYearSerializer(many=True)
    documents = OrgDocumentSerializer(many=True)
    projects = ProjectSerializer(many=True)
    penalties = PenaltySerializer(many=True)
    # 監察院案件（LK-173）：只給已上架的（views 預先載入時就篩好）；不算進裁罰筆數與分級
    control_yuan_cases = ControlYuanCaseSerializer(many=True)
    grants = serializers.SerializerMethodField()
    donation_trend = serializers.SerializerMethodField()
    court_registrations = CourtRegistrationSerializer(many=True)
    court_dissolution = serializers.SerializerMethodField()
    # 兒少安置機構評鑑（LK-174）：新到舊；沒有是空陣列
    care_evaluations = CareEvaluationSerializer(many=True)
    registries = RegistryEntrySerializer(source="registry_entries", many=True)
    donation_codes = serializers.SerializerMethodField()
    donations = serializers.SerializerMethodField()
    corporate_donors = serializers.SerializerMethodField()
    individual_donations = serializers.SerializerMethodField()
    # 政府機關給的錢（LK-335）：不算捐款人、不在 corporate_donors 裡，只給筆數與合計；沒有是 null
    agency_donations = serializers.SerializerMethodField()
    masked_donations = serializers.SerializerMethodField()
    donor_summary = serializers.SerializerMethodField()
    annual_donor_lists = serializers.SerializerMethodField()
    # 給搜尋引擎收錄嗎（LK-305）：False 時前台組織頁加 noindex；只有薄頁是 False（scoring.thin_org_q，同網站地圖）
    indexable = serializers.SerializerMethodField()
    since_roc_year = serializers.SerializerMethodField()
    categories = serializers.SerializerMethodField()
    spending = serializers.SerializerMethodField()
    mission = serializers.SerializerMethodField()
    # 做了什麼（LK-59）：官網整理、管理員核准的服務計畫與成果數字；沒有是 null
    impact = serializers.SerializerMethodField()
    partners = serializers.SerializerMethodField()
    # 近期新聞（LK-55）：依名稱自動比對的媒體報導，只有標題、媒體、日期、連結
    news = serializers.SerializerMethodField()
    # 新聞提到的捐贈（LK-116）：AI 從新聞標題與前言整理，自成一類、不併進捐款金額；每筆附媒體名稱與原文連結
    news_gifts = serializers.SerializerMethodField()
    # 政治人物以政治獻金捐贈（LK-226）：監察院賸餘政治獻金會計報告書的公益捐贈，自成一類、不併進捐款金額與趨勢圖
    fund_gifts = serializers.SerializerMethodField()
    agency_reports = serializers.SerializerMethodField()
    # 近期動態（LK-69）：官網上的社群帳號與近 12 個月的官網文章標題；都沒有是 null
    updates = serializers.SerializerMethodField()
    # 標誌（LK-68）：{url, width, height, page_url, manual}；沒有、下架、不再抓取是 null
    logo = serializers.SerializerMethodField()
    # 組織自己上傳的活動照片（LK-70）：只有圖、說明、攝影者；誰上傳與授權聲明紀錄不出現
    photos = serializers.SerializerMethodField()
    # 官網無法自動讀取（LK-146）："blocked"（擋自動讀取）、"unreachable"（連不上）、讀得到或沒爬過是空字串。
    # 只給檢核表多一行提示句；日期與技術細節只在後台。不影響層級。
    site_unreadable = serializers.SerializerMethodField()
    # 官網疑似換人、等管理員決定的先給空字串（LK-317）；為什麼是空的只在後台看得到
    website = serializers.SerializerMethodField()
    donate_url = serializers.SerializerMethodField()
    # 常用簡稱（LK-302）：組織頁標題、摘要、問答與 JSON-LD 用，讓用簡稱問 AI 的人對得到這頁。
    # 跟搜尋結果卡的「又稱」同一份資料（原本就公開）；申請時的舊名稱不算簡稱、不列。
    aliases = serializers.SerializerMethodField()

    class Meta:
        model = Organization
        fields = (
            "ubn", "name", "org_type", "representative", "registered_address", "contact_address", "phone",
            "website", "donate_url", "city", "purposes", "status", "status_label", "source_links", "disclosure_level",
            "penalty_count_5y", "penalty_major_count", "levels", "public_raised", "annual_records", "financials", "documents", "projects",
            "penalties", "control_yuan_cases", "grants", "court_registrations", "court_dissolution", "care_evaluations", "registries", "donation_codes", "donation_trend", "donations",
            "corporate_donors", "individual_donations", "agency_donations", "masked_donations", "donor_summary", "annual_donor_lists", "since_roc_year", "categories",
            "spending", "mission", "impact", "partners", "news", "news_gifts", "fund_gifts", "agency_reports", "updates", "logo", "photos", "site_unreadable", "aliases", "wikidata_qid", "updated_at", "has_data",
            "indexable",
        )

    def get_grants(self, obj):
        return GrantSerializer(distinct_grants(obj.grants.all()), many=True).data

    def get_donation_trend(self, obj):
        return scoring.donation_trend(
            list(obj.annual_records.all()), list(obj.projects.all()), distinct_grants(obj.grants.all())
        )
    def get_spending(self, obj):
        return [y.as_dict() for y in spending.by_year(obj)]

    def get_court_dissolution(self, obj):
        return court_dissolution(list(obj.court_registrations.all()))

    def get_levels(self, obj):
        # 組織頁的補助已預先載入近 5 年那幾筆，直接用，不再查一次
        return scoring.levels(obj, grants=list(obj.grants.all()))

    def get_public_raised(self, obj):
        return scoring.public_raised(list(obj.annual_records.all()), list(obj.projects.all()))

    def get_donations(self, obj):
        qs = donor_rules.recent_first(donor_rules.listed_donations(obj.donations.select_related("donor")))[:RECENT_DONATIONS]
        return DonationSerializer(qs, many=True).data

    def get_corporate_donors(self, obj):
        return donor_rules.corporate_ranking(obj)

    def get_individual_donations(self, obj):
        return donor_rules.individual_donations(obj, donor_rules.org_summary(obj))

    def get_agency_donations(self, obj):
        return donor_rules.agency_donations(obj)

    def get_masked_donations(self, obj):
        return donor_rules.masked_donations(obj)

    def get_donor_summary(self, obj):
        return donor_rules.org_summary(obj)

    def get_annual_donor_lists(self, obj):
        """官網公開的年度捐贈名單清冊（LK-48）：財務與年報分頁列出，掃描檔標「尚未讀取」。原始解析紀錄只在後台。"""
        return [
            {"year": x.year, "direction": x.direction, "direction_label": x.get_direction_display(), "title": x.title,
             "url": x.url, "scanned": x.scanned, "kept_rows": x.kept_rows}
            for x in obj.annual_donor_lists.filter(period.annual_q()).order_by("-year", "direction", "title")
        ]

    def get_donation_codes(self, obj):
        # 用統編對（讀的時候才對）：清單沒變、組織後來才進財政部名冊也對得到
        return DonationCodeSerializer(DonationCode.objects.filter(ubn=obj.ubn).order_by("code"), many=True).data

    def get_impact(self, obj):
        return org_impact.for_org(obj)

    def get_partners(self, obj):
        return donor_rules.org_partners(obj)

    def get_logo(self, obj):
        return org_logo.for_org(obj)

    def get_photos(self, obj):
        from .media import photos_for

        return photos_for(obj)

    def get_aliases(self, obj):
        names = []
        for a in obj.aliases.all():  # 已預先載入；排序同 OrgAlias.Meta（建立順序）
            if a.source == OrgAlias.Source.FORMER_NAME or a.name == obj.name or a.name in names:
                continue
            names.append(a.name)
        return names

    def get_website(self, obj):
        from crawling import site_watch  # crawling 依賴 orgs，這裡晚一點才載入

        return site_watch.public_website(obj)

    def get_donate_url(self, obj):
        from crawling import site_watch

        return site_watch.public_donate_url(obj)

    def get_site_unreadable(self, obj):
        if not self.get_website(obj):
            return ""
        from crawling.models import OrgSiteCheck  # crawling 依賴 orgs，這裡晚一點才載入

        return OrgSiteCheck.objects.filter(ubn=obj.ubn).values_list("unreadable", flat=True).first() or ""

    def get_mission(self, obj):
        """組織理念（LK-54）：官網抓到的要管理員核准才有；優先順序見 orgs/mission.py。"""
        return org_mission.for_org(obj)

    def get_news(self, obj):
        return news_services.for_org(obj)

    def get_news_gifts(self, obj):
        return news_gifts.for_org(obj)

    def get_fund_gifts(self, obj):
        from politicians import funds  # politicians 會 import orgs.models，放這裡避免循環

        return funds.for_org(obj)

    def get_agency_reports(self, obj):
        return agency_reports.for_org(obj)

    def get_updates(self, obj):
        return updates_services.for_org(obj)

    def get_indexable(self, obj):
        return not Organization.objects.filter(pk=obj.pk).filter(scoring.thin_org_q()).exists()

    def get_since_roc_year(self, obj):
        return period.since_roc_year()

    def get_categories(self, obj):
        return category_api.org_categories(obj)


class DonorListSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display")
    total = serializers.IntegerField()
    org_count = serializers.IntegerField()
    donation_count = serializers.IntegerField()
    active_year_count = serializers.IntegerField()
    last_donated_on = serializers.DateField(allow_null=True)

    class Meta:
        model = Donor
        fields = (
            "id", "name", "kind", "kind_label", "ubn", "total", "org_count", "donation_count", "active_year_count", "last_donated_on",
        )


class DonorDonationSerializer(serializers.ModelSerializer):
    org_ubn = serializers.CharField(source="organization.ubn")
    org_name = serializers.CharField(source="organization.name")
    project_name = serializers.CharField(source="project.name", default="")
    # 捐給政策性捐助受贈單位（信用保證基金等）的：前台標「政策性捐助」，不算進總額（LK-144）
    policy = serializers.BooleanField(source="organization.policy_funding")

    purpose = serializers.SerializerMethodField()

    class Meta:
        model = Donation
        fields = ("id", "donated_on", "year", "month_only", "amount", "amount_note", "purpose", "org_ubn", "org_name", "project_name",
                  "source_name", "source_url", "policy")

    def get_purpose(self, obj):
        return donor_rules.clean_purpose(obj.purpose)


class DonorDetailSerializer(DonorListSerializer):
    organizations = serializers.SerializerMethodField()
    donations = serializers.SerializerMethodField()
    fields_breakdown = serializers.SerializerMethodField()
    overview = serializers.SerializerMethodField()
    esg = serializers.SerializerMethodField()
    disasters = serializers.SerializerMethodField()
    partner_orgs = serializers.SerializerMethodField()
    # 新聞提到的捐贈（LK-116）：不算進捐款總額與排名
    news_gifts = serializers.SerializerMethodField()
    # 政策性捐助（LK-144）：不算在 total、overview、fields_breakdown 裡，另外寫出金額；沒有是 null
    policy = serializers.SerializerMethodField()
    # 給搜尋引擎收錄嗎（LK-305）：False 時前台捐款企業頁加 noindex；口徑同網站地圖（donor_rules.indexable_q）
    indexable = serializers.SerializerMethodField()

    class Meta(DonorListSerializer.Meta):
        fields = DonorListSerializer.Meta.fields + (
            "registered_name", "representative", "capital", "address", "organizations", "donations", "fields_breakdown",
            "overview", "esg", "disasters", "partner_orgs", "news_gifts", "policy", "indexable",
        )

    def get_indexable(self, obj):
        return donor_rules.is_indexable(obj)

    def get_policy(self, obj):
        count = getattr(obj, "policy_count", 0)
        if not count:
            return None
        return {"total": obj.policy_total, "count": count, "label": policy_funding.LABEL}

    def get_disasters(self, obj):
        """災害捐款（LK-113）：捐進政府賑災專戶的錢，不併進 total、overview（見 donor_rules.donor_disasters）。"""
        return donor_rules.donor_disasters(obj)

    def get_partner_orgs(self, obj):
        return donor_rules.donor_partner_orgs(obj)

    def get_news_gifts(self, obj):
        return news_gifts.for_donor(obj)

    def get_esg(self, obj):
        """上市櫃公司 ESG（LK-39）：只有對到的企業才有，只給最新一個報告年度；沒填的欄位是 null／空字串。"""
        if obj.kind != Donor.Kind.COMPANY:
            return None
        esg = company_esg.latest_for(obj)
        if esg is None:
            return None

        def num(v):
            return float(v) if v is not None else None

        return {
            "market": esg.market, "market_label": esg.get_market_display(), "code": esg.code,
            "name": esg.name, "short_name": esg.short_name, "website": esg.website,
            "report_year": esg.report_year, "published_on": esg.published_on,
            "scope1": num(esg.scope1), "scope1_verified": esg.scope1_verified,
            "scope2": num(esg.scope2), "scope2_verified": esg.scope2_verified,
            "scope3": num(esg.scope3), "scope3_verified": esg.scope3_verified,
            "renewable_ratio": num(esg.renewable_ratio), "female_manager_ratio": num(esg.female_manager_ratio),
            "salary_median": esg.salary_median,
            "climate_governance": esg.climate_governance, "climate_strategy": esg.climate_strategy,
            "climate_actions": esg.climate_actions, "transition_plan": esg.transition_plan,
            "climate_targets": esg.climate_targets,
            "source_name": esg.source_name, "source_url": esg.source_url,
        }

    def get_overview(self, obj):
        """捐款概況（LK-38）：同類排名、持續支持年度、最近一次、單筆最大、近 5 年年度趨勢。"""
        return donor_rules.donor_overview(obj)

    def get_fields_breakdown(self, obj):
        return category_api.donor_field_breakdown(obj)

    def get_organizations(self, obj):
        return donor_rules.donor_by_org(obj)

    def get_donations(self, obj):
        qs = donor_rules.recent_first(obj.donations.filter(period.donation_q()).select_related("organization", "project"))
        return DonorDonationSerializer(qs[:DONOR_DETAIL_DONATIONS], many=True).data
