// 各頁結構化資料（LK-148）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { categoryPageJsonLd, donorPageJsonLd, faqPageJsonLd, orgPageJsonLd } from "./structured-data.ts";

type Node = Record<string, unknown>;
const graph = (ld: Node) => ld["@graph"] as Node[];
const byType = (ld: Node, t: string) => graph(ld).find((n) => n["@type"] === t)!;

const org = {
  ubn: "00969129",
  name: "財團法人測試基金會",
  city: "臺北市",
  org_type: "財團法人",
  status: "active" as const,
  status_label: "營運中",
  registered_address: "",
  website: "",
  mission: null,
  public_raised: { total: 0, permit: 0, crowdfunding: 0, crowdfunding_counted: 0 },
  grants: [] as never,
  penalty_count_5y: 0,
  penalty_major_count: 0,
  penalties: [] as never,
  updated_at: "2026-11-30T03:00:00+08:00",
  categories: { fields: [{ code: "welfare", label: "社會福利", subs: [] }], targets: [] } as never,
  logo: { url: "/api/orgs/00969129/logo" } as never,
  since_roc_year: 111,
  levels: { level: 1, medal: "銅", name: "身分可查", max_level: 4, active: true, layers: [{ met: true }, { met: false }] } as never,
};

test("組織頁：ProfilePage＋麵包屑（首頁 › 領域 › 組織）＋NGO，更新日與標誌", () => {
  const ld = orgPageJsonLd(org, "https://x/orgs/00969129", "標題");
  const page = byType(ld, "ProfilePage");
  assert.equal(page.dateModified, "2026-11-30T03:00:00+08:00");
  assert.deepEqual(page.mainEntity, { "@id": "https://x/orgs/00969129#org" });
  const crumbs = (byType(ld, "BreadcrumbList").itemListElement as Node[]).map((c) => c.name);
  assert.deepEqual(crumbs, ["首頁", "社會福利", "財團法人測試基金會"]);
  assert.match(String(byType(ld, "NGO").logo), /\/api\/orgs\/00969129\/logo$/);
});

test("組織頁 graph 帶常見問答（LK-162）：跟畫面同一份 orgFaq", () => {
  const faq = byType(orgPageJsonLd(org, "https://x/orgs/00969129", "標題"), "FAQPage");
  assert.equal(faq["@id"], "https://x/orgs/00969129#faq");
  assert.equal(faq["@context"], undefined);
  const qs = (faq.mainEntity as Node[]).map((q) => q.name);
  assert.deepEqual(qs, [
    "財團法人測試基金會有被裁罰過嗎？",
    "財團法人測試基金會近 5 年募了多少錢？",
    "財團法人測試基金會的揭露層級是幾級？",
    "財團法人測試基金會的統一編號是多少？",
  ]);
});

test("捐款企業頁：公司是 Corporation，有統編才放 taxID", () => {
  const base = { id: 7, name: "甲公司", ubn: "", kind: "company", kind_label: "企業", total: 100, org_count: 1, donation_count: 1 } as const;
  assert.equal(byType(donorPageJsonLd(base as never, "https://x/donors/7"), "Corporation").taxID, undefined);
  const withUbn = byType(donorPageJsonLd({ ...base, ubn: "12345678" } as never, "https://x/donors/7"), "Corporation");
  assert.equal(withUbn.taxID, "12345678");
});

test("領域頁：CollectionPage 帶募款較多的組織清單", () => {
  const ld = categoryPageJsonLd(
    {
      code: "welfare.family",
      label: "家庭支持",
      dimension: "field",
      parent: { code: "welfare", label: "社會福利" },
      org_count: 3,
      raised_5y: 0,
      penalized_5y: 0,
      since_roc_year: 111,
      top_raised: [{ ubn: "00969129", name: "甲會", city: "", disclosure_level: 1, raised_5y: 1 }],
    },
    "https://x/categories/welfare.family",
  );
  const list = byType(ld, "CollectionPage").mainEntity as Node;
  assert.equal((list.itemListElement as Node[])[0].name, "甲會");
  assert.equal((byType(ld, "BreadcrumbList").itemListElement as Node[]).length, 3);
});

test("FAQPage 的問答數跟輸入一樣", () => {
  const ld = faqPageJsonLd("https://x/for-orgs", [{ q: "問", a: "答" }]);
  assert.equal((ld.mainEntity as Node[]).length, 1);
  assert.equal(ld["@context"], "https://schema.org");
});
