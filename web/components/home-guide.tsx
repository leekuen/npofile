import Link from "next/link";

import { FIELD_ABOUT } from "@/lib/field-about";
import { formatNumber } from "@/lib/format";
import { avatarColor } from "@/lib/org-avatar";
import { ApiUnavailableError, getGuide, getGuidePool } from "@/lib/server-api";
import type { Guide, GuidePool } from "@/lib/types";

import { Suspense } from "react";

import { LevelPenaltyNote } from "./disclaimer-note";
import { FieldIcon } from "./field-icon";
import { FieldPhoto } from "./field-photo";
import { LandingEntries, LandingForOrgs, LandingHero, LandingInstagram, LandingSources, LandingStats, LandingStatsSkeleton, LandingWhat } from "./home-landing";
import { SwapList } from "./motion";
import { OrgAvatar } from "./org-avatar";
import { heroBand } from "./page-hero";
import { PickCard, pickItem, pickRow } from "./pick-card";
import { ErrorBox, order, Skeleton } from "./ui";

const link = "text-brand-800 underline underline-offset-2 hover:text-brand-950";

/** 首頁上方兩個模式（LK-51）：「幫我挑」（預設）｜「查資料庫」。用網址記住，可分享、上一頁回得來 */
export function ModeTabs({ mode, tone = "light" }: { mode: "guide" | "db"; tone?: "light" | "dark" }) {
  const tabs = [
    { key: "guide", label: "幫我挑", href: "/" },
    { key: "db", label: "查資料庫", href: "/?mode=db" },
  ] as const;
  const dark = tone === "dark";
  return (
    <nav aria-label="首頁模式" className={`flex ${dark ? "" : "justify-center"}`}>
      <ul className={`inline-flex rounded-full p-1 text-sm font-medium ${dark ? "bg-white/10" : "bg-ink-100"}`}>
        {tabs.map((t) => {
          const active = t.key === mode;
          return (
            <li key={t.key}>
              <Link
                href={t.href}
                aria-current={active ? "page" : undefined}
                className={`flex min-h-11 items-center rounded-full px-5 py-2 transition-colors md:min-h-0 ${
                  active ? "bg-white font-bold text-brand-900 shadow-sm" : dark ? "text-white/80 hover:text-white" : "text-ink-700 hover:text-ink-900"
                }`}
              >
                {t.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** 引導模式的網址（LK-78）：pick＝點進的領域、care＝我在意的事（LK-56）、round＝再推薦到第幾輪（LK-80，0 起算、0 不寫） */
function guideHref(pick: string, care: string[] = [], round = 0) {
  const parts = [];
  if (pick) parts.push(`pick=${encodeURIComponent(pick)}`);
  if (care.length) parts.push(`care=${care.map(encodeURIComponent).join(",")}`);
  if (round > 0) parts.push(`round=${round}`);
  return parts.length ? `/?${parts.join("&")}` : "/";
}

/** 「我在意的事」（LK-56）：一顆一顆可複選的膠囊，點了立刻重排、再點一次取消；勾的記在網址（可分享）。
 *  LK-78：放在點進領域之後（它只影響領域內的順序），網址一起帶著 pick。 */
function CarePicker({ cares, picked, pick }: { cares: Guide["cares"]; picked: string[]; pick: string }) {
  const toggle = (key: string) => {
    const next = cares.map((c) => c.key).filter((k) => (k === key ? !picked.includes(k) : picked.includes(k)));
    return guideHref(pick, next);
  };
  return (
    <div role="group" aria-labelledby="care-title" className="flex flex-wrap items-center gap-2">
      <span id="care-title" className="mr-1 text-sm font-medium text-ink-700">
        我在意的事
      </span>
      {cares.map((c) => {
        const on = picked.includes(c.key);
        return (
          <Link
            key={c.key}
            href={toggle(c.key)}
            scroll={false}
            className={`inline-flex min-h-11 items-center gap-1.5 rounded-full border px-4 text-sm font-medium transition-colors ${
              on
                ? "border-brand-400 bg-brand-50 text-brand-900 hover:bg-brand-100"
                : "border-ink-200 bg-white text-ink-700 hover:border-brand-300 hover:text-ink-900"
            }`}
          >
            <span aria-hidden className={on ? "text-brand-700" : "text-ink-400"}>
              {on ? "✓" : "+"}
            </span>
            {on && <span className="sr-only">已勾選：</span>}
            {c.label}
          </Link>
        );
      })}
    </div>
  );
}

type GuideField = Guide["fields"][number];

/** 第一層（LK-78）：領域方塊，整塊可點進第二層 */
function FieldTile({ f, i }: { f: GuideField; i: number }) {
  const color = avatarColor(f.code);
  return (
    <li style={order(i)} className="stagger animate-rise">
      <Link
        href={guideHref(f.code)}
        className="group relative flex h-full flex-col overflow-hidden rounded-2xl border border-ink-200 bg-white p-4 shadow-[var(--shadow-card)] transition duration-200 hover:-translate-y-1 hover:border-brand-300 hover:shadow-[var(--shadow-card-hover)] motion-reduce:hover:translate-y-0 sm:p-5"
      >
        <span
          aria-hidden
          className="pointer-events-none absolute -top-10 -right-10 size-32 rounded-full opacity-70 transition-transform duration-300 group-hover:scale-125"
          style={{ background: `radial-gradient(closest-side, ${color}2e, transparent)` }}
        />
        <FieldIcon code={f.code} />
        <span className="mt-3 font-display text-lg font-bold text-ink-900 sm:text-xl">{f.label}</span>
        <span className="text-xs tabular-nums text-ink-600 sm:text-sm">{formatNumber(f.count)} 個組織</span>
        {f.subs?.length > 0 && <span className="mt-2 hidden text-sm leading-relaxed text-ink-600 sm:block">{f.subs.join("・")}</span>}
        <span className="mt-auto flex items-center justify-between gap-2 pt-4">
          <span className="flex -space-x-2">
            {(f.thumbs ?? f.orgs).map((o) => (
              <OrgAvatar key={o.ubn} name={o.name} field={f.code} logoUrl={o.logo_url} variant="chip" />
            ))}
          </span>
          <span className="inline-flex items-center gap-1 text-sm font-semibold whitespace-nowrap" style={{ color }}>
            看推薦
            <span aria-hidden className="transition-transform group-hover:translate-x-1">
              →
            </span>
          </span>
        </span>
      </Link>
    </li>
  );
}

/** 「再推薦三個」（LK-80）：照推薦順序換下一批三個，最後一輪再按回到第 1 輪；符合的不到 4 個就不出現。
 *  放在推薦卡上方右側、實心主按鈕（LK-131）：原本在卡片下方、白底外框，不夠顯眼 */
function RerollButton({ pool, f, picked }: { pool: GuidePool; f: GuideField; picked: string[] }) {
  if (pool.rounds < 2) return null;
  const next = (pool.round + 1) % pool.rounds;
  return (
    <div className="flex items-center justify-between gap-3 sm:gap-4">
      <span className="min-w-0 text-[13px] tabular-nums text-ink-600 sm:text-sm">
        第 {pool.round + 1}／{pool.rounds} 輪・共 {formatNumber(pool.total)} 個符合
      </span>
      <Link
        href={guideHref(f.code, picked, next)}
        scroll={false}
        className="group inline-flex min-h-11 shrink-0 items-center gap-2 rounded-full bg-brand-400 px-5 font-bold sm:px-6 whitespace-nowrap text-brand-900 shadow-sm transition-colors hover:bg-brand-300"
      >
        {next === 0 ? "從頭再看一次" : "再推薦三個"}
        <span aria-hidden className="transition-transform group-hover:translate-x-0.5">
          {next === 0 ? "↺" : "→"}
        </span>
      </Link>
    </div>
  );
}

/** 領域頁的即時資料行（LK-141；LK-147 手機不顯示，讓第一張推薦卡露出來）：分類判得出小類的只有一部分組織，所以寫「看得出主題的組織裡」，不寫「大多數」 */
function FieldMix({ f }: { f: GuideField }) {
  const topics = f.topics ?? [];
  const targets = f.targets ?? [];
  if (!topics.length && !targets.length) return null;
  return (
    <p className="mt-2 hidden max-w-xl text-sm leading-relaxed text-white/70 sm:block">
      {topics.length > 0 && (
        <>
          看得出主題的組織裡，最多是
          {topics.map((t, i) => (
            <span key={t.label}>
              {i > 0 && "、"}
              <span className="font-semibold text-white/90">{t.label}</span>
              <span className="tabular-nums">（{formatNumber(t.count)}）</span>
            </span>
          ))}
          {targets.length > 0 ? "；" : "。"}
        </>
      )}
      {targets.length > 0 && <>常服務{targets.map((t) => t.label).join("、")}。</>}
    </p>
  );
}

/** 「推薦怎麼挑？」（LK-141 的「這頁你會看到」三點；LK-147 收到卡片下方、要看才展開）：推薦怎麼挑（照 home._ranked）、卡上有什麼、怎麼換一批 */
function PickHow({ total, picked }: { total: number | null; picked: boolean }) {
  const items = [
    { title: "推薦三個組織", body: "資料公開得最齊、正在募款、近 5 年募到最多的先排；有重大裁罰的不推薦。" },
    { title: "每張卡看得到", body: "理念、捐款用途、經費、裁罰紀錄和近期新聞；點卡片看完整檔案。" },
    {
      title: "換一批或重排",
      body: `按「再推薦三個」往下看${total ? `（共 ${formatNumber(total)} 個符合）` : ""}；勾「我在意的事」，符合的先排。`,
    },
  ];
  return (
    <details className="group text-sm text-ink-600">
      <summary className="inline-flex min-h-11 cursor-pointer list-none flex-wrap items-center gap-x-2 [&::-webkit-details-marker]:hidden">
        <span>{picked ? "先排你勾的項目，再看資料公開了多少；不代表本站背書。" : "推薦依資料公開程度排序，不代表本站背書。"}</span>
        <span className={`font-medium whitespace-nowrap ${link}`}>
          推薦怎麼挑？<span aria-hidden className="ml-0.5 inline-block transition-transform group-open:rotate-180">▾</span>
        </span>
      </summary>
      <ol className="mt-2 grid gap-3 rounded-2xl border border-ink-200 bg-white p-4 sm:grid-cols-3 sm:gap-5 sm:p-5">
        {items.map((it, i) => (
          <li key={it.title} className="flex gap-3">
            <span aria-hidden className="grid size-6 shrink-0 place-items-center rounded-md bg-brand-100 text-xs font-bold text-brand-900 tabular-nums">
              {i + 1}
            </span>
            <span className="leading-relaxed">
              <span className="block font-semibold text-ink-800">{it.title}</span>
              {it.body}
            </span>
          </li>
        ))}
      </ol>
    </details>
  );
}

/** 第二層（LK-78）：點進一個領域，看推薦卡；pool 有就照它的那一輪（LK-80），讀不到退回引導模式那三張 */
function FieldPicks({ guide, f, pool }: { guide: Guide; f: GuideField; pool: GuidePool | null }) {
  const others = guide.fields.filter((x) => x.code !== f.code);
  const orgs = pool?.orgs.length ? pool.orgs : f.orgs;
  return (
    <div className="space-y-5 sm:space-y-6">
      {/* LK-147：頂端是整版照片色帶（和查資料庫等頁首同一套深青墨），只回答「我在哪、這是什麼領域」；
          高度壓低，讓推薦卡在第一屏露出來。照片已轉黑白、疊深青墨與一點領域色，當背景不當主角。 */}
      <section aria-labelledby="pick-title" className={`${heroBand} relative isolate pt-6 pb-7 md:pb-8`}>
        <FieldPhoto code={f.code} />
        <ModeTabs mode="guide" tone="dark" />
        <div className="animate-rise mt-4">
          <Link
            href={guideHref("", guide.picked)}
            className="inline-flex min-h-11 items-center gap-1 text-sm font-medium text-white/85 underline underline-offset-2 hover:text-white"
          >
            <span aria-hidden>←</span> 所有領域
          </Link>
          <h1 id="pick-title" className="font-display text-2xl leading-tight font-extrabold text-balance sm:text-[2rem]">
            {f.label}
          </h1>
          <p className="mt-1 text-sm tabular-nums text-white/70">{formatNumber(f.count)} 個組織</p>
          {FIELD_ABOUT[f.code] && <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-white/90 sm:text-base">{FIELD_ABOUT[f.code]}</p>}
          <FieldMix f={f} />
        </div>
      </section>

      {/* 操作貼在卡片正上方：左邊我在意的事、右邊再推薦三個 */}
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between md:gap-6">
        {guide.cares.length > 0 && <CarePicker cares={guide.cares} picked={guide.picked} pick={f.code} />}
        {pool && <RerollButton pool={pool} f={f} picked={guide.picked} />}
      </div>

      {/* 換領域、按「再推薦三個」時：舊卡淡出、新卡依序浮上來（LK-82） */}
      <SwapList
        ariaLabel={`${f.label}推薦組織`}
        className={pickRow}
        itemClassName={pickItem}
        items={orgs.map((o) => ({
          key: o.ubn,
          node: <PickCard o={o} field={f.code} penaltySources={guide.penalty_sources} />,
        }))}
      />

      <div>
        <PickHow total={pool?.total ?? null} picked={guide.picked.length > 0} />
        {/* LK-158：卡上有層級與「無重大裁罰」，旁邊就寫中性說明 */}
        <LevelPenaltyNote />
      </div>

      <p>
        <Link href={`/categories/${f.code}`} className={`text-sm font-medium ${link}`}>
          看{f.label}全部組織 →
        </Link>
      </p>

      {others.length > 0 && (
        <nav aria-labelledby="other-fields" className="border-t border-ink-200 pt-6">
          <h2 id="other-fields" className="text-sm font-medium text-ink-700">
            看看其他領域
          </h2>
          <ul className="mt-3 flex flex-wrap gap-2">
            {others.map((x) => (
              <li key={x.code}>
                <Link
                  href={guideHref(x.code, guide.picked)}
                  className="inline-flex min-h-11 items-center gap-2 rounded-full border border-ink-200 bg-white py-1 pr-4 pl-1 text-sm font-medium text-ink-800 transition-colors hover:border-brand-300 hover:text-ink-900"
                >
                  <FieldIcon code={x.code} size="sm" />
                  {x.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </div>
  );
}

/** 引導模式（LK-51；LK-78 改成兩層）：先列公益大類方塊，點進一個（網址 pick=）才看那一類最多三張推薦卡；0 個的大類只在最後列名稱 */
export async function HomeGuide({ care = "", pick = "", round = 0 }: { care?: string; pick?: string; round?: number }) {
  let guide;
  let pool: GuidePool | null = null;
  try {
    // 點進領域時一起拿「再推薦三個」那一輪（LK-80）；它壞了不擋整頁，退回引導模式那三張
    [guide, pool] = await Promise.all([getGuide(care), pick ? getGuidePool(pick, care, round).catch(() => null) : null]);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return (
        <div className="space-y-8">
          <LandingHero />
          <LandingEntries />
          <ErrorBox title="目前讀不到推薦">
            資料服務暫時沒有回應，請稍後重新整理，或先到
            <Link href="/?mode=db" className="underline">
              查資料庫
            </Link>
            搜尋。
          </ErrorBox>
        </div>
      );
    }
    throw e;
  }
  // 不認得的 pick（打錯、該領域今天沒有推薦）退回第一層
  const picked = guide.fields.find((f) => f.code === pick);
  if (picked) return <FieldPicks guide={guide} f={picked} pool={pool} />;
  return (
    <div>
      <LandingHero />
      <LandingEntries />
      <section id="fields" aria-labelledby="fields-title" className="scroll-mt-20 pt-14 md:pt-20">
        <h2 id="fields-title" className="font-display text-[1.6rem] leading-tight font-extrabold text-ink-900 md:text-4xl">
          從你關心的領域開始
        </h2>
        <p className="mt-2.5 max-w-2xl text-base leading-relaxed text-ink-600">
          每個領域先推薦資料公開得最齊、近 5 年沒有重大或一般裁罰的組織。
        </p>
        {guide.fields.length === 0 ? (
          <p className="surface mt-6 p-5 text-sm text-ink-700">
            目前沒有符合條件的組織，可以到
            <Link href="/?mode=db" className={link}>
              查資料庫
            </Link>
            直接搜尋。
          </p>
        ) : (
          <ul aria-label="公益領域" className="mt-6 grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
            {guide.fields.map((f, i) => (
              <FieldTile key={f.code} f={f} i={i} />
            ))}
          </ul>
        )}
        {guide.empty.length > 0 && (
          <p className="mt-4 text-sm text-ink-600">這些領域目前沒有符合條件的組織：{guide.empty.map((e) => e.label).join("、")}</p>
        )}
        <p className="mt-4 text-sm text-ink-500">推薦不代表本站背書。</p>
      </section>
      <div className="mt-14 md:mt-20">
        <LandingWhat />
      </div>
      <Suspense fallback={<LandingStatsSkeleton />}>
        <LandingStats />
      </Suspense>
      <LandingSources />
      <LandingInstagram />
      <LandingForOrgs />
    </div>
  );
}

export function HomeGuideSkeleton() {
  return (
    <div className="space-y-8" aria-hidden>
      <div className="surface space-y-3 p-5 sm:p-8">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-5 w-full max-w-xl" />
      </div>
      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        {Array.from({ length: 8 }, (_, i) => (
          <Skeleton key={i} className="h-44 sm:h-52" />
        ))}
      </div>
    </div>
  );
}
