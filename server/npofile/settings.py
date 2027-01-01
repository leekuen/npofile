"""NPOFile 後端設定：所有可變設定都走環境變數（見 server/.env.example）。"""

import os
import sys
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def dev_db_slug(repo_dir: Path) -> str:
    """本機開發：這棵工作樹的資料庫代號。.claude/worktrees/LK-75 → lk_75；主目錄 → main（LK-75）。

    scripts/dev-db.sh 用同一個規則建資料庫，兩邊要一致。"""
    parts = repo_dir.resolve().parts
    name = "main"
    for i in range(len(parts) - 2):
        if parts[i] == ".claude" and parts[i + 1] == "worktrees":
            name = parts[i + 2]
            break
    return "".join(c if c.isascii() and c.isalnum() else "_" for c in name.lower())


# 本機的 DATABASE_URL 可以寫 {worktree}（例：postgres://…/npofile_{worktree}），
# 每棵工作樹就各連自己的資料庫，不同票的 migration 不會互相弄壞。正式機不寫，不受影響。
if "{worktree}" in os.environ.get("DATABASE_URL", ""):
    os.environ["DATABASE_URL"] = os.environ["DATABASE_URL"].replace("{worktree}", dev_db_slug(BASE_DIR.parent))


def env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str) -> list[str]:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("DJANGO_SECRET_KEY 必須設定（正式環境）")
    SECRET_KEY = "dev-only-insecure-key"

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
# LK-292：換網域的過渡期，舊網域也收（Cloudflare 轉址生效前，舊網址的請求才不會被擋成 400）；
# 站內來源判斷（analytics.tracking.own_hosts）讀 ALLOWED_HOSTS，從舊網域轉過來的也算站內。
OLD_DOMAIN = os.environ.get("OLD_DOMAIN", "").strip().lower()
if OLD_DOMAIN:
    ALLOWED_HOSTS.append(OLD_DOMAIN)
    CSRF_TRUSTED_ORIGINS.append(f"https://{OLD_DOMAIN}")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "rest_framework",
    "orgs",
    "crawling",
    "community",
    "news",
    "updates",
    "analytics",
    "press",
    "politicians",  # LK-227 政治人物名冊
    "sponsor",  # LK-295 贊助 NPOFile（Portaly 金流）
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "npofile.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],  # LK-85：admin/base_site.html 換品牌（admin app 排在最前，app 內的範本蓋不過它）
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "npofile.wsgi.application"

# 正式環境：DATABASE_URL=postgres://user:pass@host:5432/npofile；沒設就用本機 SQLite（開發用）
DATABASES = {
    "default": dj_database_url.config(
        # 重用連線前先確認還活著：資料庫重啟（自動更新會重建）後，各 worker 手上的舊連線第一個請求不會 500
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=60, conn_health_checks=True
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "zh-hant"
TIME_ZONE = "Asia/Taipei"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# 快取放資料庫（LK-56）：gunicorn 各 worker 與排程 container 共用同一份，排程先算好的首頁推薦前台直接拿得到；
# 登入失敗次數也跨 worker 一起算。資料表由 migration orgs 0025 建（createcachetable）。
# 預設 MAX_ENTRIES 只有 300，滿了砍三分之一（LK-151）：首頁、同儕資助者這類預算結果放 default；
# 限次與登入鎖定放 ratelimit、瀏覽去重放 pageviews，各自一張表，大量瀏覽擠不掉限次計數。
# 新增的表由 migration orgs 0043 建（createcachetable 會建所有設定的表）。
_DB_CACHE = "django.core.cache.backends.db.DatabaseCache"
CACHES = {
    "default": {"BACKEND": _DB_CACHE, "LOCATION": "django_cache", "OPTIONS": {"MAX_ENTRIES": 20000}},
    "ratelimit": {"BACKEND": _DB_CACHE, "LOCATION": "django_cache_ratelimit", "OPTIONS": {"MAX_ENTRIES": 100000}},
    "pageviews": {"BACKEND": _DB_CACHE, "LOCATION": "django_cache_pageviews", "OPTIONS": {"MAX_ENTRIES": 100000}},
}

# Next 伺服器端打 API 時帶的共用密鑰（LK-151）：帶對的不算進公開 API 限次。compose 內部用，不對外
INTERNAL_API_TOKEN = os.environ.get("INTERNAL_API_TOKEN", "")

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", not DEBUG)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE

# LK-153：HTTPS 在 Cloudflare 結束，到 Django 已是 http。nginx（docker/nginx.conf）固定送 X-Forwarded-Proto: https、
# X-Forwarded-Host: 對外網域（不轉送訪客自帶的），Next 轉 /api/* 時也會帶 x-forwarded-host。
# 兩個都信，request.is_secure() 才對、API 分頁的 next 連結才會是 https://<網域>/api/...，不會露出 http://backend:8000。
# backend 沒有對外開埠，這兩個標頭只會從 nginx／Next 進來；本機 dev（next dev → runserver）沒有 nginx，照舊走 http。
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
# HSTS 只加在 https 的回應上（本機 http 不受影響）；不加 preload（撤不掉，見 LK-153〈邊界〉）
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "31536000"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
# check --deploy 不適用的警告（docker/entrypoint.sh 會列出其餘警告）：
# - W008 SECURE_SSL_REDIRECT：http→https 轉址 Cloudflare 已做；Django 收到的都是站內 http（healthcheck、Next 伺服器端），開了會轉圈
# - W021 SECURE_HSTS_PRELOAD：刻意不申請 preload 名單
SILENCED_SYSTEM_CHECKS = ["security.W008", "security.W021"]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    # 限次一律依真實訪客 IP（npofile/ratelimit.py，LK-151）；站內 SSR 請求不算進 api
    "DEFAULT_THROTTLE_CLASSES": ["npofile.ratelimit.PublicApiThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "api": "120/min",
        "comment_create": "3/min",
        "media_upload": "30/hour",  # 組織上傳圖片（LK-70）
        "claim_send": "5/hour",  # 組織認領送出申請／重寄驗證碼（LK-193）
        "auth": "10/min",
        "report_create": "10/hour",
        "sponsor_checkout": "10/hour",  # 贊助建結帳（LK-295）
        "sponsor_manage": "5/hour",  # 每月贊助管理連結（LK-295）
        "pv": "60/min",
        "sq": "30/min",
        "ev": "60/min",  # 前台關鍵動作（LK-207）
        "csp": "30/min",  # CSP 違規回報（LK-202）
        # 公開唯讀 API v1（LK-176）：每個 IP 每分鐘 60、每天 5,000
        "v1_min": "60/min",
        "v1_day": "5000/day",
        # 捐款類三支 v1 另計（LK-256）：每個 IP 每天 500，整批翻完誰捐給誰要很多天
        "v1_donor_day": "500/day",
    },
    "EXCEPTION_HANDLER": "npofile.errors.exception_handler",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
    "loggers": {"httpx": {"level": "WARNING"}},
}

# 爬蟲：每個請求最少間隔秒數（對來源網站客氣）
CRAWLER_MIN_INTERVAL = float(os.environ.get("CRAWLER_MIN_INTERVAL", "1.0"))

# 捐贈人清冊：個人在同一活動累計達這個金額才存姓名並顯示（口徑見 tickets/LK-06）
DONOR_INDIVIDUAL_THRESHOLD = int(os.environ.get("DONOR_INDIVIDUAL_THRESHOLD", "100000"))

# Claude 的 API 金鑰（LK-160：正式站一律用這把，照用量付費）：財報 PDF 數字、組織介紹、成果走 API；
# 企業夥伴、新聞捐贈、銀行捐贈頁走 `claude -p`，也用這把登入。沒設（下面的權杖也沒設）就跳過 AI 步驟
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
# 環境部開放資料 API 金鑰（LK-36，crawl moenv_penalties）；不設就不抓環境部裁處
MOENV_API_KEY = os.environ.get("MOENV_API_KEY", "")

# 捐款人用 Google 帳號登入（LK-163）：Google Cloud 的「網頁應用程式」用戶端 ID（公開值、不是密碼）。
# 前台 NEXT_PUBLIC_GOOGLE_CLIENT_ID 設同一個值；沒設 → 前台不顯示登入按鈕、留言暫停，/api/auth/google 回 503
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")

# 免登入表單的真人驗證（LK-152，Cloudflare Turnstile）：資料回報、組織提交報告網址、捐贈資料提供。
# 兩個都設才驗；任一個沒設（本機開發、測試）就跳過。前台 NEXT_PUBLIC_TURNSTILE_SITE_KEY 設同一個 site key。
# 跑 manage.py test 時一律關掉：本機 .env 填了測試金鑰也不影響其他測試（驗證本身的測試用 override_settings 打開）
_RUNNING_TESTS = sys.argv[1:2] == ["test"]
TURNSTILE_SITE_KEY = "" if _RUNNING_TESTS else os.environ.get("TURNSTILE_SITE_KEY", "")
TURNSTILE_SECRET_KEY = "" if _RUNNING_TESTS else os.environ.get("TURNSTILE_SECRET_KEY", "")

# Google 雲端硬碟的官方下載服務（LK-337）：金鑰由 npofile_crawler.drive 直接讀環境變數 GOOGLE_DRIVE_API_KEY，這裡不另外存。
# 沒設就照舊下載。跑 manage.py test 時清掉，本機 .env 填了真金鑰也不影響測試
if _RUNNING_TESTS:
    os.environ.pop("GOOGLE_DRIVE_API_KEY", None)

# 贊助 NPOFile（LK-295，Portaly Payment）：兩個都設才開放贊助頁；測試金鑰 pcs_test_、正式金鑰 pcs_live_，程式不用改。
# 跑 manage.py test 時一律清空（測試用 override_settings 自己給）。金鑰不要寫進 log、不要貼進對話。
PORTALY_API_KEY = "" if _RUNNING_TESTS else os.environ.get("PORTALY_API_KEY", "")
PORTALY_CALLBACK_SECRET = "" if _RUNNING_TESTS else os.environ.get("PORTALY_CALLBACK_SECRET", "")
PORTALY_API_HOST = os.environ.get("PORTALY_API_HOST", "") or "https://portaly.ai"

# 新的資料回報寄 Email 給管理員（LK-99）：REPORT_NOTIFY_EMAIL（逗號分隔）與 EMAIL_HOST 都有設才寄
SITE_URL = os.environ.get("SITE_URL", "http://localhost:3000")
# 開放資料下載檔放的資料夾（LK-175）：scheduler 每天用 export_open_data 產生，backend 在 /api/open-data 底下讀（前台 /data/* 轉過來）。
# 兩個 container 共用同一個 volume（compose 的 opendata）；沒設就放在 server/open_data
OPEN_DATA_DIR = Path(os.environ.get("OPEN_DATA_DIR") or BASE_DIR / "open_data")
# IndexNow 金鑰（LK-148）：公開的、不是秘密；前台 /indexnow-key.txt 回同一串（web/lib/site.ts 的 INDEXNOW_KEY）
INDEXNOW_KEY = os.environ.get("INDEXNOW_KEY", "223e6f2745d8b53cfc55bfd50eca254b")
REPORT_NOTIFY_EMAIL = env_list("REPORT_NOTIFY_EMAIL", "")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "") or EMAIL_HOST_USER or "webmaster@localhost"
# 申請收錄核准／退回時寄結果通知信給申請人（LK-223）；預設開，設 0 關掉（只靠進度頁）。還要有 EMAIL_HOST 才會寄
ORG_APPLICATION_NOTIFY = env_bool("ORG_APPLICATION_NOTIFY", True)
FINANCIAL_EXTRACT_MODEL = os.environ.get("FINANCIAL_EXTRACT_MODEL", "claude-opus-5-5")
# 只限本機開發：沒有 API 金鑰時用自己的 Claude Code 權杖（`claude setup-token`）跑 `claude -p`。正式站不要設（LK-160）。
# FINANCIAL_EXTRACT_MAX_PER_RUN：每次爬取最多讀幾份財報 PDF，API 與權杖都適用（0＝不限）
CLAUDE_CODE_OAUTH_TOKEN = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
FINANCIAL_EXTRACT_CLI = os.environ.get("FINANCIAL_EXTRACT_CLI", "claude")
FINANCIAL_EXTRACT_MAX_PER_RUN = int(os.environ.get("FINANCIAL_EXTRACT_MAX_PER_RUN", "50"))
# 組織官網成立宗旨（LK-54）：設了 ANTHROPIC_API_KEY 才請 Claude 濃縮成一句話介紹；每次最多摘要幾個組織（0＝不限）
MISSION_SUMMARY_MODEL = os.environ.get("MISSION_SUMMARY_MODEL", "claude-haiku-5-5")
MISSION_SUMMARY_MAX_PER_RUN = int(os.environ.get("MISSION_SUMMARY_MAX_PER_RUN", "500"))
# 官網標誌同時找幾個網站（每個網站仍是每秒一個請求，LK-121）
LOGO_WORKERS = int(os.environ.get("LOGO_WORKERS", "8"))
# 組織官網服務與成果（LK-59）：用 Claude 把官網文字整理成服務計畫與成果數字；金鑰沿用上面兩個（API 優先、沒有就走訂閱）。
# 每次最多整理幾家（0＝不限）：走訂閱時額度有上限，整理太多會卡住自己用 Claude
IMPACT_EXTRACT_MODEL = os.environ.get("IMPACT_EXTRACT_MODEL", "claude-opus-5-5")
IMPACT_EXTRACT_MAX_PER_RUN = int(os.environ.get("IMPACT_EXTRACT_MAX_PER_RUN", "40"))
# 每次跑時試下載一份衛福部「執行（服務）成果報告」（2026-11-29 只回 null；要等約 4 分鐘）；設 0 關掉
IMPACT_PROBE_MOHW = os.environ.get("IMPACT_PROBE_MOHW", "1") == "1"
# 年報與官網的企業夥伴（LK-115）：走 `claude -p`（ANTHROPIC_API_KEY 或本機的 CLAUDE_CODE_OAUTH_TOKEN，LK-160）。
# 每次最多整理幾家（0＝不限）；對不到名冊的公司全名要不要再查一次經濟部商工登記（1＝查）
PARTNER_EXTRACT_MODEL = os.environ.get("PARTNER_EXTRACT_MODEL", "claude-opus-5-5")
PARTNER_EXTRACT_MAX_PER_RUN = int(os.environ.get("PARTNER_EXTRACT_MAX_PER_RUN", "40"))
PARTNER_GCIS = os.environ.get("PARTNER_GCIS", "1") == "1"
# 新聞提到的捐贈（LK-116）：用 `claude -p`（上面的 ANTHROPIC_API_KEY）讀新聞標題與前言；每次最多讀幾則（0＝不限）
NEWS_GIFTS_MODEL = os.environ.get("NEWS_GIFTS_MODEL", "claude-haiku-5-5")
NEWS_GIFTS_MAX_PER_RUN = int(os.environ.get("NEWS_GIFTS_MAX_PER_RUN", "200"))
# 資料回報與組織提交的 AI 初判（LK-277）：走 `claude -p`。設了 ANTHROPIC_API_KEY 才在送出後自動排，
# 只有 CLAUDE_CODE_OAUTH_TOKEN 時只在管理員按「請 Claude 初判」時跑。每天最多幾筆（台北時間 0 點歸零）、每筆最多讀幾份檔
TRIAGE_MODEL = os.environ.get("TRIAGE_MODEL", "claude-opus-5-5")
TRIAGE_TIMEOUT = int(os.environ.get("TRIAGE_TIMEOUT", "900"))
TRIAGE_MAX_PER_DAY = int(os.environ.get("TRIAGE_MAX_PER_DAY", "20"))
TRIAGE_MAX_FILES = int(os.environ.get("TRIAGE_MAX_FILES", "8"))
# 每週判讀「搜不到的字」（LK-316）：專用的 API 金鑰，跟上面的 ANTHROPIC_API_KEY 分開——設那一把會讓其他 AI 步驟一起改成付費。
# 沒設就不判讀，不改用其他金鑰或訂閱權杖。每次最多判讀幾個字（0＝不限）；AUTO_APPLY=1 才把通過所有檢查的直接設成別名
SEARCH_REVIEW_ANTHROPIC_API_KEY = "" if _RUNNING_TESTS else os.environ.get("SEARCH_REVIEW_ANTHROPIC_API_KEY", "")
SEARCH_REVIEW_MODEL = os.environ.get("SEARCH_REVIEW_MODEL", "claude-sonnet-5-6")
SEARCH_REVIEW_MAX_PER_RUN = int(os.environ.get("SEARCH_REVIEW_MAX_PER_RUN", "60"))
SEARCH_REVIEW_MIN_SEARCHES = int(os.environ.get("SEARCH_REVIEW_MIN_SEARCHES", "2"))  # 30 天內搜過幾次以上才判讀
SEARCH_REVIEW_AUTO_APPLY = env_bool("SEARCH_REVIEW_AUTO_APPLY", False)
# 政治人物名冊（LK-227）：現任立委的屆別；改選後改這個（地方選舉自動抓中選會最近一次）
POLITICIANS_LEGISLATOR_TERM = int(os.environ.get("POLITICIANS_LEGISLATOR_TERM", "11"))
