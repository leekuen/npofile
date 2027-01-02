import Link from "next/link";

import { formatNumber, formatRankMoney, formatRocMonth } from "@/lib/format";
import { ApiUnavailableError, listDonors, type DonorQuery } from "@/lib/server-api";

import { DonorCreditedList } from "./donor-credited";
import { DonorCoverageLink } from "./donor-coverage-note";
import { Swap } from "./motion";
import { HeroSearch } from "./page-hero";
import { EmptyState, ErrorBox, Skeleton, LoadingHint } from "./ui";

const PAGE_SIZE = 20;
const KINDS = [
  { value: "", label: "企業與團體" },
  { value: "company", label: "只看企業" },
  { value: "group", label: "只看團體" },
];

type Search = Record<string, string | string[] | undefined>;

function pick(sp: Search, key: string) {
  const v = sp[key];
  return (Array.isArray(v) ? v[0] : v)?.trim() ?? "";
}

function href(query: DonorQuery, patch: Partial<DonorQuery>) {
  const next = { ...query, ...patch };
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(next)) {
    if (!v || (k === "page" && v === "1")) continue;
    params.set(k, v);
  }
  const s = params.toString();
  return s ? `/donors?${s}` : "/donors";
}

function readQuery(sp: Search): DonorQuery {
  return { q: pick(sp, "q"), kind: pick(sp, "kind"), policy: pick(sp, "policy") === "1" ? "1" : "", page: pick(sp, "page") || "1" };
}

/** 色帶裡的搜尋（LK-126）：關鍵字用打的；類型只有三種，改成點的（點了立刻換，不用再按查詢） */
export async function DonorSearchForm({ searchParams }: { searchParams: Promise<Search> }) {
  const query = readQuery(await searchParams);
  return (
    <div className="max-w-2xl space-y-3 md:space-y-4">
      <form key={`${query.q}|${query.kind}|${query.policy}`} action="/donors" method="get" role="search">
        {query.kind && <input type="hidden" name="kind" value={query.kind} />}
        {query.policy && <input type="hidden" name="policy" value={query.policy} />}
        <HeroSearch id="donor-q" label="企業或團體名稱、統一編號" defaultValue={query.q} placeholder="例：銀行、22099131" submit="查詢" />
      </form>
      <ul aria-label="類型" className="flex flex-wrap gap-2">
        {KINDS.map((k) => {
          const active = (query.kind ?? "") === k.value;
          return (
            <li key={k.value}>
              <Link
                href={href(query, { kind: k.value, page: "1" })}
                aria-current={active ? "true" : undefined}
                scroll={false}
                className={`inline-flex min-h-11 items-center rounded-full border px-4 text-sm font-medium transition-colors ${
                  active ? "border-white bg-white font-bold text-brand-900" : "border-white/30 text-white/85 hover:border-white/60 hover:text-white"
                }`}
              >
                {k.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** LK-144：銀行依政策捐給信用保證基金的錢預設不算，打開才算進排行。LK-320 從色帶移到排行標題旁 */
function PolicyToggle({ query }: { query: DonorQuery }) {
  const on = query.policy === "1";
  return (
    <Link
      href={href(query, { policy: on ? "" : "1", page: "1" })}
      role="switch"
      aria-checked={on}
      scroll={false}
      className="inline-flex min-h-11 items-center gap-2 text-sm text-ink-800 hover:text-brand-800"
    >
      <span
        aria-hidden
        className={`grid size-5 shrink-0 place-items-center rounded border text-xs font-bold ${
          on ? "border-brand-800 bg-brand-800 text-white" : "border-ink-500 bg-white"
        }`}
      >
        {on ? "✓" : ""}
      </span>
      含政策性捐助（信用保證基金等）
    </Link>
  );
}

export function DonorSearchFormSkeleton() {
  return <div aria-hidden className="skeleton-shine h-[7.5rem] max-w-2xl rounded-2xl bg-white/10" />;
}

export async function DonorSearch({ searchParams }: { searchParams: Promise<Search> }) {
  const query = readQuery(await searchParams);

  let page;
  try {
    page = await listDonors(query);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return <ErrorBox title="目前查不到捐款人資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
    }
    throw e;
  }

  const chips = [
    query.q && { label: `關鍵字：${query.q}`, clear: { q: "" } },
    query.kind && { label: KINDS.find((k) => k.value === query.kind)?.label ?? query.kind, clear: { kind: "" } },
  ].filter(Boolean) as { label: string; clear: Partial<DonorQuery> }[];

  const current = Number(query.page) || 1;
  const lastPage = Math.max(1, Math.ceil(page.count / PAGE_SIZE));
  const rankBase = (current - 1) * PAGE_SIZE;
  const credited = page.credited ?? [];
  const top = Math.max(1, ...page.results.map((d) => d.total));

  return (
    <section className="space-y-4" aria-label="捐款企業列表">
      <div className="md:flex md:items-center md:justify-between md:gap-6">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm max-md:gap-y-0">
          {(page.count > 0 || credited.length === 0) && (
            <span className="text-ink-700">
              共 <strong className="tabular-nums">{formatNumber(page.count)}</strong> 個，依捐款總額排序
            </span>
          )}
          {chips.map((c) => (
            <Link
              key={c.label}
              href={href(query, { ...c.clear, page: "1" })}
              className="inline-flex items-center gap-1 rounded-full border border-ink-300 bg-white px-3 py-1 text-ink-800 hover:bg-ink-100"
              aria-label={`移除條件：${c.label}`}
            >
              {c.label}
              <span aria-hidden className="text-ink-500">
                ×
              </span>
            </Link>
          ))}
          <DonorCoverageLink />
        </div>
        <PolicyToggle query={query} />
      </div>

      {/* 換條件、翻頁：整批結果先淡出再淡入（LK-82） */}
      <Swap k={`${query.q}|${query.kind}|${query.policy}|${current}`}>
        {page.results.length === 0 && credited.length > 0 ? null : page.results.length === 0 ? (
          <EmptyState title="找不到符合條件的企業或團體">換個關鍵字，或移除上面的條件再試一次。</EmptyState>
        ) : (
          <ol className="surface divide-y divide-dashed divide-ink-300 overflow-hidden">
            {page.results.map((d, i) => (
              <li key={d.id} className="reveal-row">
                <Link href={`/donors/${d.id}`} className="group flex items-center gap-3 px-4 py-4 transition-colors hover:bg-brand-50/40 max-md:items-start md:gap-4 md:px-6">
                  <span
                    className={`grid size-8 shrink-0 place-items-center rounded-full font-num text-sm font-bold tabular-nums ${
                      rankBase + i < 3 ? "bg-brand-900 text-white" : "bg-ink-100 text-ink-600"
                    }`}
                  >
                    {rankBase + i + 1}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="font-display text-lg leading-snug font-bold break-words text-brand-900 underline-offset-2 group-hover:underline">{d.name}</p>
                    <p className="mt-1 flex flex-wrap gap-x-2 gap-y-0.5 text-xs text-ink-600">
                      <span className="rounded bg-ink-100 px-1.5 text-ink-700">{d.kind_label}</span>
                      {d.ubn && <span className="tabular-nums max-md:hidden">統編 {d.ubn}</span>}
                      <span>捐給 {formatNumber(d.org_count)} 個組織</span>
                      {d.active_year_count > 0 && <span>支持 {d.active_year_count} 年</span>}
                      {d.last_donated_on && <span className="tabular-nums max-md:hidden">最近 {formatRocMonth(d.last_donated_on)}</span>}
                    </p>
                    {/* 手機：金額放到名稱下面，名稱才不會被擠成三四行 */}
                    <Amount total={d.total} top={top} className="mt-2 md:hidden" />
                  </div>
                  <Amount total={d.total} top={top} className="w-52 shrink-0 max-md:hidden" />
                </Link>
              </li>
            ))}
          </ol>
        )}
        {credited.length > 0 && (
          <div className={page.results.length > 0 ? "mt-4" : ""}>
            <DonorCreditedList rows={credited} />
          </div>
        )}
      </Swap>

      {lastPage > 1 && (
        <nav aria-label="分頁" className="flex items-center justify-between text-sm">
          {current > 1 ? (
            <Link href={href(query, { page: String(current - 1) })} className="surface px-4 py-2 font-medium text-ink-800 hover:text-brand-800">
              ‹ 上一頁
            </Link>
          ) : (
            <span />
          )}
          <span className="tabular-nums text-ink-600">
            第 {formatNumber(current)} / {formatNumber(lastPage)} 頁
          </span>
          {current < lastPage ? (
            <Link href={href(query, { page: String(current + 1) })} className="surface px-4 py-2 font-medium text-ink-800 hover:text-brand-800">
              下一頁 ›
            </Link>
          ) : (
            <span />
          )}
        </nav>
      )}
    </section>
  );
}

/** 金額＋長條（LK-320）：長條是跟同一頁最多的那家比，只當輔助；完整金額在企業內頁 */
function Amount({ total, top, className }: { total: number; top: number; className: string }) {
  return (
    <div className={className}>
      <p className="font-num text-lg leading-tight font-bold whitespace-nowrap tabular-nums text-ink-900">{formatRankMoney(total)}</p>
      <div aria-hidden className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink-100">
        <div className="h-full min-w-1 rounded-full bg-brand-400" style={{ width: `${((total / top) * 100).toFixed(1)}%` }} />
      </div>
    </div>
  );
}

export function DonorSearchSkeleton() {
  return (
    <div className="space-y-3">
      <LoadingHint />
      <div className="space-y-px overflow-hidden surface">
        {Array.from({ length: 6 }, (_, i) => (
          <div key={i} className="flex items-center gap-3 px-4 py-4 sm:px-6">
            <Skeleton className="size-8 rounded-full" />
            <div className="flex-1 space-y-2">
              <Skeleton className="h-4 w-1/2" />
              <Skeleton className="h-3 w-1/3" />
            </div>
            <Skeleton className="h-4 w-20" />
          </div>
        ))}
      </div>
    </div>
  );
}
