import type { Metadata } from "next";
import { Suspense } from "react";

import { ErrorBox, PageHeader, SectionHeading, Skeleton, TextLink } from "@/components/ui";
import { PENALTY_SCOPE } from "@/lib/disclaimers";
import { formatBytes, formatNumber, formatRocDate } from "@/lib/format";
import { jsonLdString } from "@/lib/org-seo";
import { ApiUnavailableError, getOpenData } from "@/lib/server-api";
import { absoluteUrl } from "@/lib/site";
import { DATA_SOURCES } from "@/lib/sources";
import { siteDatasetJsonLd } from "@/lib/structured-data";
import type { OpenData } from "@/lib/types";

// LK-175：開放資料下載頁。檔案每天由後端產生，網址固定（/data/organizations.csv），永遠是最新一版
export const metadata: Metadata = {
  title: "開放資料",
  description: "整包下載非營利組織名冊、公開勸募、裁罰、政府補助與領域分類（CSV、JSON），附授權與欄位說明，每天更新。",
  alternates: { canonical: "/data" },
};

type Ready = Extract<OpenData, { available: true }>;

const dl =
  "inline-flex min-h-11 items-center rounded-full border border-ink-300 bg-white px-4 text-sm font-medium text-brand-900 underline underline-offset-2 hover:border-brand-400 md:min-h-0 md:py-1.5";

export default function DataPage() {
  return (
    <div className="mx-auto max-w-4xl space-y-8">
      <PageHeader title="開放資料" description="每天更新，整包下載，授權與資料日期都附在檔案裡。" />
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <DataBody />
      </Suspense>
    </div>
  );
}

async function DataBody() {
  let data: Ready | null = null;
  try {
    data = await getOpenData();
  } catch (e) {
    if (!(e instanceof ApiUnavailableError)) throw e;
    return <ErrorBox title="暫時讀不到資料集">請稍後再試。</ErrorBox>;
  }
  if (!data) return <ErrorBox title="資料集準備中">今天的檔案還在產生，請稍後再來。</ErrorBox>;
  const cite = `資料來源：非營利檔案 NPOFile，資料日期 ${data.data_date}，${absoluteUrl("/data")}`;
  return (
    <div className="space-y-8">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(siteDatasetJsonLd(absoluteUrl("/data"), DATA_SOURCES, undefined, data)) }}
      />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <p className="text-ink-800">
          資料日期 <strong className="font-semibold tabular-nums">{data.data_date}</strong>（民國 {formatRocDate(data.data_date)}）
        </p>
        <a href={`/data/${data.zip.alias}`} download className={dl}>
          下載全部（zip，{formatBytes(data.zip.bytes)}）
        </a>
      </div>

      <section aria-labelledby="datasets" className="space-y-3">
        <SectionHeading id="datasets">資料集</SectionHeading>
        <ul className="surface divide-y divide-ink-100">
          {data.datasets.map((d) => (
            <li key={d.name} className="px-4 py-4 sm:px-5">
              <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
                <div className="min-w-0">
                  <p className="font-semibold text-ink-900">
                    {d.title}
                    <span className="ml-2 font-mono text-xs font-normal text-ink-600">{d.name}</span>
                  </p>
                  <p className="mt-1 text-sm text-ink-700">{d.about}</p>
                  <p className="mt-1 text-sm tabular-nums text-ink-600">{formatNumber(d.rows)} 筆</p>
                </div>
                <div className="flex flex-col gap-2 md:shrink-0 md:flex-row">
                  <a href={`/data/${d.csv.name}`} download className={dl}>
                    CSV（{formatBytes(d.csv.bytes)}）
                  </a>
                  <a href={`/data/${d.json.name}`} download className={dl}>
                    JSON（{formatBytes(d.json.bytes)}）
                  </a>
                </div>
              </div>
              <details className="mt-3">
                <summary className="inline-flex min-h-11 cursor-pointer items-center text-sm text-brand-800 underline underline-offset-2 md:min-h-0">
                  欄位說明
                </summary>
                <div className="mt-2 space-y-2">
                  <p className="text-sm">
                    <TextLink href={d.anchor}>這份資料的口徑</TextLink>
                  </p>
                  <dl className="divide-y divide-ink-100 text-sm">
                    {d.fields.map((f) => (
                      <div key={f.key} className="grid gap-x-4 gap-y-0.5 py-2 md:grid-cols-[14rem_minmax(0,1fr)]">
                        <dt>
                          <span className="font-mono text-xs break-all text-ink-900">{f.key}</span>
                          <span className="ml-2 text-ink-700">{f.title}</span>
                        </dt>
                        <dd className="text-ink-700">{f.desc}</dd>
                      </div>
                    ))}
                  </dl>
                </div>
              </details>
            </li>
          ))}
        </ul>
        <p className="text-sm text-ink-700">
          也可以單獨下載 <a href={`/data/${data.readme.name}`} className="text-brand-800 underline underline-offset-2">README.md</a>、
          <a href={`/data/${data.datapackage.name}`} className="text-brand-800 underline underline-offset-2">datapackage.json</a>
          （Frictionless Data 格式，給程式讀）。
        </p>
        {/* LK-256：企業與團體捐款不整批提供（整包「誰捐給誰」就能做出同議題資助者，那是認領組織的工具 LK-255） */}
        <p className="text-sm text-ink-700">
          企業捐款明細請看各組織頁與
          <TextLink href="/donors" className="mx-1">
            捐款企業
          </TextLink>
          頁，不提供整批下載。
        </p>
      </section>

      <section aria-labelledby="license" className="space-y-3">
        <SectionHeading id="license">授權與引用</SectionHeading>
        <div className="space-y-2 text-sm leading-relaxed text-ink-800 sm:text-base">
          <p>
            本站整理的部分採用 <TextLink href={data.license.url}>{data.license.name}</TextLink>，使用時請註明出處；
            原始政府資料依《<TextLink href={data.gov_license.url}>{data.gov_license.name}</TextLink>》利用，原提供機關見
            <TextLink href="/about#sources" className="ml-1">
              資料來源
            </TextLink>
            。
          </p>
          <p>
            引用格式：<span className="break-words">{cite}</span>
          </p>
          <p>
            公開募款不是全部捐款（<TextLink href="/about#public-raised">說明</TextLink>），裁罰{PENALTY_SCOPE}，以原機關公告為準（
            <TextLink href="/penalty-levels">分級</TextLink>）。個人捐款人、群眾集資、官網文件、AI 整理的介紹與留言不在檔案裡。
          </p>
          <p>
            只要查幾家組織，用 <TextLink href="/developers">API</TextLink> 比較方便；其他引用格式見
            <TextLink href="/cite" className="ml-1">
              引用與媒體
            </TextLink>
            。
          </p>
        </div>
      </section>
    </div>
  );
}
