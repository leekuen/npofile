// 零相依 ISO/IEC 18004 QR Code 編碼器（AGY-01 社群推薦小卡用）：
// 支援 Byte 模式、容錯等級 M、Version 1～6（最多 106 UTF-8 位元組，足以涵蓋所有本站組織網址）。
// 純函式、不碰 React 或外部套件，方便以 node --test 驗證。

interface VersionSpec {
  version: number;
  size: number;
  dataCodewords: number;
  ecPerBlock: number;
  blocks: number;
  align: readonly number[];
}

// ISO/IEC 18004 Table 1 & Table 9（Level M，Version 1～6 所有區塊長度皆相等）
const VERSIONS: readonly VersionSpec[] = [
  { version: 1, size: 21, dataCodewords: 16, ecPerBlock: 10, blocks: 1, align: [] },
  { version: 2, size: 25, dataCodewords: 28, ecPerBlock: 16, blocks: 1, align: [6, 18] },
  { version: 3, size: 29, dataCodewords: 44, ecPerBlock: 26, blocks: 1, align: [6, 22] },
  { version: 4, size: 33, dataCodewords: 64, ecPerBlock: 18, blocks: 2, align: [6, 26] },
  { version: 5, size: 37, dataCodewords: 86, ecPerBlock: 24, blocks: 2, align: [6, 30] },
  { version: 6, size: 41, dataCodewords: 108, ecPerBlock: 16, blocks: 4, align: [6, 34] },
];

// GF(256) 指數與對數表（本原多項式 0x11d：x^8 + x^4 + x^3 + x^2 + 1）
const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
{
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
}

function gfMul(a: number, b: number): number {
  return a === 0 || b === 0 ? 0 : GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsGenerator(degree: number): Uint8Array {
  let poly = new Uint8Array([1]);
  for (let i = 0; i < degree; i++) {
    const next = new Uint8Array(poly.length + 1);
    const factor = GF_EXP[i];
    for (let j = 0; j < poly.length; j++) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(poly[j], factor);
    }
    poly = next;
  }
  return poly;
}

function rsRemainder(data: Uint8Array, ecCount: number): Uint8Array {
  const gen = rsGenerator(ecCount);
  const rem = new Uint8Array(ecCount);
  for (let i = 0; i < data.length; i++) {
    const factor = data[i] ^ rem[0];
    rem.copyWithin(0, 1);
    rem[ecCount - 1] = 0;
    if (factor !== 0) {
      for (let j = 0; j < ecCount; j++) {
        rem[j] ^= gfMul(gen[j + 1], factor);
      }
    }
  }
  return rem;
}

function encodeCodewords(bytes: Uint8Array, spec: VersionSpec): Uint8Array {
  const bits: number[] = [];
  const pushBits = (val: number, len: number) => {
    for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1);
  };

  // Byte mode (0100) + 8-bit character count（Version 1～9 固定 8 bit）
  pushBits(0b0100, 4);
  pushBits(bytes.length, 8);
  for (const b of bytes) pushBits(b, 8);

  const capacityBits = spec.dataCodewords * 8;
  const termLen = Math.min(4, capacityBits - bits.length);
  for (let i = 0; i < termLen; i++) bits.push(0);
  while (bits.length % 8 !== 0) bits.push(0);

  const data = new Uint8Array(spec.dataCodewords);
  let byteIdx = 0;
  for (let i = 0; i < bits.length; i += 8) {
    let b = 0;
    for (let j = 0; j < 8; j++) b = (b << 1) | bits[i + j];
    data[byteIdx++] = b;
  }
  // 依規格以 0xEC、0x11 交替補齊剩餘資料碼字
  let padToggle = 0;
  while (byteIdx < spec.dataCodewords) {
    data[byteIdx++] = padToggle === 0 ? 0xec : 0x11;
    padToggle ^= 1;
  }

  // 分塊計算 Reed-Solomon 容錯碼字並交錯排列
  const dataPerBlock = spec.dataCodewords / spec.blocks;
  const dataBlocks: Uint8Array[] = [];
  const ecBlocks: Uint8Array[] = [];
  for (let b = 0; b < spec.blocks; b++) {
    const slice = data.subarray(b * dataPerBlock, (b + 1) * dataPerBlock);
    dataBlocks.push(slice);
    ecBlocks.push(rsRemainder(slice, spec.ecPerBlock));
  }

  const out = new Uint8Array(spec.dataCodewords + spec.blocks * spec.ecPerBlock);
  let pos = 0;
  for (let i = 0; i < dataPerBlock; i++) {
    for (let b = 0; b < spec.blocks; b++) out[pos++] = dataBlocks[b][i];
  }
  for (let i = 0; i < spec.ecPerBlock; i++) {
    for (let b = 0; b < spec.blocks; b++) out[pos++] = ecBlocks[b][i];
  }
  return out;
}

function buildFunctionMatrix(spec: VersionSpec): { modules: boolean[][]; isFunc: boolean[][] } {
  const n = spec.size;
  const modules = Array.from({ length: n }, () => Array<boolean>(n).fill(false));
  const isFunc = Array.from({ length: n }, () => Array<boolean>(n).fill(false));

  const setFunc = (r: number, c: number, dark: boolean) => {
    if (r < 0 || r >= n || c < 0 || c >= n) return;
    modules[r][c] = dark;
    isFunc[r][c] = true;
  };

  // 三個角落的 7×7 定位圖案＋1 格白色分隔邊框
  const drawFinder = (top: number, left: number) => {
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const r = top + dr;
        const c = left + dc;
        if (r < 0 || r >= n || c < 0 || c >= n) continue;
        const dist = Math.max(Math.abs(dr - 3), Math.abs(dc - 3));
        const dark = dist !== 2 && dist <= 3;
        setFunc(r, c, dark);
      }
    }
  };
  drawFinder(0, 0);
  drawFinder(0, n - 7);
  drawFinder(n - 7, 0);

  // 定時圖案（row 6 與 col 6）
  for (let i = 8; i < n - 8; i++) {
    setFunc(6, i, i % 2 === 0);
    setFunc(i, 6, i % 2 === 0);
  }

  // 對齊圖案（Version 2+）
  const lastAlign = spec.align[spec.align.length - 1];
  for (const r of spec.align) {
    for (const c of spec.align) {
      if ((r === 6 && c === 6) || (r === 6 && c === lastAlign) || (r === lastAlign && c === 6)) continue;
      for (let dr = -2; dr <= 2; dr++) {
        for (let dc = -2; dc <= 2; dc++) {
          const dist = Math.max(Math.abs(dr), Math.abs(dc));
          setFunc(r + dr, c + dc, dist !== 1);
        }
      }
    }
  }

  // 預留格式資訊區域＋固定深色模組 (4*v + 9, 8)
  for (let i = 0; i <= 8; i++) {
    if (i !== 6) {
      isFunc[8][i] = true;
      isFunc[i][8] = true;
    }
  }
  for (let i = 0; i < 8; i++) isFunc[8][n - 1 - i] = true;
  for (let i = 0; i < 7; i++) isFunc[n - 1 - i][8] = true;
  setFunc(4 * spec.version + 9, 8, true);

  return { modules, isFunc };
}

function writeFormatInfo(modules: boolean[][], mask: number): void {
  const n = modules.length;
  // Level M = 00，加上 3-bit 遮罩編號
  const data = (0b00 << 3) | (mask & 0b111);
  let rem = data << 10;
  for (let i = 4; i >= 0; i--) {
    if (rem & (1 << (i + 10))) rem ^= 0x537 << i;
  }
  const bits = ((data << 10) | rem) ^ 0x5412;

  const bit = (idx: number) => ((bits >>> idx) & 1) === 1;
  // 左上定位圖案周圍（MSB 14 → LSB 0）
  for (let i = 0; i <= 5; i++) modules[8][i] = bit(14 - i);
  modules[8][7] = bit(8);
  modules[8][8] = bit(7);
  modules[7][8] = bit(6);
  for (let i = 0; i <= 5; i++) modules[5 - i][8] = bit(5 - i);
  // 左下與右上定位圖案旁
  for (let i = 0; i <= 6; i++) modules[n - 1 - i][8] = bit(14 - i);
  for (let i = 0; i <= 7; i++) modules[8][n - 8 + i] = bit(7 - i);
}

const MASKS: readonly ((r: number, c: number) => boolean)[] = [
  (r, c) => (r + c) % 2 === 0,
  (r) => r % 2 === 0,
  (_r, c) => c % 3 === 0,
  (r, c) => (r + c) % 3 === 0,
  (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0,
  (r, c) => ((r * c) % 2) + ((r * c) % 3) === 0,
  (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2 === 0,
  (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2 === 0,
];

function placeData(modules: boolean[][], isFunc: boolean[][], codewords: Uint8Array): void {
  const n = modules.length;
  let bitIdx = 0;
  const totalBits = codewords.length * 8;
  let upward = true;

  for (let right = n - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5; // 跳過第 6 欄垂直定時圖案
    for (let step = 0; step < n; step++) {
      const r = upward ? n - 1 - step : step;
      for (let dx = 0; dx < 2; dx++) {
        const c = right - dx;
        if (isFunc[r][c]) continue;
        let dark = false;
        if (bitIdx < totalBits) {
          dark = ((codewords[bitIdx >>> 3] >>> (7 - (bitIdx & 7))) & 1) === 1;
          bitIdx++;
        }
        modules[r][c] = dark;
      }
    }
    upward = !upward;
  }
}

function penaltyScore(m: boolean[][]): number {
  const n = m.length;
  let score = 0;

  // 規則 1：同列／同欄連續 5 個以上同色
  for (let r = 0; r < n; r++) {
    let run = 1;
    for (let c = 1; c < n; c++) {
      if (m[r][c] === m[r][c - 1]) run++;
      else {
        if (run >= 5) score += 3 + (run - 5);
        run = 1;
      }
    }
    if (run >= 5) score += 3 + (run - 5);
  }
  for (let c = 0; c < n; c++) {
    let run = 1;
    for (let r = 1; r < n; r++) {
      if (m[r][c] === m[r - 1][c]) run++;
      else {
        if (run >= 5) score += 3 + (run - 5);
        run = 1;
      }
    }
    if (run >= 5) score += 3 + (run - 5);
  }

  // 規則 2：2×2 同色方塊
  for (let r = 0; r < n - 1; r++) {
    for (let c = 0; c < n - 1; c++) {
      const v = m[r][c];
      if (v === m[r][c + 1] && v === m[r + 1][c] && v === m[r + 1][c + 1]) score += 3;
    }
  }

  // 規則 3：類定位圖案 1:1:3:1:1 搭配 4 格留白
  const patA = [true, false, true, true, true, false, true, false, false, false, false];
  const patB = [false, false, false, false, true, false, true, true, true, false, true];
  for (let r = 0; r < n; r++) {
    for (let c = 0; c <= n - 11; c++) {
      let a = true;
      let b = true;
      for (let k = 0; k < 11; k++) {
        if (m[r][c + k] !== patA[k]) a = false;
        if (m[r][c + k] !== patB[k]) b = false;
      }
      if (a || b) score += 40;
    }
  }
  for (let c = 0; c < n; c++) {
    for (let r = 0; r <= n - 11; r++) {
      let a = true;
      let b = true;
      for (let k = 0; k < 11; k++) {
        if (m[r + k][c] !== patA[k]) a = false;
        if (m[r + k][c] !== patB[k]) b = false;
      }
      if (a || b) score += 40;
    }
  }

  // 規則 4：深色比例偏離 50%
  let dark = 0;
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (m[r][c]) dark++;
  const pct = (dark * 100) / (n * n);
  score += Math.floor(Math.abs(pct - 50) / 5) * 10;

  return score;
}

export interface QrMatrix {
  version: number;
  size: number;
  modules: boolean[][];
}

/** 將字串編碼為 QR Code（Byte 模式、容錯等級 M、Version 1～6，最多 106 UTF-8 位元組） */
export function encodeQr(text: string): QrMatrix {
  const bytes = new TextEncoder().encode(text);
  // Byte 模式 header 占 12 bits（4-bit mode + 8-bit length），每版可放 dataCodewords - 2 位元組
  const spec = VERSIONS.find((v) => bytes.length <= v.dataCodewords - 2);
  if (!spec) {
    throw new RangeError(`QR Code 文字過長（${bytes.length} 位元組，上限 106）`);
  }

  const codewords = encodeCodewords(bytes, spec);
  const { modules: base, isFunc } = buildFunctionMatrix(spec);
  placeData(base, isFunc, codewords);

  let bestMask = 0;
  let bestScore = Infinity;
  let bestModules: boolean[][] = base;

  for (let mask = 0; mask < 8; mask++) {
    const fn = MASKS[mask];
    const candidate = base.map((row, r) => row.map((v, c) => (isFunc[r][c] ? v : fn(r, c) ? !v : v)));
    writeFormatInfo(candidate, mask);
    const s = penaltyScore(candidate);
    if (s < bestScore) {
      bestScore = s;
      bestMask = mask;
      bestModules = candidate;
    }
  }
  void bestMask;

  return { version: spec.version, size: spec.size, modules: bestModules };
}

/** 產出精簡單一 <path> SVG（可直接轉 data URI 給 ImageResponse 嵌入） */
export function qrSvg(text: string, opts?: { fg?: string; bg?: string; quiet?: number }): string {
  const fg = opts?.fg ?? "#0F3A42";
  const bg = opts?.bg ?? "#FFFFFF";
  const quiet = opts?.quiet ?? 2;
  const { size, modules } = encodeQr(text);
  const total = size + quiet * 2;
  const cmds: string[] = [];
  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) {
      if (modules[r][c]) cmds.push(`M${c + quiet},${r + quiet}h1v1h-1z`);
    }
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${total} ${total}" shape-rendering="crispEdges"><rect width="${total}" height="${total}" fill="${bg}"/><path fill="${fg}" d="${cmds.join("")}"/></svg>`;
}
