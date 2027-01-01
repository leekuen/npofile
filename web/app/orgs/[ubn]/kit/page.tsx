import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { BadgeEmbed } from "@/components/badge-embed";
import { FunderListPromo } from "@/components/funder-list-promo";
import { HashHighlight } from "@/components/hash-highlight";
import { OrgSubmitForm, type SubmitKind } from "@/components/org-submit-form";
import { ErrorBox, LevelBadge, PageHeader, SectionHeading, TextLink, PageLoader } from "@/components/ui";
import { LEVEL_DISCLAIMER } from "@/lib/disclaimers";
import { CHECK_GUIDE, CORRECTION_SOURCES, LEVEL_SUMMARY } from "@/lib/level-guide";
import { ApiUnavailableError, getOrg } from "@/lib/server-api";
import type { OrgDetail } from "@/lib/types";

// LK-250：每家工具包內容幾乎一樣，Google 判成重複頁 → 不給收錄，連結照追（搜尋的人該落在組織頁）
export const metadata: Metadata = { title: "組織工具包", robots: { index: false, follow: true } };

export default function KitPage({ params }: PageProps<"/orgs/[ubn]/kit">) {
  return (
    <Suspense fallback={<KitSkeleton />}>
      <KitView params={params} />
    </Suspense>
  );
}

async function KitView({ params }: { params: Promise<{ ubn: string }> }) {
  const { ubn } = await params;
  let org: OrgDetail | null;
  try {
    org = await getOrg(ubn);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return <ErrorBox title="目前讀不到這個組織的資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
    }
    throw e;
  }
  if (!org) notFound();

  return (
    <div className="space-y-8">
      <PageHeader
        crumbs={[
          { href: "/", label: "組織" },
          { href: `/orgs/${org.ubn}`, label: org.name },
          { label: "組織工具包" },
        ]}
        title="組織工具包"
        description={`給${org.name}的承辦人：把揭露徽章貼到官網，看看下一級還差哪些事；報告放上官網後，把網址貼給我們。不用註冊。`}
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section aria-labelledby="badge" className="surface min-w-0 space-y-4 p-4 sm:p-5">
          <SectionHeading id="badge">你們的揭露徽章</SectionHeading>
          <BadgeEmbed ubn={org.ubn} orgName={org.name} />
          <p className="text-sm text-ink-600">
            徽章每天依公開資料自動更新，升級或降級都會跟著變。{LEVEL_DISCLAIMER}；點徽章會到你們在本站的組織頁，捐款人可以在那裡查證。
          </p>
        </section>

        <NextSteps org={org} />
      </div>

      <section aria-labelledby="claim" className="surface flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5">
        <div className="space-y-1">
          <SectionHeading id="claim">認領這個組織頁</SectionHeading>
          <p className="text-sm text-ink-700">認領後可以看更多同議題組織的資助者（企業與基金會前 10 家、政府補助機關全部），也可以自己上傳標誌與活動照片。</p>
        </div>
        <TextLink href={`/orgs/${org.ubn}/manage?from=kit`} className="shrink-0">
          前往組織管理
        </TextLink>
      </section>

      <FunderListPromo />

      <section aria-labelledby="fix" className="space-y-3">
        <SectionHeading id="fix">資料有錯？</SectionHeading>
        <p className="text-ink-700">
          政府來源的資料本站不能直接改，請到下面的原始來源更正，下次抓取後這裡會自動更新。
        </p>
        <p className="text-ink-700">
          如果是本站整理時出的錯——AI 讀錯的財報數字、對錯組織的補助或新聞、標誌不對——或希望下架某些內容，請
          <TextLink href={`/orgs/${org.ubn}?report=wrong#data-notice`}>直接回報給本站</TextLink>
          ，不用登入，會送到管理員手上。
        </p>
        <ul className="surface divide-y divide-ink-100">
          {CORRECTION_SOURCES.map((s) => (
            <li key={s.what} className="flex flex-col gap-0.5 px-4 py-3 text-sm sm:flex-row sm:gap-4 sm:px-5">
              <span className="font-medium text-ink-900 sm:w-64 sm:shrink-0">{s.what}</span>
              <TextLink href={s.where.href}>{s.where.label}</TextLink>
            </li>
          ))}
        </ul>
        <p className="text-sm text-ink-600">
          每一級的完整條件與做法見 <TextLink href="/for-orgs">給非營利組織</TextLink>。
        </p>
      </section>
      {/* 檢核表「組織工具包」連到 #submit-report（LK-146）：站內換頁時內容晚到，瀏覽器不會自己捲過去 */}
      <HashHighlight />
    </div>
  );
}

/** 缺的條件對應的報告種類：表單預設選這個（LK-106） */
function submitKind(missing: string[]): SubmitKind {
  if (missing.some((k) => k.startsWith("financial"))) return "financial";
  return "work";
}

/** 下一級還差哪幾條、每條怎麼做；更後面的層級只列名稱與一句話；最後是貼報告網址的表單（LK-106） */
function NextSteps({ org }: { org: OrgDetail }) {
  const lv = org.levels;
  const next = lv.layers.find((l) => l.level === lv.level + 1);
  const later = lv.layers.filter((l) => l.level > lv.level + 1);
  const missing = next ? next.checks.filter((c) => !c.met).map((c) => c.key) : [];

  return (
    <section aria-labelledby="next" className="surface min-w-0 space-y-4 p-4 sm:p-5">
      <SectionHeading id="next">下一級還差什麼</SectionHeading>
      {lv.active && (
        <div className="flex items-center gap-3">
          <span className="text-sm text-ink-600">目前</span>
          <LevelBadge level={lv.level} size="lg" />
        </div>
      )}

      {!lv.active ? (
        <p className="text-ink-800">
          這個組織目前是「{org.status_label}」，不分層級。若仍在運作，請先向所在地國稅局確認稅籍登記。
        </p>
      ) : !next ? (
        <p className="text-ink-800">已經是最高一級。記得每年持續公開財務報告與年報，層級才會維持。</p>
      ) : (
        <>
          <p className="text-ink-800">
            升到「{next.medal}・{next.name}」還差這幾件事：
          </p>
          <ol className="space-y-3">
            {next.checks
              .filter((c) => !c.met)
              .map((c, i) => {
                const g = CHECK_GUIDE[c.key];
                return (
                  <li key={c.key} className="rounded-xl bg-brand-50 p-3.5 ring-1 ring-brand-100">
                    <p className="font-medium text-ink-900">
                      {i + 1}. {c.label}
                      {c.hint && <span className="ml-1 font-normal text-ink-600">（{c.hint}）</span>}
                    </p>
                    {g && <p className="mt-1 text-sm text-ink-700">{g.how}</p>}
                    {g?.links && g.links.length > 0 && (
                      <p className="mt-1.5 flex flex-wrap gap-x-4 text-sm">
                        {g.links.map((l) => (
                          <TextLink key={l.href} href={l.href}>
                            {l.label}
                          </TextLink>
                        ))}
                      </p>
                    )}
                  </li>
                );
              })}
          </ol>
        </>
      )}

      {lv.active && later.length > 0 && (
        <div className="border-t border-ink-100 pt-3">
          <p className="text-sm font-medium text-ink-700">再往上</p>
          <ul className="mt-1 space-y-1 text-sm text-ink-600">
            {later.map((l) => (
              <li key={l.level}>
                <span className="font-medium text-ink-800">
                  {l.medal}・{l.name}
                </span>
                ：{LEVEL_SUMMARY[l.level]}
              </li>
            ))}
          </ul>
        </div>
      )}

      {lv.active && (
        <div id="submit-report" className="scroll-mt-24 space-y-3 border-t border-ink-100 pt-4">
          <h3 className="font-semibold text-ink-900">已經放上官網了？</h3>
          <p className="text-sm text-ink-700">貼上報告的網址，系統會先讀一遍，管理員確認後就更新，不用等下次抓取。</p>
          <OrgSubmitForm ubn={org.ubn} defaultKind={submitKind(missing)} />
        </div>
      )}
    </section>
  );
}

function KitSkeleton() {
  return <PageLoader />;
}
