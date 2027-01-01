// 捐款企業頁、分類頁的標題與描述（LK-138）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { categoryMetaDescription, categoryTitle, donorMetaDescription, donorTitle, searchResultRobots } from "./page-seo.ts";

const donor = {
  name: "中國信託商業銀行",
  ubn: "",
  kind_label: "企業",
  total: 2036750124,
  org_count: 8,
  donation_count: 39,
};

test("捐款企業標題用名稱", () => {
  assert.equal(donorTitle(donor), "中國信託商業銀行的公開捐款紀錄");
});

test("捐款企業描述：總額、組織數、筆數；沒有統編不寫統編", () => {
  const d = donorMetaDescription(donor);
  assert.match(d, /^中國信託商業銀行（企業）近 5 年公開捐款 2,036,750,124 元，捐給 8 個組織，共 39 筆。/);
  assert.doesNotMatch(d, /統一編號/);
});

test("捐款企業描述：有統編就寫；沒有捐款紀錄不寫 0 元", () => {
  const d = donorMetaDescription({ ...donor, ubn: "12345678", total: 0, org_count: 0, donation_count: 0 });
  assert.match(d, /（企業，統一編號 12345678）近 5 年沒有公開捐款紀錄/);
});

test("捐款企業描述：只有政策性捐助的寫出來，不寫成沒有捐款紀錄（LK-144）", () => {
  const policy = { total: 1521004198, count: 5, label: "政策性捐助" };
  const d = donorMetaDescription({ ...donor, total: 0, org_count: 0, donation_count: 0, policy });
  assert.match(d, /近 5 年只有政策性捐助（信用保證基金等）1,521,004,198 元，共 5 筆/);
});

test("描述超過 160 字會截斷", () => {
  const d = donorMetaDescription({ ...donor, name: "長".repeat(200) });
  assert.equal(d.length, 160);
  assert.ok(d.endsWith("…"));
});

const category = {
  label: "社會福利",
  dimension: "field" as const,
  org_count: 11287,
  raised_5y: 35666638484,
  penalized_5y: 238,
  since_roc_year: 111,
};

test("分類標題：領域與服務對象", () => {
  assert.equal(categoryTitle(category), "社會福利領域的非營利組織");
  assert.equal(categoryTitle({ label: "兒少", dimension: "target" }), "服務兒少的非營利組織");
});

test("分類描述：組織數、近 5 年募款、受裁罰組織數", () => {
  assert.equal(
    categoryMetaDescription(category),
    "社會福利領域的非營利組織：共 11,287 個組織，近 5 年（民國 111 年起）公開募款 35,666,638,484 元，238 個組織受過裁罰。資料來自衛福部公益勸募管理系統等政府公開資料。",
  );
  assert.match(categoryMetaDescription({ ...category, penalized_5y: 0 }), /沒有組織受過行政裁罰/);
});

test("站內搜尋結果不收錄（LK-209）：只看非空的 q", () => {
  assert.deepEqual(searchResultRobots("兒童"), { index: false, follow: true });
  assert.deepEqual(searchResultRobots(["a", "b"]), { index: false, follow: true });
  assert.equal(searchResultRobots(undefined), null);
  assert.equal(searchResultRobots(""), null);
  assert.equal(searchResultRobots("   "), null);
});
