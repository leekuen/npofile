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

const DISALLOW = ["/api/", "/admin/", "/login", "/register"];

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      { userAgent: "*", allow: "/", disallow: DISALLOW },
      { userAgent: AI_BOTS, allow: "/", disallow: DISALLOW },
    ],
    sitemap: absoluteUrl("/sitemap.xml"),
  };
}
