// LK-220：申請收錄須知的收錄範圍要跟爬蟲退回的類別（LK-64）同一把尺：make test-web
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { NOT_INCLUDED, PREPARE } from "./org-apply.ts";

const OUT_OF_SCOPE = readFileSync(new URL("../../server/crawling/out_of_scope.py", import.meta.url), "utf8");

test("out_of_scope.py 的每一類，須知的「不收錄」都有列", () => {
  const pyLabels = [...OUT_OF_SCOPE.matchAll(/\(\s*"([^"]+)",\s*re\.compile/g)].map((m) => m[1]);
  assert.ok(pyLabels.length >= 5, "抓不到 out_of_scope.py 的類別，格式改了？");
  pyLabels.push("社區發展協會"); // category() 另外判斷的那一類
  const shown = NOT_INCLUDED.map((x) => x.label);
  for (const label of pyLabels) assert.ok(shown.includes(label), `須知漏了「${label}」`);
});

test("每一類都有一句為什麼", () => {
  for (const x of NOT_INCLUDED) assert.ok(x.why.trim().length > 0, x.label);
});

test("要準備什麼：統編與佐證網址都在", () => {
  const all = PREPARE.flatMap((g) => g.items.map((i) => i.label)).join("｜");
  assert.match(all, /統一編號/);
  assert.ok(PREPARE.some((g) => g.key === "evidence" && g.items.length > 0));
});
