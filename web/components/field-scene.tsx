import type { ReactNode } from "react";

import { avatarColor } from "@/lib/org-avatar";

/** 幫我挑領域頁的主視覺（LK-141）：幾何磚——8 格圓角方磚，一格是 LOGO 的資料夾、一格是領域圖示，
 *  其他是圓、半圓、長條。只用品牌四色（LK-85）加該領域的代表色（LK-09）。純裝飾（領域名稱就在旁邊）。
 *  每個領域的磚排法不同（順序照領域輪轉）。圖完整縮放（meet）、外框 2:1，窄螢幕不裁切。
 *  設計稿與選型經過：donorhelps/brand/hero-explore/proposal.html（方向 C）。 */

const INK = "#0F3A42";
const TEAL = "#56C2B0";
const TEAL2 = "#2AA891";
const MIST = "#EDF6F4";
/** LOGO 的 O（資料夾，86×76） */
const FOLDER = "M9 0h22l8 9h38a9 9 0 0 1 9 9v49a9 9 0 0 1-9 9H9a9 9 0 0 1-9-9V9a9 9 0 0 1 9-9z";

const ring = (x: number, y: number, r: number) => `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`;
/** 領域剪影（100×100） */
const SHAPES: Record<string, string> = {
  welfare: "M50 86C20 63 8 46 14 31 20 16 40 13 50 29 60 13 80 16 86 31 92 46 80 63 50 86Z",
  education: "M8 24Q29 15 48 25V84Q29 74 8 82ZM52 25Q71 15 92 24V82Q71 74 52 84Z",
  culture: "M50 10C76 10 94 30 91 52 89 70 72 64 66 73 60 83 67 91 51 91 27 91 9 73 9 50 9 28 27 10 50 10Z",
  health: "M38 10h24v28h28v24H62v28H38V62H10V38h28Z",
  environment: "M14 88C10 48 38 12 90 12 90 62 62 90 14 88Z",
  animal: "M50 50C70 50 82 70 78 81 74 92 61 85 50 85 39 85 26 92 22 81 18 70 30 50 50 50Z" + ring(20, 40, 9) + ring(37, 23, 10) + ring(63, 23, 10) + ring(80, 40, 9),
  international: ring(50, 50, 42),
  rights: "M12 14H88Q94 14 94 20V64Q94 70 88 70H46L24 90V70H12Q6 70 6 64V20Q6 14 12 14Z",
};
/** 剪影上的細節：線條，或（文化）挖空的顏料孔 */
const DETAILS: Record<string, { d: string; filled?: boolean }> = {
  culture: { d: ring(30, 42, 6) + ring(42, 26, 6) + ring(62, 26, 6) + ring(74, 44, 6), filled: true },
  international: { d: "M8 50H92M50 8C66 22 66 78 50 92M50 8C34 22 34 78 50 92M16 30H84M16 70H84" },
  environment: { d: "M20 82L62 40" },
  education: { d: "M50 25V84" },
  rights: { d: "M26 34H74M26 50H60" },
};
const ORDER = ["welfare", "education", "culture", "health", "environment", "animal", "international", "rights"];

const W = 460;
const H = 230;
const T = 106; // 一格的邊長
const GAP = 10;

type Tile = { bg: string; body: ReactNode };

function tiles(code: string, color: string): Tile[] {
  const tint = `${color}26`;
  const detail = DETAILS[code];
  return [
    { bg: TEAL, body: <circle cx={0} cy={T} r={T} fill={INK} /> },
    {
      bg: MIST,
      body: (
        <g transform="translate(14 18) scale(.9)">
          <path d={FOLDER} fill={TEAL} />
        </g>
      ),
    },
    {
      bg: color,
      body: (
        <g transform="translate(15 15) scale(.76)">
          <path d={SHAPES[code]} fill={MIST} />
          {detail && <path d={detail.d} fill={detail.filled ? color : "none"} stroke={color} strokeWidth={3.5} strokeLinecap="round" />}
        </g>
      ),
    },
    {
      bg: INK,
      body: (
        <>
          <circle cx={T / 2} cy={T / 2} r={30} fill={TEAL} />
          <circle cx={T / 2} cy={T / 2} r={12} fill={INK} />
        </>
      ),
    },
    {
      bg: tint,
      body: (
        <>
          <circle cx={T / 2} cy={0} r={T / 2} fill={color} />
          <circle cx={T / 2} cy={T} r={T / 2} fill={color} opacity={0.45} />
        </>
      ),
    },
    {
      bg: INK,
      body: (
        <>
          <rect x={18} y={18} width={16} height={T - 36} rx={8} fill={TEAL} />
          <rect x={45} y={18} width={16} height={T - 36} rx={8} fill={MIST} />
          <rect x={72} y={18} width={16} height={T - 36} rx={8} fill={color} />
        </>
      ),
    },
    {
      bg: TEAL,
      body: (
        <>
          <circle cx={T} cy={0} r={T} fill={MIST} opacity={0.9} />
          <circle cx={T} cy={0} r={52} fill={TEAL2} />
        </>
      ),
    },
    {
      bg: MIST,
      body: (
        <>
          <g transform="translate(22 26) scale(.72)" style={{ mixBlendMode: "multiply" }}>
            <path d={FOLDER} fill={color} fillOpacity={0.85} />
          </g>
          <g transform="translate(8 14) scale(.72)" style={{ mixBlendMode: "multiply" }}>
            <path d={FOLDER} fill={TEAL} fillOpacity={0.85} />
          </g>
        </>
      ),
    },
  ];
}

export function FieldScene({ code, className = "" }: { code: string; className?: string }) {
  if (!SHAPES[code]) return null;
  const all = tiles(code, avatarColor(code));
  // 每個領域從不同的磚開始排（一次跳 3 格，8 個領域 8 種排法），領域圖示那一格的位置跟著變
  const shift = (ORDER.indexOf(code) * 3) % all.length;
  const ox = (W - 4 * T - 3 * GAP) / 2;
  const oy = (H - 2 * T - GAP) / 2;
  return (
    <div aria-hidden className={`aspect-[2/1] ${className}`}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid meet" className="block size-full">
        <defs>
          <clipPath id="field-tile">
            <rect width={T} height={T} rx={14} />
          </clipPath>
        </defs>
        {all.map((_, i) => {
          const tile = all[(i + shift) % all.length];
          return (
            <g key={i} transform={`translate(${ox + (i % 4) * (T + GAP)} ${oy + Math.floor(i / 4) * (T + GAP)})`}>
              <g clipPath="url(#field-tile)">
                <rect width={T} height={T} fill={tile.bg} />
                {tile.body}
              </g>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
