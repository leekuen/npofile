import Link from "next/link";
import { notFound } from "next/navigation";

import { formatNumber } from "@/lib/format";
import { MOHW_CHARITY_SYSTEM } from "@/lib/guides";
import { jsonLdString } from "@/lib/org-seo";
import { reportFindings, reportPath, reportRows, reportTitle, type YearReport } from "@/lib/report";
import { ApiUnavailableError, getYearReport } from "@/lib/server-api";
import { absoluteUrl, PUBLIC_RAISED_HREF } from "@/lib/site";
import { yearReportJsonLd } from "@/lib/structured-data";

import { ErrorBox, PageHeader, PageLoader, SectionHeading, TextLink } from "./ui";

const LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/deed.zh-hant";

/** meta description：第一句結論（已帶日期與來源） */
export function reportDescription(r: YearReport): string {
  const first = reportFindings(r)[0];
  return first.length > 160 ? `${first.slice(0, 159)}…` : first;
}

/** 年度公益勸募數據報告（LK-303）：結論句 → 同內容表格 → 前 10 名；年度範圍同排行頁 */
export async function YearReportView({ params }: { params: Promise<{ year: string }> }) {
  const { year } = await params;
  let r: YearReport | null;
  try {
    r = await getYearReport(year);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return <ErrorBox title="目前讀不到報告資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
    }
    throw e;
  }
  if (!r) notFound();
  const title = reportTitle(r.year);
  const path = reportPath(r.year);
  const findings = reportFindings(r);
  const rows = reportRows(r);

  return (
    <div className="space-y-8">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: jsonLdString(
            yearReportJsonLd(absoluteUrl(path), {
              title,
              description: reportDescription(r),
              path,
              year: r.year,
              dataDate: r.data_date,
              findings,
              variables: rows.map((x) => ({ name: x.label, value: x.value, description: x.how })),
              sourceName: MOHW_CHARITY_SYSTEM.label,
              sourceUrl: MOHW_CHARITY_SYSTEM.url,
              licenseUrl: LICENSE_URL,
            }),
          ),
        }}
      />
      <PageHeader crumbs={[{ href: "/", label: "組織" }, { label: "年度數據報告" }]} title={title}>
        <nav aria-label="年度" className="flex flex-wrap gap-2 pt-1 text-sm">
          {r.years.map((y) => (
            <Link
              key={y}
              href={reportPath(y)}
              aria-current={y === r.year ? "page" : undefined}
              className={`inline-flex min-h-11 items-center rounded-full px-3.5 font-medium tabular-nums md:min-h-9 ${
                y === r.year ? "bg-brand-800 text-white" : "bg-white text-ink-800 ring-1 ring-ink-200 hover:bg-brand-50"
              }`}
            >
              民國 {y} 年
            </Link>
          ))}
        </nav>
        <p className="text-sm text-ink-600">
          資料截至 <time dateTime={r.data_date}>{r.data_date}</time>
          {r.ongoing
            ? "・這一年還在申報中，數字會再增加"
            : r.settled
              ? ""
              : "・這一年結束還不滿一年，可能還有補申報；滿一年後才列出增減、前 10 大占比與逾期比率"}
        </p>
      </PageHeader>

      <section aria-labelledby="findings" className="space-y-3">
        <SectionHeading id="findings">重點</SectionHeading>
        <ul className="surface list-disc space-y-2 py-4 pr-4 pl-9 text-base leading-relaxed text-ink-900 sm:pr-5">
          {findings.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="table" className="space-y-3">
        <SectionHeading id="table">數據表</SectionHeading>
        <div className="surface px-4 sm:px-5">
          <div className="hidden overflow-x-auto md:block">
            <table className="w-full min-w-[32rem] border-collapse text-sm">
              <caption className="sr-only">{title}</caption>
              <thead>
                <tr className="border-b border-ink-200 text-left text-ink-600">
                  <th scope="col" className="py-2 pr-4 font-medium">指標</th>
                  <th scope="col" className="py-2 pr-4 text-right font-medium">數值</th>
                  <th scope="col" className="py-2 font-medium">怎麼算</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-100">
                {rows.map((x) => (
                  <tr key={x.key}>
                    <th scope="row" className="py-2 pr-4 text-left font-medium whitespace-nowrap text-ink-900">{x.label}</th>
                    <td className="py-2 pr-4 text-right whitespace-nowrap tabular-nums">{x.value}</td>
                    <td className="py-2 text-ink-700">{x.how}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {/* 手機：一個指標一列，不用左右滑 */}
          <dl className="divide-y divide-ink-100 py-1 md:hidden">
            {rows.map((x) => (
              <div key={x.key} className="py-3">
                <dt className="flex items-baseline justify-between gap-3">
                  <span className="font-medium text-ink-900">{x.label}</span>
                  <span className="tabular-nums text-ink-900">{x.value}</span>
                </dt>
                <dd className="pt-1 text-sm text-ink-700">{x.how}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      {r.top.length > 0 && (
        <section aria-labelledby="top" className="space-y-3">
          <SectionHeading id="top">實募金額前 {r.top.length} 名</SectionHeading>
          <ol className="surface divide-y divide-ink-100 px-4 sm:px-5">
            {r.top.map((o, i) => (
              <li key={o.ubn} className="flex items-baseline gap-3 py-2.5 text-sm">
                <span className="w-6 shrink-0 text-right tabular-nums text-ink-600">{i + 1}</span>
                <span className="min-w-0 flex-1">
                  <TextLink href={`/orgs/${o.ubn}`}>{o.name}</TextLink>
                  {o.city ? <span className="ml-2 text-ink-600">{o.city}</span> : null}
                </span>
                <span className="shrink-0 tabular-nums">{formatNumber(o.raised)} 元</span>
              </li>
            ))}
          </ol>
          <p className="text-sm">
            <TextLink href={`/rankings/${r.year}`}>看民國 {r.year} 年完整排行（前 50 名）</TextLink>
          </p>
        </section>
      )}

      <section aria-labelledby="notes" className="space-y-2 text-sm text-ink-600">
        <h2 id="notes" className="font-semibold text-ink-800">資料說明</h2>
        <p>
          金額與案數只算向衛福部公益勸募管理系統申報、由衛福部核准的公益勸募；不含臺北市等地方政府核准的勸募、群眾集資，也不含定期定額、會員、企業等不必申請勸募許可的捐款，不是團體全部的捐款。
          <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
            說明
          </TextLink>
        </p>
        <p>
          裁罰只算公益勸募類、處分日期在西元 {r.year + 1911} 年，而且已對上本站組織的紀錄。來源：
          <TextLink href={MOHW_CHARITY_SYSTEM.url}>{MOHW_CHARITY_SYSTEM.label}</TextLink>。
          引用請註明「非營利檔案 NPOFile，資料截至 {r.data_date}，{absoluteUrl(path)}」。
        </p>
      </section>
    </div>
  );
}

export function YearReportSkeleton() {
  return <PageLoader />;
}
