// 捐款人分享圖（LK-324）：make test-web
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const source = readFileSync(new URL("../app/donors/[id]/share.png/route.tsx", import.meta.url), "utf-8");

test("能不能公開每次都先問後端，不能包進快取：不然捐款人改成不公開後，舊圖上還印著名稱", () => {
  const cached = source.slice(source.indexOf('"use cache"'), source.indexOf("export async function GET"));
  const handler = source.slice(source.indexOf("export async function GET"));
  assert.ok(cached.includes("renderShareCard("));
  assert.ok(!cached.includes("getDonor("));
  assert.ok(handler.indexOf("await getDonor(") < handler.indexOf("await renderDonorShareImage("));
});
