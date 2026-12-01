# LK-112：銀行捐贈揭露頁清單（後台，只有管理員看得到）＋2026-12-01 逐家查找的結果。
# 編號 0017：origin/feature/LK-121 已用了 0016（0016_website_kind）。兩張都進 stage 時要補一個合併 migration
# （manage.py makemigrations crawling --merge），或把本檔的 dependencies 改指 0016_website_kind。

from django.db import migrations, models

FOUND, NOT_FOUND, BLOCKED, OTHER, NONE = "found", "not_found", "blocked", "other_format", "none"

# （銀行全名, 統編, 官網, 結果, 揭露頁網址, 格式, 期間, 讀法, 啟用, 備註）
BANKS = [
    ("臺灣銀行股份有限公司", "", "https://www.bot.com.tw/", OTHER,
     "https://www.bot.com.tw/tw/about/charity-activity/subsidy-donation", "文字型 PDF（每年一檔）", "年度累計、每季更新", "", False,
     "沒有銀行公會格式的頁；公開的是依《中央政府各機關對民間團體及個人補(捐)助預算執行應注意事項》的補(捐)助執行情形"
     "（有逐筆核准日期，對象含個人與學校）。curl 會被 WAF 擋（403）。是否收待使用者決定。"),
    ("臺灣土地銀行股份有限公司", "", "https://www.landbank.com.tw/", OTHER,
     "https://www.landbank.com.tw/Category/Items/%E6%8D%90%E5%8A%A9%E6%B0%91%E9%96%93%E5%9C%98%E9%AB%94%E4%BD%9C%E6%A5%AD%E8%A6%81%E9%BB%9E%E5%8F%8A%E6%94%AF%E5%87%BA%E6%98%8E%E7%B4%B0",
     "PDF＋CSV（每季）", "每季（年度累計）", "", False,
     "補(捐)助明細表（公股格式），CSV 有對象、用途、核准日期、金額；含獎助學金與個人。是否收待使用者決定。"),
    ("合作金庫商業銀行股份有限公司", "", "https://www.tcb-bank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "查過公開揭露事項全部子頁、公司治理選單、公司治理運作情形頁與搜尋；利害關係人專區導到金控 ESG 站未細查。"),
    ("第一商業銀行股份有限公司", "", "https://www.firstbank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "法定公開揭露事項、公司治理專區都沒有；只有第一銀行文教基金會的年度捐贈清冊（掃描 PDF，那是基金會不是銀行）。"),
    ("華南商業銀行股份有限公司", "", "https://www.hncb.com.tw/", BLOCKED, "", "", "", "", False,
     "自動抓取被導到 sorry.html（WAF），連 robots.txt 都讀不到；依規定停手。"),
    ("彰化商業銀行股份有限公司", "51811609", "https://www.bankchb.com/", NOT_FOUND, "", "", "", "", False,
     "法定公開揭露事項（riskMgr.jsp）、利害關係人專區、公司治理頁的原始碼都沒有捐贈字樣；頁面大量靠 JS 載入。"),
    ("上海商業儲蓄銀行股份有限公司", "03036306", "https://www.scsb.com.tw/", NOT_FOUND, "", "", "", "", False,
     "官網只有新聞式的捐贈敘述；對關係人的捐贈在公開資訊觀測站重大訊息（LK-49 已收）。"),
    ("台北富邦商業銀行股份有限公司", "", "https://www.fubon.com/banking/", OTHER,
     "https://www.fubon.com/banking/ESG/SocialCommitment.html", "網頁總額／年報 PDF", "年度", "", False,
     "沒有逐筆揭露頁；ESG 頁只有公益捐贈年度總額，明細在年報 PDF（未核實）。"),
    ("國泰世華商業銀行股份有限公司", "", "https://www.cathaybk.com.tw/", BLOCKED,
     "https://www.cathaybk.com.tw/cathaybk/personal/about/brand/intro/donation-info/", "網頁表格", "全部年度一頁，逐筆日期",
     "cathay", False,
     "頁面本身是公開網頁表格（計畫名稱｜受贈單位｜捐贈日期｜金額，含海外分行捐給外國團體的），讀法已寫好；"
     "但網站防火牆對名稱含「crawler」的爬蟲識別一律不回應（逾時），一般瀏覽器識別才回應。改識別字串等於繞過，沒有做，先不啟用，待使用者決定。"),
    ("中國輸出入銀行", "", "https://www.eximbank.com.tw/", OTHER,
     "https://www.eximbank.com.tw/zh-tw/GID/DAG/Pages/DomateInfo.aspx", "CSV（每年一檔）", "年度，逐筆核准日期", "exim", True,
     "沒有銀行公會格式的頁；公開的是捐助公告（公股補捐助格式，「{民國年}年度捐助公告.csv」），每年 1～3 筆。"
     "先收（內容同樣是銀行捐給哪些團體），是否保留待使用者確認；名稱看不出是團體的（個人）不收。"),
    ("高雄銀行股份有限公司", "79854797", "https://www.bok.com.tw/", NOT_FOUND, "", "", "", "", False,
     "法定公開揭露事項、公司治理頁只有守則 PDF。"),
    ("兆豐國際商業銀行股份有限公司", "", "https://www.megabank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "法定公開揭露事項頁內容靠 JS 載入、抓到空白；利害關係人專區只寫「贊助經費或物資予非營利組織」沒有明細。"),
    ("全國農業金庫股份有限公司", "", "https://www.agribank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "其他公開揭露事項、公開揭露事項（第 1 頁）、公司治理都沒有。"),
    ("花旗(台灣)商業銀行股份有限公司", "", "https://www.citibank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "法定揭露移到 citigroup.com 的台灣頁，10 個分類都沒有捐贈項目。"),
    ("王道商業銀行股份有限公司", "70745361", "https://www.o-bank.com/", NOT_FOUND, "", "", "", "", False,
     "法定公開揭露事項只有資本適足、呆帳、財務業務、內控聲明；公司治理頁也沒有。"),
    ("臺灣中小企業銀行股份有限公司", "03793407", "https://www.tbb.com.tw/", NOT_FOUND, "", "", "", "", False,
     "公司治理情形只有 3 份 PDF，法定公開揭露事項沒有捐贈項目。"),
    ("渣打國際商業銀行股份有限公司", "", "https://www.sc.com/tw/", FOUND,
     "https://www.sc.com/tw/regulatory-announcement/", "網頁表格（每期一頁）", "每半年，無逐筆日期", "sc", True,
     "列表頁「法定公開揭露事項」連到每半年一頁 external-donation-YYYYh1/h2（有缺期與例外網址，一律從列表頁讀）；"
     "近幾期多為實物捐贈（金額寫零元）。robots.txt 沒擋。"),
    ("台中商業銀行股份有限公司", "51816908", "https://www.tcbbank.com.tw/", BLOCKED, "", "", "", "", False,
     "首頁與 robots.txt 都連不上（ECONNRESET／ECONNREFUSED）。"),
    ("京城商業銀行股份有限公司", "", "https://www.ktb.com.tw/", BLOCKED, "", "", "", "", False,
     "robots.txt 預設 Disallow: /（只開放少數路徑），開放的法定揭露事項頁沒有捐贈。"),
    ("滙豐(台灣)商業銀行股份有限公司", "", "https://www.hsbc.com.tw/", NOT_FOUND, "", "", "", "", False,
     "法定公開揭露事項沒有；robots.txt 擋所有 PDF（Disallow: /*.pdf$）。"),
    ("瑞興商業銀行股份有限公司", "", "https://www.taipeistarbank.com.tw/", FOUND,
     "https://www.taipeistarbank.com.tw/About/Donates", "網頁表格", "累積一頁，逐筆日期", "taipeistar", True,
     "最新一筆公益捐贈是 2019 年（不在近 5 年），2022 年只有政治獻金專戶（不收）；目前讀進來 0 筆。"),
    ("華泰商業銀行股份有限公司", "", "https://www.hwataibank.com.tw/", NONE,
     "https://www.hwataibank.com.tw/public/public04-10/", "文字型 PDF", "年度，無逐筆日期", "", False,
     "111～114 年度都寫「無」；PDF 的中文抽不出字（字型編碼），有新資料時改用 Claude 讀。"),
    ("臺灣新光商業銀行股份有限公司", "", "https://www.skbank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "公司治理專區 11 份文件、法定公開揭露事項都沒有。"),
    ("陽信商業銀行股份有限公司", "", "https://www.sunnybank.com.tw/", BLOCKED, "", "", "", "", False,
     "Cloudflare 機器人驗證（連 robots.txt 都是驗證頁），依規定停手。"),
    ("板信商業銀行股份有限公司", "", "https://www.bop.com.tw/", NOT_FOUND, "", "", "", "", False,
     "選單靠 JS 載入，讀得到的頁面都沒有公司治理或捐贈連結。"),
    ("三信商業銀行股份有限公司", "", "https://www.cotabank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "網站地圖、重要公告、公司治理揭露只有守則與公司治理主管資訊。"),
    ("聯邦商業銀行股份有限公司", "86380802", "https://www.ubot.com.tw/", NOT_FOUND, "", "", "", "", False,
     "法定公開揭露事項與 ESG 治理的資料檔都沒有捐贈。"),
    ("遠東國際商業銀行股份有限公司", "86517096", "https://www.feib.com.tw/", FOUND,
     "https://www.feib.com.tw/detail?id=327", "網頁表格（每年一張）", "年度，無逐筆日期", "feib", True,
     "「捐贈事項｜金額」，受贈單位與說明寫在同一格；含關係企業（遠鼎公司）與學校，後端自動退回非收錄對象。"),
    ("元大商業銀行股份有限公司", "", "https://www.yuantabank.com.tw/", FOUND,
     "https://www.yuantabank.com.tw/bank/environmentalSustainability/list4.do", "圖片（PNG）", "累積，逐筆年月", "", False,
     "內容是一張圖（environmentalSustainability15.png），分政黨／利害關係人／公益團體三表；要讀圖（OCR 或 Claude 看圖），這次沒做。"),
    ("永豐商業銀行股份有限公司", "", "https://bank.sinopac.com/", NOT_FOUND, "", "", "", "", False,
     "公司治理運作情形 PDF 有列這個評估項目但沒有明細；法定揭露、利害關係人專區都沒有。"),
    ("玉山商業銀行股份有限公司", "", "https://www.esunbank.com/", NOT_FOUND, "", "", "", "", False,
     "公司治理頁約 35 份 PDF、法定公開揭露事項、誠信經營 PDF 都沒有。"),
    ("凱基商業銀行股份有限公司", "", "https://www.kgibank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "公司治理運作情形分頁只有公司治理主管資訊。"),
    ("星展(台灣)商業銀行股份有限公司", "", "https://www.dbs.com.tw/", FOUND,
     "https://www.dbs.com.tw/iwov-resources/pdf/LegalDisclaimersandAnnouncements/10_CorporateGovernanceRules_Procedures/sponsorship-release-on-website.pdf",
     "文字型 PDF", "年度，逐筆日期", "dbs", True,
     "一份 PDF 逐年往下排，分政黨／利害關係人／公益團體／其他；只收公益團體段。"),
    ("台新國際商業銀行股份有限公司", "", "https://www.taishinbank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "守則寫會揭露，但法定揭露事項頁原始碼沒有捐贈。"),
    ("安泰商業銀行股份有限公司", "86928561", "https://www.entiebank.com.tw/", NONE,
     "https://www.entiebank.com.tw/entie/0.1.4.3", "網頁文字（JS 載入）", "當年累計至季底", "", False,
     "原文：本行並無對政黨、利害關係人及公益團體捐贈。"),
    ("中國信託商業銀行股份有限公司", "", "https://www.ctbcbank.com/", FOUND,
     "https://www.ctbcbank.com/content/dam/twrbo/pdf/aboutctbc/corpgovernance_operation_20260930.pdf",
     "文字型 PDF（公司治理運作情形第（七）項）", "每季，當年累計", "ctbc", True,
     "列表頁有機器人驗證不讀；PDF 檔名是季底日期，直接試每年最新一季。只有受贈單位與金額，含關係企業與學校。"),
    ("將來商業銀行股份有限公司", "", "https://www.nextbank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "資訊揭露三個分類的檔案都沒有捐贈項目。"),
    ("連線商業銀行股份有限公司", "", "https://www.linebank.com.tw/", NOT_FOUND, "", "", "", "", False,
     "corp 子網域的公司治理情形 PDF 只有前幾項，法定公開事項也沒有。"),
    ("樂天國際商業銀行股份有限公司", "", "https://www.rakuten-bank.com.tw/", BLOCKED, "", "", "", "", False,
     "公司治理運作情形 PDF 與資料介面都被導到反機器人頁，依規定停手。"),
]


def seed(apps, schema_editor):
    Page = apps.get_model("crawling", "BankDisclosurePage")
    import datetime

    for bank, ubn, website, status, url, fmt, period, parser, enabled, note in BANKS:
        Page.objects.update_or_create(bank=bank, defaults={
            "ubn": ubn, "website": website, "status": status, "url": url, "file_format": fmt, "period": period,
            "parser": parser, "enabled": enabled, "note": note, "checked_on": datetime.date(2026, 12, 1),
        })


class Migration(migrations.Migration):

    dependencies = [
        ("crawling", "0015_lk68_logo"),
    ]

    operations = [
        migrations.CreateModel(
            name="BankDisclosurePage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("bank", models.CharField(help_text="捐款人名稱用這個（寫公司全名）。", max_length=100, unique=True, verbose_name="銀行")),
                ("ubn", models.CharField(blank=True, max_length=8, verbose_name="統一編號")),
                ("website", models.URLField(blank=True, max_length=300, verbose_name="官網")),
                ("status", models.CharField(choices=[("found", "有揭露頁"), ("not_found", "找不到"), ("blocked", "被擋（機器人驗證、robots、連不上）"), ("other_format", "有，但不是這種揭露（補捐助公告、年報等）"), ("none", "有，內容寫「無捐贈」")], default="not_found", max_length=20, verbose_name="查找結果")),
                ("url", models.URLField(blank=True, max_length=500, verbose_name="揭露頁網址")),
                ("file_format", models.CharField(blank=True, help_text="例：網頁表格、文字型 PDF、圖片", max_length=50, verbose_name="格式")),
                ("period", models.CharField(blank=True, help_text="例：每半年、年度、每季累計", max_length=50, verbose_name="期間單位")),
                ("parser", models.CharField(blank=True, choices=[("sc", "渣打：列表頁＋每半年一頁"), ("cathay", "國泰世華：一頁全部年度"), ("feib", "遠東：一頁、每年一張表"), ("taipeistar", "瑞興：一頁逐筆日期"), ("dbs", "星展：PDF，分政黨／利害關係人／公益團體"), ("ctbc", "中國信託：每季公司治理運作情形 PDF 第（七）項"), ("exim", "輸出入銀行：每年補(捐)助公告 CSV"), ("claude", "交給 Claude 讀（讀不成表格的網頁或 PDF）")], max_length=20, verbose_name="讀法")),
                ("enabled", models.BooleanField(default=False, verbose_name="啟用抓取")),
                ("note", models.TextField(blank=True, help_text="查過哪些地方、為什麼找不到或被擋。", verbose_name="備註")),
                ("checked_on", models.DateField(blank=True, null=True, verbose_name="查找日期")),
            ],
            options={"verbose_name": "銀行捐贈揭露頁", "verbose_name_plural": "銀行捐贈揭露頁", "ordering": ["bank"]},
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
