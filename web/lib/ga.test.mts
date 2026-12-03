// Google Analytics 4 的評估 ID 與 data-track 標記（LK-208）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { normalizeMeasurementId, readTrackMark } from "./ga.ts";

test("評估 ID：只收 G- 開頭英數，其他當沒設", () => {
  assert.equal(normalizeMeasurementId(" g-abc123xyz "), "G-ABC123XYZ");
  assert.equal(normalizeMeasurementId(""), "");
  assert.equal(normalizeMeasurementId("UA-12345-1"), "");
  assert.equal(normalizeMeasurementId("G-<script>"), "");
});

/** 只做 readTrackMark 用到的部分：closest 與 attributes */
function fakeEl(attrs: Record<string, string>) {
  const el = {
    attributes: Object.entries(attrs).map(([name, value]) => ({ name, value })),
    getAttribute: (n: string) => attrs[n] ?? null,
    closest: (sel: string) => (sel === "[data-track]" && "data-track" in attrs ? el : null),
  };
  return el as unknown as EventTarget;
}

test("讀出事件名與 data-track-* 參數", () => {
  const el = fakeEl({ "data-track": "donate_click", "data-track-org_id": "00968923", "data-track-location": "hero", href: "x" });
  assert.deepEqual(readTrackMark(el), ["donate_click", { org_id: "00968923", location: "hero" }]);
});

test("沒有標記、名稱不合格、不是元素都不送", () => {
  assert.equal(readTrackMark(fakeEl({ href: "x" })), null);
  assert.equal(readTrackMark(fakeEl({ "data-track": "Bad Name" })), null);
  assert.equal(readTrackMark(null), null);
  assert.equal(readTrackMark({} as EventTarget), null);
});

test("參數值最長 100 字、參數名不合格的略過", () => {
  const el = fakeEl({ "data-track": "share", "data-track-item_id": "x".repeat(150), "data-track-Bad-Key": "y" });
  const mark = readTrackMark(el);
  assert.equal(mark?.[1].item_id.length, 100);
  assert.equal(Object.keys(mark?.[1] ?? {}).length, 1);
});
