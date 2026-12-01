import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { formatMoney, formatNumber } from "@/lib/format";
import { jsonLdString } from "@/lib/org-seo";
import { ApiUnavailableError, getTopics, listOrgs } from "@/lib/server-api";
import { absoluteUrl, PUBLIC_RAISED_HREF } from "@/lib/site";
import { collectionPageJsonLd } from "@/lib/structured-data";
import { cityFromSlug, topicMetaDescription, topicPath, topicTitle } from "@/lib/topics";
import type { OrgSummary, TopicItem } from "@/lib/types";

import { Card, EmptyState, ErrorBox, LevelBadge, PageHeader, PageLoader, SectionHeading, Stat, TextLink } from "./ui";

export type TopicData = {
  topic: TopicItem;
  others: TopicItem[];
  total: number;
  penalized: number;
  since: number;
  raised: OrgSummary[];
  level: OrgSummary[];
};

/** 領域×縣市（LK-165）：只有 /api/topics 列出的組合才有頁（內容夠厚），其他 404 */
export async function loadTopic(code: string, citySlugValue: string): Promise<TopicData | null> {
  const city = cityFromSlug(citySlugValue);
  if (!city) return null;
  const data = await getTopics();
  const topic = data.topics.find((t) => t.field === code && t.city === city);
  if (!topic) return null;
  const q = { field: code, city };
  const [all, pen, lv] = await Promise.all([
    listOrgs({ ...q, ordering: "raised" }),
    listOrgs({ ...q, penalty: "any" }),
    listOrgs({ ...q, ordering: "level" }),
  ]);
  return {
    topic,
    others: data.topics.filter((t) => t.field === code && t.city !== city),
    total: all.count,
    penalized: pen.count,
    since: data.since_roc_year,
    raised: all.results.filter((o) => o.public_raised_5y > 0),
    level: lv.results.slice(0, 10),
  };
}

export function topicDescription(d: TopicData): string {
  return topicMetaDescription({
    city: d.topic.city,
    field_label: d.topic.field_label,
    total: d.total,
    active_count: d.topic.org_count,
    penalized: d.penalized,
    since_roc_year: d.since,
    top: d.raised.map((o) => o.name),
  });
}

export async function TopicOverviewView({ params }: { params: Promise<{ code: string; city: string }> }) {
  const { code, city } = await params;
  let d: TopicData | null;
  try {
    d = await loadTopic(decodeURIComponent(code), decodeURIComponent(city));
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return <ErrorBox title="目前讀不到這一頁的資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
    }
    throw e;
  }
  if (!d) notFound();
  const { topic } = d;
  const path = topicPath(topic.field, topic.city)!;
  const title = topicTitle(topic);
  const listHref = `/?field=${topic.field}&city=${encodeURIComponent(topic.city)}`;

  return (
    <div className="space-y-8">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: jsonLdString(
            collectionPageJsonLd(absoluteUrl(path), {
              name: title,
              description: topicDescription(d),
              crumbs: [
                { name: `${topic.field_label}領域的非營利組織`, path: `/categories/${topic.field}` },
                { name: topic.city, path },
              ],
              listName: `${title}：近 5 年公開募款較多`,
              orgs: d.raised,
            }),
          ),
        }}
      />
      <PageHeader
        crumbs={[
          { href: "/", label: "組織" },
          { href: `/categories/${topic.field}`, label: topic.field_label },
        ]}
        title={`${topic.city}的${topic.field_label}組織`}
      >
        <dl className="grid grid-cols-1 gap-3 pt-2 sm:grid-cols-3">
          <Stat label="組織" value={formatNumber(d.total)} />
          <Stat label="公開資料到「活動可查」以上" value={formatNumber(topic.org_count)} />
          <Stat label="受裁罰的組織" value={formatNumber(d.penalized)} tone={d.penalized > 0 ? "alert" : "default"} />
        </dl>
        <div className="pt-2 text-sm">
          <Link
            href={listHref}
            className="inline-block rounded-xl bg-brand-400 px-4 py-2.5 font-semibold text-brand-900 shadow-sm transition-colors hover:bg-brand-300"
          >
            看全部 {formatNumber(d.total)} 個組織
          </Link>
        </div>
        <p className="text-xs text-ink-600">
          分類依官方勸募用途與組織名稱推測，可能有誤。「公開募款」只算申請勸募許可的募款與群眾集資，不是組織全部的捐款。
          <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
            說明
          </TextLink>
        </p>
      </PageHeader>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title={`近 5 年公開募款最多（民國 ${d.since} 年起）`}>
          {d.raised.length === 0 ? (
            <EmptyState title="近 5 年沒有公益勸募紀錄" />
          ) : (
            <OrgList rows={d.raised.map((o) => ({ ...o, city: undefined, right: <span className="tabular-nums">{formatMoney(o.public_raised_5y)}</span> }))} />
          )}
        </Section>
        <Section title="揭露層級最高">
          <OrgList rows={d.level.map((o) => ({ ...o, city: undefined, right: <LevelBadge level={o.disclosure_level} /> }))} />
        </Section>
      </div>

      {d.others.length > 0 && (
        <Section title={`其他縣市的${topic.field_label}組織`}>
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {d.others.map((t) => (
              <TextLink key={t.city} href={topicPath(t.field, t.city)!}>
                {t.city}
              </TextLink>
            ))}
          </p>
        </Section>
      )}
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

export function OrgList({ rows }: { rows: { ubn: string; name: string; city?: string; right: ReactNode }[] }) {
  return (
    <Card className="p-0 sm:p-0">
      <ol className="divide-y divide-ink-100">
        {rows.map((o, i) => (
          <li key={o.ubn} className="flex items-center gap-3 px-4 py-3 text-sm">
            <span className="w-6 shrink-0 text-right font-semibold tabular-nums text-ink-500">{i + 1}</span>
            <span className="min-w-0 flex-1 break-words">
              <TextLink href={`/orgs/${o.ubn}`}>{o.name}</TextLink>
              {o.city && <span className="ml-2 text-xs text-ink-500">{o.city}</span>}
            </span>
            <span className="shrink-0">{o.right}</span>
          </li>
        ))}
      </ol>
    </Card>
  );
}

export function TopicOverviewSkeleton() {
  return <PageLoader />;
}
