import assert from "node:assert/strict";
import test from "node:test";

import { encodeQr, qrSvg } from "./qr.ts";

test("encodeQr picks minimal version and draws valid finder & timing patterns", () => {
  const qr = encodeQr("https://npofile.leekuen.com/orgs/00969129");
  assert.equal(qr.version, 3);
  assert.equal(qr.size, 29);

  // 三個角落的 7×7 定位圖案外框應全黑、第二圈全白、中心 3×3 全黑
  for (const [top, left] of [
    [0, 0],
    [0, qr.size - 7],
    [qr.size - 7, 0],
  ]) {
    for (let dr = 0; dr < 7; dr++) {
      for (let dc = 0; dc < 7; dc++) {
        const dist = Math.max(Math.abs(dr - 3), Math.abs(dc - 3));
        assert.equal(qr.modules[top + dr][left + dc], dist !== 2, `finder (${top + dr},${left + dc})`);
      }
    }
  }

  // 定時圖案交替黑白
  for (let i = 8; i < qr.size - 8; i++) {
    assert.equal(qr.modules[6][i], i % 2 === 0);
    assert.equal(qr.modules[i][6], i % 2 === 0);
  }

  // 固定深色模組 (4*v + 9, 8)
  assert.equal(qr.modules[4 * qr.version + 9][8], true);
});

test("encodeQr supports short URLs (v1) through long URLs (v6) and rejects >106 bytes", () => {
  assert.equal(encodeQr("https://a.tw").version, 1);
  assert.equal(encodeQr("https://npofile.leekuen.com/orgs/12345678?utm_source=recommend_card_share_test").version, 5);
  assert.throws(() => encodeQr("a".repeat(107)), RangeError);
});

test("qrSvg renders crisp single-path SVG with quiet zone and custom colors", () => {
  const svg = qrSvg("https://npofile.leekuen.com/orgs/00969129", { fg: "#0F3A42", bg: "#FFFFFF", quiet: 2 });
  assert.match(svg, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" viewBox="0 0 33 33"/);
  assert.ok(svg.includes('fill="#0F3A42"'));
  assert.ok(svg.includes('fill="#FFFFFF"'));
  assert.ok(svg.includes("M2,2h1v1h-1z")); // 左上定位方塊起點在 quiet=2
});

test("encodeQr round-trip: format BCH, unmasking, RS syndromes, and byte payload decode cleanly across versions 1-6", () => {
  // 獨立解碼驗證：確認格式資訊兩份一致、BCH 餘數為 0、Reed-Solomon 每個區塊 syndrome 全為 0、且還原出原網址
  const EXP = new Uint8Array(512);
  const LOG = new Uint8Array(256);
  let x = 1;
  for (let i = 0; i < 255; i++) {
    EXP[i] = x;
    LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
  const mul = (a: number, b: number) => (a === 0 || b === 0 ? 0 : EXP[LOG[a] + LOG[b]]);

  const SPECS = [
    null,
    { data: 16, ec: 10, blocks: 1, align: [] as number[] },
    { data: 28, ec: 16, blocks: 1, align: [6, 18] },
    { data: 44, ec: 26, blocks: 1, align: [6, 22] },
    { data: 64, ec: 18, blocks: 2, align: [6, 26] },
    { data: 86, ec: 24, blocks: 2, align: [6, 30] },
    { data: 108, ec: 16, blocks: 4, align: [6, 34] },
  ];

  const MASKS: ((r: number, c: number) => boolean)[] = [
    (r, c) => (r + c) % 2 === 0,
    (r) => r % 2 === 0,
    (_r, c) => c % 3 === 0,
    (r, c) => (r + c) % 3 === 0,
    (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0,
    (r, c) => ((r * c) % 2) + ((r * c) % 3) === 0,
    (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2 === 0,
    (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2 === 0,
  ];

  const samples = [
    "https://a.tw", // V1
    "https://npofile.tw/orgs/12", // V2
    "https://npofile.leekuen.com/orgs/00969129", // V3 (標準正式站組織頁網址)
    "https://npofile.leekuen.com/orgs/00969129?utm_source=card", // V4 (2 blocks)
    "https://npofile.leekuen.com/orgs/00969129?utm_source=recommend_card_share_test", // V5 (2 blocks)
    "https://npofile.leekuen.com/orgs/00969129?ref=donor_social_card_v6_four_blocks_check_01234567890", // V6 (4 blocks)
  ];

  for (const input of samples) {
    const { version, size: n, modules } = encodeQr(input);
    const spec = SPECS[version]!;

    // 1. 讀取兩份格式資訊並比對一致＋BCH 檢核
    const readBit = (r: number, c: number) => (modules[r][c] ? 1 : 0);
    let fmt1 = 0;
    for (const [r, c] of [
      [8, 0], [8, 1], [8, 2], [8, 3], [8, 4], [8, 5], [8, 7], [8, 8], [7, 8],
      [5, 8], [4, 8], [3, 8], [2, 8], [1, 8], [0, 8],
    ]) fmt1 = (fmt1 << 1) | readBit(r, c);
    let fmt2 = 0;
    for (let i = 0; i <= 6; i++) fmt2 = (fmt2 << 1) | readBit(n - 1 - i, 8);
    for (let i = 0; i <= 7; i++) fmt2 = (fmt2 << 1) | readBit(8, n - 8 + i);
    assert.equal(fmt1, fmt2, `format info mismatch for v${version}`);

    const rawFmt = fmt1 ^ 0x5412;
    let rem = rawFmt;
    for (let i = 4; i >= 0; i--) if (rem & (1 << (i + 10))) rem ^= 0x537 << i;
    assert.equal(rem, 0, `format BCH invalid for v${version}`);
    const ecLevel = (rawFmt >>> 13) & 0b11;
    const mask = (rawFmt >>> 10) & 0b111;
    assert.equal(ecLevel, 0b00, "EC level must be M (00)");

    // 2. 標記功能區並依 zigzag 反向讀出碼字
    const isFunc = Array.from({ length: n }, () => Array<boolean>(n).fill(false));
    for (let r = 0; r < 9; r++) for (let c = 0; c < 9; c++) isFunc[r][c] = true;
    for (let r = 0; r < 9; r++) for (let c = n - 8; c < n; c++) isFunc[r][c] = true;
    for (let r = n - 8; r < n; r++) for (let c = 0; c < 9; c++) isFunc[r][c] = true;
    for (let i = 0; i < n; i++) { isFunc[6][i] = true; isFunc[i][6] = true; }
    const lastA = spec.align[spec.align.length - 1];
    for (const ar of spec.align) {
      for (const ac of spec.align) {
        if ((ar === 6 && ac === 6) || (ar === 6 && ac === lastA) || (ar === lastA && ac === 6)) continue;
        for (let dr = -2; dr <= 2; dr++) for (let dc = -2; dc <= 2; dc++) isFunc[ar + dr][ac + dc] = true;
      }
    }

    const totalCodewords = spec.data + spec.ec * spec.blocks;
    const cw = new Uint8Array(totalCodewords);
    let bitIdx = 0;
    let upward = true;
    for (let right = n - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (let step = 0; step < n; step++) {
        const r = upward ? n - 1 - step : step;
        for (let dx = 0; dx < 2; dx++) {
          const c = right - dx;
          if (isFunc[r][c]) continue;
          if (bitIdx < totalCodewords * 8) {
            const unmasked = modules[r][c] !== MASKS[mask](r, c);
            if (unmasked) cw[bitIdx >>> 3] |= 1 << (7 - (bitIdx & 7));
            bitIdx++;
          }
        }
      }
      upward = !upward;
    }

    // 3. 反交錯並檢查每個區塊的 Reed-Solomon syndrome 全為 0
    const dpb = spec.data / spec.blocks;
    const dataBytes: number[] = [];
    for (let b = 0; b < spec.blocks; b++) {
      const block = new Uint8Array(dpb + spec.ec);
      for (let i = 0; i < dpb; i++) block[i] = cw[i * spec.blocks + b];
      for (let i = 0; i < spec.ec; i++) block[dpb + i] = cw[spec.data + i * spec.blocks + b];
      for (let s = 0; s < spec.ec; s++) {
        let syn = 0;
        const root = EXP[s];
        for (let k = 0; k < block.length; k++) syn = mul(syn, root) ^ block[k];
        assert.equal(syn, 0, `RS syndrome ${s} non-zero in v${version} block ${b}`);
      }
      for (let i = 0; i < dpb; i++) dataBytes.push(block[i]);
    }

    // 4. 解析 Byte mode (0100) 與長度，還原原始字串
    const mode = dataBytes[0] >>> 4;
    const len = ((dataBytes[0] & 0x0f) << 4) | (dataBytes[1] >>> 4);
    assert.equal(mode, 0b0100, "Byte mode");
    const out = new Uint8Array(len);
    for (let i = 0; i < len; i++) {
      out[i] = ((dataBytes[1 + i] & 0x0f) << 4) | (dataBytes[2 + i] >>> 4);
    }
    assert.equal(new TextDecoder().decode(out), input);
  }
});
