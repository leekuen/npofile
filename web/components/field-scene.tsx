import { avatarColor } from "@/lib/org-avatar";

/** 幫我挑領域頁的主視覺（LK-141）：像素小場景——天空、遠山、地面，加上領域道具和右邊的大像素圖示。
 *  純裝飾（領域名稱就在旁邊）；顏色依 LK-09 領域色算。圖一律完整縮放（meet）、外框固定 2:1，
 *  左右空出來的地方用同樣分層的底色補滿——窄螢幕不裁切（設計稿 donorhelps/brand/hero-explore/pixel.html）。 */

type Bitmap = string[]; // X＝主色、o＝亮色、.＝透明

const ICONS: Record<string, Bitmap> = {
  welfare: ["............", "..XX....XX..", ".XoXX..XXXX.", "XoXXXXXXXXXX", "XXXXXXXXXXXX", "XXXXXXXXXXXX", ".XXXXXXXXXX.", "..XXXXXXXX..", "...XXXXXX...", "....XXXX....", ".....XX.....", "............"],
  education: ["............", ".XXXX..XXXX.", "XooooXXooooX", "Xo..oXXo..oX", "XooooXXooooX", "Xo..oXXo..oX", "XooooXXooooX", "Xo..oXXo..oX", "XooooXXooooX", "XXXXXXXXXXXX", ".....XX.....", "............"],
  culture: ["....XXXX....", "..XXXXXXXX..", ".XX..XXX..X.", "XXX..XXX..XX", "X..XXXXXXXXX", "X..XXX..XXXX", "XXXXX....XXX", "XXXXXX..XXXX", ".XXXXXXXXXX.", "..XXXXXoXX..", "....XXXXX...", "............"],
  health: ["............", "....XXXX....", "....XooX....", "....XooX....", ".XXXXooXXXX.", ".XooooooooX.", ".XooooooooX.", ".XXXXooXXXX.", "....XooX....", "....XooX....", "....XXXX....", "............"],
  environment: [".....XX.....", "....XXXX....", "...XXoXXX...", "..XXXXXXXX..", "...XXXXoX...", "..XXXXXXXX..", ".XXoXXXXXXX.", "XXXXXXXXXXXX", ".....oo.....", ".....oo.....", ".....oo.....", "...oooooo..."],
  animal: ["....XXX..XXX....", "....XXX..XXX....", ".XX..X....X..XX.", "XXXX........XXXX", "XXXX..XXXX..XXXX", ".XX..XXXXXX..XX.", "....XXXXXXXX....", "...XXXXooXXXX...", "...XXXXXXXXXX...", "...XXXXXXXXXX...", "....XXX..XXX....", "................"],
  international: ["....XXXX....", "..XXoXXoXX..", ".XoXXoXXXoX.", ".XoXXoXXXoX.", "XooooooooooX", "XXoXXoXXXoXX", "XXoXXoXXXoXX", "XooooooooooX", ".XoXXoXXXoX.", ".XoXXoXXXoX.", "..XXoXXoXX..", "....XXXX...."],
  rights: ["............", "XXXXXXXXXXXX", "XooooooooooX", "Xo........oX", "XoXXXXXXX.oX", "Xo........oX", "XoXXXXX...oX", "XooooooooooX", "XXXXXXXXXXXX", "..XXX.......", "..XX........", "..X........."],
};

const PROPS: Record<string, Bitmap> = {
  sun: ["...X...", ".X.X.X.", "..XXX..", "XXXXXXX", "..XXX..", ".X.X.X.", "...X..."],
  cloud: ["...XXX...", ".XXXXXXX.", "XXXXXXXXX", ".XXXXXXX."],
  heart: [".XX.XX.", "XXXXXXX", "XXXXXXX", ".XXXXX.", "..XXX..", "...X..."],
  house: ["....X....", "...XXX...", "..XXXXX..", ".XXXXXXX.", "..XoXXX..", "..XoXXX..", "..XXXXX.."],
  pencil: [".X.", "XXX", "XXX", "XXX", "XXX", "XXX", "ooo", ".o."],
  note: ["..XXXX", "..X..X", "..X..X", "..X..X", "XXX.XX", "XXX.XX"],
  pill: [".XXXooo.", "XXXXoooo", "XXXXoooo", ".XXXooo."],
  tree: ["..X..", ".XXX.", "XXXXX", ".XXX.", "XXXXX", "..o..", "..o.."],
  paw: ["X.X.X", ".....", ".XXX.", "XXXXX", ".XXX."],
  plane: [".....X...", "X....XX..", "XXXXXXXXX", "X....XX..", ".....X..."],
  ballot: ["XXXXXXX", "X.....X", "X....oX", "Xo..o.X", "X.oo..X", "X.....X", "XXXXXXX"],
  books: ["XXXXXXXX", "oooooooX", "XXXXXXXX", ".XXXXXXX", ".ooooooX", ".XXXXXXX"],
};

type Tone = "main" | "mid" | "warm" | "white";
/** 每個領域的道具：[道具, 第幾格（x）, 第幾格（y）, 顏色] */
const SCENES: Record<string, [string, number, number, Tone][]> = {
  welfare: [["house", 4, 11, "main"], ["heart", 15, 5, "mid"], ["cloud", 6, 3, "white"]],
  education: [["books", 6, 12, "main"], ["pencil", 16, 10, "warm"], ["sun", 4, 2, "warm"]],
  culture: [["note", 6, 6, "main"], ["note", 15, 9, "mid"], ["cloud", 10, 2, "white"]],
  health: [["pill", 6, 14, "main"], ["heart", 15, 6, "mid"], ["sun", 5, 3, "warm"]],
  environment: [["tree", 4, 11, "main"], ["tree", 10, 12, "mid"], ["tree", 16, 11, "main"], ["sun", 6, 2, "warm"]],
  animal: [["paw", 3, 17, "mid"], ["paw", 10, 15, "mid"], ["paw", 17, 17, "mid"], ["sun", 6, 3, "warm"]],
  international: [["plane", 5, 4, "main"], ["cloud", 13, 7, "white"], ["cloud", 3, 10, "white"]],
  rights: [["ballot", 6, 11, "main"], ["heart", 16, 7, "mid"], ["sun", 4, 2, "warm"]],
};

const W = 460;
const H = 230;
const CELL = 10;
const GROUND = 19; // 地面從第幾格開始

function hue(hex: string): [number, number] {
  const n = parseInt(hex.slice(1), 16);
  const r = (n >> 16) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2;
  if (mx === mn) return [0, 0];
  const d = mx - mn;
  const s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
  const h = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h * 60, s * 100];
}

export function scenePalette(code: string) {
  const main = avatarColor(code);
  const [h, s] = hue(main);
  const c = (sat: number, l: number, dh = 0) => `hsl(${(h + dh + 360) % 360} ${(s * sat).toFixed(0)}% ${l}%)`;
  return { main, white: "#fff", sky: c(0.6, 95), haze: c(0.65, 90), hill: c(0.7, 82), mid: c(0.8, 64), light: c(0.85, 72), warm: `hsl(${(h + 45) % 360} 85% 62%)` };
}

function Pixels({ map, x, y, size, fill, light }: { map: Bitmap; x: number; y: number; size: number; fill: string; light: string }) {
  return map.flatMap((row, j) =>
    [...row].map((ch, i) =>
      ch === "." ? null : (
        <rect key={`${i}-${j}`} x={x + i * size} y={y + j * size} width={size + 0.5} height={size + 0.5} fill={ch === "o" ? light : fill} />
      ),
    ),
  );
}

export function FieldScene({ code, className = "" }: { code: string; className?: string }) {
  const icon = ICONS[code];
  if (!icon) return null;
  const p = scenePalette(code);
  const cols = W / CELL;
  const hills = Array.from({ length: cols }, (_, i) => Math.max(1, Math.round(2 + 1.6 * Math.sin(i / 3.2) + 1.2 * Math.sin(i / 1.7 + 1))));
  const iconCols = Math.max(...icon.map((r) => r.length));
  const big = 11;
  // 天空／霧／地面線／地面的分界，和下面 SVG 的格數一致；左右補底用
  const pct = (cells: number) => `${((cells * CELL * 100) / H).toFixed(1)}%`;
  const backdrop = `linear-gradient(${p.sky} ${pct(8)}, ${p.haze} ${pct(8)} ${pct(GROUND)}, ${p.mid} ${pct(GROUND)} ${pct(GROUND + 1)}, ${p.light} ${pct(GROUND + 1)})`;
  return (
    <div aria-hidden className={`aspect-[2/1] overflow-hidden rounded-xl ${className}`} style={{ background: backdrop }}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid meet" shapeRendering="crispEdges" className="block size-full">
        <rect width={W} height={H} fill={p.sky} />
        <rect y={8 * CELL} width={W} height={(GROUND - 8) * CELL} fill={p.haze} />
        {hills.map((hgt, i) => (
          <rect key={`h${i}`} x={i * CELL} y={(GROUND - hgt) * CELL} width={CELL} height={hgt * CELL} fill={p.hill} />
        ))}
        <rect y={GROUND * CELL} width={W} height={CELL} fill={p.mid} />
        <rect y={(GROUND + 1) * CELL} width={W} height={H - (GROUND + 1) * CELL} fill={p.light} />
        {hills.map((_, i) =>
          i % 4 === 1 ? <rect key={`g${i}`} x={i * CELL} y={(GROUND + 2 + (i % 3 === 0 ? 1 : 0)) * CELL} width={CELL} height={CELL} fill={p.mid} /> : null,
        )}
        {(SCENES[code] ?? []).map(([name, x, y, tone], k) => (
          <g key={`p${k}`}>
            <Pixels map={PROPS[name]} x={x * CELL} y={y * CELL} size={CELL} fill={p[tone]} light={tone === "main" ? p.light : p.white} />
          </g>
        ))}
        <Pixels map={icon} x={W - iconCols * big - 30} y={GROUND * CELL - icon.length * big} size={big} fill={p.main} light={p.light} />
      </svg>
    </div>
  );
}
