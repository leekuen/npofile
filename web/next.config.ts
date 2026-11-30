import type { NextConfig } from "next";

const API_BASE = process.env.API_BASE ?? "http://127.0.0.1:8000";

// LK-79：這些爬蟲不跑 JavaScript。Next 對動態頁預設把 <title>、description 晚一點用串流塞進頁面，
// 列在這裡的才會在 <head> 一開始就拿到。Next 內建清單已有 Google、Bing、Apple 等，這裡補上 AI 搜尋與助理的爬蟲。
const HTML_LIMITED_BOTS =
  /[\w-]+-Google|Google-[\w-]+|Chrome-Lighthouse|Slurp|DuckDuckBot|baiduspider|yandex|sogou|bitlybot|tumblr|vkShare|quora link preview|redditbot|ia_archiver|Bingbot|BingPreview|applebot|facebookexternalhit|facebookcatalog|Twitterbot|LinkedInBot|Slackbot|Discordbot|WhatsApp|SkypeUriPreview|Yeti|googleweblight|GPTBot|OAI-SearchBot|ChatGPT-User|ClaudeBot|Claude-SearchBot|Claude-User|anthropic-ai|PerplexityBot|Perplexity-User|CCBot|Bytespider|Amazonbot|meta-externalagent|DuckAssistBot|MistralAI-User|cohere-ai/i;

const nextConfig: NextConfig = {
  cacheComponents: true,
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
  // LK-93：/orgs 沒有頁面（組織頁在 /orgs/<統編>），轉到查資料庫；Next 會把原本的查詢參數一起帶過去
  redirects() {
    return [{ source: "/orgs", destination: "/?mode=db", permanent: false }];
  },
  // 瀏覽器端的 /api/* 轉給 Django：同源，登入 cookie 與 CSRF 才會生效
  rewrites() {
    return [{ source: "/api/:path*", destination: `${API_BASE}/api/:path*` }];
  },
};

export default nextConfig;
