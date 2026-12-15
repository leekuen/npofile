import type { Metadata } from "next";
import { Chiron_GoRound_TC, Inter, Noto_Sans_TC } from "next/font/google";
import Image from "next/image";
import Link from "next/link";
import { Suspense } from "react";

import { AuthStatus } from "@/components/auth-status";
import { AuthProvider } from "@/components/auth-provider";
import { GoogleAnalytics } from "@/components/google-analytics";
import { HeaderSearch, HeaderSearchFallback } from "@/components/header-search";
import { MotionProvider } from "@/components/motion";
import { PageViewTracker } from "@/components/page-view-tracker";
import { SiteNav, SiteNavFallback } from "@/components/site-nav";
import { jsonLdString } from "@/lib/org-seo";
import { SITE_DESCRIPTION, SITE_EMAIL, SITE_INSTAGRAM_URL, SITE_NAME, SITE_OG_IMAGE, SITE_URL } from "@/lib/site";
import { InstagramIcon } from "@/components/instagram-icon";
import { MailIcon } from "@/components/mail-icon";
import { HeartIcon } from "@/components/heart-icon";
import { ADSENSE_CLIENT, SUPPORT_URL } from "@/lib/ads";
import { GRANT_AGENCIES } from "@/lib/sources";

import "./globals.css";

// LK-195：頁尾連結分組；LK-157：/privacy、/terms 網址固定，Google 登入的 OAuth 品牌頁引用這兩個連結
const FOOTER_GROUPS = [
  {
    title: "查資料",
    links: [
      { href: "/", label: "組織" },
      { href: "/diamond", label: "鑽石級組織" },
      { href: "/donors", label: "捐款企業" },
      { href: "/rankings", label: "年度募款排行" },
      { href: "/guides", label: "捐款指南" },
    ],
  },
  {
    title: "資料與引用",
    links: [
      { href: "/about", label: "資料說明" },
      { href: "/data", label: "開放資料" },
      { href: "/developers", label: "API" },
      { href: "/cite", label: "引用與媒體" },
    ],
  },
  {
    title: "關於本站",
    links: [
      { href: "/press", label: "新聞室" },
      { href: "/for-orgs", label: "給組織" },
      { href: "/orgs/apply", label: "申請收錄" },
      { href: "/privacy", label: "隱私權政策" },
      { href: "/terms", label: "服務條款" },
    ],
  },
] as const;

// 中文字型很大，Google 會切成多段 unicode-range，瀏覽器只下載頁面用到的字；不預載以免拖慢首屏
const notoSansTC = Noto_Sans_TC({ subsets: ["latin"], variable: "--font-noto-sans-tc", preload: false, display: "swap" });
const goRound = Chiron_GoRound_TC({ subsets: ["latin"], weight: ["700", "800"], variable: "--font-goround", preload: false, display: "swap", adjustFontFallback: false });
const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: SITE_NAME, template: `%s｜${SITE_NAME}` },
  description: SITE_DESCRIPTION,
  applicationName: SITE_NAME,
  openGraph: {
    type: "website",
    siteName: SITE_NAME,
    locale: "zh_TW",
    title: SITE_NAME,
    description: SITE_DESCRIPTION,
    images: [SITE_OG_IMAGE],
  },
  twitter: { card: "summary_large_image", title: SITE_NAME, description: SITE_DESCRIPTION, images: [SITE_OG_IMAGE] },
  // LK-301：AdSense 網站審核用的帳號標記（Google 接受 meta 標記驗證）；沒設發布商 ID 就不輸出
  ...(ADSENSE_CLIENT ? { other: { "google-adsense-account": ADSENSE_CLIENT } } : {}),
};

/** 品牌字標（LK-85）：NPOFile 是轉外框的 SVG，不靠字體載入；寬高比 3174:813 */
function Wordmark({ className }: { className: string }) {
  return <Image src="/brand/npofile-wordmark.svg" alt="NPOFile" width={3174} height={813} priority className={className} />;
}

// LK-79：全站一份 WebSite（含站內搜尋）與 Organization，讓搜尋引擎與 AI 認得這個網站是誰、怎麼搜
const SITE_JSON_LD = {
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "WebSite",
      "@id": `${SITE_URL}/#website`,
      name: SITE_NAME,
      alternateName: ["非營利檔案", "NPOFile"],
      url: `${SITE_URL}/`,
      inLanguage: "zh-Hant-TW",
      description: SITE_DESCRIPTION,
      potentialAction: {
        "@type": "SearchAction",
        target: { "@type": "EntryPoint", urlTemplate: `${SITE_URL}/?mode=db&q={search_term_string}` },
        "query-input": "required name=search_term_string",
      },
    },
    {
      "@type": "Organization",
      "@id": `${SITE_URL}/#publisher`,
      name: SITE_NAME,
      alternateName: ["非營利檔案", "NPOFile"],
      url: `${SITE_URL}/`,
      // LK-148：品牌標誌與一句話介紹，讓搜尋引擎與 AI 認得出版者
      logo: { "@type": "ImageObject", url: `${SITE_URL}/apple-icon.png` },
      description: SITE_DESCRIPTION,
      publishingPrinciples: `${SITE_URL}/about`,
      // LK-225：官方社群帳號
      sameAs: [SITE_INSTAGRAM_URL],
      // LK-276：官方聯絡信箱
      email: SITE_EMAIL,
    },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="zh-Hant-TW" className={`h-full antialiased ${notoSansTC.variable} ${goRound.variable} ${inter.variable}`}>
      {ADSENSE_CLIENT && (
        <head>
          {/* LK-301：AdSense 審核要求全站 <head> 放這段程式碼。只載入 Google 的程式，不會自己出廣告（後台沒開自動廣告）；
              id 跟 components/ad-slot.tsx 一樣，版位元件看到已載入就不重複插入 */}
          <script
            id="adsbygoogle-js"
            async
            src={`https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${ADSENSE_CLIENT}`}
            crossOrigin="anonymous"
          />
        </head>
      )}
      <body className="flex min-h-full flex-col font-sans">
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdString(SITE_JSON_LD) }} />
        <AuthProvider>
          <a
            href="#main"
            className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-xl focus:bg-white focus:px-4 focus:py-2 focus:shadow"
          >
            跳到主要內容
          </a>
          <header className="sticky top-0 z-30 border-b border-ink-200/80 bg-white/85 backdrop-blur supports-[backdrop-filter]:bg-white/75">
            {/* 手機（LK-85）：字標比舊的「檔」字方塊寬，選單換到第二排，第一排只放字標與登入狀態；sm 以上照舊一排 */}
            <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-3 px-4 py-2.5 sm:flex-nowrap sm:px-6">
              <div className="contents sm:flex sm:min-w-0 sm:items-center sm:gap-5">
                <Link href="/" className="flex min-h-[44px] shrink-0 items-center gap-3 py-1 text-brand-900 sm:min-h-0">
                  <Wordmark className="h-5 w-auto sm:h-6" />
                  <span className="hidden border-l border-brand-900 pl-3 text-xs leading-tight font-bold tracking-[0.2em] sm:block">
                    非營利
                    <br />
                    檔案
                  </span>
                  <span className="sr-only sm:hidden">非營利檔案</span>
                </Link>
                <div className="order-last -mx-2 mt-1 w-full sm:order-none sm:mx-0 sm:mt-0 sm:w-auto">
                  <Suspense fallback={<SiteNavFallback />}>
                    <SiteNav />
                  </Suspense>
                </div>
              </div>
              {/* 頁首搜尋（LK-142）：電腦是輸入框、手機是圖示；首頁本身有大搜尋框就不出現 */}
              <div className="flex shrink-0 items-center gap-2 md:gap-3">
                <Suspense fallback={<HeaderSearchFallback />}>
                  <HeaderSearch />
                </Suspense>
                <AuthStatus />
              </div>
            </div>
          </header>
          <PageViewTracker />
          <GoogleAnalytics />
          <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6 sm:py-10">
            <MotionProvider>{children}</MotionProvider>
          </main>
          <footer className="mt-8 border-t border-ink-200 bg-white">
            {/* LK-195：連結分三組直欄（掃讀快、層級清楚），資料來源退到最底一列、字色更淡，不跟導覽搶 */}
            <div className="mx-auto max-w-6xl px-4 pt-10 pb-8 sm:px-6">
              <div className="grid gap-8 md:grid-cols-[minmax(0,1fr)_auto] md:gap-16">
                <div className="flex flex-col items-start gap-4">
                  <p className="flex items-center gap-3 text-brand-900">
                    <Wordmark className="h-6 w-auto" />
                    <span className="border-l border-brand-900 pl-3 text-xs leading-tight font-bold tracking-[0.2em]">
                      非營利
                      <br />
                      檔案
                    </span>
                  </p>
                  {/* LK-225 官方 IG、LK-276 官方信箱；手機點擊區 44px */}
                  <div className="flex flex-wrap gap-2">
                    <a
                      href={SITE_INSTAGRAM_URL}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex min-h-[44px] items-center gap-2 rounded-full border border-ink-200 px-3.5 text-sm text-ink-700 hover:border-brand-300 hover:text-brand-800 md:min-h-9"
                    >
                      <InstagramIcon className="size-4" />
                      在 Instagram 追蹤我們
                      <span className="text-ink-500">@npofile</span>
                    </a>
                    <a
                      href={`mailto:${SITE_EMAIL}`}
                      className="inline-flex min-h-[44px] items-center gap-2 rounded-full border border-ink-200 px-3.5 text-sm text-ink-700 hover:border-brand-300 hover:text-brand-800 md:min-h-9"
                    >
                      <MailIcon className="size-4" />
                      寫信給我們
                      <span className="text-ink-500">{SITE_EMAIL}</span>
                    </a>
                    {/* LK-289：小額支持；沒設 SUPPORT_URL 就不出現 */}
                    {SUPPORT_URL && (
                      <a
                        href={SUPPORT_URL}
                        target="_blank"
                        rel="noopener noreferrer"
                        data-track="support_click"
                        className="inline-flex min-h-[44px] items-center gap-2 rounded-full border border-brand-300 bg-brand-50 px-3.5 text-sm font-medium text-brand-800 hover:border-brand-500 md:min-h-9"
                      >
                        <HeartIcon className="size-4" />
                        支持 NPOFile
                      </a>
                    )}
                  </div>
                </div>
                <nav aria-label="頁尾" className="grid grid-cols-2 gap-x-6 gap-y-6 sm:grid-cols-3 md:gap-x-14">
                  {FOOTER_GROUPS.map((group) => (
                    <div key={group.title}>
                      <h2 className="text-xs font-semibold tracking-wider text-ink-500">{group.title}</h2>
                      {/* LK-101：手機上每個頁尾連結至少 44px 高的點擊區，md 以上還原原本行高 */}
                      <ul className="mt-2 text-sm [&_a]:inline-flex [&_a]:min-h-[44px] [&_a]:items-center md:mt-3 md:space-y-2 md:[&_a]:min-h-0">
                        {group.links.map((link) => (
                          <li key={link.href}>
                            <Link href={link.href} className="text-ink-700 hover:text-brand-800 hover:underline">
                              {link.label}
                            </Link>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </nav>
              </div>
              <div className="mt-8 border-t border-ink-200 pt-6">
                <p className="max-w-4xl text-xs leading-relaxed text-ink-500">
                  <span className="font-semibold text-ink-600">資料來源</span>
                  <span aria-hidden className="mx-1.5 text-ink-300">
                    |
                  </span>
                  衛生福利部公益勸募管理系統（含捐贈人清冊）、{GRANT_AGENCIES}的補(捐)助季報、臺北市政府勞動局違反勞動基準法事業單位公布總表、勞動部違反勞動法令事業單位查詢系統、環境部列管事業污染源裁處資料、行政院公共工程委員會拒絕往來廠商公告、衛生福利部社福人員勞動申訴及溝通平臺違規停止補助名單、財政部非營利事業機關團體資料集與全國營業(稅籍)登記資料集、經濟部商工登記公示資料、證交所與櫃買中心企業 ESG 資訊揭露彙總資料（依政府資料開放授權條款－第 1 版利用）；公開資訊觀測站重大訊息、保險業公開資訊觀測站捐贈情形表、衛生福利部社會及家庭署兒少法裁罰專區；挖貝 WaBay 群眾集資專案頁。資料以各來源公告為準。
                </p>
              </div>
            </div>
          </footer>
        </AuthProvider>
      </body>
    </html>
  );
}
