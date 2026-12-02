// 徽章嵌入程式碼（LK-180）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { BADGE_UTM_SOURCE, badgeCodes, badgePageUrl } from "./badge-codes.ts";

const origin = "https://npofile.example";

test("三種程式碼的連結都帶 utm_source=npofile-badge，圖片網址不帶", () => {
  assert.equal(BADGE_UTM_SOURCE, "npofile-badge");
  const [html, md, url] = badgeCodes(origin, "00969129", "測試基金會");
  const page = "https://npofile.example/orgs/00969129?utm_source=npofile-badge";
  const img = "https://npofile.example/api/orgs/00969129/badge.svg";
  assert.equal(badgePageUrl(origin, "00969129"), page);
  assert.equal(html.code, `<a href="${page}"><img src="${img}" alt="測試基金會在 NPOFile 的揭露層級" height="20"></a>`);
  assert.equal(md.code, `[![測試基金會在 NPOFile 的揭露層級](${img})](${page})`);
  assert.equal(url.code, img);
  assert.ok(url.hint.includes(`記得把圖片連到 ${page}`));
});
