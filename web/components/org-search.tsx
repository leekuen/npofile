import Link from "next/link";
import { type ReactNode, Suspense } from "react";

import { formatMoney, formatNumber } from "@/lib/format";
import { hasPenaltyType, PENALTY_OPTIONS, PENALTY_TYPES } from "@/lib/penalty-filter";
import { ApiUnavailableError, getFilters, getOrgSuggestions, getTaxonomy, listOrgs, listPoliticians, type OrgQuery } from "@/lib/server-api";
import { filterCount, filterToggleLabel, isSearching } from "@/lib/search-filters";
import { PUBLIC_RAISED_HREF } from "@/lib/site";
import type { OrgSummary } from "@/lib/types";

import { CategoryBrowser, CategoryChip, INFERRED_CATEGORY_NOTE } from "./categories";
import { CollapsibleFilters } from "./collapsible-filters";
import { LevelPenaltyNote } from "./disclaimer-note";
import { ListOriginTracker } from "./list-origin";
import { PenaltyFilter } from "./penalty-filter";
import { SearchRescue } from "./search-rescue";
import { SearchTracker } from "./search-tracker";
import { ModeTabs } from "./home-guide";
import { HeroSearch, heroBand, heroTitle } from "./page-hero";
import { FieldPicksSection, HomeDiscover, HomeSectionSkeleton } from "./home-discover";
import { Swap } from "./motion";
import { AdSlot } from "./ad-slot";
import { ADSENSE_SLOT_SEARCH } from "@/lib/ads";
import { ErrorBox, LevelBadge, order, PenaltyBadge, Skeleton, StatusBadge, LoadingHint, TextLink } from "./ui";
import { PartyTag } from "./party-tag";

const PAGE_SIZE = 20;

const DEFAULT_ORDERING = "raised";
const ORDERINGS = [
  { value: "raised", label: "依近 5 年公開募款排序" },
  { value: "level", label: "依揭露層級排序" },
  { value: "name", label: "依名稱排序" },
  { value: "penalties", label: "依裁罰筆數排序" },
];

// 層級篩選（LK-93）：網址只用一個 level 參數，送後端時「○以上」換成 level_min
const LEVEL_OPTIONS = [
  { value: "4", label: "鑽石", api: { level: "4" } },
  { value: "gte3", label: "金以上", api: { level_min: "3" } },
  { value: "gte2", label: "銀以上", api: { level_min: "2" } },
  { value: "gte1", label: "銅以上", api: { level_min: "1" } },
  { value: "0", label: "資料不足", api: { level: "0" } },
];

type Search = Record<string, string | string[] | undefined>;

function pick(sp: Search, key: string) {
  const v = sp[key];
  return (Array.isArray(v) ? v[0] : v)?.trim() ?? "";
}

function href(query: OrgQuery, patch: Partial<OrgQuery>) {
  const next = { ...query, ...patch };
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(next)) {
    if (!v || (k === "ordering" && v === DEFAULT_ORDERING) || (k === "page" && v === "1")) continue;
    params.set(k, v);
  }
  const s = params.toString();
  return s ? `/?${s}` : "/?mode=db"; // 條件全部拿掉仍留在查資料庫，不跳回引導模式（LK-51）
}

const selectCls =
  "w-full truncate rounded-xl border border-ink-300 bg-white px-3 py-2.5 text-sm text-ink-900 hover:border-ink-400 focus:border-brand-600 focus:outline-none";

export async function OrgSearch({ searchParams, stats }: { searchParams: Promise<Search>; stats?: ReactNode }) {
  const sp = await searchParams;
  const query: OrgQuery = {
    q: pick(sp, "q"),
    city: pick(sp, "city"),
    status: pick(sp, "status"),
    ordering: pick(sp, "ordering") || DEFAULT_ORDERING,
    field: pick(sp, "field"),
    sub: pick(sp, "sub"),
    target: pick(sp, "target"),
    level: pick(sp, "level"),
    penalty: pick(sp, "penalty"),
    ptype: "",
    page: pick(sp, "page") || "1",
  };
  const levelOption = LEVEL_OPTIONS.find((o) => o.value === query.level);
  // 裁罰篩選（LK-145）：類型只跟「有重大」「有重大或一般」一起用，其他時候不帶進網址與條件
  const penaltyOption = PENALTY_OPTIONS.find((o) => o.value === query.penalty);
  if (!penaltyOption) query.penalty = "";
  if (hasPenaltyType(query.penalty!)) query.ptype = pick(sp, "ptype");
  const ptypeOption = PENALTY_TYPES.find((o) => o.value === query.ptype);
  if (!ptypeOption) query.ptype = "";
  const apiQuery: OrgQuery = { ...query, level: "", ...levelOption?.api };

  let filters, page, taxonomy;
  try {
    [filters, page, taxonomy] = await Promise.all([getFilters(), listOrgs(apiQuery), getTaxonomy()]);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return (
        <div className="space-y-6">
          <ModeTabs mode="db" />
          <ErrorBox title="目前查不到組織資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>
        </div>
      );
    }
    throw e;
  }

  // 零結果才多問一次放寬比對（LK-204）；讀不到就是空的，不擋整頁
  const suggestions = page.count === 0 && query.q ? await getOrgSuggestions(query.q) : [];
  // LK-229：關鍵字等於某位有捐款紀錄的政治人物全名，結果上方多一行連到他的頁面；讀不到就當沒有，不擋組織結果
  const politicians = query.q ? await listPoliticians({ name: query.q }).catch(() => []) : [];

  const statusLabel = Object.fromEntries(filters.statuses.map((s) => [s.value, s.label]));
  const fieldNode = taxonomy.fields.find((f) => f.code === query.field);
  const subNode = fieldNode?.subs.find((s) => s.code === query.sub);
  const targetNode = taxonomy.targets.find((t) => t.code === query.target);
  const chips = [
    query.q && { label: `關鍵字：${query.q}`, clear: { q: "" } },
    fieldNode && { label: fieldNode.label, clear: { field: "", sub: "" } },
    subNode && { label: `${fieldNode!.label} › ${subNode.label}`, clear: { sub: "" } },
    targetNode && { label: `服務對象：${targetNode.label}`, clear: { target: "" }, inferred: true },
    query.city && { label: query.city, clear: { city: "" } },
    query.status && { label: statusLabel[query.status] ?? query.status, clear: { status: "" } },
    levelOption && { label: `層級：${levelOption.label}`, clear: { level: "" } },
    penaltyOption && { label: penaltyOption.chip, clear: { penalty: "", ptype: "" } },
    ptypeOption && { label: `裁罰類型：${ptypeOption.label}`, clear: { ptype: "" } },
  ].filter(Boolean) as { label: string; clear: Partial<OrgQuery>; inferred?: boolean }[];

  const current = Number(query.page) || 1;
  const lastPage = Math.max(1, Math.ceil(page.count / PAGE_SIZE));
  // 探索區：什麼條件都沒有、在第 1 頁（改排序不算條件）；領域區：選了領域或服務對象、沒有關鍵字、在第 1 頁（LK-18）
  const showDiscover = current === 1 && !query.q && !query.city && !query.status && !query.level && !query.penalty && !query.field && !query.sub && !query.target;
  const showPicks = current === 1 && !query.q && Boolean(query.field || query.sub || query.target);
  // LK-184：手機（<768px）有關鍵字或條件時，篩選收成一顆按鈕、統計收起、領域列移到結果下面，結果先出現；電腦版不變
  const searching = isSearching(query);
  const numberNotes = (
    <>
      {/* LK-167：右欄與排序用的「公開募款」不是全部捐款 */}
      <p className="text-xs text-ink-600">
        「公開募款」只算申請勸募許可的募款與群眾集資，不是組織全部的捐款。
        <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
          說明
        </TextLink>
      </p>
      {/* LK-158：右欄的層級與裁罰旁邊就有中性說明 */}
      <LevelPenaltyNote />
    </>
  );
  const categories = (
    <CategoryBrowser
      taxonomy={taxonomy}
      field={query.field ?? ""}
      sub={query.sub ?? ""}
      hrefFor={(patch) => href(query, { ...patch, page: "1" })}
    />
  );

  return (
    <div className="space-y-8">
      {/* LK-126：搜尋區改成和首頁同一套深色色帶；模式切換放在色帶最上面 */}
      {/* LK-266：手機搜尋後只留切換、搜尋框、篩選，大標題改成只給讀屏（區塊仍以它命名），結果先進第一個畫面；電腦版不變 */}
      <section aria-labelledby="search-title" className={`${heroBand} pt-6 pb-10 md:pb-12 ${searching ? "max-md:pt-3 max-md:pb-4" : ""}`}>
        <ModeTabs mode="db" tone="dark" />
        <div className={`mt-7 ${searching ? "max-md:mt-3" : ""} grid gap-8 lg:grid-cols-[minmax(0,1fr)_14rem] lg:items-stretch lg:gap-10`}>
        <div className="min-w-0 space-y-5">
        <h1 id="search-title" className={`animate-rise relative isolate max-w-2xl ${heroTitle} ${searching ? "max-md:sr-only" : ""}`}>
          查一個非營利組織的<Marker>募款</Marker>與<Marker delay={1}>裁罰</Marker>紀錄
        </h1>
        <form
          key={`${query.q}|${query.city}|${query.status}|${query.level}|${query.penalty}|${query.ptype}|${query.ordering}|${query.field}|${query.sub}|${query.target}`}
          action="/"
          method="get"
          role="search"
          style={order(1)}
          className="stagger animate-rise space-y-3"
        >
          {query.field && <input type="hidden" name="field" value={query.field} />}
          {query.sub && <input type="hidden" name="sub" value={query.sub} />}
          <HeroSearch id="org-q" label="組織名稱或統一編號" labelHidden defaultValue={query.q} placeholder="組織名稱或統一編號" />
          <CollapsibleFilters
            collapsed={searching}
            label={filterToggleLabel(filterCount(query))}
            className="grid grid-cols-2 gap-2 sm:gap-3 md:grid-cols-[repeat(4,minmax(0,1fr))_minmax(0,1.4fr)]"
          >
            <label className="text-sm">
              <span className="sr-only">縣市</span>
              <select name="city" defaultValue={query.city} className={selectCls}>
                <option value="">全部縣市</option>
                {filters.cities.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            <label className="text-sm">
              <span className="sr-only">營運狀態</span>
              <select name="status" defaultValue={query.status} className={selectCls}>
                <option value="">全部營運狀態</option>
                {filters.statuses.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-sm">
              <span className="sr-only">服務對象</span>
              <select name="target" defaultValue={query.target} className={selectCls}>
                <option value="">全部服務對象</option>
                {taxonomy.targets.map((t) => (
                  <option key={t.code} value={t.code}>
                    {t.label}（{formatNumber(t.count)}）
                  </option>
                ))}
              </select>
              {/* LK-198：服務對象是依名稱猜的，跟其他官方篩選條件不同，要讓人看得到、不是只有 hover 才知道 */}
              <span className="mt-1 block text-xs text-ink-500">{INFERRED_CATEGORY_NOTE}</span>
            </label>
            <label className="text-sm">
              <span className="sr-only">揭露層級</span>
              <select name="level" defaultValue={levelOption ? query.level : ""} className={selectCls}>
                <option value="">全部層級</option>
                {LEVEL_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="col-span-2 text-sm md:col-span-1">
              <span className="sr-only">排序</span>
              <select name="ordering" defaultValue={query.ordering} className={selectCls}>
                {ORDERINGS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
            <PenaltyFilter penalty={query.penalty!} ptype={query.ptype!} selectCls={selectCls} />
          </CollapsibleFilters>
        </form>
        </div>
        {/* 手機搜尋後統計收起；contents 讓電腦版的格線照舊 */}
        {searching ? <div className="contents max-md:hidden">{stats}</div> : stats}
        </div>
      </section>

      {searching ? <div className="max-md:hidden">{categories}</div> : categories}

      {showDiscover && (
        <Suspense fallback={<HomeSectionSkeleton />}>
          <HomeDiscover />
        </Suspense>
      )}
      {showPicks && (
        <Suspense key={`${query.field}|${query.sub}|${query.target}|${query.city}|${query.status}`} fallback={<HomeSectionSkeleton />}>
          <FieldPicksSection query={query} />
        </Suspense>
      )}

      {/* 只在手機有間距：電腦版的領域列不在這裡，不能多出一段下方空白 */}
      <div className="max-md:space-y-8">
      <section aria-labelledby="org-list-title" className="space-y-4">
      <h2 id="org-list-title" className="sr-only">
        組織列表
      </h2>
      {/* LK-182：有關鍵字就記一筆搜尋（後台看熱門與搜不到的字），不顯示任何東西 */}
      {query.q && (
        <SearchTracker
          q={query.q}
          count={page.count}
          approximate={Boolean(page.approximate)}
          filtered={chips.length > 1}
        />
      )}
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {page.approximate ? (
          // LK-252：完全符合 0 筆，後端改列「你可能在找」裡最接近的幾筆
          <span className="mr-1 text-ink-700">
            沒有完全符合的組織，以下是名稱最接近的 <strong className="tabular-nums">{formatNumber(page.count)}</strong> 個
          </span>
        ) : (
          <span className="mr-1 text-ink-700">
            共 <strong className="tabular-nums">{formatNumber(page.count)}</strong> 個組織
          </span>
        )}
        {chips.map((c) => (
          <Link
            key={c.label}
            href={href(query, { ...c.clear, page: "1" })}
            className="inline-flex items-center gap-1 rounded-full border border-brand-200 bg-brand-50 px-3 py-1 text-brand-900 hover:border-brand-400"
            aria-label={`移除條件：${c.label}${c.inferred ? `（${INFERRED_CATEGORY_NOTE}）` : ""}`}
            title={c.inferred ? INFERRED_CATEGORY_NOTE : undefined}
          >
            {c.label}
            {c.inferred && <span className="text-xs text-ink-500">推測</span>}
            <span aria-hidden className="text-ink-500">
              ×
            </span>
          </Link>
        ))}
      </div>
      {politicians.length > 0 && (
        <p className="rounded-xl border border-brand-200 bg-brand-50 px-4 py-3 text-sm text-ink-800">
          政治人物：
          {politicians.map((p, i) => (
            <span key={p.id}>
              {i > 0 && "、"}
              <TextLink href={`/politicians/${p.id}`}>{p.name}</TextLink>（{p.title}）
              <PartyTag party={p.party} className="ml-1" />
            </span>
          ))}
        </p>
      )}
      {searching ? (
        <>
          <div className="space-y-1 max-md:hidden">{numberNotes}</div>
          {/* LK-266：手機搜尋後兩段說明收成一行，點了展開原文（LK-158 中性說明一點就看得到） */}
          <details className="group/notes md:hidden">
            <summary className="inline-flex min-h-11 cursor-pointer list-none items-center text-sm font-medium text-brand-800 underline underline-offset-2 [&::-webkit-details-marker]:hidden">
              這些數字怎麼看
              <span aria-hidden className="ml-1 inline-block transition-transform group-open/notes:rotate-180">
                ▾
              </span>
            </summary>
            <div className="space-y-1 pb-2">{numberNotes}</div>
          </details>
        </>
      ) : (
        <div className="space-y-1">{numberNotes}</div>
      )}

      {/* 換條件、翻頁：整批結果先淡出再淡入（LK-82），不逐筆動 */}
      <Swap k={`${query.q}|${query.city}|${query.status}|${query.level}|${query.penalty}|${query.ptype}|${query.ordering}|${query.field}|${query.sub}|${query.target}|${current}`}>
        {page.results.length === 0 ? (
          // LK-204：零結果不再是死路——你可能在找、依領域瀏覽、回報入口
          <SearchRescue
            q={query.q ?? ""}
            hasFilters={chips.length > (query.q ? 1 : 0)}
            suggestions={suggestions}
            fields={taxonomy.fields}
          />
        ) : (
          // 點進組織後，組織頁可以「‹ 回到搜尋結果」回到這個網址（LK-205）
          <ListOriginTracker label="搜尋結果">
            <OrgRows orgs={page.results} penaltyDetail={Boolean(query.penalty || query.ordering === "penalties")} />
          </ListOriginTracker>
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
      {/* LK-289：唯一的廣告版位，只在有結果時出（零結果的救援區塊不放）；換條件、翻頁用 key 重新掛載一格新的 */}
      {page.results.length > 0 && ADSENSE_SLOT_SEARCH && (
        <AdSlot
          key={`${query.q}|${query.city}|${query.status}|${query.level}|${query.penalty}|${query.ptype}|${query.ordering}|${query.field}|${query.sub}|${query.target}|${current}`}
          slot={ADSENSE_SLOT_SEARCH}
        />
      )}
      </section>
      {/* 零結果時救援區塊已有依領域瀏覽（連到領域頁、不帶關鍵字），這裡的會保留關鍵字、點了照樣零結果，不重複出（LK-204） */}
      {searching && page.count > 0 && (
        <div className="space-y-2 md:hidden">
          <h2 className="text-sm font-medium text-ink-700">依領域瀏覽</h2>
          {categories}
        </div>
      )}
      </div>
    </div>
  );
}

/** 組織列表（首頁與鑽石級專頁共用，LK-46）。LK-93 參照 Charity Navigator 搜尋結果改左右分欄：
 * 左欄是名稱、所在地｜統編｜類型、規模＋分類標籤；右欄是大號層級徽章、一個重點數字、有裁罰才出現的紅字，
 * 掃清單時眼睛只要往右看。層級只代表公開了多少，不是評價，所以右欄不放分數或好壞字眼。
 * 清單不放標誌（LK-76）；手機上下排列，徽章移到名稱下面那一行。 */
export function OrgRows({ orgs, penaltyDetail = false }: { orgs: OrgSummary[]; penaltyDetail?: boolean }) {
  return (
    <ul className="surface divide-y divide-dashed divide-ink-300 px-4 sm:px-6">
      {orgs.map((org, i) => {
        const scale = revenueScale(org.latest_revenue);
        return (
          <li key={org.ubn} style={order(i)} className="stagger animate-rise">
            <Link
              href={`/orgs/${org.ubn}`}
              className="group -mx-4 grid grid-cols-[minmax(0,1fr)] gap-x-4 gap-y-3 px-4 py-5 transition-colors hover:bg-brand-50/40 sm:-mx-6 sm:px-6 lg:grid-cols-[minmax(0,1fr)_16rem] lg:gap-x-8"
            >
              <div className="min-w-0 space-y-2">
                <p className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                  <span className="font-display text-lg leading-snug font-bold text-brand-900 underline-offset-2 group-hover:underline">
                    {org.name}
                  </span>
                  {org.status !== "active" && <StatusBadge status={org.status} label={org.status_label} />}
                </p>
                {/* 靠簡稱找到的，說一下為什麼會出現（LK-142） */}
                {org.matched_aliases && org.matched_aliases.length > 0 && (
                  <p className="text-sm text-ink-600">又稱：{org.matched_aliases.join("、")}</p>
                )}
                <div className="lg:hidden">
                  <LevelBadge level={org.disclosure_level} size="lg" />
                </div>
                <p className="flex flex-wrap items-center gap-x-2 text-sm text-ink-700">
                  {[org.city, `統編 ${org.ubn}`, org.org_type].filter(Boolean).map((t, j) => (
                    <span key={j} className="flex items-center gap-x-2 tabular-nums">
                      {j > 0 && (
                        <span aria-hidden className="text-ink-300">
                          |
                        </span>
                      )}
                      {t}
                    </span>
                  ))}
                </p>
                {(scale || org.tags.length > 0) && (
                  <p className="flex flex-wrap gap-1.5 pt-1">
                    {scale && (
                      <span
                        className="inline-flex items-center rounded-full bg-ink-100 px-2.5 py-0.5 text-xs font-medium text-ink-800 tabular-nums"
                        title={`民國 ${org.latest_revenue!.year} 年度總收入`}
                      >
                        {scale}
                      </span>
                    )}
                    {org.tags.map((t) => (
                      <CategoryChip key={t.code} tag={t} link={false} />
                    ))}
                  </p>
                )}
              </div>
              <div className="flex flex-col gap-2 lg:border-l lg:border-ink-200 lg:pl-8">
                <div className="hidden lg:block">
                  <LevelBadge level={org.disclosure_level} size="lg" />
                </div>
                <KeyFigure org={org} />
                {org.penalty_count_5y > 0 && (
                  <PenaltyBadge count={org.penalty_count_5y} major={org.penalty_major_count} />
                )}
                {/* 篩或排裁罰時（LK-145）：分開寫重大、一般各幾筆，掃名單不必點進去 */}
                {penaltyDetail && org.penalty_count_5y > 0 && (
                  <p className="text-xs text-ink-700 tabular-nums">
                    重大 {org.penalty_major_count}・一般 {org.penalty_count_5y - org.penalty_major_count}
                  </p>
                )}
              </div>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** 右欄的重點數字：近 5 年公開募款；沒有就放最近一年的總收入；兩者都沒有寫「—」（LK-93） */
function KeyFigure({ org }: { org: OrgSummary }) {
  const [label, value] =
    org.public_raised_5y > 0
      ? ["近 5 年公開募款", formatMoney(org.public_raised_5y)]
      : org.latest_revenue
        ? [`總收入（${org.latest_revenue.year} 年度）`, formatMoney(org.latest_revenue.total_revenue)]
        : ["近 5 年公開募款", null];
  return (
    <p className="flex items-baseline justify-between gap-x-4 text-sm lg:block lg:pt-1">
      <span className="text-ink-600 lg:block">{label}</span>
      <span className="font-num font-semibold whitespace-nowrap text-ink-900 tabular-nums lg:block lg:text-lg">
        {value ?? <span className="text-ink-400">—</span>}
      </span>
    </p>
  );
}

/** 規模標籤（LK-93）：依近 5 年內最近一年的總收入分四級，含下限、不含上限；沒有總收入不出標籤 */
export function revenueScale(rev: OrgSummary["latest_revenue"]): string | null {
  if (!rev) return null;
  const v = rev.total_revenue;
  if (v >= 1e8) return "年收入 1 億以上";
  if (v >= 1e7) return "年收入 1,000 萬–1 億";
  if (v >= 1e6) return "年收入 100 萬–1,000 萬";
  return "年收入未滿 100 萬";
}

export function OrgSearchSkeleton() {
  return (
    <div className="space-y-8">
      <LoadingHint />
      <div className="surface space-y-5 p-5 sm:p-8">
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-12 w-full max-w-3xl" />
        <Skeleton className="h-9 w-full max-w-xl" />
      </div>
      <div className="surface divide-y divide-dashed divide-ink-300 px-4 sm:px-6">
        {Array.from({ length: 6 }, (_, i) => (
          <div key={i} className="flex items-start gap-4 py-5">
            <div className="flex-1 space-y-2">
              <Skeleton className="h-5 w-1/2" />
              <Skeleton className="h-3 w-1/3" />
            </div>
            <Skeleton className="hidden h-16 w-64 lg:block" />
          </div>
        ))}
      </div>
    </div>
  );
}

/** 標題重點字下方的玻璃青螢光筆，由左往右畫出來（LK-50） */
function Marker({ children, delay = 0 }: { children: ReactNode; delay?: number }) {
  return (
    <span className="relative inline-block">
      <span
        aria-hidden
        style={{ animationDelay: `${0.35 + delay * 0.2}s` }}
        className="animate-grow-x absolute inset-x-0 bottom-[0.08em] -z-10 h-[0.38em] origin-left rounded-sm bg-brand-400/45"
      />
      {children}
    </span>
  );
}
