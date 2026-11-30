// 字母章規則的測試（LK-72）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { avatarColor, avatarLetter, FIELD_COLORS, fieldFromTags, NEUTRAL_COLOR, shortName } from "./org-avatar.ts";

test("去掉法人、國名、縣市前綴後取第一個字", () => {
  assert.equal(avatarLetter("財團法人台灣兒童暨家庭扶助基金會"), "兒");
  assert.equal(avatarLetter("社團法人中華民國紅十字會"), "紅");
  assert.equal(avatarLetter("財團法人臺北市私立愛愛院"), "愛");
  assert.equal(avatarLetter("社團法人新北市身心障礙者福利促進協會"), "身");
  assert.equal(avatarLetter("中華民國唐氏症關愛者協會"), "唐");
  assert.equal(avatarLetter("臺灣省私立仁愛之家"), "仁");
  assert.equal(avatarLetter("財團法人 伊甸社會福利基金會"), "伊");
  assert.equal(avatarLetter("創世社會福利基金會"), "創");
});

test("英文轉大寫、全剝光就用原名、空白給問號", () => {
  assert.equal(avatarLetter("ecpat taiwan"), "E");
  assert.equal(shortName("台灣"), "台灣");
  assert.equal(avatarLetter("財團法人"), "財");
  assert.equal(avatarLetter("  "), "?");
});

test("沒分類或不認得的分類用中性灰", () => {
  assert.equal(avatarColor(null), NEUTRAL_COLOR);
  assert.equal(avatarColor(undefined), NEUTRAL_COLOR);
  assert.equal(avatarColor("other"), NEUTRAL_COLOR);
  assert.equal(avatarColor("religion"), NEUTRAL_COLOR);
  assert.equal(avatarColor("welfare"), FIELD_COLORS.welfare);
});

test("列表 tags 取第一個大類，跳過服務對象", () => {
  assert.equal(fieldFromTags([{ code: "target.children" }, { code: "education.tutoring" }]), "education");
  assert.equal(fieldFromTags([{ code: "health" }]), "health");
  assert.equal(fieldFromTags([{ code: "target.elderly" }]), null);
  assert.equal(fieldFromTags([]), null);
});

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

test("每個底色上的白字對比 ≥ 4.5:1（WCAG AA）", () => {
  for (const hex of [...Object.values(FIELD_COLORS), NEUTRAL_COLOR]) {
    const ratio = 1.05 / (luminance(hex) + 0.05);
    assert.ok(ratio >= 4.5, `${hex} 對白字只有 ${ratio.toFixed(2)}:1`);
  }
});
