// 捐款企業頁、領域頁的分享預覽圖（LK-209）：1200×630，版型跟組織分享圖（LK-95，orgs/[ubn]/share.png）同一套——
// 玻璃青底、右上兩片半透明資料夾紙、名稱大字、下方兩組數字、網址＋來源小字、品牌字標。
// 組織分享圖多了揭露層級與裁罰，維持它自己的檔案不動；這裡只放兩種新圖共用的部分。
import "server-only";

import { readFile } from "node:fs/promises";
import { join } from "node:path";

import { ImageResponse } from "next/og";

import { nameFontSize } from "./og-card";

const INK = "#0F3A42";
const MIST = "#EDF6F4";
const GLASS = "#56C2B0";
const MUTED = "#4b5f62";

/** 產好的圖：社群平台與快取都可以留一小時（同組織分享圖）；退回共用圖只留 5 分鐘，後端恢復後很快換回專屬圖 */
export const SHARE_CACHE_HEADERS = { "Cache-Control": "public, max-age=3600, s-maxage=3600, stale-while-revalidate=86400" };
const FALLBACK_CACHE_HEADERS = { "Cache-Control": "public, max-age=300" };

/** 中文字型：向 Google Fonts 只要這張圖用到的字（text= 子集） */
export async function loadFont(text: string, weight: number): Promise<ArrayBuffer> {
  const css = await fetch(
    `https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@${weight}&text=${encodeURIComponent(text)}`,
  ).then((r) => (r.ok ? r.text() : Promise.reject(new Error(`字型 CSS ${r.status}`))));
  const url = css.match(/src: url\((.+?)\) format\('(?:opentype|truetype)'\)/)?.[1];
  if (!url) throw new Error("字型 CSS 裡找不到 ttf／otf");
  const res = await fetch(url);
  if (!res.ok) throw new Error(`字型檔 ${res.status}`);
  return res.arrayBuffer();
}

export function readPublic(path: string) {
  return readFile(join(process.cwd(), "public", path));
}

export interface ShareCard {
  /** 名稱上方的小標，例「企業」「領域」 */
  eyebrow: string;
  name: string;
  /** 最多兩組；value 是 null 的整組不畫 */
  stats: { label: string; value: string | null }[];
  /** 不含 https:// 的網址，例 npofile.com/donors/12 */
  url: string;
  footer: string;
}

export async function renderShareCard(card: ShareCard): Promise<Uint8Array> {
  const stats = card.stats.filter((s): s is { label: string; value: string } => !!s.value).slice(0, 2);
  const nameSize = nameFontSize(card.name);
  const strong = ` ${card.name}${stats.map((s) => s.value).join("")}`;
  const regular = ` ${card.eyebrow}${stats.map((s) => s.label).join("")}非營利檔案${card.url}${card.footer}`;
  const [black, bold, medium, wordmark] = await Promise.all([
    loadFont(card.name, 900),
    loadFont(strong, 700),
    loadFont(regular, 500),
    readPublic("brand/npofile-wordmark.svg"),
  ]);
  const wordmarkSrc = `data:image/svg+xml;base64,${wordmark.toString("base64")}`;

  const image = new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", position: "relative", background: MIST, fontFamily: "Noto Sans TC", color: INK }}>
        <div
          style={{ position: "absolute", right: -90, top: -150, width: 420, height: 420, borderRadius: 28, background: GLASS, opacity: 0.32, transform: "rotate(10deg)" }}
        />
        <div
          style={{ position: "absolute", right: 110, top: -70, width: 250, height: 250, borderRadius: 24, background: GLASS, opacity: 0.22, transform: "rotate(-6deg)" }}
        />
        <div
          style={{
            position: "absolute",
            top: 0,
            left: 0,
            width: 1200,
            height: 630,
            padding: 72,
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
          }}
        >
          <div style={{ display: "flex", flexDirection: "column" }}>
            <div style={{ display: "flex", fontSize: 26, fontWeight: 500, color: MUTED }}>{card.eyebrow}</div>
            <div
              style={{
                marginTop: 30,
                maxWidth: 1056,
                fontSize: nameSize,
                fontWeight: 900,
                lineHeight: 1.22,
                textWrap: "balance",
                letterSpacing: nameSize > 60 ? 1 : 0,
              }}
            >
              {card.name}
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column" }}>
            <div style={{ display: "flex", gap: 72 }}>
              {stats.map((s) => (
                <div key={s.label} style={{ display: "flex", flexDirection: "column" }}>
                  <div style={{ fontSize: 26, fontWeight: 500, color: MUTED }}>{s.label}</div>
                  <div style={{ fontSize: 54, fontWeight: 700, marginTop: 4 }}>{s.value}</div>
                </div>
              ))}
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", marginTop: 24 }}>
              <div style={{ display: "flex", flexDirection: "column", fontWeight: 500, color: "#5f7276" }}>
                <div style={{ fontSize: 26 }}>{card.url}</div>
                <div style={{ fontSize: 20, marginTop: 6 }}>{card.footer}</div>
              </div>
              <div style={{ display: "flex", alignItems: "center" }}>
                {/* eslint-disable-next-line @next/next/no-img-element -- 產圖引擎只認 <img> */}
                <img src={wordmarkSrc} width={234} height={60} alt="NPOFile" />
                <div style={{ width: 2, height: 48, background: INK, marginLeft: 20, marginRight: 18 }} />
                <div style={{ display: "flex", flexDirection: "column", fontSize: 20, fontWeight: 500, lineHeight: 1.25, letterSpacing: 4 }}>
                  <span>非營利</span>
                  <span>檔案</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    ),
    {
      width: 1200,
      height: 630,
      fonts: [
        { name: "Noto Sans TC", data: black, weight: 900, style: "normal" },
        { name: "Noto Sans TC", data: bold, weight: 700, style: "normal" },
        { name: "Noto Sans TC", data: medium, weight: 500, style: "normal" },
      ],
    },
  );
  return new Uint8Array(await image.arrayBuffer());
}

/** 回應：有專屬圖回專屬圖；沒有（不公開、沒資料、產圖失敗）回全站共用圖，不出破圖 */
export async function shareImageResponse(png: Uint8Array | null): Promise<Response> {
  const body = png ?? (await readPublic("brand/og-default.png"));
  return new Response(new Uint8Array(body), {
    headers: { "Content-Type": "image/png", ...(png ? SHARE_CACHE_HEADERS : FALLBACK_CACHE_HEADERS) },
  });
}
