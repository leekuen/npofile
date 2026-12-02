import type { MetadataRoute } from "next";

import { absoluteUrl } from "@/lib/site";

// LK-79：一般搜尋引擎與 AI 搜尋／助理的爬蟲都明確放行（明列出來，Cloudflare 或日後有人加全站規則時一眼看得出意圖）。
// 只擋登入、註冊與後台；/api/ 是給前台自己用的 JSON，不讓爬蟲直接吃。
const AI_BOTS = [
  "GPTBot",
  "OAI-SearchBot",
  "ChatGPT-User",
  "ClaudeBot",
  "Claude-SearchBot",
  "Claude-User",
  "PerplexityBot",
  "Perplexity-User",
  "Google-Extended",
  "Applebot-Extended",
  "Bingbot",
  "CCBot",
];

const DISALLOW = ["/api/", "/admin/", "/login", "/register", "/watch"]; // LK-187：我的關注只給本人
// LK-175：/data/ 是開放資料下載檔，明確放行
// LK-148：組織標誌與揭露徽章是圖片，結構化資料（NGO 的 logo）與組織官網會引用，要讓爬蟲讀得到
// LK-176：公開 API 的規格檔要讓 AI 代理與爬蟲讀得到；其他 /api/ 照擋（不把 API 當網頁收）；LK-175：開放資料下載檔
const ALLOW = ["/", "/data/", "/api/orgs/*/logo", "/api/orgs/*/badge.svg", "/api/v1/openapi.json"];

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      { userAgent: "*", allow: ALLOW, disallow: DISALLOW },
      { userAgent: AI_BOTS, allow: ALLOW, disallow: DISALLOW },
    ],
    sitemap: absoluteUrl("/sitemap.xml"),
  };
}
