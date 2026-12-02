// 主題落地頁（LK-165）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { CITY_SLUGS, cityFromSlug, rankingMetaDescription, rankingTitle, topicMetaDescription, topicPath, topicTitle } from "./topics.ts";

test("22 個縣市代號一對一、可以互轉", () => {
  assert.equal(Object.keys(CITY_SLUGS).length, 22);
  assert.equal(new Set(Object.values(CITY_SLUGS)).size, 22);
  for (const [city, slug] of Object.entries(CITY_SLUGS)) assert.equal(cityFromSlug(slug), city);
  assert.equal(cityFromSlug("taipei-x"), null);
  assert.equal(topicPath("welfare", "臺北市"), "/categories/welfare/taipei");
  assert.equal(topicPath("welfare", "某某市"), null);
});

test("主題頁標題與描述", () => {
  assert.equal(topicTitle({ city: "臺北市", field_label: "社會福利" }), "臺北市的社會福利非營利組織");
  assert.equal(
    topicMetaDescription({
      city: "臺北市",
      field_label: "社會福利",
      total: 1505,
      active_count: 313,
      penalized: 12,
      since_roc_year: 111,
      top: ["甲會", "乙會", "丙會", "丁會"],
    }),
    "臺北市社會福利領域共 1,505 個組織，313 個公開資料到「活動可查」以上，12 個受過裁罰。近 5 年（民國 111 年起）公開募款較多的有甲會、乙會、丙會。資料來自衛福部公益勸募管理系統等政府公開資料。",
  );
});

test("年度排行標題與描述", () => {
  assert.equal(rankingTitle(114), "民國 114 年公益勸募實募金額排行");
  assert.equal(
    rankingMetaDescription({ year: 114, org_count: 816, total: 10034367687, top: ["甲會"] }),
    "民國 114 年共 816 個組織申報公益勸募實募，合計 10,034,367,687 元。前三名：甲會。資料來自衛福部公益勸募管理系統。",
  );
});
