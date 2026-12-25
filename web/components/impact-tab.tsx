import type { ReactNode } from "react";

import { formatRocDate } from "@/lib/format";
import type { ImpactMetric, OrgDetail, Project } from "@/lib/types";

import { DocumentItems } from "./org-documents";
import { OrgPhotos } from "./org-photos";
import { OrgUpdatesSection } from "./org-updates";
import { Card, EmptyState, TextLink } from "./ui";

/** 做了什麼（LK-59）：組織官網整理出的成果數字與服務計畫（管理員核准後才有），
 *  加上衛福部勸募活動的目的與成果報告連結、官網的工作／成果報告與年報，最後是近期動態（LK-69）。 */
export function ImpactTab({ org }: { org: OrgDetail }) {
  const metrics = org.impact?.metrics ?? [];
  const programs = org.impact?.programs ?? [];
  const permits = org.projects.filter((p) => p.channel === "permit");
  const reports = org.documents.filter((d) => d.kind === "work" || d.kind === "annual");
  const reportYears = [...new Set(reports.map((d) => d.year))].sort((a, b) => b - a);
  const updates = org.updates;

  const photos = org.photos ?? [];

  if (!photos.length && !metrics.length && !programs.length && !permits.length && !reports.length && !updates) {
    return (
      <EmptyState title="這個組織還沒有公開的服務成果資料">
        是這個組織的人嗎？<TextLink href="/for-orgs">看看怎麼讓捐款人看到你們的成果</TextLink>
      </EmptyState>
    );
  }

  return (
    <div className="space-y-8">
      <OrgPhotos ubn={org.ubn} photos={photos} />

      {metrics.length > 0 && (
        <section>
          <Title>成果數字</Title>
          <ul className="grid grid-cols-[repeat(auto-fill,minmax(10.5rem,1fr))] gap-3">
            {metrics.map((m) => (
              <li key={m.label}>
                <MetricCard m={m} />
              </li>
            ))}
          </ul>
        </section>
      )}

      {programs.length > 0 && (
        <section>
          <Title>服務計畫</Title>
          <ul className="grid gap-3 sm:grid-cols-2">
            {programs.map((p) => (
              <li key={p.name}>
                <Card className="h-full">
                  <h3 className="font-semibold break-words text-ink-900">{p.name}</h3>
                  {p.description && <p className="mt-1 text-sm text-ink-800">{p.description}</p>}
                  {(p.audience || p.region) && (
                    <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-ink-600">
                      {p.audience && <span>服務對象：{p.audience}</span>}
                      {p.region && <span>地區：{p.region}</span>}
                    </p>
                  )}
                  {p.source_url && (
                    <p className="mt-2 text-xs">
                      <TextLink href={p.source_url}>官網原頁</TextLink>
                    </p>
                  )}
                </Card>
              </li>
            ))}
          </ul>
        </section>
      )}

      {(metrics.length > 0 || programs.length > 0) && (
        <p className="-mt-4 text-xs text-ink-600">
          整理自組織官網，內容由組織自行公布
          {org.impact?.fetched_on && `（${formatRocDate(org.impact.fetched_on)} 抓取）`}。
        </p>
      )}

      {permits.length > 0 && (
        <section>
          <Title>勸募活動與成果報告</Title>
          <Card className="p-0 sm:p-0">
            <ul className="divide-y divide-ink-100">
              {permits.map((p) => (
                <PermitRow key={p.id} p={p} />
              ))}
            </ul>
          </Card>
          <p className="mt-2 text-xs text-ink-600">近 5 年（民國 {org.since_roc_year} 年起）。成果報告在衛福部活動頁下載。</p>
        </section>
      )}

      {reports.length > 0 && (
        <section>
          <Title>官網的工作報告與年報</Title>
          <Card className="p-0 sm:p-0">
            <ul className="divide-y divide-ink-100">
              {reportYears.map((y) => (
                <li key={y} className="flex flex-col gap-1 px-4 py-3 text-sm sm:flex-row sm:gap-4">
                  <span className="w-16 shrink-0 font-semibold tabular-nums text-ink-700">{y} 年</span>
                  <ul className="min-w-0 flex-1 space-y-1">
                    <DocumentItems docs={reports.filter((d) => d.year === y)} />
                  </ul>
                </li>
              ))}
            </ul>
          </Card>
        </section>
      )}

      {updates && <OrgUpdatesSection updates={updates} />}
    </div>
  );
}

function Title({ children }: { children: ReactNode }) {
  return <h2 className="mb-3 font-display text-xl font-bold text-ink-900">{children}</h2>;
}

/** 「2025-12」→「114 年 12 月」；「2025」→「114 年」 */
function formatAsOf(asOf: string): string {
  const [y, m] = asOf.split("-");
  if (!y) return "";
  return m ? `${Number(y) - 1911} 年 ${Number(m)} 月` : `${Number(y) - 1911} 年`;
}

/** row：手機上排成一列（標籤在左、數字在右），不畫外框與折線；電腦版照舊是一張卡（LK-318） */
export function MetricCard({ m, row = false }: { m: ImpactMetric; row?: boolean }) {
  return (
    <Card
      className={`flex h-full flex-col ${
        row
          ? "max-md:grid max-md:grid-cols-[minmax(0,1fr)_auto] max-md:items-baseline max-md:gap-x-3 max-md:bg-transparent max-md:p-0! max-md:shadow-none"
          : ""
      }`}
    >
      <p className="text-sm text-ink-700">{m.label}</p>
      <p className={`mt-1 text-ink-900 ${row ? "max-md:mt-0" : ""}`}>
        <span className={`font-num text-2xl font-bold whitespace-nowrap tabular-nums ${row ? "max-md:text-xl" : ""}`}>{m.value_text}</span>
        {m.unit && <span className="ml-1 text-sm font-medium text-ink-700">{m.unit}</span>}
      </p>
      {m.series.length >= 2 && <Sparkline series={m.series} label={m.label} className={row ? "max-md:hidden" : ""} />}
      <p className={`mt-auto flex flex-wrap gap-x-2 pt-2 text-xs text-ink-600 ${row ? "max-md:mt-0 max-md:pt-0" : ""}`}>
        {m.as_of && <span>{formatAsOf(m.as_of)}</span>}
        {m.source_url && <TextLink href={m.source_url}>出處</TextLink>}
      </p>
    </Card>
  );
}

/** 同一指標兩個以上時間點的小折線（舊到新）；只看趨勢，數字寫在 aria-label 與滑過提示 */
function Sparkline({ series, label, className = "" }: { series: ImpactMetric["series"]; label: string; className?: string }) {
  const w = 120;
  const h = 32;
  const values = series.map((s) => s.value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pts = series.map((s, i) => {
    const x = (i / (series.length - 1)) * (w - 4) + 2;
    const y = h - 2 - ((s.value - min) / span) * (h - 4);
    return [x, y] as const;
  });
  const desc = series.map((s) => `${formatAsOf(s.as_of)} ${s.value_text}`).join("、");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className={`mt-2 h-8 w-32 text-brand-600 ${className}`} role="img" aria-label={`${label}：${desc}`}>
      <title>{desc}</title>
      <polyline
        points={pts.map(([x, y]) => `${x},${y}`).join(" ")}
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {pts.map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r={i === pts.length - 1 ? 3 : 2} fill="currentColor" />
      ))}
    </svg>
  );
}

/** 活動年度（民國）：看開始日，沒有看結束日，都沒有看名稱裡的西元年（「2020-2021 …」取第一個） */
function rocYear(p: Project): number | null {
  const iso = p.start_date ?? p.end_date;
  if (iso) return Number(iso.slice(0, 4)) - 1911;
  const m = p.name.match(/(?<!\d)(20\d{2})(?!\d)/);
  return m ? Number(m[1]) - 1911 : null;
}

function PermitRow({ p }: { p: Project }) {
  const closed = Boolean(p.closed_filed_on || p.closed_done);
  const year = rocYear(p);
  return (
    <li className="px-4 py-3 text-sm">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:gap-4">
        <span className="w-16 shrink-0 font-semibold tabular-nums text-ink-700">{year ? `${year} 年` : "—"}</span>
        <div className="min-w-0 flex-1">
          <p className="font-medium break-words text-ink-900">{p.name}</p>
          {p.description && <p className="mt-1 line-clamp-3 text-ink-700">{p.description}</p>}
          <p className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs text-ink-600">
            {closed ? (
              <>
                <span>
                  已結案備查
                  {p.closed_filed_on && `（${formatRocDate(p.closed_filed_on)}）`}
                  {p.closed_late && "（逾期）"}
                </span>
                {p.source_url && <TextLink href={p.source_url}>看成果報告</TextLink>}
              </>
            ) : (
              <>
                <span>還沒有成果報告</span>
                {p.source_url && <TextLink href={p.source_url}>看活動頁</TextLink>}
              </>
            )}
          </p>
        </div>
      </div>
    </li>
  );
}
