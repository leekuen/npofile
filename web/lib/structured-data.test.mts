// 各頁結構化資料（LK-148）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { categoryPageJsonLd, collectionPageJsonLd, donorPageJsonLd, faqPageJsonLd, orgPageJsonLd } from "./structured-data.ts";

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
  wikidata_qid: "",
  mission: null,
  public_raised: { total: 0, permit: 0, crowdfunding: 0, crowdfunding_counted: 0 },
  grants: [] as never,
  penalty_count_5y: 0,
  penalty_major_count: 0,
  penalties: [] as never,
  updated_at: "2026-11-30T03:00:00+08:00",
  has_data: true,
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

test("主題落地頁（LK-165）：CollectionPage＋ItemList 順序同畫面＋麵包屑", () => {
  const ld = collectionPageJsonLd("https://x/categories/welfare/taipei", {
    name: "臺北市的社會福利非營利組織",
    description: "描述",
    crumbs: [
      { name: "社會福利領域的非營利組織", path: "/categories/welfare" },
      { name: "臺北市", path: "/categories/welfare/taipei" },
    ],
    listName: "近 5 年公開募款較多",
    orgs: [
      { ubn: "00969129", name: "甲會" },
      { ubn: "11111111", name: "乙會" },
    ],
  });
  const list = byType(ld, "CollectionPage").mainEntity as Node;
  assert.deepEqual((list.itemListElement as Node[]).map((i) => [i.position, i.name]), [[1, "甲會"], [2, "乙會"]]);
  assert.equal((byType(ld, "BreadcrumbList").itemListElement as Node[]).length, 3);
  const empty = collectionPageJsonLd("https://x/r", { name: "n", description: "d", crumbs: [], listName: "l", orgs: [] });
  assert.equal(byType(empty, "CollectionPage").mainEntity, undefined);
});

test("引用與媒體頁：WebPage＋麵包屑（LK-180）", async () => {
  const { citePageJsonLd } = await import("./structured-data.ts");
  const ld = citePageJsonLd("https://npofile.example/cite", { name: "引用與媒體", description: "說明" });
  const page = byType(ld, "WebPage");
  assert.equal(page.url, "https://npofile.example/cite");
  assert.deepEqual(page.breadcrumb, { "@id": "https://npofile.example/cite#breadcrumb" });
  const crumbs = byType(ld, "BreadcrumbList").itemListElement as { name: string; position: number }[];
  assert.deepEqual(crumbs.map((c) => [c.position, c.name]), [[1, "首頁"], [2, "引用與媒體"]]);
});

test("資料集：有開放資料時 distribution 是 14 個檔加 zip，附授權與資料日期；沒有時維持原樣", async () => {
  const { siteDatasetJsonLd } = await import("./structured-data.ts");
  const file = (name: string) => ({ name, bytes: 10 });
  const datasets = ["organizations", "fundraising", "penalties", "grants", "donations", "donors", "taxonomy"].map((n) => ({
    name: n,
    title: n,
    csv: file(`${n}.csv`),
    json: file(`${n}.json`),
  }));
  const od = { data_date: "2026-12-02", license: { url: "https://creativecommons.org/licenses/by/4.0/" }, zip: { alias: "npofile-open-data.zip", bytes: 5 }, datasets };
  const ld = siteDatasetJsonLd("https://x/about", [], undefined, od) as Node;
  const dist = ld.distribution as Node[];
  assert.equal(dist.length, 15);
  assert.ok(dist.every((d) => d["@type"] === "DataDownload" && typeof d.contentUrl === "string" && d.encodingFormat));
  assert.equal(dist.filter((d) => d.encodingFormat === "text/csv").length, 7);
  assert.ok(dist.some((d) => String(d.contentUrl).endsWith("/data/npofile-open-data.zip")));
  assert.equal(ld.dateModified, "2026-12-02");
  assert.match(String(ld.license), /creativecommons/);
  assert.equal(siteDatasetJsonLd("https://x/about", []).distribution, undefined);
});
