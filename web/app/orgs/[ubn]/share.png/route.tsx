// 組織分享預覽圖（LK-95）：/orgs/<統編>/share.png，1200×630。
// 只有「有資料」的組織由組織頁的 metadata 指到這裡（其他組織用全站共用圖 SITE_OG_IMAGE）；
// 萬一被直接打開、或產圖失敗（後端連不到、字型抓不到），一律回全站共用圖，不會出現破圖或方框字。
import { readFile } from "node:fs/promises";
import { join } from "node:path";

import { cacheLife } from "next/cache";
import { ImageResponse } from "next/og";

import { levelCaption, levelMedal } from "@/components/ui";
import { PENALTY_SCOPE_SHORT, shareImageFooter } from "@/lib/disclaimers";
import { nameFontSize, OG_MEDAL_COLORS, raisedText } from "@/lib/og-card";
import { penaltyCategoryText, penaltyLevelText } from "@/lib/org-highlights";
import { getOrgShareCard } from "@/lib/server-api";
import { SITE_URL } from "@/lib/site";
import { PENALTY_SOURCE_COUNT } from "@/lib/sources";

const INK = "#0F3A42";
const MIST = "#EDF6F4";
const GLASS = "#56C2B0";
const MUTED = "#4b5f62";
const ALERT = "#991b1b"; // 有重大裁罰：跟組織頁裁罰卡一樣用深紅（字本身寫了等級與筆數，顏色只是輔助）

// 社群平台、瀏覽器與中間的快取都可以留一小時；後端資料一天重算一次，不必更即時
const CACHE_HEADERS = { "Cache-Control": "public, max-age=3600, s-maxage=3600, stale-while-revalidate=86400" };

/** 中文字型：向 Google Fonts 只要這張圖用到的字（text= 子集，通常幾十 KB），不必把整套 Noto Sans TC 打包進來 */
async function loadFont(text: string, weight: number): Promise<ArrayBuffer> {
  const css = await fetch(
    `https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@${weight}&text=${encodeURIComponent(text)}`,
  ).then((r) => (r.ok ? r.text() : Promise.reject(new Error(`字型 CSS ${r.status}`))));
  const url = css.match(/src: url\((.+?)\) format\('(?:opentype|truetype)'\)/)?.[1];
  if (!url) throw new Error("字型 CSS 裡找不到 ttf／otf");
  const res = await fetch(url);
  if (!res.ok) throw new Error(`字型檔 ${res.status}`);
  return res.arrayBuffer();
}

async function readPublic(path: string) {
  return readFile(join(process.cwd(), "public", path));
}

/** 產好的 PNG 依統編快取（伺服器記憶體）：同一張圖被反覆抓，只有第一次會打後端與字型 */
async function renderShareImage(ubn: string): Promise<Uint8Array | null> {
  "use cache";
  cacheLife("hours");

  const org = await getOrgShareCard(ubn);
  if (!org || !org.has_data) return null;

  const level = Math.max(0, Math.min(4, org.disclosure_level));
  const medal = OG_MEDAL_COLORS[level];
  const raised = raisedText(org.public_raised_5y);
  const url = `${new URL(SITE_URL).host}/orgs/${org.ubn}`;
  const nameSize = nameFontSize(org.name);
  const penalized = org.penalty_count_5y > 0;
  // 裁罰寫出等級與類型（LK-143）：「一般 1 筆」＋小字「勞動法令」；沒有裁罰寫「0 筆」＋小字查了幾個來源
  // （LK-183：跟組織頁「本站查的 N 個行政裁罰來源…」同一個 N，查不到不寫成斷言；LK-348：寫明不含刑事案件）
  const penaltyValue = penalized ? penaltyLevelText(org.penalty_count_5y, org.penalty_major_count ?? 0) : "0 筆";
  const penaltyCategory = penalized
    ? penaltyCategoryText(org.penalty_categories ?? [])
    : `查了 ${PENALTY_SOURCE_COUNT} 個來源，${PENALTY_SCOPE_SHORT}`;
  const penaltyColor = (org.penalty_major_count ?? 0) > 0 ? ALERT : INK; // LK-257：只有一般裁罰用一般字色，重大才紅

  const footer = shareImageFooter(penalized); // LK-158：圖被轉傳出去也看得到來源與「以原機關公告為準」

  const strong = ` ${org.name}${levelMedal(level)}${raised ?? ""}${penaltyValue}`;
  const regular = ` 揭露層級${levelCaption(level)}近 5 年公開募款裁罰非營利檔案${url}${penaltyCategory}${footer}`;
  const [black, bold, medium, wordmark] = await Promise.all([
    loadFont(org.name, 900),
    loadFont(strong, 700),
    loadFont(regular, 500),
    readPublic("brand/npofile-wordmark.svg"),
  ]);
  const wordmarkSrc = `data:image/svg+xml;base64,${wordmark.toString("base64")}`;

  const stat = (label: string, value: string, color = INK, note = "") => (
    <div style={{ display: "flex", flexDirection: "column" }}>
      <div style={{ fontSize: 26, fontWeight: 500, color: MUTED }}>{label}</div>
      <div style={{ fontSize: 54, fontWeight: 700, color, marginTop: 4 }}>{value}</div>
      {note && <div style={{ fontSize: 26, fontWeight: 500, color: MUTED, marginTop: 2 }}>{note}</div>}
    </div>
  );

  const image = new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          position: "relative",
          background: MIST,
          fontFamily: "Noto Sans TC",
          color: INK,
        }}
      >
        {/* 品牌的兩片半透明資料夾紙（同全站共用圖，縮小退到右上角，不跟名稱搶） */}
        <div
          style={{
            position: "absolute",
            right: -90,
            top: -150,
            width: 420,
            height: 420,
            borderRadius: 28,
            background: GLASS,
            opacity: 0.32,
            transform: "rotate(10deg)",
          }}
        />
        <div
          style={{
            position: "absolute",
            right: 110,
            top: -70,
            width: 250,
            height: 250,
            borderRadius: 24,
            background: GLASS,
            opacity: 0.22,
            transform: "rotate(-6deg)",
          }}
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
            <div style={{ display: "flex", alignItems: "center", fontSize: 26, fontWeight: 500, color: MUTED }}>
              <span>揭露層級</span>
              <span
                style={{
                  marginLeft: 16,
                  padding: "4px 22px",
                  borderRadius: 999,
                  background: medal.bg,
                  color: medal.fg,
                  border: `3px solid ${medal.ring}`,
                  fontSize: 32,
                  fontWeight: 700,
                }}
              >
                {levelMedal(level)}
              </span>
              <span style={{ marginLeft: 14 }}>{levelCaption(level)}</span>
            </div>
            <div
              style={{
                marginTop: 30,
                maxWidth: 1056,
                fontSize: nameSize,
                fontWeight: 900,
                lineHeight: 1.22,
                textWrap: "balance", // 兩行時上下行長度接近，不會剩一個字掉到第二行
                letterSpacing: nameSize > 60 ? 1 : 0,
              }}
            >
              {org.name}
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column" }}>
            <div style={{ display: "flex", gap: 72 }}>
              {raised && stat("近 5 年公開募款", raised)}
              {stat("裁罰", penaltyValue, penaltyColor, penaltyCategory)}
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", marginTop: 24 }}>
              {/* LK-158：網址下多一行來源小字；上方間距從 40 縮成 24，兩行名稱時才不會貼到數字 */}
              <div style={{ display: "flex", flexDirection: "column", fontWeight: 500, color: "#5f7276" }}>
                <div style={{ fontSize: 26 }}>{url}</div>
                <div style={{ fontSize: 20, marginTop: 6 }}>{footer}</div>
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

export async function GET(_req: Request, ctx: RouteContext<"/orgs/[ubn]/share.png">) {
  const { ubn } = await ctx.params;
  let png: Uint8Array | null = null;
  try {
    png = await renderShareImage(ubn);
  } catch (e) {
    console.error(`[share.png] ${ubn} 產圖失敗，改回全站共用圖：${(e as Error).message}`);
  }
  const body = png ?? (await readPublic("brand/og-default.png"));
  return new Response(new Uint8Array(body), {
    headers: { "Content-Type": "image/png", ...(png ? CACHE_HEADERS : { "Cache-Control": "public, max-age=300" }) },
  });
}
