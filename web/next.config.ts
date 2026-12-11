import type { NextConfig } from "next";

const API_BASE = process.env.API_BASE ?? "http://127.0.0.1:8000";

// LK-79：這些爬蟲不跑 JavaScript。Next 對動態頁預設把 <title>、description 晚一點用串流塞進頁面，
// 列在這裡的才會在 <head> 一開始就拿到。Next 內建清單已有 Google、Bing、Apple 等，這裡補上 AI 搜尋與助理的爬蟲。
const HTML_LIMITED_BOTS =
  /[\w-]+-Google|Google-[\w-]+|Chrome-Lighthouse|Slurp|DuckDuckBot|baiduspider|yandex|sogou|bitlybot|tumblr|vkShare|quora link preview|redditbot|ia_archiver|Bingbot|BingPreview|applebot|facebookexternalhit|facebookcatalog|Twitterbot|LinkedInBot|Slackbot|Discordbot|WhatsApp|SkypeUriPreview|Yeti|googleweblight|GPTBot|OAI-SearchBot|ChatGPT-User|ClaudeBot|Claude-SearchBot|Claude-User|anthropic-ai|PerplexityBot|Perplexity-User|CCBot|Bytespider|Amazonbot|meta-externalagent|DuckAssistBot|MistralAI-User|cohere-ai/i;

// LK-153：全站安全標頭。HTTPS 由 Cloudflare 終結，HSTS 先不加 preload（進了名單撤不掉，見票的〈邊界〉）。
// 被別人用 iframe 包起來（點擊劫持）：X-Frame-Options 給舊瀏覽器，新瀏覽器看 CSP 的 frame-ancestors。
const SECURITY_HEADERS = [
  { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

// 其餘 CSP 先只回報不擋（Report-Only），確認沒有誤擋再改成正式（LK-153 驗收第 3 條）。
// - script：Next 的頁面資料（RSC）是內嵌 <script>，又開了 cacheComponents（頁面先產好、不能每次換 nonce），只能 'unsafe-inline'；
//   開發模式的熱更新要 eval，只在 next dev 加。
// - frame：組織動態的 YouTube 最新影片（org-updates.tsx，youtube-nocookie）；Cloudflare Turnstile（LK-152）也是 iframe＋script。
// - 字型：next/font 自己代管，同源；圖片：Logo、徽章都在同源 /api，data:／blob: 給內嵌小圖與預覽。
const isDev = process.env.NODE_ENV === "development";
const TURNSTILE = "https://challenges.cloudflare.com";
// LK-163：Google 登入按鈕（GIS）的 script、樣式、iframe 與 FedCM 請求都在這個路徑下
const GOOGLE_GSI = "https://accounts.google.com/gsi/";
// LK-208：Google Analytics 4（有設評估 ID 才載入）：gtag.js 在 googletagmanager，資料送到 (region).google-analytics.com
const GA_SCRIPT = "https://www.googletagmanager.com";
const GA_CONNECT = "https://*.google-analytics.com https://*.analytics.google.com https://*.googletagmanager.com";
const GA_IMG = "https://*.google-analytics.com https://*.googletagmanager.com";
// LK-289：AdSense（有設發布商 ID 才加）。Google 只支援 nonce＋strict-dynamic 的嚴格 CSP、明說不支援自己列網域清單
// （廣告的網域會變，見 support.google.com/adsense/answer/16283098）；本站開了 cacheComponents 不能換 nonce，
// 而這份 CSP 仍是只回報不擋，所以開廣告時 script／img／frame／connect 放寬到 https:，免得後台違規回報被廣告灌滿。
// 之後要把 CSP 改成正式擋（LK-153）時，開著廣告就得重新評估這一段。
const ADS_ON = /^ca-pub-\d{16}$/i.test((process.env.NEXT_PUBLIC_ADSENSE_CLIENT ?? "").trim());
const ADS = ADS_ON ? " https:" : "";
const CSP_REPORT_ONLY = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""} ${TURNSTILE} ${GOOGLE_GSI} ${GA_SCRIPT}${ADS}`,
  `style-src 'self' 'unsafe-inline' ${GOOGLE_GSI}`,
  `img-src 'self' data: blob: ${GA_IMG}${ADS}`,
  "font-src 'self' data:",
  `connect-src 'self' ${TURNSTILE} ${GOOGLE_GSI} ${GA_CONNECT}${ADS}`,
  `frame-src https://www.youtube-nocookie.com ${TURNSTILE} ${GOOGLE_GSI}${ADS}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
  // LK-202：違規送回本站收集（後台「CSP 違規回報」），看一段時間沒有誤擋再改正式。
  // report-to 給新瀏覽器（配下面的 Reporting-Endpoints），report-uri 給還不支援的。
  "report-uri /api/csp-report",
  "report-to csp",
].join("; ");

const nextConfig: NextConfig = {
  cacheComponents: true,
  poweredByHeader: false,
  htmlLimitedBots: HTML_LIMITED_BOTS,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  headers() {
    return [
      {
        source: "/:path*",
        headers: [
          ...SECURITY_HEADERS,
          { key: "Content-Security-Policy-Report-Only", value: CSP_REPORT_ONLY },
          { key: "Reporting-Endpoints", value: 'csp="/api/csp-report"' },
        ],
      },
    ];
  },
  // LK-93：/orgs 沒有頁面（組織頁在 /orgs/<統編>），轉到查資料庫；Next 會把原本的查詢參數一起帶過去
  redirects() {
    return [
      { source: "/orgs", destination: "/?mode=db", permanent: false },
      // LK-163：前台不再開放 Email 註冊，舊連結導到登入頁（?next= 會一起帶過去）
      { source: "/register", destination: "/login", permanent: false },
    ];
  },
  // 瀏覽器端的 /api/* 轉給 Django：同源，登入 cookie 與 CSRF 才會生效
  rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_BASE}/api/:path*` },
      // LK-175：開放資料下載檔（永遠是最新一版）；後端只認清單上的檔名，不受 API 限次
      { source: "/data/:file([\\w.-]+\\.(?:csv|json|md|zip))", destination: `${API_BASE}/api/open-data/files/:file` },
    ];
  },
};

export default nextConfig;
