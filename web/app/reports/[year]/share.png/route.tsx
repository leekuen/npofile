// 年度報告分享預覽圖（LK-306）：/reports/<民國年>/share.png，1200×630。
// 深青墨底、右半邊 2×2 照片（CC0，同報告頁）、實募大數字、團體數與案數、狀態、資料截至日期、品牌字標。
// 圖會被轉傳很久：只有滿一年的年度才放「較前一年增減」，其他年度放狀態標籤（今年申報中、去年未滿一年）；前 10 大占比、逾期比率不放。
// 查無年度、後端讀不到、產圖失敗一律回全站共用圖。
import { cacheLife } from "next/cache";
import { ImageResponse } from "next/og";

import { formatNumber } from "@/lib/format";
import { reportAmount, reportChange, reportStatus } from "@/lib/report";
import { REPORT_PHOTOS } from "@/lib/report-photos";
import { getYearReport } from "@/lib/server-api";
import { loadFont, readPublic, shareImageResponse } from "@/lib/share-card";
import { SITE_URL } from "@/lib/site";

const INK = "#0a272d";
const BRAND_200 = "#a9ddd2";
const BRAND_300 = "#7fcfbf";
const BRAND_100 = "#d3eee8";

async function renderReportShareImage(year: string): Promise<Uint8Array | null> {
  "use cache";
  cacheLife("hours");

  const r = await getYearReport(year);
  if (!r || r.total <= 0) return null;
  const amount = reportAmount(r.total);
  const status = reportStatus(r);
  const change = reportChange(r);
  const host = new URL(SITE_URL).host;
  const eyebrow = "NPOFILE 年度數據報告";
  const title = `民國 ${r.year} 年（${r.year + 1911}）公益勸募實募金額`;
  const sub = `${formatNumber(r.org_count)} 個團體申報・${formatNumber(r.project_count)} 案核准活動`;
  const chip = change ? `較 ${change.prevYear} 年${change.up ? "增加" : "減少"} ${change.pct}` : status.label;
  const foot = `${host}/reports/${r.year}・資料截至 ${r.data_date}・來源：衛福部公益勸募管理系統`;
  const credit = "照片 CC0";

  const [black, bold, medium, wordmark, ...photos] = await Promise.all([
    loadFont(`${amount.num}${amount.unit}`, 900),
    loadFont(`${title}${chip}`, 700),
    loadFont(`${eyebrow}${sub}${foot}${credit}非營利檔案`, 500),
    readPublic("brand/npofile-wordmark.svg"),
    ...REPORT_PHOTOS.slice(0, 4).map((p) => readPublic(p.src.slice(1))),
  ]);
  // 深色底：字標的深青字改白（資料夾的玻璃青不動）
  const white = wordmark.toString("utf8").replace(/fill="#0f3a42"/g, 'fill="#ffffff"');
  const wordmarkSrc = `data:image/svg+xml;base64,${Buffer.from(white).toString("base64")}`;
  const photoSrcs = photos.map((b) => `data:image/jpeg;base64,${b.toString("base64")}`);

  const image = new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", position: "relative", background: INK, fontFamily: "Noto Sans TC", color: "#fff" }}>
        {/* 右半邊照片 2×2，往左淡進深色 */}
        <div style={{ position: "absolute", top: 0, right: 0, width: 600, height: 630, display: "flex", flexWrap: "wrap" }}>
          {photoSrcs.map((src, i) => (
            // eslint-disable-next-line @next/next/no-img-element -- 產圖引擎只認 <img>
            <img key={i} src={src} width={300} height={315} style={{ objectFit: "cover", opacity: 0.55 }} alt="" />
          ))}
        </div>
        <div
          style={{
            position: "absolute",
            top: 0,
            left: 0,
            width: 1200,
            height: 630,
            backgroundImage: `linear-gradient(90deg, ${INK} 0%, ${INK} 45%, rgba(10,39,45,0.55) 75%, rgba(10,39,45,0.25) 100%)`,
          }}
        />
        <div style={{ position: "absolute", top: 0, left: 0, width: 1200, height: 630, padding: 64, display: "flex", flexDirection: "column", justifyContent: "space-between" }}>
          <div style={{ display: "flex", flexDirection: "column" }}>
            <div style={{ fontSize: 24, fontWeight: 500, letterSpacing: 4, color: BRAND_300 }}>{eyebrow}</div>
            <div style={{ fontSize: 40, fontWeight: 700, marginTop: 18 }}>{title}</div>
            <div style={{ display: "flex", alignItems: "baseline", marginTop: 6 }}>
              <span style={{ fontSize: 168, fontWeight: 900, lineHeight: 1, letterSpacing: -4 }}>{amount.num}</span>
              <span style={{ fontSize: 56, fontWeight: 700, color: BRAND_200, marginLeft: 12 }}>{amount.unit}</span>
            </div>
            <div style={{ fontSize: 28, fontWeight: 500, color: BRAND_100, marginTop: 14 }}>{sub}</div>
            <div style={{ display: "flex", marginTop: 20 }}>
              <div style={{ fontSize: 24, fontWeight: 700, color: BRAND_200, border: `2px solid ${BRAND_300}`, borderRadius: 999, padding: "6px 20px" }}>{chip}</div>
            </div>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end" }}>
            <div style={{ display: "flex", flexDirection: "column", fontSize: 20, fontWeight: 500, color: BRAND_200 }}>
              <div>{foot}</div>
            </div>
            <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end" }}>
              {/* eslint-disable-next-line @next/next/no-img-element -- 產圖引擎只認 <img> */}
              <img src={wordmarkSrc} width={195} height={50} alt="NPOFile" />
              <div style={{ fontSize: 16, fontWeight: 500, color: "rgba(255,255,255,0.6)", marginTop: 8 }}>{credit}</div>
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

export async function GET(_req: Request, ctx: RouteContext<"/reports/[year]/share.png">) {
  const { year } = await ctx.params;
  let png: Uint8Array | null = null;
  try {
    png = await renderReportShareImage(year);
  } catch (e) {
    console.error(`[reports share.png] ${year} 產圖失敗，改回全站共用圖：${(e as Error).message}`);
  }
  return shareImageResponse(png);
}
