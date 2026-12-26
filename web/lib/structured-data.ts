// 各頁給搜尋引擎與 AI 讀的 schema.org 結構化資料（LK-148）。
// 純函式，不碰 React，方便測試；文字與數字都來自頁面上本來就公開的內容（不藏只給爬蟲看的字）。
import { orgFaq, orgJsonLd, orgSummarySentence } from "./org-seo.ts";
import { categoryMetaDescription, categoryTitle, donorMetaDescription, donorTitle } from "./page-seo.ts";
import { SITE_NAME, SITE_URL } from "./site.ts";
import type { CategoryOverview, DonorDetail, OrgDetail } from "./types.ts";

const WEBSITE_ID = `${SITE_URL}/#website`;
const PUBLISHER_ID = `${SITE_URL}/#publisher`;

type Crumb = { name: string; path: string };

function abs(path: string): string {
  return `${SITE_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

/** 麵包屑：首頁 › … › 這一頁。path 是站內路徑 */
export function breadcrumbLd(pageUrl: string, crumbs: Crumb[]): Record<string, unknown> {
  return {
    "@type": "BreadcrumbList",
    "@id": `${pageUrl}#breadcrumb`,
    itemListElement: [{ name: "首頁", path: "/" }, ...crumbs].map((c, i) => ({
      "@type": "ListItem",
      position: i + 1,
      name: c.name,
      item: abs(c.path),
    })),
  };
}

/** 這一頁本身：屬於哪個網站、講的是誰、最後更新、誰出版 */
function webPageLd(
  pageUrl: string,
  opts: { type?: string; name: string; description: string; aboutId?: string; dateModified?: string },
): Record<string, unknown> {
  return {
    "@type": opts.type ?? "WebPage",
    "@id": `${pageUrl}#webpage`,
    url: pageUrl,
    name: opts.name,
    description: opts.description,
    inLanguage: "zh-Hant-TW",
    isPartOf: { "@id": WEBSITE_ID },
    publisher: { "@id": PUBLISHER_ID },
    breadcrumb: { "@id": `${pageUrl}#breadcrumb` },
    ...(opts.aboutId ? { about: { "@id": opts.aboutId }, mainEntity: { "@id": opts.aboutId } } : {}),
    ...(opts.dateModified ? { dateModified: opts.dateModified } : {}),
  };
}

type PageOrg = Parameters<typeof orgFaq>[0] & Pick<OrgDetail, "categories" | "logo" | "wikidata_qid">;

/** 組織頁：WebPage＋麵包屑（首頁 › 主要領域 › 組織）＋NGO＋常見問答（LK-162，跟頁面下方那一區同一份） */
export function orgPageJsonLd(org: PageOrg, pageUrl: string, title: string): Record<string, unknown> {
  const field = org.categories?.fields?.[0];
  const ngo = orgJsonLd(org, pageUrl);
  if (org.logo?.url) ngo.logo = abs(org.logo.url);
  return {
    "@context": "https://schema.org",
    "@graph": [
      webPageLd(pageUrl, {
        type: "ProfilePage",
        name: title,
        description: orgSummarySentence(org),
        aboutId: `${pageUrl}#org`,
        dateModified: org.updated_at,
      }),
      breadcrumbLd(pageUrl, [
        ...(field ? [{ name: field.label, path: `/categories/${field.code}` }] : []),
        { name: org.name, path: `/orgs/${org.ubn}` },
      ]),
      ngo,
      faqNode(pageUrl, orgFaq(org)),
    ],
  };
}

type PageDonor = Pick<DonorDetail, "id" | "name" | "ubn" | "kind" | "kind_label" | "total" | "org_count" | "donation_count"> &
  Partial<Pick<DonorDetail, "registered_name" | "address">>;

/** 捐款企業頁：WebPage＋麵包屑（首頁 › 捐款企業 › 這家）＋企業（有統編放 taxID） */
export function donorPageJsonLd(donor: PageDonor, pageUrl: string): Record<string, unknown> {
  const entity: Record<string, unknown> = {
    "@type": donor.kind === "company" ? "Corporation" : "Organization",
    "@id": `${pageUrl}#donor`,
    name: donor.name,
    url: pageUrl,
  };
  if (donor.registered_name && donor.registered_name !== donor.name) entity.legalName = donor.registered_name;
  if (donor.ubn) {
    entity.taxID = donor.ubn;
    entity.identifier = { "@type": "PropertyValue", propertyID: "統一編號", value: donor.ubn };
  }
  if (donor.address) entity.address = { "@type": "PostalAddress", addressCountry: "TW", streetAddress: donor.address };
  return {
    "@context": "https://schema.org",
    "@graph": [
      webPageLd(pageUrl, {
        type: "ProfilePage",
        name: donorTitle(donor),
        description: donorMetaDescription(donor),
        aboutId: `${pageUrl}#donor`,
      }),
      breadcrumbLd(pageUrl, [
        { name: "捐款企業", path: "/donors" },
        { name: donor.name, path: `/donors/${donor.id}` },
      ]),
      entity,
    ],
  };
}

type PageCategory = Pick<
  CategoryOverview,
  "code" | "label" | "dimension" | "parent" | "org_count" | "raised_5y" | "penalized_5y" | "since_roc_year" | "top_raised"
>;

/** 領域頁：CollectionPage＋麵包屑＋近 5 年募款前幾名的組織清單 */
export function categoryPageJsonLd(c: PageCategory, pageUrl: string): Record<string, unknown> {
  const crumbs: Crumb[] = [];
  if (c.parent) crumbs.push({ name: c.parent.label, path: `/categories/${c.parent.code}` });
  crumbs.push({ name: categoryTitle(c), path: `/categories/${c.code}` });
  const page = webPageLd(pageUrl, { type: "CollectionPage", name: categoryTitle(c), description: categoryMetaDescription(c) });
  if (c.top_raised.length > 0) {
    page.mainEntity = {
      "@type": "ItemList",
      name: `${categoryTitle(c)}：近 5 年公開募款較多的組織`,
      numberOfItems: c.top_raised.length,
      itemListElement: c.top_raised.map((o, i) => ({
        "@type": "ListItem",
        position: i + 1,
        name: o.name,
        url: abs(`/orgs/${o.ubn}`),
      })),
    };
  }
  return { "@context": "https://schema.org", "@graph": [page, breadcrumbLd(pageUrl, crumbs)] };
}

/** 主題落地頁（LK-165：領域×縣市、年度排行）：CollectionPage＋麵包屑＋頁面上那份組織清單（順序同畫面） */
export function collectionPageJsonLd(
  pageUrl: string,
  opts: { name: string; description: string; crumbs: Crumb[]; listName: string; orgs: { ubn: string; name: string }[] },
): Record<string, unknown> {
  const page = webPageLd(pageUrl, { type: "CollectionPage", name: opts.name, description: opts.description });
  if (opts.orgs.length > 0) {
    page.mainEntity = {
      "@type": "ItemList",
      name: opts.listName,
      numberOfItems: opts.orgs.length,
      itemListElement: opts.orgs.map((o, i) => ({ "@type": "ListItem", position: i + 1, name: o.name, url: abs(`/orgs/${o.ubn}`) })),
    };
  }
  return { "@context": "https://schema.org", "@graph": [page, breadcrumbLd(pageUrl, opts.crumbs)] };
}

/** 常見問答（畫面上看得到的同一份問答） */
export function faqPageJsonLd(pageUrl: string, faq: { q: string; a: string }[]): Record<string, unknown> {
  return { "@context": "https://schema.org", ...faqNode(pageUrl, faq) };
}

function faqNode(pageUrl: string, faq: { q: string; a: string }[]): Record<string, unknown> {
  return {
    "@type": "FAQPage",
    "@id": `${pageUrl}#faq`,
    url: pageUrl,
    inLanguage: "zh-Hant-TW",
    mainEntity: faq.map((f) => ({
      "@type": "Question",
      name: f.q,
      acceptedAnswer: { "@type": "Answer", text: f.a },
    })),
  };
}

/** 整個資料庫當成一份資料集（資料說明頁）：讓 Google 資料集搜尋與 AI 知道資料從哪來、涵蓋什麼 */
export function siteDatasetJsonLd(
  pageUrl: string,
  sources: { name: string; url: string }[],
  sinceYear?: number,
  openData?: OpenDataLdInput | null,
): Record<string, unknown> {
  return {
    "@context": "https://schema.org",
    "@type": "Dataset",
    "@id": `${SITE_URL}/#dataset`,
    name: `${SITE_NAME}：台灣非營利組織公開資訊彙整`,
    alternateName: "台灣非營利組織募款、捐款、政府補助、財務與裁罰紀錄",
    description:
      "彙整台灣約十萬個財政部登記的非營利事業機關團體，以及其中有公開紀錄的組織之公益勸募活動與實募金額、捐贈人清冊、群眾集資、政府補助、財務報告與年報、受裁罰紀錄（重大、一般、輕微分級）、法院登記公告與資訊揭露層級。資料來自衛福部、財政部、勞動部、環境部等政府公開資料與組織官網，每天凌晨更新。",
    url: pageUrl,
    inLanguage: "zh-Hant-TW",
    keywords: ["非營利組織", "NPO", "公益勸募", "捐款", "政府補助", "裁罰", "財務報告", "資訊揭露", "台灣"],
    creator: { "@id": PUBLISHER_ID },
    publisher: { "@id": PUBLISHER_ID },
    isAccessibleForFree: true,
    spatialCoverage: { "@type": "Place", name: "臺灣", address: { "@type": "PostalAddress", addressCountry: "TW" } },
    ...(sinceYear ? { temporalCoverage: `${sinceYear}/..` } : {}),
    isBasedOn: sources.map((s) => ({ "@type": "CreativeWork", name: s.name, url: s.url })),
    ...(openData ? openDataLd(openData) : {}),
  };
}

type OpenDataLdInput = {
  data_date: string;
  license: { url: string };
  zip: { alias: string; bytes: number };
  datasets: { name: string; title: string; csv: { name: string; bytes: number }; json: { name: string; bytes: number } }[];
};

/** 開放資料下載（LK-175）：每個檔一個 DataDownload（每份資料 × CSV、JSON，加整包 zip；LK-256 起捐款兩份不再提供），授權與資料日期 */
function openDataLd(d: OpenDataLdInput): Record<string, unknown> {
  const dl = (name: string, file: string, format: string, bytes: number) => ({
    "@type": "DataDownload",
    name,
    encodingFormat: format,
    contentUrl: abs(`/data/${file}`),
    contentSize: `${bytes} B`,
  });
  return {
    license: d.license.url,
    dateModified: d.data_date,
    distribution: [
      ...d.datasets.flatMap((s) => [
        dl(`${s.title}（CSV）`, s.csv.name, "text/csv", s.csv.bytes),
        dl(`${s.title}（JSON）`, s.json.name, "application/json", s.json.bytes),
      ]),
      dl("全部資料集（zip）", d.zip.alias, "application/zip", d.zip.bytes),
    ],
  };
}

/** 「引用與媒體」頁（LK-180）：WebPage＋麵包屑（首頁 › 引用與媒體） */
export function citePageJsonLd(pageUrl: string, opts: { name: string; description: string }): Record<string, unknown> {
  return {
    "@context": "https://schema.org",
    "@graph": [webPageLd(pageUrl, opts), breadcrumbLd(pageUrl, [{ name: opts.name, path: "/cite" }])],
  };
}

/** 新聞室列表（LK-189）：CollectionPage＋麵包屑 */
export function pressIndexJsonLd(pageUrl: string, opts: { name: string; description: string }): Record<string, unknown> {
  return {
    "@context": "https://schema.org",
    "@graph": [
      webPageLd(pageUrl, { ...opts, type: "CollectionPage" }),
      breadcrumbLd(pageUrl, [{ name: opts.name, path: "/press" }]),
    ],
  };
}

/** 單篇新聞稿（LK-189）：NewsArticle＋麵包屑（首頁 › 新聞室 › 這一篇）；文字都是頁面上看得到的那些 */
export function pressArticleJsonLd(
  pageUrl: string,
  r: { title: string; summary: string; published_at: string; updated_at: string; body: string; slug: string; imageUrls?: string[] },
): Record<string, unknown> {
  return {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "NewsArticle",
        "@id": `${pageUrl}#article`,
        url: pageUrl,
        mainEntityOfPage: pageUrl,
        headline: r.title,
        description: r.summary,
        articleBody: r.body,
        datePublished: r.published_at,
        dateModified: r.updated_at,
        inLanguage: "zh-Hant-TW",
        image: (r.imageUrls?.length ? r.imageUrls : ["/brand/og-default.png"]).map(abs),
        author: { "@id": PUBLISHER_ID },
        publisher: { "@id": PUBLISHER_ID },
        isPartOf: { "@id": WEBSITE_ID },
      },
      breadcrumbLd(pageUrl, [
        { name: "新聞室", path: "/press" },
        { name: r.title, path: `/press/${r.slug}` },
      ]),
    ],
  };
}

/** 捐款指南列表（LK-251）：CollectionPage＋麵包屑＋各篇清單 */
export function guidesIndexJsonLd(
  pageUrl: string,
  opts: { name: string; description: string; guides: { title: string; path: string }[] },
): Record<string, unknown> {
  const page = webPageLd(pageUrl, { name: opts.name, description: opts.description, type: "CollectionPage" });
  page.mainEntity = {
    "@type": "ItemList",
    name: opts.name,
    numberOfItems: opts.guides.length,
    itemListElement: opts.guides.map((g, i) => ({ "@type": "ListItem", position: i + 1, name: g.title, url: abs(g.path) })),
  };
  return { "@context": "https://schema.org", "@graph": [page, breadcrumbLd(pageUrl, [{ name: opts.name, path: "/guides" }])] };
}

/** 單篇捐款指南（LK-251）：Article＋麵包屑（首頁 › 捐款指南 › 這一篇）＋頁面上那份常見問題 */
export function guideArticleJsonLd(
  pageUrl: string,
  g: { title: string; description: string; path: string; published: string; checked: string; faq: { q: string; a: string }[]; citations: string[] },
): Record<string, unknown> {
  return {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "Article",
        "@id": `${pageUrl}#article`,
        url: pageUrl,
        mainEntityOfPage: pageUrl,
        headline: g.title,
        description: g.description,
        datePublished: g.published,
        dateModified: g.checked,
        inLanguage: "zh-Hant-TW",
        image: [abs("/brand/og-default.png")],
        author: { "@id": PUBLISHER_ID },
        publisher: { "@id": PUBLISHER_ID },
        isPartOf: { "@id": WEBSITE_ID },
        citation: g.citations,
      },
      breadcrumbLd(pageUrl, [
        { name: "捐款指南", path: "/guides" },
        { name: g.title, path: g.path },
      ]),
      ...(g.faq.length > 0 ? [faqNode(pageUrl, g.faq)] : []),
    ],
  };
}

/** 年度公益勸募數據報告（LK-303）：Article（結論句）＋Dataset（同一份數字）＋麵包屑；文字都是頁面上看得到的那些 */
export function yearReportJsonLd(
  pageUrl: string,
  r: {
    title: string;
    description: string;
    path: string;
    year: number;
    dataDate: string;
    findings: string[];
    variables: { name: string; value: string; description: string }[];
    sourceName: string;
    sourceUrl: string;
    licenseUrl: string;
  },
): Record<string, unknown> {
  const western = r.year + 1911;
  return {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "Article",
        "@id": `${pageUrl}#article`,
        url: pageUrl,
        mainEntityOfPage: pageUrl,
        headline: r.title,
        description: r.description,
        articleBody: r.findings.join("\n"),
        dateModified: r.dataDate,
        inLanguage: "zh-Hant-TW",
        image: [abs("/brand/og-default.png")],
        author: { "@id": PUBLISHER_ID },
        publisher: { "@id": PUBLISHER_ID },
        isPartOf: { "@id": WEBSITE_ID },
        about: { "@id": `${pageUrl}#dataset` },
      },
      {
        "@type": "Dataset",
        "@id": `${pageUrl}#dataset`,
        name: `${r.title}（統計表）`,
        description: r.description,
        url: pageUrl,
        inLanguage: "zh-Hant-TW",
        keywords: ["公益勸募", "實募金額", "成果備查", "裁罰", "非營利組織", "台灣", `民國 ${r.year} 年`, `${western}`],
        temporalCoverage: `${western}`,
        dateModified: r.dataDate,
        creator: { "@id": PUBLISHER_ID },
        publisher: { "@id": PUBLISHER_ID },
        license: r.licenseUrl,
        isAccessibleForFree: true,
        spatialCoverage: { "@type": "Place", name: "臺灣", address: { "@type": "PostalAddress", addressCountry: "TW" } },
        isBasedOn: { "@type": "CreativeWork", name: r.sourceName, url: r.sourceUrl },
        variableMeasured: r.variables.map((v) => ({
          "@type": "PropertyValue",
          name: v.name,
          value: v.value,
          description: v.description,
        })),
      },
      breadcrumbLd(pageUrl, [{ name: r.title, path: r.path }]),
    ],
  };
}
