// 組織社群推薦小卡（AGY-01）：/orgs/<統編>/recommend.png?slogan=donor|support|check，1080×1350（4:5）。
// 適用 FB、IG 貼文與 Threads；僅限「有公開資料」且「營運中」的組織，其餘一律回 404（不產出推薦小卡）。
import { readFile } from "node:fs/promises";
import { join } from "node:path";

import { cacheLife } from "next/cache";
import { ImageResponse } from "next/og";

import { levelCaption, levelMedal } from "@/components/ui";
import { PENALTY_SCOPE_SHORT } from "@/lib/disclaimers";
import { OG_MEDAL_COLORS, raisedText } from "@/lib/og-card";
import { avatarColor, avatarLetter } from "@/lib/org-avatar";
import { penaltyCategoryText, penaltyLevelText } from "@/lib/org-highlights";
import { qrSvg } from "@/lib/qr";
import {
  canRecommendOrg,
  cardDisclaimer,
  cardNameFontSize,
  cardSummary,
  resolveSlogan,
  type RecommendSloganKey,
} from "@/lib/recommend-card";
import { getOrgLogoPngDataUri, getOrgShareCard } from "@/lib/server-api";
import { absoluteUrl, SITE_URL } from "@/lib/site";

const INK = "#0F3A42";
const MIST = "#EDF6F4";
const GLASS = "#56C2B0";
const MUTED = "#4b5f62";
const BODY = "#334d52";
const BORDER = "#cde2de";
const ALERT = "#991b1b"; // 重大裁罰：深紅（同組織頁與 LK-95）

const CACHE_HEADERS = { "Cache-Control": "public, max-age=3600, s-maxage=3600, stale-while-revalidate=86400" };

/** 中文字型：向 Google Fonts 只要這張圖用到的字（text= 子集，同 LK-95） */
async function loadFont(text: string, weight: number): Promise<ArrayBuffer> {
  const unique = Array.from(new Set(text)).join("");
  const css = await fetch(
    `https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@${weight}&text=${encodeURIComponent(unique)}`,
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

/** 產好的 4:5 PNG 依（統編＋標語代號）快取；不符合出現條件回 null（由 GET 回 404） */
async function renderRecommendCard(ubn: string, sloganKey: RecommendSloganKey): Promise<Uint8Array | null> {
  "use cache";
  cacheLife("hours");

  const org = await getOrgShareCard(ubn);
  if (!org || !canRecommendOrg(org)) return null;

  const slogan = resolveSlogan(sloganKey);
  const level = Math.max(0, Math.min(4, org.disclosure_level));
  const medal = OG_MEDAL_COLORS[level];
  const raised = raisedText(org.public_raised_5y);
  const summary = cardSummary(org.mission_summary);
  const fullUrl = absoluteUrl(`/orgs/${org.ubn}`);
  const shortUrl = `${new URL(SITE_URL).host}/orgs/${org.ubn}`;
  const nameSize = cardNameFontSize(org.name);
  const penalized = org.penalty_count_5y > 0;
  const penaltyValue = penalized ? penaltyLevelText(org.penalty_count_5y, org.penalty_major_count ?? 0) : "0 筆";
  const penaltyCategory = penalized ? penaltyCategoryText(org.penalty_categories ?? []) : PENALTY_SCOPE_SHORT; // LK-348：0 筆時寫明不含刑事案件
  const penaltyColor = (org.penalty_major_count ?? 0) > 0 ? ALERT : INK; // LK-257：只有一般裁罰用一般字色，重大才紅
  const disclaimer = cardDisclaimer(penalized);
  const letter = avatarLetter(org.name);
  const letterBg = avatarColor(org.primary_field);

  const qrMarkup = qrSvg(fullUrl, { fg: INK, bg: "#FFFFFF", quiet: 2 });
  const qrSrc = `data:image/svg+xml;base64,${Buffer.from(qrMarkup, "utf-8").toString("base64")}`;

  const blackChars = ` ${slogan.text}${org.name}`;
  const boldChars = ` 捐款人推薦分享掃描查看完整公開檔案${levelMedal(level)}${raised ?? ""}${penaltyValue}${letter}`;
  const mediumChars = ` 揭露層級${levelCaption(level)}近 5 年公開募款裁罰紀錄非營利檔案${summary ?? ""}${penaltyCategory}${shortUrl}${disclaimer}`;

  const [black, bold, medium, wordmark, logoSrc] = await Promise.all([
    loadFont(blackChars, 900),
    loadFont(boldChars, 700),
    loadFont(mediumChars, 500),
    readPublic("brand/npofile-wordmark.svg"),
    getOrgLogoPngDataUri(org.logo_url),
  ]);
  const wordmarkSrc = `data:image/svg+xml;base64,${wordmark.toString("base64")}`;

  // LK-352：重大、一般都有時，「重大 1 筆・一般 3 筆」剛好比半欄寬，「筆」會被擠到下一行；裁罰欄分寬一點就放得下
  const major = org.penalty_major_count ?? 0;
  const penaltyFlex = major > 0 && org.penalty_count_5y > major ? 1.6 : 1;
  const statBlock = (label: string, value: string, color = INK, note = "", flex = 1) => (
    <div style={{ display: "flex", flexDirection: "column", flex }}>
      <div style={{ fontSize: 23, fontWeight: 500, color: MUTED }}>{label}</div>
      <div style={{ fontSize: 44, fontWeight: 700, color, marginTop: 6, lineHeight: 1.15 }}>{value}</div>
      {note && <div style={{ fontSize: 22, fontWeight: 500, color: MUTED, marginTop: 4 }}>{note}</div>}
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
        {/* 品牌玻璃青半透明資料夾疊層（BRAND.md：呼應「把檔案攤開，透過去看」） */}
        <div
          style={{
            position: "absolute",
            right: -110,
            top: -120,
            width: 440,
            height: 440,
            borderRadius: 42,
            background: GLASS,
            opacity: 0.28,
            transform: "rotate(12deg)",
          }}
        />
        <div
          style={{
            position: "absolute",
            right: 90,
            top: -70,
            width: 240,
            height: 240,
            borderRadius: 32,
            background: GLASS,
            opacity: 0.2,
            transform: "rotate(-8deg)",
          }}
        />
        <div
          style={{
            position: "absolute",
            left: -130,
            bottom: 110,
            width: 320,
            height: 320,
            borderRadius: 36,
            background: GLASS,
            opacity: 0.16,
            transform: "rotate(-10deg)",
          }}
        />

        <div
          style={{
            position: "absolute",
            top: 0,
            left: 0,
            width: 1080,
            height: 1350,
            padding: "60px 64px 50px 64px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
          }}
        >
          {/* ① 上方：捐款人個人推薦標語 */}
          <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-start" }}>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                padding: "8px 22px",
                borderRadius: 999,
                background: "rgba(86, 194, 176, 0.26)",
                border: `2px solid ${GLASS}`,
                fontSize: 24,
                fontWeight: 700,
                color: INK,
              }}
            >
              捐款人推薦分享
            </div>
            <div
              style={{
                marginTop: 22,
                maxWidth: 952,
                fontSize: 48,
                fontWeight: 900,
                lineHeight: 1.32,
                color: INK,
                textWrap: "balance",
              }}
            >
              {slogan.text}
            </div>
          </div>

          {/* ② 中央：攤開的組織公開檔案白卡 */}
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              background: "#FFFFFF",
              borderRadius: 34,
              border: `2px solid ${BORDER}`,
              boxShadow: "0 18px 44px rgba(15, 58, 66, 0.08)",
              padding: "46px 54px",
            }}
          >
            {/* 頂列：標誌／字母章 ＋ 揭露層級 */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 24 }}>
              {logoSrc ? (
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    height: 92,
                    maxWidth: 220,
                    padding: "10px 16px",
                    borderRadius: 20,
                    background: "#FFFFFF",
                    border: `2px solid #dfece9`,
                  }}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element -- 產圖引擎只認 <img> */}
                  <img src={logoSrc} alt="" style={{ maxHeight: 72, maxWidth: 188, objectFit: "contain" }} />
                </div>
              ) : (
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    width: 88,
                    height: 88,
                    borderRadius: 22,
                    background: letterBg,
                    color: "#FFFFFF",
                    fontSize: 46,
                    fontWeight: 700,
                  }}
                >
                  {letter}
                </div>
              )}

              <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                <span style={{ fontSize: 22, fontWeight: 500, color: MUTED }}>揭露層級</span>
                <span
                  style={{
                    display: "flex",
                    alignItems: "center",
                    padding: "6px 22px",
                    borderRadius: 999,
                    background: medal.bg,
                    color: medal.fg,
                    border: `3px solid ${medal.ring}`,
                    fontSize: 28,
                    fontWeight: 700,
                  }}
                >
                  {levelMedal(level)}
                </span>
                <span style={{ fontSize: 23, fontWeight: 500, color: MUTED }}>{levelCaption(level)}</span>
              </div>
            </div>

            {/* 組織名稱 */}
            <div
              style={{
                marginTop: 32,
                maxWidth: 840,
                fontSize: nameSize,
                fontWeight: 900,
                lineHeight: 1.24,
                color: INK,
                textWrap: "balance",
              }}
            >
              {org.name}
            </div>

            {/* 一句話介紹（條件 1：沒有就省略、不留空白框） */}
            {summary && (
              <div
                style={{
                  marginTop: 26,
                  paddingLeft: 20,
                  borderLeft: `5px solid ${GLASS}`,
                  fontSize: 28,
                  fontWeight: 500,
                  lineHeight: 1.5,
                  color: BODY,
                }}
              >
                {summary}
              </div>
            )}

            {/* 公開檔案數字（近 5 年公開募款 >0 才顯示；裁罰紀錄 0 筆也寫） */}
            <div
              style={{
                display: "flex",
                gap: 48,
                marginTop: 38,
                paddingTop: 30,
                borderTop: `2px solid #e6f0ee`,
              }}
            >
              {raised && statBlock("近 5 年公開募款", raised)}
              {statBlock("裁罰紀錄", penaltyValue, penaltyColor, penaltyCategory, penaltyFlex)}
            </div>
          </div>

          {/* ③ 底部：QR Code 查檔案 ＋ NPOFile 字標 ＋ 中立免責小字 */}
          <div style={{ display: "flex", flexDirection: "column" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 24 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 22 }}>
                <div
                  style={{
                    display: "flex",
                    padding: 10,
                    borderRadius: 20,
                    background: "#FFFFFF",
                    border: `2px solid ${BORDER}`,
                  }}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element -- 產圖引擎只認 <img> */}
                  <img src={qrSrc} width={132} height={132} alt="組織檔案 QR Code" />
                </div>
                <div style={{ display: "flex", flexDirection: "column" }}>
                  <div style={{ fontSize: 27, fontWeight: 700, color: INK }}>掃描查看完整公開檔案</div>
                  <div style={{ fontSize: 22, fontWeight: 500, color: MUTED, marginTop: 6 }}>{shortUrl}</div>
                </div>
              </div>

              <div style={{ display: "flex", alignItems: "center" }}>
                {/* eslint-disable-next-line @next/next/no-img-element -- 產圖引擎只認 <img> */}
                <img src={wordmarkSrc} width={172} height={44} alt="NPOFile" />
                <div style={{ width: 2, height: 40, background: INK, marginLeft: 16, marginRight: 14 }} />
                <div
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    fontSize: 18,
                    fontWeight: 500,
                    lineHeight: 1.25,
                    letterSpacing: 3,
                    color: INK,
                  }}
                >
                  <span>非營利</span>
                  <span>檔案</span>
                </div>
              </div>
            </div>

            <div style={{ marginTop: 22, fontSize: 19, fontWeight: 500, color: MUTED }}>{disclaimer}</div>
          </div>
        </div>
      </div>
    ),
    {
      width: 1080,
      height: 1350,
      fonts: [
        { name: "Noto Sans TC", data: black, weight: 900, style: "normal" },
        { name: "Noto Sans TC", data: bold, weight: 700, style: "normal" },
        { name: "Noto Sans TC", data: medium, weight: 500, style: "normal" },
      ],
    },
  );
  return new Uint8Array(await image.arrayBuffer());
}

export async function GET(req: Request, ctx: RouteContext<"/orgs/[ubn]/recommend.png">) {
  const { ubn } = await ctx.params;
  if (!/^\d{8}$/.test(ubn)) {
    return new Response("Not Found", { status: 404, headers: { "Cache-Control": "public, max-age=300" } });
  }
  const slogan = resolveSlogan(new URL(req.url).searchParams.get("slogan"));
  let png: Uint8Array | null = null;
  try {
    png = await renderRecommendCard(ubn, slogan.key);
  } catch (e) {
    console.error(`[recommend.png] ${ubn}（${slogan.key}）產圖失敗：${(e as Error).message}`);
    return new Response("無法產生推薦小卡，請稍後再試", {
      status: 503,
      headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
    });
  }
  if (!png) {
    return new Response("Not Found", { status: 404, headers: { "Cache-Control": "public, max-age=300" } });
  }
  return new Response(new Uint8Array(png), {
    headers: {
      "Content-Type": "image/png",
      "X-Content-Type-Options": "nosniff",
      ...CACHE_HEADERS,
    },
  });
}
