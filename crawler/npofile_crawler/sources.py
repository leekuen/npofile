"""來源登記表：後端只透過這裡認識有哪些來源。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass

from . import (bank_gifts, care_evaluations, child_welfare, control_yuan, corporate_gifts, donor_list_urls, environment, fia, fia_business, five_ten, five_ten_agencies, five_ten_reports, grants, impact, judicial, labor, local_groups, local_permits, logo, long_term_care, mission,
               moe_foundations, mohw, monthly_statements, orgsite, partners, preschool, procurement, registries, relief, subsidy_stop, swft, tpe_foundations, twnpos, violations, wabay, websites,
               worldvision)
from .http import PoliteClient
from .items import Item


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    url: str
    official: bool
    fetch: Callable[[PoliteClient, int | None], Iterator[Item]]
    description: str = ""
    # 寫進資料時掛的來源名稱；同一個網站的不同抓法共用一個，才不會把同一個專案存成兩份
    data_name: str = ""
    # fetch 另外收哪些參數（後端依設定給值）：threshold＝清冊個人門檻、since_roc＝只收這個民國年度起、
    # plan＝記住抓到哪裡的 mohw.ActivityPlan（後端用資料庫版本）、revisit＝要回頭再看的專案編號、orgs＝（統編, 名稱）名冊、
    # orgs_city＝（統編, 名稱, 所在縣市）名冊、seen_regs＝已存過的法院登記公告編號、floor_reached＝法院登記公告回補完了沒、listed＝列表讀到幾筆（[0]，給 crawl 判斷網站改版）、
    # targets＝要爬的（統編, 官網）、extractor＝讀報告數字的 financials.ClaudeExtractor（沒設金鑰是 None）、seen_docs＝已讀過數字的檔案網址
    # have＝已經收過的財報編號（不再下載）、have_hashes＝已收過的清冊檔內容雜湊（payload sha256，LK-236）、labor_docs＝別的勞動來源已收過的處分字號（同一張處分不收兩次）
    # skipped＝讀不到、略過的檔的原因（list，寫進執行紀錄的備註，LK-109）
    # mission_raw＝主管機關名冊的宗旨（LK-65）、mission_targets＝要找成立宗旨的（統編, 名稱, 官網）、summarizer＝整理介紹的 mission.ClaudeSummarizer／ClaudeCodeSummarizer（都沒設是 None）、
    # mission_seen＝{統編: 上次抓到的宗旨原文雜湊}（沒變就不再送審）
    # logo_targets＝要找標誌的（統編, 名稱, 官網）（LK-68）、workers＝同時找幾個網站（LK-121）
    # website_needed＝還沒有能爬的官網的統編（LK-121）
    # impact_targets／impact_extractor／impact_seen／impact_counts／mohw_probe＝官網服務與成果（LK-59），意思同上，見 impact.fetch
    # partner_targets／partner_extractor／partner_seen／partner_resolver／partner_counts／partner_gcis＝年報與官網的企業夥伴（LK-115），見 partners.fetch
    # agency_orgs＝站上組織缺哪些欄位（LK-270）、report_orgs＝站上組織的名稱（LK-271）、unmatched＝站上沒有的機構（寫進執行紀錄的備註），見 five_ten_agencies、five_ten_reports
    # moenv_api_key＝環境部開放資料 API 金鑰、since_date＝上次成功抓取往前推的日期（只抓新的）
    # stats＝這次抓取的統計（control_yuan.Stats，寫進執行紀錄的備註；LK-173）
    # bank_pages＝後台啟用的銀行揭露頁（LK-112）、bank_reader＝讀不成表格時用的 bank_gifts.ClaudeCodeReader（沒設是 None）、bank_stats＝每家讀到／丟掉幾筆
    options: tuple[str, ...] = ()
    # 解析規則的版本（LK-74）：payload 的 parser 比這個小的報告，「have」不算已收過，下次會重新下載、重新解析
    parser_version: int = 0
    # 統編不在組織資料庫的資料不存（例：挖貝上公司提的商品集資），不進審核清單
    known_orgs_only: bool = False
    # 先審核的來源：同一筆（同編號）核准過之後，數字更新直接上架，不再每天進審核清單
    update_approved: bool = False
    # 整份重新下載的年更資料（LK-32）：「crawl all」距上次成功不到這麼多天就略過（0＝每次都跑）；指名跑不受限
    every_days: int = 0
    # 要設了這個設定（環境變數）才跑得動：沒設時「crawl all」略過、不當成失敗；指名跑會失敗並寫明原因（LK-36）
    requires_setting: str = ""
    # 有自己的排程（例：每週一次的官網成立宗旨，LK-54）：「crawl all」一律略過，只有指名跑才跑
    own_schedule: bool = False
    # 一律先待審核（LK-173 監察院案件）：後台「自動上架」打勾也照樣進審核清單，管理員核准才上架
    always_review: bool = False

    @property
    def record_name(self) -> str:
        return self.data_name or self.name


SOURCES = {
    s.key: s
    for s in (
        Source("fia", fia.SOURCE_NAME, fia.SOURCE_URL, True, fia.fetch, "政府公開資料：組織名冊"),
        # LK-62：有營業稅籍的財團法人、社團法人不在上面的非營利名冊；整份約 66 MB 壓縮檔，一週重抓一次就夠
        Source("fia_business", fia_business.SOURCE_NAME, fia_business.SOURCE_PAGE, True, fia_business.fetch,
               "政府公開資料：財政部營業人名冊裡名稱有「財團法人／社團法人」的（例：國巨基金會、中鋼集團教育基金會），"
               "補進非營利名冊沒有的組織；分支（有總機構統編）、附設單位、營業部與門市、個人獨資不收；"
               "統編已在站上、或站上已有同名組織（同一個組織的另一個統編）的不收；已建過的不再更新；每 7 天整份重抓一次",
               options=("orgs",), every_days=7),
        Source("mohw", mohw.SOURCE_NAME, mohw.BASE + "/app39/", True, mohw.fetch,
               "政府公開資料：團體基本資料、歷年募款、近五年裁處", options=("since_roc",)),
        Source("mohw_activities", "衛生福利部公益勸募管理系統（勸募活動與捐贈人清冊）", mohw.BASE + "/app39/",
               True, mohw.fetch_activities,
               "政府公開資料：近 5 年的勸募活動與捐贈人清冊，每次接著上次的進度、只抓新的與有變動的；"
               "「每次最多抓幾筆」算的是活動數",
               data_name=mohw.SOURCE_NAME, options=("threshold", "since_roc", "plan")),
        Source("mohw_violations", "衛生福利部公益勸募管理系統（違規公告，全部年度）", mohw.BASE + "/app39/violation/violationIndex",
               True, violations.fetch,
               "政府公開資料：所有年度的裁處（團體頁只列近五年）；「每次最多抓幾筆」算的是公告筆數",
               data_name=mohw.SOURCE_NAME, options=("since_roc",)),
        # LK-170：只在一個縣市辦的勸募由地方政府許可，衛福部系統沒有；先接臺北市（六都盤點見 tickets/LK-170）
        Source("tpe_permits", local_permits.TPE_SOURCE_NAME, local_permits.TPE_PAST_LIST, True, local_permits.fetch_taipei,
               "政府公開資料：臺北市政府社會局「歷年度許可案件」每年一份統計表（PDF）與「本年度許可案件」一案一頁；"
               "近 5 年核准的活動（含早一年核准、跨進近 5 年的），許可文號、期間、實籌款、成果／結案備查；"
               "表上只有名稱，對組織時名稱可省略法人類別但要唯一，對不上的進審核清單（統編空白）；"
               "實籌款 0 或空白存成「未提供」，不算進近 5 年公開募款；跟衛福部同組織、同期間、同名的活動只留衛福部那筆",
               options=("since_roc", "orgs")),
        Source("wabay", wabay.SOURCE_NAME, wabay.BASE + "/projects", False, wabay.fetch,
               "群眾集資平台：非營利組織在挖貝提的集資專案（依提案者統編對組織；只收收錄的組織）；"
               "每天抓進行中的專案，結束後 14 天內再回頭看；不影響揭露指數",
               options=("revisit", "skipped"), known_orgs_only=True, update_approved=True),
        Source("mohw_grants", grants.MOHW.name, grants.DATASET_PAGE.format(id=grants.MOHW.id), True, grants.fetch_mohw,
               "政府公開資料：衛福部（含社家署、健保署、疾管署等）每季公開的補(捐)助核定案件；"
               "近 5 年每年取最新一季的累計表，受補助對象名稱跟組織名稱完全相同才收（「某某附設某某」算給上層法人）",
               options=("since_roc", "orgs")),
        Source("esf_grants", grants.ESF.name, grants.DATASET_PAGE.format(id=grants.ESF.id), True, grants.fetch_esf,
               "政府公開資料：勞動部就業安定基金（多元就業開發方案、職業訓練、身障就業等）每季公開的補(捐)助核定案件；"
               "近 5 年每年取最新一季的累計表，對組織的規則同衛福部補助",
               options=("since_roc", "orgs")),
        # LK-30：更多部會，規則都同衛福部補助
        *(
            Source(key, spec.name, grants.DATASET_PAGE.format(id=spec.id), True, grants.fetcher(spec),
                   f"政府公開資料：{what}每季公開的補(捐)助核定案件；近 5 年每年取最新一季的累計表，對組織的規則同衛福部補助",
                   options=("since_roc", "orgs"))
            for key, spec, what in (
                ("k12ea_grants", grants.K12EA, "教育部國民及學前教育署"),
                ("wda_grants", grants.WDA, "勞動部勞動力發展署及所屬分署（公務預算與特別預算；寫「對個人」的列不收）"),
                ("nidf_grants", grants.NIDF, "新住民發展基金（內政部移民署）對個人及團體"),
                ("oac_grants", grants.OAC, "海洋委員會（含海巡署、海保署等所屬；111、112 年只公開 PDF，讀不到）"),
                ("mdf_grants", grants.MDF, "醫療發展基金（衛福部；基金預算，跟衛福部主管公務預算的表是不同的錢）"),
            )
        ),
        # LK-108：整份一張表、每列自帶年度的資料集（不是每季累計表）
        *(
            Source(key, spec.name, grants.DATASET_PAGE.format(id=spec.id), True, grants.fetcher(spec),
                   f"政府公開資料：{what}；近 5 年的列，對組織的規則同衛福部補助",
                   options=("since_roc", "orgs"))
            for key, spec, what in (
                ("moc_grants", grants.MOC, "文化部及所屬館所的獎補助已結案核銷案件（金額是核定金額；申請者是個人的不收）"),
                ("hakka_grants", grants.HAKKA, "客家委員會對民間團體的補(捐)助（資料集只放今年度，每季更新）"),
                ("wra_grants", grants.WRA, "經濟部水利署對民間團體辦理水利宣導活動或研討會的捐助（有統一編號，統編在站上就直接對組織；資料集只放今年度）"),
            )
        ),
        # LK-117：地方政府的補助（同一套欄位，盤點與不接的理由見 tickets/LK-117）、衛福部公益彩券回饋金核定表
        *(
            Source(key, spec.name, grants.DATASET_PAGE.format(id=spec.id), True, grants.fetcher(spec),
                   f"政府公開資料：{what}；近 5 年，對組織的規則同衛福部補助",
                   options=("since_roc", "orgs"))
            for key, spec, what in (
                ("tpe_env_grants", grants.TPE_ENV, "臺北市政府環境教育基金對民間團體環境教育計畫的補(捐)助（每年一份）"),
                ("tpe_mil_grants", grants.TPE_MIL, "臺北市政府兵役局補助民間團體經費（一份表、110 年起）"),
                ("tnn_tour_grants", grants.TNN_TOUR, "臺南市政府觀光旅遊局對民間團體補(捐)助（每年一份，金額千元換成元）"),
                ("tnn_env_grants", grants.TNN_ENV, "臺南市政府環境保護局對民間團體補(捐)助（每年一份）"),
                ("tao_tour_grants", grants.TAO_TOUR, "桃園市政府觀光旅遊局對民間團體補(捐)助（每年一份）"),
            )
        ),
        Source("lottery_grants", grants.LOTTERY_NAME, grants.LOTTERY_PAGE, True, grants.fetch_lottery,
               "政府公開資料：衛福部公益彩券回饋金申請補助核定表（全國性，PDF；每年核定後加一行檔案網址）；"
               "核定經常＋核定資本為 0（沒通過）的不收，申請單位名稱對組織的規則同衛福部補助",
               options=("since_roc", "orgs")),
        *(
            Source(spec.key, spec.source_name, labor.DATASET_PAGE.format(id=spec.dataset), True, labor.fetcher(spec),
                   f"政府公開資料：{spec.county}依勞動基準法第 80-1 條公布的違反事業單位（每月更新的總表）；"
                   "只收名稱像非營利組織或對得上站上組織的處分，負責人姓名不存；"
                   "名稱像非營利組織但對不上的，進審核清單（統編空白）等管理員指定組織或退回",
                   options=("orgs", "labor_docs"))
            for spec in labor.SPECS
        ),
        # LK-37：勞動部全國系統（22 縣市＋勞動部所屬機關、10 部勞動法規）；地方每月上傳，整份重抓一個月一次就夠
        Source(labor.MOL_KEY, labor.MOL_SOURCE_NAME, labor.MOL_SITE, True, labor.fetch_mol,
               "政府公開資料：勞動部彙整全國各縣市與勞動部所屬機關公布的違反勞動法令事業單位（勞基法、性平法、職安法、"
               "就服法、勞退條例、職災保險法等）；按名稱關鍵字（財團法人、社團法人、基金會、協會、學會等）下載全部年度，"
               "只收名稱像非營利組織或對得上站上組織的處分；名稱裡的負責人姓名切掉不存；"
               "名稱像非營利組織但對不上的，進審核清單（統編空白）等管理員指定組織或退回；"
               "臺北市總表已收過的處分字號不重複收；每 30 天整份重抓一次",
               options=("orgs", "labor_docs"), every_days=30),
        Source("moenv_penalties", environment.SOURCE_NAME, environment.DATASET_PAGE, True, environment.fetch,
               "政府公開資料：各縣市環保局與環境部對列管事業的污染源裁處（每天更新）；用統一編號對組織，只收站上已有的組織，"
               "不進審核清單；第一次全部回補，之後每天只抓上次以來新匯入的。違規人名稱與地址不存。要設 MOENV_API_KEY 才會跑",
               options=("orgs", "moenv_api_key", "since_date", "listed"), known_orgs_only=True,
               requires_setting="MOENV_API_KEY"),
        Source("pcc_debarment", procurement.SOURCE_NAME, procurement.DATASET_PAGE, True, procurement.fetch,
               "政府公開資料：工程會公告中的拒絕往來廠商（政府採購法第 101 條停權，每天整份讀一次）；用統一編號對組織，"
               "只收站上已有的組織，不進審核清單；到期從名單消失的照樣保留。負責人、身分證、聯絡人與地址不存",
               options=("orgs", "listed"), known_orgs_only=True),
        # LK-67：衛福部社福人員勞動申訴平臺的違規停止補助名單（量很少，含過期約 7 筆）
        Source(subsidy_stop.KEY, subsidy_stop.SOURCE_NAME, subsidy_stop.INDEX_URL, True, subsidy_stop.fetch,
               "政府公開資料：受衛福部補助的單位薪資未全額給付或薪資回捐，查獲屬實後停止補助並公布名稱；"
               "停補期間已過的也收（內容寫停止補助期間）。只收名稱像非營利組織或對得上站上組織的；"
               "名稱像非營利組織但對不上的，進審核清單（統編空白）等管理員指定組織或退回；每 30 天整份重抓一次",
               options=("orgs", "listed"), every_days=30),
        # LK-172：社家署兒少法裁罰專區（縣市政府依兒少權益法處分的兒少福利機構；人名不存）
        Source(child_welfare.KEY, child_welfare.SOURCE_NAME, child_welfare.LIST_PAGE, True, child_welfare.fetch,
               "政府公開資料：各縣市政府依兒童及少年福利與權益保障法處分兒少福利機構（安置機構、育幼院、托嬰中心等），"
               "登錄在衛福部社家署兒少權益保障資訊網的裁罰專區；只收對象是機構的，行為人（個人）不收，"
               "機構欄寫的是個人姓名（未立案收托）的整筆不收；負責人、行為人姓名不存，事實摘要裡的姓名換成○○○。"
               "附設機構歸母法人；對不上組織的進審核清單（統編空白）等管理員指定組織或退回。"
               "每天只讀列表第 1 頁、沒讀過的詳情（第一次整份回補）；「每次最多抓幾筆」算的是詳情頁數",
               options=("orgs", "have", "listed", "skipped")),
        # LK-350：衛福部彙整的長照機構裁處名冊（地方政府依長期照顧服務法裁處；負責人姓名不存）
        Source(long_term_care.KEY, long_term_care.SOURCE_NAME, long_term_care.NOTICE_URL, True, long_term_care.fetch,
               "政府公開資料：各縣市政府依長期照顧服務法第 47 條、第 47 條之 1 裁處並公布名稱的長照機構，衛福部彙整成一份 PDF 名冊，"
               "每次從公告頁找最新的檔。附設機構歸母法人；只收對得上站上組織的，名稱像非營利組織但對不上的"
               "進審核清單（統編空白）等管理員指定組織或退回，公司、個人經營與未立案的不收。負責人姓名不存，"
               "機構名稱與事由裡的同一個姓名換成○○○。版面認不得時整份不收、執行紀錄記失敗；每 7 天整份重讀一次",
               options=("orgs", "listed"), every_days=7),
        # LK-349：教育部彙整的幼兒園、教保服務中心裁罰（地方政府處分；負責人、行為人姓名不存）
        Source(preschool.KEY, preschool.SOURCE_NAME, preschool.SEARCH_URL, True, preschool.fetch,
               "政府公開資料：各縣市政府依幼兒教育及照顧法、教保服務人員條例處分的幼兒園與教保服務中心，由教育部彙整。"
               "用基金會、法人、協會、非營利、委託 5 個關鍵字查園名，只收罰機構的，罰老師、保育員個人的不收，姓名不存。"
               "用處分當時的園名對組織：園所在站上有頁面的掛園所，沒有的掛當時的承辦法人；對不上的進審核清單（統編空白）"
               "等管理員指定組織或退回。列表看不出哪家有新處分，所以每 7 天整份重讀一次；「每次最多抓幾筆」算的是讀幾家園所",
               options=("orgs", "listed"), every_days=7),
        # LK-174：兒少安置機構評鑑等第只當參考資訊（不是裁罰、不進揭露指數）；評鑑約 3 年一次，每 30 天查一次有沒有新年度
        Source(care_evaluations.KEY, care_evaluations.SOURCE_NAME, care_evaluations.SITE + "/lp-18-1.html", True,
               care_evaluations.fetch,
               "政府公開資料：衛福部兒少安置及教養機構評鑑等第（優、甲、乙、丙、丁）。107 年度讀開放資料 CSV，"
               "111 年度起讀衛福部公告的結果一覽表 PDF（每次看公告列表前 10 頁，有新年度的結果公告就一起讀）。"
               "機構名稱跟組織名稱完全相同、或「某某附設」的某某跟組織名稱完全相同才對到組織；"
               "對不上的照存（組織空白），在後台「兒少安置機構評鑑」指定組織。不影響揭露指數；每 30 天整份重抓一次",
               options=("orgs", "listed"), every_days=30),
        Source("judicial", judicial.SOURCE_NAME, judicial.LIST_PAGE, True, judicial.fetch,
               "政府公開資料：司法院每天公告的社團法人、財團法人設立、變更、解散、清算登記（108-12-09 起全部保留）；"
               "法人名稱跟組織名稱完全相同且唯一才連（同名的用法院所在縣市挑），對不到的記下不顯示、後台可手動指定；"
               "董事、監察人姓名不存；不改財政部名冊的營運狀態。第一次會回補全部，之後每天只抓新的；「每次最多抓幾筆」算的是公告筆數",
               options=("orgs_city", "seen_regs", "floor_reached", "listed")),
        # LK-49：企業依法公開的捐贈（受贈者對不到組織、捐給政黨的進審核清單，只在後台）
        Source("mops_donations", corporate_gifts.MOPS_SOURCE_NAME, corporate_gifts.MOPS_PAGE, True, corporate_gifts.fetch_mops,
               "政府公開資料：上市櫃公司在公開資訊觀測站發布的捐贈重大訊息（董事會通過對關係人的捐贈、對非關係人的重大捐贈），"
               "逐日讀當天全部公司的重大訊息、挑出捐贈公告；第一次回補近 5 年，之後每天只讀上次讀完以來的幾個月。"
               "受贈對象名稱跟組織完全相同且唯一才上架，對不到的進審核清單等管理員指定組織；金額寫成範圍的照原文顯示、不算進加總。"
               "查太快會被擋，每天間隔約 5 秒；「每次最多抓幾筆」算的是天數",
               options=("since_roc", "orgs", "since_date", "listed")),
        Source("insurer_donations", corporate_gifts.INS_SOURCE_NAME, corporate_gifts.INS_INDEX, True, corporate_gifts.fetch_insurers,
               "政府公開資料：保險業公開資訊觀測站上每家壽險、產險公司依資訊公開管理辦法公開的「對政黨、利害關係人及公益團體所為之捐贈情形」，"
               "近 5 年逐筆（受贈團體、日期、金額）；公司清單每次從該站下拉選單讀。受贈團體對不到組織的、捐給政黨的進審核清單，前台不出現；"
               "「每次最多抓幾筆」算的是公司數",
               options=("since_roc", "orgs")),
        # LK-109：國營與公股事業依政府補(捐)助規定公開的捐助明細，進企業捐贈（捐款者＝那家事業，用統編建企業）
        *(
            Source(spec.key, corporate_gifts.SOE_SOURCE_NAME.format(name=spec.donor_name),
                   grants.DATASET_PAGE.format(id=spec.dataset.id), True, corporate_gifts.soe_fetcher(spec),
                   f"政府公開資料：{spec.donor_name}依政府補(捐)助規定在政府資料開放平臺公開的捐助明細；近 5 年，"
                   "同一年取最新一份累計表、同一筆不重複算。受款者是個人（或看不出是團體）的不收；"
                   "名稱對不到組織的、捐給政黨的進審核清單（學校、政府機關、社區發展協會等自動退回），前台不出現；"
                   "讀不到的檔（例：下載到機器人驗證頁）略過，原因寫在執行紀錄",
                   options=("since_roc", "orgs", "skipped"))
            for spec in corporate_gifts.SOE_SPECS
        ),
        # LK-112：本國銀行官網依銀行公會公司治理實務守則公開的捐贈（揭露頁網址清單在後台「銀行捐贈揭露頁」）
        Source("bank_donations", bank_gifts.SOURCE_NAME, bank_gifts.SOURCE_URL, True, bank_gifts.fetch,
               "銀行官網公開資料：本國銀行依銀行業公司治理實務守則第三章第 16 條之一，在官網揭露的「對政黨、利害關係人及公益團體所為之捐贈情形」，"
               "只讀後台「銀行捐贈揭露頁」清單上勾了啟用的銀行，近 5 年逐筆；政黨、政治獻金專戶、參選人與沒有中文名稱的外國團體不收。"
               "實物捐贈金額空白、項目照原文顯示；沒有逐筆日期的記期間最後一天並在用途寫明期間。受贈單位對不到組織的進審核清單，前台不出現。"
               "robots.txt 擋的、機器人驗證的頁不讀；每 7 天讀一次，「每次最多抓幾筆」算的是銀行數",
               options=("since_roc", "orgs", "bank_pages", "bank_reader", "bank_stats"), every_days=7),
        # LK-113：衛福部賑災專戶公開徵信的法人捐款（受款方是政府專戶，只在企業頁列「災害捐款」，不掛組織、不併進捐款總額）
        Source("mohw_relief", relief.SOURCE_NAME, relief.INDEX, True, relief.fetch,
               "政府公開資料：衛福部賑災專戶每半年公告的捐贈清冊（每個災害一張工作表）與大災害專案專區的逐日清冊"
               "（土耳其震災、0402 臺鐵事故）。只收名稱看得出是公司、基金會、協會、寺廟等法人的列，個人、匿名、"
               "名字遮蔽的（113 年起全部遮蔽）在抓取時就丟掉；近 5 年以前的不收。清冊每半年才更新，每 30 天跑一次就夠；"
               "「每次最多抓幾筆」算的是檔案數",
               options=("since_roc", "listed"), every_days=30),
        # LK-118：台灣世界展望會每月公開徵信（一個月約 11.8 萬列，幾乎都是個人）：個人在爬蟲端就丟
        Source("worldvision", worldvision.SOURCE_NAME, worldvision.PAGE_URL, False, worldvision.fetch,
               "台灣世界展望會官網「年度徵信」每月公開的捐款人名稱與金額；只留名稱有法人字樣（公司、企業、銀行、基金會、協會、"
               "學校、寺、宮、教會、公會…或結尾是行、社、廠、店）而且對得到站上組織或財政部營業人名冊的列，記成世界展望會的捐款；"
               "個人、對不到名冊的（含獨資商號）在爬蟲端就丟，不存、不進審核清單、不寫進紀錄。每次只抓最新一個已公布、還沒收過的月份，"
               "日期用該月最後一天並標示只有月份；每秒最多 1 次請求，對方回錯誤或變慢就停、下次重抓。"
               "每月另外排程在離峰時段跑一次，不在每晚的 crawl all 裡；「每次最多抓幾筆」算的是頁數（抽樣用，沒讀完的月份下次照樣重抓）",
               options=("orgs", "have", "listed"), known_orgs_only=True, own_schedule=True),
        # LK-353：組織官網按月公開的捐款徵信（目前只有弘能家園），只收法人，規則同 LK-118
        Source("monthly_statements", monthly_statements.SOURCE_NAME, "", False, monthly_statements.fetch,
               "組織自己官網按月公開的捐款徵信（目前只有弘能家園）：只留名稱像法人而且對得到站上組織或財政部營業人名冊的列；"
               "個人、對不到的在爬蟲端就丟，不存、不寫進紀錄。只收近 5 年，日期用該月最後一天並標示只有月份；"
               "已讀過的檔不再下載，每 7 天回去看一次；「每次最多抓幾筆」算的是檔案數",
               options=("orgs", "have", "since_roc", "listed"), known_orgs_only=True, every_days=7),
        Source("orgsite", "組織官網（年報與財務報告）", "", False, orgsite.fetch,
               "組織自己官網公開的近 5 年財務報告、年報、工作／成果報告；設了 ANTHROPIC_API_KEY（或 CLAUDE_CODE_OAUTH_TOKEN）才會讀出報告裡的數字，"
               "每次最多讀 FINANCIAL_EXTRACT_MAX_PER_RUN 份（預設 50），先讀之前收到還沒讀的報告、沒有任何財務數字的組織優先；"
               "讀過沒讀出數字的檔不再讀（LK-218）；單一據點、單一勸募活動、期中、預算、別的單位的報表不當成整個組織整年的財報（LK-323）。"
               "讀出的數字自動對帳後直接上架（LK-61）。「每次最多抓幾筆」算的是組織數",
               data_name=orgsite.SOURCE_NAME, options=("since_roc", "targets", "extractor", "seen_docs", "skipped_docs", "site_status",
                                                      "backlog", "on_read", "read_stats", "empty_docs", "org_name",
                                                      "read_years", "settled", "blank", "judge")),
        Source("orgsite_mission", "組織官網（成立宗旨與一句話介紹）", "", False, mission.fetch,
               "組織自己官網「關於我們／宗旨／緣起」頁上的成立宗旨；只找教育部名冊沒有宗旨、管理員也沒改過的組織。"
               "設了 ANTHROPIC_API_KEY 才請 Claude 濃縮成 40 字內的一句話介紹（會產生 API 費用），沒設就取原文第一句；"
               "一律先待審核，核准後才在組織頁顯示。原文跟上次一樣的不再送審。每週日另外排程跑一次，不在每晚的 crawl all 裡；"
               "「每次最多抓幾筆」算的是組織數",
               data_name=mission.SOURCE_NAME, options=("mission_raw", "orgs", "mission_targets", "summarizer", "mission_seen"), own_schedule=True),
        Source("orgsite_impact", "組織官網（服務計畫與成果數字）", "", False, impact.fetch,
               "組織自己官網「成果、影響力、年度報告、服務、計畫、關於」這類網頁（只讀網頁、不讀 PDF），用 Claude 整理成服務計畫與成果數字；"
               "只找有資料又有官網的組織。成果數字要附原文那一句、而且那一句真的在原頁上才收。要設 ANTHROPIC_API_KEY（會產生 API 費用）"
               "才會整理，沒設就只記跳過幾家；一律先待審核，核准後才在組織頁「做了什麼」顯示。"
               "網頁文字跟上次一樣的不再整理、不再送審。每週日另外排程跑一次，不在每晚的 crawl all 裡；「每次最多抓幾筆」算的是組織數",
               data_name=impact.SOURCE_NAME,
               options=("impact_targets", "impact_extractor", "impact_seen", "impact_counts", "mohw_probe"), own_schedule=True),
        # LK-115：組織自己公開的夥伴／贊助／感謝名單；只收對得到名冊的法人，個人不收不存
        Source("orgsite_partners", partners.SOURCE_NAME, "", False, partners.fetch,
               "組織自己官網上「合作夥伴、贊助單位、感謝名單、企業夥伴、支持我們」這類網頁（含圖片替代文字），以及站上已收的年報、"
               "工作／成果報告 PDF 裡的感謝頁，用 Claude 整理出支持它的企業與基金會。名稱要能在原文逐字找到才收；"
               "只收對得到站上組織、上市櫃公司、站上既有企業／團體捐款人或商工登記（公司全名完全相同）的法人，"
               "對不到但像公司或團體的只記名稱在後台，個人姓名一律不收不存。金額原文有寫、那一句對得上才留；"
               "沒有金額的不算捐款金額與筆數。要設 ANTHROPIC_API_KEY 而且裝了 Claude Code（會產生 API 費用）才會整理，"
               "沒有就只記跳過幾家；整理出來直接上架、前台標示 AI 整理。網頁文字跟上次一樣、報告讀過的不再讀。"
               "每週日另外排程跑一次，不在每晚的 crawl all 裡；「每次最多抓幾筆」算的是組織數",
               options=("partner_targets", "partner_extractor", "partner_seen", "partner_resolver", "partner_counts", "partner_gcis"),
               own_schedule=True),
        # LK-68：標誌是組織自己的、用來指出「這是誰」；只縮成小圖保存，活動照片一律不抓
        Source("orgsite_logo", logo.SOURCE_NAME, "", False, logo.fetch,
               "組織自己官網首頁上的標誌（Logo）：依序找標成 logo 的圖、apple-touch-icon、方形而且不像照片的 og:image、"
               "64px 以上的 favicon；縮成最長邊 256px 的小圖保存（不留原圖），記下原始網址。只找有官網的組織；"
               "管理員換過圖或標成「不再抓取」的不動。抓到直接上架，顯示在組織頁與列表。每天另外排程跑一次"
               "（同一家一週只找一次，官網換網址的隔天就找；同時找好幾個網站，每個網站仍是每秒一個請求），"
               "不在每晚的 crawl all 裡；「每次最多抓幾筆」算的是組織數",
               options=("logo_targets", "workers"), own_schedule=True),
        # LK-121：從幾份有網址欄的公開名冊補官網，每個網址都連上去確認首頁寫著組織名稱才收
        Source("org_websites", websites.SOURCE_NAME, "https://data.gov.tw/", True, websites.fetch,
               "政府開放資料（經濟部社會創新組織登錄、環境部、青年署、運動部、花蓮縣、臺中市、文化部、教育部、國科會、NCC、臺北市、僑委會的名冊）、"
               "教育部教育基金會資訊網上基金會自己填的官網與 Wikidata 上的組織官網："
               "有統編用統編、沒有就名稱完全相同而且唯一才對；只替還沒有官網（或只有臉書）的組織找；"
               "每個網址都會打開首頁，寫著組織名稱才收（名冊常有填錯的）。管理員改過官網的不動。"
               "每週一另外排程跑一次，不在每晚的 crawl all 裡；「每次最多抓幾筆」算的是要驗證的網址數",
               options=("orgs", "website_needed", "moenv_api_key", "workers"), own_schedule=True),
        # LK-110：教育部主管的財團法人把年度清冊上傳到教育部平台（臺北市教育局平台的檔案主機 robots.txt 全擋，不收）
        Source("moe_donor_lists", moe_foundations.SOURCE_NAME, moe_foundations.PAGE, True, moe_foundations.fetch,
               "政府公開資料：教育部「教育基金會資訊網」上教育財團法人依財團法人法第 25 條上傳的年度「接受補助、捐贈名單清冊」"
               "與「支付獎助、捐贈名單清冊」；只收平台標「公開」「部份公開」的，「不公開」與沒填的不下載。基金會名稱跟組織名稱"
               "完全相同且唯一才收；讀檔、分類、個人門檻與去重同官網的年度清冊。近 5 年，已收過的不再下載；還沒收到檔的（只寫官網沒上傳檔、或新出現的）"
               "分成 7 組、每晚查一組，同一份每週查一次；「每次最多抓幾筆」算的是清冊份數",
               data_name=moe_foundations.SOURCE_NAME, options=("since_roc", "orgs", "have", "listed")),
        # LK-111：管理員在後台維護的「清冊網址」（資助型基金會的支付清冊所在頁），每週回去看有沒有新年度的檔
        Source("donor_list_urls", donor_list_urls.SOURCE_NAME, "", False, donor_list_urls.fetch,
               "管理員在後台「清冊網址」登記的年度捐贈名單清冊所在頁（或檔案）：每 7 天回去看一次，頁上新出現的清冊檔才下載；"
               "讀檔、分類、個人門檻與去重同官網的年度清冊（同一份檔官網爬蟲已收過的，覆蓋同一份、不重複）；"
               "停用的網址不看。「每次最多抓幾筆」算的是網址數",
               data_name=orgsite.SOURCE_NAME, options=("since_roc", "list_urls", "have", "have_ubns"), every_days=7),
        Source("swft", swft.SOURCE_NAME, swft.SITE_URL, True, swft.fetch,
               "政府公開資料：全國性社會福利財團法人送衛福部備查的年度決算，從「年度決算總表」讀收入、支出、餘絀與資產負債（寫進年度財務）；"
               "近 5 年、到去年為止，已收過的年度不再下載；名稱跟組織完全相同才收；「每次最多抓幾筆」算的是決算份數",
               options=("since_roc", "orgs", "have", "listed")),
        # LK-236：臺北市社會局主管的社福財團法人放在社會局平台公開的報告與清冊（名冊每家都收，報告只收對得到組織的）
        Source("tpe_foundations", tpe_foundations.SOURCE_NAME, tpe_foundations.PAGE, True, tpe_foundations.fetch,
               "政府公開資料：臺北市政府社會局「基金會公開資料查詢」上社福財團法人依財團法人法第 25 條公開的工作報告、"
               "收支餘絀表與資產負債表（同年度合成一份財務報告，設了 ANTHROPIC_API_KEY（或 CLAUDE_CODE_OAUTH_TOKEN）才讀出數字，"
               "每次上限同官網財報；同年度有會計師稽核報告就標經會計師查核）、接受／支付捐贈名單清冊（讀檔、分類、去重同官網的年度清冊；年度看清冊上的日期，平台標的年度只當備援，同一份檔重傳到別的年度只收一份）；"
               "工作計畫、經費預算、監察人報告不收。每家的許可文號、許可日期、設立基金、登記財產記進主管機關名冊（對不上的等管理員指定）。"
               "基金會名稱跟組織名稱完全相同且唯一才收報告；近 5 年，已收過的清冊與已讀過的財報不再下載；每 7 天跑一次；"
               "「每次最多抓幾筆」算的是下載的檔數",
               options=("since_roc", "orgs", "have", "listed", "extractor", "on_read", "read_stats", "empty_docs", "skipped_docs",
                        "have_hashes"),
               every_days=7),
        Source("twnpos", twnpos.SOURCE_NAME, twnpos.SITE_URL, False, twnpos.fetch,
               "自律聯盟會員自己上傳的年度財務報告（公開雲端資料夾的 PDF），讀出捐款收入、收入合計與支出合計；掃描檔用影像辨識，"
               "讀不到就只留報告連結；近 5 年，已收過的年度不再下載；名稱跟組織完全相同才收；"
               "影像辨識很慢，每次最多跑的分鐘數到了就停，下次接著抓",
               options=("since_roc", "orgs", "have", "listed"), known_orgs_only=True, parser_version=twnpos.PARSER_VERSION),
        Source("510_agencies", "一起夢想（微型社福機構頁）", five_ten.BASE + "/credit-investment", False, five_ten_agencies.fetch,
               "一起夢想代募款的微型社福，機構頁上公開的最近一年財報（餘絀及稅額計算表、資產負債表；數字由官網來源每晚一起讀）；"
               "站上空白的團體類型（名稱寫「社團法人」的才補）與介紹（AI 整理過才上架）一起補；"
               "只收統編在站上的，站上沒有的統編寫在執行紀錄；每 30 天跑一次；「每次最多抓幾筆」算的是機構數",
               data_name=five_ten.SOURCE_NAME, options=("agency_orgs", "summarizer", "mission_seen", "listed", "unmatched"),
               known_orgs_only=True, every_days=30),
        Source("510_reports", "一起夢想（微型社福每月款項使用報告）", five_ten.BASE + "/credit-investment", False, five_ten_reports.fetch,
               "一起夢想代募款的微型社福，每月公開的款項使用報告：本月捐款、一起夢想填補、支出、餘款與報告連結（2021 年的只存連結）；"
               "已結束合作、沒帶統編的用名稱對，要唯一；一起夢想自己的月報存成工作報告。先從最近的月份補到 2021 年，"
               "全部讀完之後每次只看最近 4 個月的列表；站上沒有的機構寫在執行紀錄；「每次最多抓幾筆」算的是報告份數",
               data_name=five_ten.SOURCE_NAME, options=("report_orgs", "have", "since_date", "listed", "unmatched"),
               known_orgs_only=True, own_schedule=True),
        Source("moe_registry", registries.MOE_NAME, registries.DATASET_PAGE.format(id=registries.MOE_DATASET), True,
               registries.fetch_moe,
               "政府公開資料：教育部主管的教育財團法人名冊（主管機關、登記財產、成立宗旨、服務對象、基金會狀態）；"
               "每月檢查一次。名稱跟組織名稱完全相同且唯一才連起來，對不上的記在「主管機關名冊」等管理員指定；"
               "董事長、執行長、聯絡人的姓名與聯絡方式不存",
               options=("orgs",), every_days=30),
        # LK-173：監察院糾正案、調查報告、彈劾案裡寫出名稱的兒少安置機構（不是裁罰；一律待審核）
        Source(control_yuan.KEY, control_yuan.SOURCE_NAME, control_yuan.LIST_PAGES["correction"], True, control_yuan.fetch,
               "政府公開資料：監察院網站的糾正案、調查報告、彈劾案列表全部讀一次，案由有兒少安置機構字樣（育幼院、少年之家、"
               "兒童之家、家園、教養院、安置機構、院童、院生、兒少…）的才下載案文 PDF；在案由與案文找機構全名對組織"
               "（附設機構歸母法人，規則同補助）。履勘、座談、訪談句子裡順帶提到的機構不算；匿名的（A 機構、某安置機構）不收。"
               "案由與案文原文不存（常有人名），只存案號、審議日期、類型、被糾正機關、機構名稱與出現頁碼。"
               "一律進審核清單，管理員確認是事件發生地、挑事件類別後才在組織頁「監察院案件」顯示；不算裁罰、不影響揭露指數。"
               "2026-12-26 起沒有排程：對方網站要先過真人驗證，程式讀不到，我們不繞過（LK-347）。"
               "「每次最多抓幾筆」算的是下載的案文數",
               options=("orgs", "listed", "stats"), own_schedule=True, always_review=True),
        Source("einvoice_codes", registries.EINVOICE_NAME, registries.DATASET_PAGE.format(id=registries.EINVOICE_DATASET),
               True, registries.fetch_einvoice,
               "政府公開資料：電子發票受捐贈機關或團體的捐贈碼；每月檢查一次。用統一編號對組織，統編不在組織名冊的不顯示",
               every_days=30),
        # LK-191：內政部三份名冊，只補站上已有的組織（對不上的記在「主管機關名冊」等管理員指定，不新增組織）
        Source("moi_temples", registries.TEMPLE_NAME, registries.DATASET_PAGE.format(id=registries.TEMPLE_DATASET), True,
               registries.fetch_temples,
               "政府公開資料：內政部全國宗教資訊系統的寺廟名冊（教別、登記別）；每月檢查一次。有統一編號的只用統編對組織；"
               "沒統編的，名冊上只有這一間叫這個名字、名稱跟組織完全相同且唯一、組織所在縣市也相同才連起來；"
               "對不上的記在「主管機關名冊」等管理員指定。負責人、電話、地址不存",
               options=("orgs_city",), every_days=30),
        Source("moi_religious_foundations", registries.RELIGIOUS_FOUNDATION_NAME,
               registries.DATASET_PAGE.format(id=registries.RELIGIOUS_FOUNDATION_DATASET), True,
               registries.fetch_religious_foundations,
               "政府公開資料：內政部主管的宗教財團法人名冊；每月檢查一次。名稱跟組織名稱完全相同且唯一才連起來，"
               "對不上的記在「主管機關名冊」等管理員指定。負責人、電話、地址不存",
               options=("orgs",), every_days=30),
        Source("moi_national_groups", registries.NATIONAL_GROUP_NAME,
               registries.DATASET_PAGE.format(id=registries.NATIONAL_GROUP_DATASET), True,
               registries.fetch_national_groups,
               "政府公開資料：內政部全國性人民團體名冊（成立日期）；每月檢查一次。名稱跟組織名稱完全相同且唯一才連起來，"
               "對不上的記在「主管機關名冊」等管理員指定。理事長、地址不存",
               options=("orgs",), every_days=30),
        # LK-240：地方政府的人民團體與社區發展協會名冊（臺中、高雄、臺北、新北、南投、屏東），只補站上已有的組織
        Source("local_groups", local_groups.SOURCE_NAME, local_groups.DATASET_PAGE.format(id=local_groups.SPECS[0].dataset),
               True, local_groups.fetch,
               "政府公開資料：臺中市、高雄市、臺北市、新北市、南投縣、屏東縣社會局（處）的人民團體名冊與社區發展協會名冊"
               "（團體類別、成立日期、立案字號、運作情形）；每月檢查一次。名冊沒有統編：名稱跟組織完全相同（名冊沒寫社團法人也算，"
               "但要全站唯一）、組織所在縣市相同、同縣市名冊上只有一個這個名字才連起來；對不上的記在「主管機關名冊」，"
               "政治人物捐過、有統編的受贈方會依名冊新增組織（politicians add_recipient_orgs）。理事長、會址、電話、電子郵件不存",
               options=("orgs_city", "skipped"), every_days=30),
    )
}
