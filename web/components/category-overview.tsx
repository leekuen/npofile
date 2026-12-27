import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { formatCompact, formatMoney, formatNumber, formatRocDate } from "@/lib/format";
import { jsonLdString } from "@/lib/org-seo";
import { ApiUnavailableError, getCategory, getTopics } from "@/lib/server-api";
import { absoluteUrl, PUBLIC_RAISED_HREF } from "@/lib/site";
import { categoryPageJsonLd } from "@/lib/structured-data";
import { topicPath } from "@/lib/topics";
import type { CategoryOverview } from "@/lib/types";

import { ListOriginTracker } from "./list-origin";
import { PenaltyLevelTag } from "./penalty-level";
import { ShareButton } from "./share-button";
import { Card, EmptyState, ErrorBox, PageHeader, LevelBadge, SectionHeading, Stat, TextLink, PageLoader } from "./ui";

function listHref(c: CategoryOverview) {
  if (c.dimension === "target") return `/?target=${c.code}`;
  return c.parent ? `/?field=${c.parent.code}&sub=${c.code}` : `/?field=${c.code}`;
}

export async function CategoryOverviewView({ params }: { params: Promise<{ code: string }> }) {
  const { code } = await params;
  let c: CategoryOverview | null;
  try {
    c = await getCategory(decodeURIComponent(code));
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return <ErrorBox title="目前讀不到這個分類的資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
    }
    throw e;
  }
  if (!c) notFound();
  // 各縣市的主題頁（LK-165）：只列內容夠厚、有頁的縣市；讀不到就不顯示這一行
  const cityTopics =
    c.dimension === "field" && !c.parent
      ? ((await getTopics().catch(() => null))?.topics ?? []).filter((t) => t.field === c.code)
      : [];

  return (
    // 頁上點進組織後，組織頁可以「‹ 回到〈領域〉」（LK-205）
    <ListOriginTracker label={c.dimension === "target" ? `服務${c.label}的組織` : c.label} className="space-y-8">
      {/* LK-148：領域頁的結構化資料（清單頁、麵包屑、募款較多的組織） */}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(categoryPageJsonLd(c, absoluteUrl(`/categories/${c.code}`))) }}
      />
      <PageHeader
        crumbs={[
          { href: "/", label: "組織" },
          c.dimension === "target"
            ? { label: "服務對象" }
            : c.parent
              ? { href: `/categories/${c.parent.code}`, label: c.parent.label }
              : { label: "領域" },
        ]}
        title={c.dimension === "target" ? `服務${c.label}的組織` : c.label}
      >
        {/* LK-267：手機（<768px）首屏要看得到主要動作與三個數字：動作緊接標題、數字併成一張卡、兩句說明收成一行可展開。
            電腦版維持原樣（下面 hidden md:* 那幾塊），只在手機換這幾塊。 */}
        <div className="flex flex-wrap items-center gap-3 pt-1 text-sm md:hidden">
          <Link
            href={listHref(c)}
            className="inline-flex min-h-11 items-center rounded-xl bg-brand-400 px-4 font-semibold text-brand-900 shadow-sm transition-colors hover:bg-brand-300"
          >
            看全部 {formatNumber(c.org_count)} 個組織
          </Link>
          <ShareButton
            path={`/categories/${c.code}`}
            title={`${c.dimension === "target" ? `服務${c.label}的組織` : c.label}｜非營利檔案`}
            contentType="category"
            itemId={c.code}
          />
        </div>
        <dl className="surface grid grid-cols-[auto_1fr_auto] divide-x divide-ink-100 py-3 md:hidden">
          <CompactStat label="組織" value={formatNumber(c.org_count)} />
          <CompactStat label="近 5 年公開募款" value={c.raised_5y >= 1e4 ? `${formatCompact(c.raised_5y)}元` : formatMoney(c.raised_5y)} />
          <CompactStat label="受裁罰的組織" value={formatNumber(c.penalized_5y)} alert={c.penalized_5y > 0} />
        </dl>
        <details className="group/note text-xs text-ink-600 md:hidden">
          <summary className="inline-flex min-h-11 cursor-pointer list-none items-center gap-1 font-semibold text-brand-800 [&::-webkit-details-marker]:hidden">
            數字怎麼算<span className="font-normal text-ink-600">（募款自民國 {c.since_roc_year} 年起）</span>
            <span aria-hidden className="transition-transform group-open/note:rotate-180">
              ▾
            </span>
          </summary>
          <p>
            「公開募款」只算申請勸募許可的募款與群眾集資，不是組織全部的捐款。
            <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
              說明
            </TextLink>
          </p>
          <p className="mt-1">分類依官方勸募用途與組織名稱推測，可能有誤。</p>
        </details>
        <dl className="hidden grid-cols-1 gap-3 pt-2 sm:grid-cols-3 md:grid">
          <Stat label="組織" value={formatNumber(c.org_count)} />
          <Stat label={`近 5 年公開募款（民國 ${c.since_roc_year} 年起）`} value={formatMoney(c.raised_5y)} />
          <Stat label="受裁罰的組織" value={formatNumber(c.penalized_5y)} tone={c.penalized_5y > 0 ? "alert" : "default"} />
        </dl>
        {/* LK-167 */}
        <p className="hidden text-xs text-ink-600 md:block">
          「公開募款」只算申請勸募許可的募款與群眾集資，不是組織全部的捐款。
          <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
            說明
          </TextLink>
        </p>
        <div className="hidden flex-wrap items-center gap-x-4 gap-y-3 pt-2 text-sm md:flex">
          <Link
            href={listHref(c)}
            className="rounded-xl bg-brand-400 px-4 py-2.5 font-semibold text-brand-900 shadow-sm transition-colors hover:bg-brand-300"
          >
            看全部 {formatNumber(c.org_count)} 個組織
          </Link>
          <ShareButton
            path={`/categories/${c.code}`}
            title={`${c.dimension === "target" ? `服務${c.label}的組織` : c.label}｜非營利檔案`}
            contentType="category"
            itemId={c.code}
          />
          {c.subs.length > 0 && (
            <span className="flex flex-wrap gap-x-3 gap-y-1">
              <span className="text-ink-600">細分：</span>
              {c.subs.map((s) => (
                <TextLink key={s.code} href={`/categories/${s.code}`}>
                  {s.label}
                </TextLink>
              ))}
            </span>
          )}
        </div>
        {c.subs.length > 0 && (
          <p className="flex flex-wrap gap-x-3 gap-y-1 text-sm md:hidden">
            <span className="text-ink-600">細分：</span>
            {c.subs.map((s) => (
              <TextLink key={s.code} href={`/categories/${s.code}`}>
                {s.label}
              </TextLink>
            ))}
          </p>
        )}
        {cityTopics.length > 0 && (
          <p className="flex flex-wrap gap-x-3 gap-y-1 text-sm">
            <span className="text-ink-600">各縣市：</span>
            {cityTopics.map((t) => (
              <TextLink key={t.city} href={topicPath(t.field, t.city)!}>
                {t.city}
              </TextLink>
            ))}
          </p>
        )}
        <p className="hidden text-xs text-ink-600 md:block">分類依官方勸募用途與組織名稱推測，可能有誤。</p>
      </PageHeader>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="揭露層級最高">
          {c.top_level.length === 0 ? (
            <EmptyState title="這個分類還沒有組織" />
          ) : (
            <OrgList rows={c.top_level.map((o) => ({ ...o, right: <LevelBadge level={o.disclosure_level} /> }))} />
          )}
        </Section>
        <Section title={`近 5 年公開募款最多`}>
          {c.top_raised.length === 0 ? (
            <EmptyState title="近 5 年沒有公益勸募紀錄" />
          ) : (
            <OrgList
              rows={c.top_raised.map((o) => ({ ...o, right: <span className="tabular-nums">{formatMoney(o.raised_5y)}</span> }))}
            />
          )}
        </Section>
      </div>

      <Section title="支持這個分類最多的企業與團體">
        {c.top_donors.length === 0 ? (
          <EmptyState title="還沒有收錄到這個分類的捐贈人清冊" />
        ) : (
          <Card className="p-0 sm:p-0">
            <ol className="divide-y divide-ink-100">
              {c.top_donors.map((d, i) => (
                <li key={d.donor_id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
                  <span className="w-6 text-right font-semibold tabular-nums text-ink-500">{i + 1}</span>
                  <span className="min-w-0 flex-1 break-words">
                    <TextLink href={`/donors/${d.donor_id}`}>{d.name}</TextLink>
                    <span className="ml-2 inline-block rounded bg-ink-100 px-1.5 text-xs text-ink-700">{d.kind_label}</span>
                    <span className="ml-2 text-xs text-ink-500">捐給 {formatNumber(d.org_count)} 個組織</span>
                  </span>
                  <span className="font-medium tabular-nums">{formatMoney(d.total)}</span>
                </li>
              ))}
            </ol>
          </Card>
        )}
      </Section>

      <Section title={`裁罰紀錄（重大與近 5 年的一般，共 ${formatNumber(c.penalty_total)} 筆）`}>
        {c.penalties.length === 0 ? (
          <EmptyState title="這個分類沒有收錄到行政裁罰紀錄" />
        ) : (
          <ul className="space-y-3">
            {c.penalties.map((p) => (
              <li key={p.id}>
                <Card className="border-l-4 border-l-red-600">
                  <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                    <PenaltyLevelTag level={p.level} />
                    <span className="font-semibold tabular-nums text-red-900">{formatRocDate(p.decided_on)}</span>
                    <TextLink href={`/orgs/${p.org_ubn}?tab=penalties`}>{p.org_name}</TextLink>
                  </p>
                  {p.level === "major" && p.level_note && (
                    <p className="mt-1 text-sm font-semibold text-red-800">狀況：{p.level_note}</p>
                  )}
                  <p className="mt-1 text-sm break-words text-ink-800">{p.content}</p>
                  {p.fine_text && <p className="mt-1 text-xs text-ink-600">{p.fine_text}</p>}
                </Card>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </ListOriginTracker>
  );
}

/** 手機版統計卡裡的一欄（LK-267）：小標籤在上、數字在下，三欄並排塞進一張卡 */
function CompactStat({ label, value, alert = false }: { label: string; value: string; alert?: boolean }) {
  return (
    <div className="min-w-0 px-3 first:pl-4 last:pr-4">
      <dt className="text-xs whitespace-nowrap text-ink-600">{label}</dt>
      <dd className={`mt-0.5 font-num text-lg font-semibold tabular-nums ${alert ? "text-red-700" : "text-ink-900"}`}>{value}</dd>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <SectionHeading className="mb-3">{title}</SectionHeading>
      {children}
    </section>
  );
}

function OrgList({ rows }: { rows: { ubn: string; name: string; city: string; right: ReactNode }[] }) {
  return (
    <Card className="p-0 sm:p-0">
      <ol className="divide-y divide-ink-100">
        {rows.map((o, i) => (
          <li key={o.ubn} className="flex items-center gap-3 px-4 py-3 text-sm">
            <span className="w-5 text-right font-semibold tabular-nums text-ink-500">{i + 1}</span>
            <span className="min-w-0 flex-1 break-words">
              <TextLink href={`/orgs/${o.ubn}`}>{o.name}</TextLink>
              {o.city && <span className="ml-2 text-xs text-ink-500">{o.city}</span>}
            </span>
            {o.right}
          </li>
        ))}
      </ol>
    </Card>
  );
}

export function CategoryOverviewSkeleton() {
  return <PageLoader />;
}
