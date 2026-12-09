// 捐款指南（LK-251）：make test-web
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { POPULAR_COUNT, POPULAR_GROUPS } from "./guide-orgs.ts";
import { formatGuideDate, getGuide, guidePath, GUIDES, lawUrl } from "./guides.ts";
import { guideArticleJsonLd } from "./structured-data.ts";

test("代稱不重複、標題與描述各篇不同", () => {
  for (const key of ["slug", "title", "description"] as const) {
    const values = GUIDES.map((g) => g[key]);
    assert.equal(new Set(values).size, values.length, key);
  }
  assert.equal(GUIDES.length, 7);
});

test("每篇都有常見問題、出處與目錄裡的 faq／sources 錨點；出處都是 https", () => {
  for (const g of GUIDES) {
    assert.ok(g.faq.length > 0, g.slug);
    assert.ok(g.sources.length > 0, g.slug);
    assert.ok(g.sources.every((s) => s.url.startsWith("https://")), g.slug);
    const ids = g.toc.map(([id]) => id);
    assert.ok(ids.includes("faq") && ids.includes("sources"), g.slug);
    assert.equal(new Set(ids).size, ids.length, `${g.slug} 目錄錨點重複`);
    assert.match(g.checked, /^\d{4}-\d{2}-\d{2}$/);
  }
});

test("法條網址與日期格式", () => {
  assert.equal(lawUrl("D0050138", 7), "https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=D0050138&flno=7");
  assert.equal(formatGuideDate("2026-12-07"), "2026 年 12 月 7 日");
  assert.equal(guidePath("fundraising-permit"), "/guides/fundraising-permit");
  assert.equal(getGuide("nope"), undefined);
});

test("後端 IndexNow 的指南清單跟前台同一份", () => {
  const py = readFileSync(new URL("../../server/orgs/management/commands/indexnow_ping.py", import.meta.url), "utf8");
  const block = py.match(/GUIDE_PAGES = \[([\s\S]*?)\]/)![1];
  const paths = [...block.matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  assert.deepEqual(paths, ["/guides", ...GUIDES.map((g) => guidePath(g.slug))]);
});

test("Article＋麵包屑＋FAQPage", () => {
  const g = GUIDES[0];
  const ld = guideArticleJsonLd(`https://npofile.example${guidePath(g.slug)}`, {
    title: g.title,
    description: g.description,
    path: guidePath(g.slug),
    published: g.published,
    checked: g.checked,
    faq: g.faq,
    citations: g.sources.map((s) => s.url),
  });
  const types = (ld["@graph"] as Record<string, unknown>[]).map((n) => n["@type"]);
  assert.deepEqual(types, ["Article", "BreadcrumbList", "FAQPage"]);
  const crumbs = (ld["@graph"] as Record<string, unknown>[])[1].itemListElement as { name: string }[];
  assert.deepEqual(crumbs.map((c) => c.name), ["首頁", "捐款指南", g.title]);
});

test("捐款機構推薦名單（LK-259）：統編 8 碼不重複、一次查詢不超過後端上限 60、領域代碼認得", () => {
  const ubns = POPULAR_GROUPS.flatMap((g) => g.orgs.map(([u]) => u));
  assert.ok(ubns.every((u) => /^\d{8}$/.test(u)));
  assert.equal(new Set(ubns).size, ubns.length);
  assert.equal(POPULAR_COUNT, ubns.length);
  const fields = new Set(["welfare", "education", "culture", "health", "environment", "animal", "international", "rights"]);
  for (const g of POPULAR_GROUPS) {
    assert.ok(g.orgs.length <= 60, g.id);
    assert.ok(fields.has(g.field), g.id);
  }
  assert.ok(getGuide("popular-charities")!.title.includes(String(POPULAR_COUNT)));
});
