import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { agencyNote } from "@/lib/agency-note";
import { jsonLdString, orgCitation, orgFaq, orgSummarySentence, orgTitle } from "@/lib/org-seo";
import { orgPageJsonLd } from "@/lib/structured-data";
import { absoluteUrl, PUBLIC_RAISED_HREF, PUBLIC_RAISED_NOTE } from "@/lib/site";
import { formatCountAndTotal, formatDonationWhen, formatMoney, formatNumber, formatRocDate, shortSourceName } from "@/lib/format";
import { ApiUnavailableError, getOrg } from "@/lib/server-api";
import { LEVEL_DISCLAIMER } from "@/lib/disclaimers";
import { PENALTY_CATEGORIES, PENALTY_LEVELS_HREF } from "@/lib/penalty-levels";
import { DisclosureChecklist } from "./disclosure-checklist";
import { DonationList } from "./donation-list";
import { GRANT_AGENCIES, noPenaltyText, PENALTY_SOURCES_HREF } from "@/lib/sources";
import type {
  CareEvaluation,
  ControlYuanCase,
  CourtRegistration,
  Grant,
  OrgDetail,
  OrgLogo,
  OrgMission,
  Penalty,
  Project,
  RegistryEntry,
} from "@/lib/types";

import { OrgCategoryTags } from "./categories";
import { OrgAvatar } from "./org-avatar";
import { DocumentItems } from "./org-documents";
import { OrgGive, OrgGiveButton } from "./org-give";
import { Comments } from "./comments";
import { ReportForm } from "./report-form";
import { FinancialChart, TrendChart } from "./financial-chart";
import { SpendingBar } from "./spending-bar";
import { FinancialSourceLine } from "./source-line";
import { IncomeSources, latestIncomeYear } from "./income-sources";
import { HashHighlight } from "./hash-highlight";
import { ImpactTab, MetricCard } from "./impact-tab";
import { AgencyReportsCard } from "./agency-reports";
import { OrgFundGifts } from "./fund-gifts";
import { OrgNewsGifts } from "./news-gifts";
import { OrgNews } from "./org-news";
import { OrgStickyBar } from "./org-sticky-bar";
import { OrgTabs } from "./org-tabs";
import { ShareButton } from "./share-button";
import { canRecommendOrg } from "@/lib/recommend-card";
import { financeFigures, latestContributions, raisedByYear } from "@/lib/org-highlights";
import {
  FinanceCard,
  GrantsCard,
  HighlightCard,
  LevelCard,
  LevelPill,
  MoneyCard,
  ProjectsCard,
  RecordCard,
  StatBand,
  StatusBadges,
} from "./org-overview";
import { PeerFunders } from "./peer-funders";
import { NextReads } from "./next-reads";
import { Phrase } from "./phrase";
import { RecentOrgRecorder } from "./recent-orgs";
import { OrgCrumb } from "./list-origin";
import { SimilarOrgs } from "./similar-orgs";
import { SocialLinks } from "./org-updates";
import { CiteCopy } from "./cite-copy";
import { PenaltyNote } from "./disclaimer-note";
import { PenaltyLevelTag } from "./penalty-level";
import { Card, EmptyState, ErrorBox, SectionHeading, SourceNote, StatusBadge, TextLink, PageLoader } from "./ui";

// 基本資料改放右側欄（LK-11），分頁只留資料；舊連結 ?tab=basic 會落到預設分頁。
// LK-77 參照 Candid 組織頁的 Summary：預設分頁改成「總覽」，每一區給一小段、再連到完整的分頁
const TABS = [
  { key: "overview", label: "總覽" },
  { key: "donations", label: "募款與捐款人" },
  { key: "impact", label: "做了什麼" },
  { key: "finance", label: "財務與年報" },
  { key: "projects", label: "捐款專案" },
  { key: "grants", label: "政府補助" },
  { key: "penalties", label: "受裁罰紀錄" },
] as const;
type TabKey = (typeof TABS)[number]["key"];
const DEFAULT_TAB: TabKey = "overview";

export async function OrgDetailView({
  params,
  searchParams,
}: {
  params: Promise<{ ubn: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [{ ubn }, sp] = await Promise.all([params, searchParams]);
  const rawTab = Array.isArray(sp.tab) ? sp.tab[0] : sp.tab;
  const tab: TabKey = TABS.some((t) => t.key === rawTab)
    ? (rawTab as TabKey)
    : DEFAULT_TAB;

  let org: OrgDetail | null;
  try {
    org = await getOrg(ubn);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return (
        <ErrorBox title="目前讀不到這個組織的資料">
          資料服務暫時沒有回應，請稍後重新整理。
        </ErrorBox>
      );
    }
    throw e;
  }
  if (!org) notFound();

  // 分頁列（LK-104／LK-197）：有資料的標筆數；沒資料的不列進分頁列，但網址仍可直接訪問（見下方 OrgTabs 的 filter）；裁罰筆數照舊紅色
  const lists = org.annual_donor_lists ?? [];
  const tabMeta: Record<TabKey, { count: string | null; alert?: boolean; dim?: boolean }> = {
    overview: { count: null },
    donations: {
      count: null,
      dim:
        org.public_raised.total === 0 &&
        fundedYears(org).length === 0 &&
        org.donations.length === 0 &&
        !org.corporate_donors.length &&
        !org.individual_donations &&
        !org.agency_donations &&
        !org.masked_donations &&
        !org.agency_reports,
    },
    impact: { count: null, dim: !org.impact?.metrics.length && !org.impact?.programs.length },
    finance: {
      count: org.documents.length ? `${formatNumber(org.documents.length)} 份` : null,
      dim: !org.financials.length && !org.documents.length && !lists.length && !(org.spending ?? []).length,
    },
    projects: { count: org.projects.length ? formatNumber(org.projects.length) : null, dim: !org.projects.length },
    grants: { count: null, dim: !org.grants.length },
    // 只數直接顯示的（LK-57），輕微不算
    // 監察院案件（LK-173）不算裁罰、不算進筆數；只有它時分頁不變淡
    penalties: {
      count: org.penalty_count_5y ? formatNumber(org.penalty_count_5y) : null,
      alert: true,
      dim: !org.penalties.length && !org.control_yuan_cases?.length,
    },
  };

  return (
    <div className="space-y-6">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(orgPageJsonLd(org, absoluteUrl(`/orgs/${org.ubn}`), orgTitle(org))) }}
      />
      <RecentOrgRecorder ubn={org.ubn} name={org.name} />
      {/* 頁首捲出畫面後，頂部滑出固定列（LK-90） */}
      <OrgStickyBar
        watchId="org-header"
        name={org.name}
        field={org.categories.fields[0]?.code}
        logoUrl={org.logo?.url}
        logoWidth={org.logo?.width}
        logoHeight={org.logo?.height}
        level={org.levels.level}
        website={org.website}
      />
      {/* ① 身分帶（LK-104）：淡青底；名稱最大、✓ 徽章緊貼名字；右側（手機在下方）是揭露層級卡 */}
      <header
        id="org-header"
        className="-mx-4 -mt-8 bg-gradient-to-b from-brand-50 to-ink-50 px-4 pt-3 pb-2 sm:mx-0 sm:mt-0 sm:rounded-3xl sm:from-brand-50 sm:to-white sm:p-6 sm:ring-1 sm:ring-brand-100"
      >
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_15.5rem] lg:items-start lg:gap-8">
          <div className="min-w-0 space-y-3">
            <nav aria-label="位置" className="text-sm text-ink-600 max-md:has-[[data-crumb-home]]:hidden">
              {/* 從列表點進來的換成「‹ 回到搜尋結果」（LK-205）；從外部直接進來的維持「組織」 */}
              <OrgCrumb
                ubn={org.ubn}
                className="inline-flex min-h-11 items-center underline-offset-2 hover:text-brand-800 hover:underline md:min-h-0"
              />
            </nav>
            {/* 手機：頭像＋名稱一列、徽章換到下一列整列寬；桌機徽章緊貼名稱下方 */}
            <div className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-3 gap-y-2 sm:gap-x-4">
              <div className="sm:row-span-2">
                <OrgAvatar
                  name={org.name}
                  field={org.categories.fields[0]?.code}
                  logoUrl={org.logo?.url}
                  logoWidth={org.logo?.width}
                  logoHeight={org.logo?.height}
                  variant="header"
                />
              </div>
              <h1 className="font-display text-2xl font-extrabold text-balance break-words text-ink-900 max-md:break-keep sm:text-[2rem] sm:leading-tight">
                <OrgNameTitle name={org.name} />
              </h1>
              <div className="col-span-2 sm:col-span-1 sm:col-start-2">
                {/* 手機（LK-265）：層級大卡改成徽章列最前面的一顆膠囊 */}
                <StatusBadges org={org} lead={<LevelPill org={org} />} />
              </div>
            </div>
            {org.mission && <MissionBlurb mission={org.mission} />}
            <BasicInfo org={org} />
            {/* 首屏只放出口；許可文號、收據提醒在分頁內容之後的捐款區（LK-200） */}
            <div className="flex flex-wrap items-start gap-2 pt-0.5">
              <OrgGiveButton org={org} />
              <ShareButton
                path={`/orgs/${org.ubn}`}
                title={`${org.name}｜非營利檔案`}
                contentType="org"
                itemId={org.ubn}
                recommend={canRecommendOrg(org) ? { ubn: org.ubn, orgName: org.name } : undefined}
              />
            </div>
            {org.logo && <LogoCredit logo={org.logo} reportHref={reportHref(org.ubn, tab)} />}
            {org.court_dissolution && (
              <div role="alert" className="rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-red-900">
                <p className="font-semibold">
                  <span aria-hidden>⚠ </span>
                  已向法院辦理解散（{formatRocDate(org.court_dissolution.posted_on)}，{org.court_dissolution.court}
                  {org.court_dissolution.case_type === "liquidation_end" ? "，清算已終結" : ""}）
                </p>
                {org.court_dissolution.source_url && (
                  <p className="mt-1 text-sm">
                    <TextLink href={org.court_dissolution.source_url}>看法院公告</TextLink>
                  </p>
                )}
              </div>
            )}
          </div>
          {/* ② 揭露層級（手機改成名稱下方的層級膠囊 LevelPill，LK-265） */}
          <LevelCard org={org} className="max-md:hidden" />
        </div>
      </header>

      {/* ③ 深色數字帶：全頁唯一的深底 */}
      <StatBand org={org} />

      <div className="min-w-0">
        <OrgTabs
          active={tab}
          tabs={TABS.filter((t) => t.key === DEFAULT_TAB || !tabMeta[t.key].dim).map((t) => ({
            key: t.key,
            label: t.label,
            href: t.key === DEFAULT_TAB ? `/orgs/${org.ubn}` : `/orgs/${org.ubn}?tab=${t.key}`,
            ...tabMeta[t.key],
          }))}
        />
        <div key={tab} className="animate-rise pt-5">
          {/* 做了什麼（LK-59）的成果數字照官網公布的時間，不限近 5 年；各區自己寫期間 */}
          {tab !== "impact" && tab !== "overview" && (
            <p className="mb-4 text-sm text-ink-600">
              {tab === "penalties"
                ? "近 5 年（從今天往前算 5 年），重大的不論多久以前都列出"
                : `近 5 年（民國 ${org.since_roc_year} 年起）`}
            </p>
          )}
          {tab === "overview" && <OverviewTab org={org} />}
          {tab === "donations" && <DonationsTab org={org} />}
          {tab === "impact" && <ImpactTab org={org} />}
          {tab === "finance" && <FinanceTab org={org} />}
          {tab === "projects" && <ProjectsTab org={org} />}
          {tab === "grants" && <GrantsTab grants={org.grants} />}
          {tab === "penalties" && <PenaltiesTab org={org} />}
        </div>
      </div>

      {/* 看完紀錄才決定要不要捐：捐款區放在分頁內容之後（LK-200），每個分頁都有 */}
      <OrgGive org={org} />
      {/* 看完不是死路（LK-205）：同領域的其他組織；沒有就整段不出 */}
      <SimilarOrgs ubn={org.ubn} />
      <NextReads slugs={NEXT_READS} />
      <OrgFaq org={org} />
      <DataNotice ubn={org.ubn} report={sp.report === "image" ? "image" : sp.report === "wrong" ? "wrong" : undefined} />
      <Comments ubn={org.ubn} />
    </div>
  );
}

/** 常見問答（LK-162）：每個分頁都在、預設收合；文字跟 JSON-LD 的 FAQPage 是同一份（orgFaq），不另寫只給爬蟲看的字 */
function OrgFaq({ org }: { org: OrgDetail }) {
  return (
    <section id="faq" aria-labelledby="faq-title" className="surface scroll-mt-28 px-4 py-3 sm:px-5 sm:py-4">
      <h2 id="faq-title" className="font-semibold text-ink-900">
        常見問答
      </h2>
      <div className="mt-1 divide-y divide-ink-100">
        {orgFaq(org).map((f) => (
          <details key={f.q} className="group/faq">
            <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 py-2 text-sm font-medium text-ink-900 [&::-webkit-details-marker]:hidden">
              <span className="min-w-0 break-words">{f.q}</span>
              <span aria-hidden className="shrink-0 text-ink-500 transition-transform group-open/faq:rotate-90">
                ›
              </span>
            </summary>
            <p className="pb-3 text-sm leading-relaxed text-pretty text-ink-700">{f.a}</p>
          </details>
        ))}
      </div>
    </section>
  );
}

/** 「申請移除或更正」標誌：回到同一頁、打開下面的回報表單並先選好「圖片」 */
function reportHref(ubn: string, tab: TabKey) {
  const q = tab === DEFAULT_TAB ? "report=image" : `tab=${tab}&report=image`;
  return `/orgs/${ubn}?${q}#data-notice`;
}

/** 標誌的權利聲明（LK-68）：標誌是組織的，我們只拿來指出「這是誰」；組織不同意可以申請移除 */
function LogoCredit({ logo, reportHref }: { logo: OrgLogo; reportHref: string }) {
  return (
    <p className="text-xs text-ink-500">
      {logo.uploaded ? "標誌由組織提供" : "標誌權利屬於該組織"}
      {logo.page_url && (
        <>
          ｜來源：<TextLink href={logo.page_url}>官網</TextLink>
        </>
      )}
      <span aria-hidden className="mx-1.5 text-ink-300">·</span>
      <Link href={reportHref} scroll={false} className="text-brand-800 underline underline-offset-2 hover:text-brand-900">
        申請移除或更正
      </Link>
    </p>
  );
}

/** 資料怎麼來的＋回報（LK-61）：資料抓到就直接上架、沒有人工逐筆核對，所以每頁都給回報的地方。
 * report：從標誌旁的「申請移除或更正」進來時是 image（LK-68）、從組織工具包「回報給本站」進來是 wrong（LK-96）：
 * 表單直接打開、類型先選好，並捲到表單 */
function DataNotice({ ubn, report }: { ubn: string; report?: "image" | "wrong" }) {
  return (
    <section id="data-notice" aria-labelledby="data-notice-title" className="surface scroll-mt-28 space-y-2 px-4 py-4 sm:px-5">
      <h2 id="data-notice-title" className="font-semibold text-ink-900">
        資料有誤？
      </h2>
      <p className="text-sm text-ink-700">
        這頁由程式從公開來源自動整理後直接上架，沒有人工逐筆核對；財報數字與一句話介紹有些是 AI 讀的。
        <TextLink href="/about#ai">怎麼產生的</TextLink>
      </p>
      <details key={report ?? "closed"} open={report ? true : undefined} className="group/report text-sm">
        <summary className="cursor-pointer list-none font-medium text-brand-800 underline underline-offset-2 group-open/report:mb-3">
          回報這個組織的資料問題
        </summary>
        <ReportForm ubn={ubn} initialKind={report} focusOnMount={Boolean(report)} />
      </details>
    </section>
  );
}

/** 組織理念（LK-54／LK-65）：一句話粗體；介紹只露 2 行（手機 1 行，LK-265），「看更多」展開全文、AI 註記與原文出處（LK-104） */
function MissionBlurb({ mission }: { mission: OrgMission }) {
  const full = mission.text.trim() !== mission.summary.trim();
  const intro = (mission.intro ?? []).join("");
  const source = mission.source_url ? (
    <TextLink href={mission.source_url}>{mission.origin_label}</TextLink>
  ) : (
    mission.origin_label
  );
  return (
    <div className="group/mission max-w-3xl space-y-1">
      <p className="text-base font-bold text-ink-900 sm:text-lg">{mission.summary}</p>
      {intro && (
        <p className="line-clamp-2 text-sm text-ink-700 group-has-[details[open]]/mission:line-clamp-none max-md:line-clamp-1 max-md:group-has-[details[open]]/mission:line-clamp-none sm:text-base">
          {intro}
        </p>
      )}
      <details className="group/more text-sm text-ink-600">
        {/* 手機往上疊 8px（點擊區仍 44px，只蓋到上面不能點的介紹文字），首屏多省一點（LK-265） */}
        <summary className="inline-flex min-h-11 cursor-pointer list-none items-center font-semibold text-brand-800 underline-offset-2 hover:underline max-md:-mt-2 md:min-h-0">
          <span className="group-open/more:hidden">{intro ? "看更多" : full ? "看原文" : "出處"}</span>
          <span className="hidden group-open/more:inline">收起</span>
        </summary>
        <div className="mt-1 space-y-1">
          {mission.summarized_by_site && <p className="text-xs">一句話與介紹由本站用 AI 整理，以原文為準。</p>}
          {full && (
            <blockquote className="whitespace-pre-line break-words border-l-2 border-ink-200 pl-3 text-ink-800">{mission.text}</blockquote>
          )}
          <p className="pl-3 text-xs text-ink-500">出處：{source}</p>
        </div>
      </details>
    </div>
  );
}

// 條件沒達到時，點過去看得到相關資料的分頁
const CHECK_TAB: Record<string, string> = {
  results_filed: "projects",
  financial_recent: "finance",
  financial_consecutive: "finance",
  report: "finance",
};

/** 層級的補充（LK-104 從原本右欄 LevelPanel 搬到檢核表旁）：下一層還差什麼、層級不代表背書、組織工具包入口 */
function LevelNotes({ org }: { org: OrgDetail }) {
  const lv = org.levels;
  const next = lv.layers.find((l) => l.level === lv.level + 1);
  const gaps = next?.checks.filter((c) => !c.met) ?? [];
  return (
    <div className="space-y-2 text-sm">
      {lv.active && gaps.length > 0 && (
        <div>
          <p className="font-medium text-ink-900">
            升到{next!.medal}（{next!.name}）還差：
          </p>
          <ul className="mt-1 space-y-0.5 pl-4 text-ink-700">
            {gaps.map((c) => (
              <li key={c.key} className="list-disc">
                {CHECK_TAB[c.key] ? (
                  <Link href={`/orgs/${org.ubn}?tab=${CHECK_TAB[c.key]}`} scroll={false} className="text-brand-800 underline underline-offset-2">
                    {c.label}
                  </Link>
                ) : (
                  c.label
                )}
                {c.hint && `（${c.hint}）`}
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-xs text-ink-600">{LEVEL_DISCLAIMER}；受裁罰紀錄不影響層級，另外標示。</p>
      {/* LK-42：給組織承辦人的入口（徽章與升級建議） */}
      <p>
        <TextLink href={`/orgs/${org.ubn}/kit`}>你是這個組織？取得徽章與升級建議</TextLink>
      </p>
    </div>
  );
}

const NA = <span className="text-ink-500">未收錄</span>;
/** 申請收錄的來源名稱開頭（server community.models.OrgApplication.SOURCE_NAME）：
 * 「組織自行申請（管理員 YYYY-MM-DD 核對）」與「組織自行申請－佐證 N」（LK-222） */
const SELF_APPLIED = "組織自行申請";

/** 官網顯示（LK-102）：手機只顯示網域（如 ccf.org.tw），`md:`（768px）以上顯示完整網址；
 * 連結一律指向完整網址。沒有子路徑、也沒有 www 的網址兩種寫法相同，就不拆成兩段。 */
function websiteParts(website: string) {
  const full = website.replace(/^https?:\/\//, "").replace(/\/$/, "");
  const host = full.split("/")[0].replace(/^www\./, "");
  return { full, host };
}

function WebsiteText({ website }: { website: string }) {
  const { full, host } = websiteParts(website);
  if (full === host) return <>{full}</>;
  return (
    <>
      <span className="md:hidden">{host}</span>
      <span className="hidden md:inline">{full}</span>
    </>
  );
}

function Field({ label, children, wide = false }: { label: string; children: ReactNode; wide?: boolean }) {
  return (
    <div className={`min-w-0 ${wide ? "sm:col-span-2 lg:col-span-3" : ""}`}>
      <dt className="text-xs text-ink-500">{label}</dt>
      <dd className="mt-0.5 break-words text-ink-900">{children}</dd>
    </div>
  );
}

/** 右側欄的基本資料：聯絡方式放前面，捐款前最常用 */
function ContactFields({ org }: { org: OrgDetail }) {
  const sameAddress =
    org.contact_address && org.contact_address === org.registered_address;
  // 名冊與捐贈碼的出處接在財政部等來源後面（同名的只列一次）
  // 組織自己申請收錄的（LK-222 寫入、LK-224 顯示）：改寫成「由組織申請提供＋核對日」，連同佐證排在政府來源後面
  const applied = org.source_links.filter((s) => s.name?.startsWith(SELF_APPLIED));
  const appliedMain = applied.find((s) => !s.name.includes("佐證"));
  const checkedOn = appliedMain?.name.match(/(\d{4}-\d{2}-\d{2})/)?.[1];
  const evidence = applied.filter((s) => s !== appliedMain && s.url);
  const sources = [
    ...org.source_links.filter((s) => !s.name?.startsWith(SELF_APPLIED)),
    ...[...org.registries, ...org.donation_codes].map((x) => ({
      name: x.source_name,
      url: x.source_url,
    })),
  ].filter(
    (src, i, all) => src.name && all.findIndex((s) => s.name === src.name) === i,
  );
  return (
    <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
      <Field label="統一編號">
        <span className="font-num tabular-nums">{org.ubn}</span>
      </Field>
      <Field label="電話">
        {org.phone ? (
          <a
            href={`tel:${org.phone}`}
            className="text-brand-800 underline underline-offset-2"
          >
            {org.phone}
          </a>
        ) : (
          NA
        )}
      </Field>
      <Field label="官網">
        {org.website ? (
          <TextLink href={org.website}>
            <WebsiteText website={org.website} />
          </TextLink>
        ) : (
          NA
        )}
      </Field>
      {org.updates?.social && (
        <Field label="社群">
          <SocialLinks social={org.updates.social} />
        </Field>
      )}
      {org.donation_codes.length > 0 && (
        <Field label="發票捐贈碼">
          <span className="font-mono text-base font-bold tracking-wider">
            {org.donation_codes.map((c) => c.code).join("、")}
          </span>
          <span className="mt-0.5 block text-xs text-ink-600">
            結帳時說出或掃描這個碼，就能把發票捐給這個組織
          </span>
        </Field>
      )}
      <Field label={sameAddress ? "地址" : "聯絡地址"}>
        {org.contact_address || org.registered_address || NA}
      </Field>
      {!sameAddress && org.contact_address && org.registered_address && (
        <Field label="登記地址">{org.registered_address}</Field>
      )}
      <Field label="負責人">{org.representative || NA}</Field>
      <Field label="勸募用途">{org.purposes || NA}</Field>
      {uniqueRegistries(org.registries).map((r, i) => (
        <RegistryFields key={`${r.source_name}-${i}`} entry={r} />
      ))}
      <Field label="資料來源" wide>
        {sources.length || applied.length ? (
          <ul className="flex flex-wrap gap-x-4 gap-y-1">
            {sources.map((src) => (
              <li key={src.name}>
                <TextLink href={src.url}>{src.name}</TextLink>
              </li>
            ))}
            {appliedMain && (
              <li>
                {appliedMain.url ? (
                  <TextLink href={appliedMain.url}>基本資料由組織申請提供</TextLink>
                ) : (
                  "基本資料由組織申請提供"
                )}
                {checkedOn && `，經本站管理員於 ${checkedOn} 核對`}
              </li>
            )}
            {evidence.map((src) => (
              <li key={src.name}>
                <TextLink href={src.url}>{src.name.slice(SELF_APPLIED.length).replace(/^[－-]/, "申請")}</TextLink>
              </li>
            ))}
          </ul>
        ) : (
          "管理員手動建立"
        )}
      </Field>
    </dl>
  );
}

/** 同一份名冊對到同一個組織兩次（寺廟名冊偶有同一統編兩列，LK-191）：顯示的內容一樣就只列一次 */
function uniqueRegistries(entries: RegistryEntry[]): RegistryEntry[] {
  const seen = new Set<string>();
  return entries.filter((r) => {
    const key = [r.source_name, r.authority, r.founded_on, r.religion, r.registration, r.group_type, r.status, r.registered_assets].join("|");
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** 主管機關名冊那幾行（LK-32；內政部名冊的成立日期、教別、登記別 LK-191；地方名冊的團體類別 LK-240）：每一行都是有資料才出現 */
function RegistryFields({ entry }: { entry: RegistryEntry }) {
  const year = entry.data_date
    ? Number(entry.data_date.slice(0, 4)) - 1911
    : null;
  return (
    <>
      {entry.authority && <Field label="主管機關">{entry.authority}</Field>}
      {entry.group_type && <Field label="團體類別">{entry.group_type}</Field>}
      {entry.founded_on && <Field label="成立日期">{formatRocDate(entry.founded_on)}</Field>}
      {entry.religion && <Field label="教別">{entry.religion}</Field>}
      {entry.registration && <Field label="登記別">{entry.registration}</Field>}
      {entry.registered_assets !== null && (
        <Field label="登記財產總額">
          {formatMoney(entry.registered_assets)}
          <span className="ml-1 text-xs text-ink-500">
            （{entry.authority}名冊{year ? `，${year} 年` : ""}）
          </span>
        </Field>
      )}
      {entry.status && <Field label="名冊狀態">{entry.status}</Field>}
    </>
  );
}

/** 身分帶的精簡標籤＋「基本資料 ▾」（LK-104）：領域、縣市、組織類型、營運狀態一排；
 * 電話、官網、地址、負責人、名冊、資料來源收進展開區，打開時換到下一行佔滿寬度 */
function BasicInfo({ org }: { org: OrgDetail }) {
  const tag = "inline-flex items-center rounded-full bg-white px-2.5 py-0.5 text-xs text-ink-700 ring-1 ring-ink-200 ring-inset sm:text-sm";
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <OrgCategoryTags categories={org.categories} />
      {org.city && <span className={tag}>{org.city}</span>}
      {org.org_type && <span className={tag}>{org.org_type}</span>}
      <StatusBadge status={org.status} label={org.status_label} />
      <details className="group/basic open:mt-2 open:basis-full">
        <summary className="inline-flex min-h-11 cursor-pointer list-none items-center gap-1 px-1 text-sm font-semibold text-brand-800 underline-offset-2 hover:underline md:min-h-0">
          基本資料<span className="font-normal max-sm:hidden">（電話、地址、官網）</span>
          <span aria-hidden className="text-xs transition-transform group-open/basic:rotate-180">
            ▾
          </span>
        </summary>
        {/* 收起時不佔寬度，「基本資料 ▾」才排得進標籤那一排 */}
        <div className="mt-2 hidden rounded-2xl bg-white p-4 ring-1 ring-ink-200 group-open/basic:block">
          <ContactFields org={org} />
        </div>
      </details>
    </div>
  );
}

const COURT_RECENT = 5;

function CourtRegistrationItem({ r }: { r: CourtRegistration }) {
  const dissolved = r.case_type === "dissolution" || r.case_type === "liquidation_end";
  return (
    <li className="border-t border-ink-100 pt-2 first:border-t-0 first:pt-0">
      <p className="flex flex-wrap items-baseline justify-between gap-x-2">
        <span className={`font-medium ${dissolved ? "text-red-800" : "text-ink-900"}`}>{r.case_label}</span>
        <span className="text-xs tabular-nums text-ink-600">{formatRocDate(r.posted_on)}</span>
      </p>
      <p className="text-xs text-ink-600">{r.court}</p>
      {r.change_items.length > 0 && <p className="text-xs text-ink-700">變更：{r.change_items.join("、")}</p>}
      {r.property_total !== null && (
        <p className="text-xs text-ink-700">
          財產總額 <span className="font-num tabular-nums">{formatMoney(r.property_total)}</span>
        </p>
      )}
      {r.source_url && (
        <p className="text-xs">
          <TextLink href={r.source_url}>法院公告</TextLink>
        </p>
      )}
    </li>
  );
}

function CourtRegistrationsBody({ regs }: { regs: CourtRegistration[] }) {
  const recent = regs.slice(0, COURT_RECENT);
  const rest = regs.slice(COURT_RECENT);
  return (
    <>
      {regs.length === 0 ? (
        <p className="mt-2 text-sm text-ink-600">司法院法人登記公告（108 年 12 月起）查無這個組織的登記異動。</p>
      ) : (
        <>
          <ul className="mt-3 space-y-2 text-sm">
            {recent.map((r) => (
              <CourtRegistrationItem key={r.id} r={r} />
            ))}
          </ul>
          {rest.length > 0 && (
            <details className="group/more mt-2">
              <summary className="cursor-pointer list-none text-sm text-brand-800 underline underline-offset-2">
                <span className="group-open/more:hidden">看全部 {regs.length} 筆</span>
                <span className="hidden group-open/more:inline">收起</span>
              </summary>
              <ul className="mt-2 space-y-2 border-t border-ink-100 pt-2 text-sm">
                {rest.map((r) => (
                  <CourtRegistrationItem key={r.id} r={r} />
                ))}
              </ul>
            </details>
          )}
          <p className="mt-3 border-t border-ink-100 pt-3">
            <SourceNote name="司法院 法人登記公告" url="https://www.judicial.gov.tw/tw/lp-144-1.html" />
          </p>
        </>
      )}
    </>
  );
}

/** 司法院法人登記公告（LK-31）：LK-104 從右欄搬到總覽最下面，收起來、點開看最近 5 筆 */
function CourtRegistrationsCard({ regs }: { regs: CourtRegistration[] }) {
  return (
    <details className="group surface px-4 py-3 sm:px-5">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between font-display font-bold text-ink-900">
        <span>
          法院登記異動
          <span className="ml-2 text-sm font-normal text-ink-600">{regs.length ? `${formatNumber(regs.length)} 筆` : "查無"}</span>
        </span>
        <span aria-hidden className="text-ink-500 transition-transform group-open:rotate-90">
          ›
        </span>
      </summary>
      <div className="mt-1 pb-1">
        <CourtRegistrationsBody regs={regs} />
      </div>
    </details>
  );
}

function careRecheckText(e: CareEvaluation) {
  if (!e.recheck) return "";
  return e.recheck_passed ? "複評通過" : "複評未通過";
}

/** 兒少安置機構評鑑（LK-174）：主管機關的評鑑等第只是參考資訊——不是裁罰、不影響揭露層級，所以放總覽、不放裁罰分頁。
 * 有資料才出現；收起時標題列就看得到最近一個年度的等第（附設好幾家的寫家數） */
function CareEvaluationsCard({ evals, orgName }: { evals: CareEvaluation[]; orgName: string }) {
  if (evals.length === 0) return null;
  const latestYear = evals[0].year;
  const latest = evals.filter((e) => e.year === latestYear);
  const headline =
    latest.length === 1 ? `${latestYear} 年度 ${latest[0].grade_label}` : `${latestYear} 年度 ${latest.length} 家機構`;
  return (
    <details className="group surface px-4 py-3 sm:px-5">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between font-display font-bold text-ink-900">
        <span>
          兒少安置機構評鑑
          <span className="ml-2 text-sm font-normal text-ink-600">{headline}</span>
        </span>
        <span aria-hidden className="text-ink-500 transition-transform group-open:rotate-90">
          ›
        </span>
      </summary>
      <div className="mt-1 pb-1">
        <ul className="mt-3 space-y-2 text-sm">
          {evals.map((e) => (
            <li key={`${e.year}-${e.name}`} className="border-t border-ink-100 pt-2 first:border-t-0 first:pt-0">
              <p className="flex flex-wrap items-baseline justify-between gap-x-2">
                <span className="font-medium text-ink-900">
                  {e.year} 年度：{e.grade_label}
                  {careRecheckText(e) && <span className="ml-1 font-normal text-ink-700">（{careRecheckText(e)}）</span>}
                </span>
                {e.source_url && (
                  <TextLink href={e.source_url} className="text-xs">
                    {e.file_url.endsWith(".csv") ? "開放資料" : "衛福部公告"}
                  </TextLink>
                )}
              </p>
              {e.name !== orgName && <p className="text-xs text-ink-600">{e.name}</p>}
              {e.note && <p className="text-xs text-ink-600">{e.note}</p>}
            </li>
          ))}
        </ul>
        <p className="mt-3 border-t border-ink-100 pt-3 text-xs leading-relaxed text-ink-600">
          衛福部與地方政府依兒少權益法定期評鑑兒少安置及教養機構，等第由高到低為優、甲、乙、丙、丁。這是評鑑結果，不是裁罰。
        </p>
      </div>
    </details>
  );
}

/** help：這一區怎麼解讀的捐款指南（LK-251），標題旁一個小連結；沒給就跟原本一樣 */
function SectionTitle({ children, help }: { children: ReactNode; help?: string }) {
  if (!help) {
    return (
      <h2 className="mb-3 font-display text-xl font-bold text-ink-900">
        {children}
      </h2>
    );
  }
  return (
    <div className="mb-3 flex flex-wrap items-center gap-x-3 md:items-baseline">
      <h2 className="font-display text-xl font-bold text-ink-900">{children}</h2>
      <TextLink href={help} className="inline-flex min-h-11 items-center text-sm md:min-h-0">
        怎麼看？
      </TextLink>
    </div>
  );
}

/** 來源會列出沒有勸募的年度（含未來年度），實募與預募都是 0 的不顯示 */
function fundedYears(org: OrgDetail) {
  return org.annual_records.filter((a) => a.raised > 0 || a.target > 0);
}

// 顏色跟著種類走（勸募藍、集資橘、補助綠），某種沒有資料時其他線不換色
const DONATION_SERIES = [
  { key: "permit", label: "公益勸募", styleIndex: 0 },
  { key: "crowdfunding", label: "群眾集資", styleIndex: 1 },
  { key: "grants", label: "政府補助", styleIndex: 2 },
] as const;

/** 近 5 年受捐款趨勢（LK-33）：至少 2 個年度有金額才畫；只畫有錢的線 */
function DonationTrend({ org }: { org: OrgDetail }) {
  const rows = org.donation_trend ?? [];
  const funded = rows.filter((r) => r.permit > 0 || r.crowdfunding > 0 || r.grants > 0);
  if (funded.length < 2) return null;
  const series = DONATION_SERIES.filter((s) => rows.some((r) => r[s.key] > 0)).map((s) => ({ ...s }));
  return (
    <section>
      <SectionTitle>近 5 年受捐款趨勢</SectionTitle>
      <Card>
        <TrendChart
          rows={rows}
          series={series}
          label={`近 ${rows.length} 年${series.map((s) => s.label).join("、")}金額折線圖，數字見下方表格與政府補助分頁`}
          partialYear={org.since_roc_year + 4}
        />
        <p className="mt-3 text-xs text-ink-600">
          三種錢來源不同、可能重疊，所以分開畫、不相加；沒有收錄到的年度畫成 0。
        </p>
      </Card>
    </section>
  );
}

function DonationsTab({ org }: { org: OrgDetail }) {
  const years = fundedYears(org);
  const maxRaised = Math.max(0, ...years.map((a) => a.raised));
  const pr = org.public_raised;
  const hasContributions = latestContributions(org.financials ?? []) !== null;
  return (
    <div className="space-y-6">
      {/* LK-167：這一頁的金額都是公開募款，不是全部捐款；有財報捐款收入就指過去 */}
      {pr.total > 0 && (
        <p className="text-sm leading-relaxed text-ink-700">
          這裡的金額是「公開募款」：{PUBLIC_RAISED_NOTE}
          <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
            為什麼
          </TextLink>
          {hasContributions && (
            <>
              ・
              <TextLink href={`/orgs/${org.ubn}?tab=finance`} scroll={false}>
                看財報捐款收入
              </TextLink>
            </>
          )}
        </p>
      )}
      <DonationTrend org={org} />
      {pr.crowdfunding > 0 && (
        <section>
          <SectionTitle>近 5 年公開募款</SectionTitle>
          <Card>
            <dl className="grid gap-3 text-sm sm:grid-cols-3">
              <div>
                <dt className="text-ink-600">合計</dt>
                <dd className="font-num text-lg font-semibold tabular-nums">{formatMoney(pr.total)}</dd>
              </div>
              <div>
                <dt className="text-ink-600">公益勸募申報</dt>
                <dd className="font-num font-semibold tabular-nums">{formatMoney(pr.permit)}</dd>
              </div>
              <div>
                <dt className="text-ink-600">群眾集資</dt>
                <dd className="font-num font-semibold tabular-nums">
                  {formatMoney(pr.crowdfunding)}
                  {pr.crowdfunding_counted < pr.crowdfunding && (
                    <span className="ml-1 text-xs font-normal text-ink-600">計入 {formatMoney(pr.crowdfunding_counted)}</span>
                  )}
                </dd>
              </div>
            </dl>
            {pr.crowdfunding_counted < pr.crowdfunding && (
              <p className="mt-3 text-xs text-ink-600">當年度已申報勸募的，不再加計同年度的群眾集資，避免同一筆捐款算兩次。</p>
            )}
          </Card>
        </section>
      )}
      {org.agency_reports && (
        <section>
          <SectionTitle>經一起夢想募得</SectionTitle>
          <AgencyReportsCard reports={org.agency_reports} />
        </section>
      )}
      <section>
        <SectionTitle help="/guides/fundraising-permit">年度募款</SectionTitle>
        {years.length === 0 ? (
          <EmptyState title="近 5 年沒有收錄到募款紀錄">
            這個組織可能近年沒有向主管機關申請公益勸募。
          </EmptyState>
        ) : (
          <Card className="overflow-x-auto p-0 sm:p-0">
            <table className="w-full text-sm">
              <thead className="bg-ink-50 text-ink-700">
                <tr>
                  <th
                    scope="col"
                    className="px-2 py-2 sm:px-3 text-left font-medium whitespace-nowrap"
                  >
                    年度（民國）
                  </th>
                  <th
                    scope="col"
                    className="hidden w-full min-w-16 px-2 py-2 sm:px-3 text-left font-medium sm:table-cell"
                  >
                    <span className="sr-only">實募金額比較</span>
                  </th>
                  <th
                    scope="col"
                    className="px-2 py-2 sm:px-3 text-right font-medium whitespace-nowrap"
                  >
                    實募金額
                  </th>
                  <th
                    scope="col"
                    className="px-2 py-2 sm:px-3 text-right font-medium whitespace-nowrap"
                  >
                    預募金額
                  </th>
                  <th
                    scope="col"
                    className="px-2 py-2 sm:px-3 text-right font-medium whitespace-nowrap"
                  >
                    達成率
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-100 tabular-nums">
                {years.map((a, i) => (
                  <tr key={`${a.year}-${a.source_name}`} className="transition-colors hover:bg-brand-50/40">
                    <td className="px-2 py-2 sm:px-3">{a.year}</td>
                    <td
                      className="hidden px-2 py-2 sm:px-3 sm:table-cell"
                      aria-hidden
                    >
                      <div
                        className="animate-grow-x h-3 origin-left rounded-r-md bg-gradient-to-r from-brand-400 to-brand-700"
                        style={{
                          width: `${maxRaised ? (a.raised / maxRaised) * 100 : 0}%`,
                          animationDelay: `${0.1 + i * 0.08}s`,
                        }}
                      />
                    </td>
                    <td className="px-2 py-2 sm:px-3 text-right whitespace-nowrap">
                      {formatMoney(a.raised)}
                    </td>
                    <td className="px-2 py-2 sm:px-3 text-right whitespace-nowrap">
                      {formatMoney(a.target)}
                    </td>
                    <td className="px-2 py-2 sm:px-3 text-right">
                      {a.achievement_rate === null ? "—" : <AchievementRate rate={a.achievement_rate} />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="border-t border-ink-100 px-3 py-2">
              <SourceNote
                name={years[0].source_name}
                url={years[0].source_url}
              />
            </p>
          </Card>
        )}
      </section>

      <DonorRankings org={org} />

      {org.donations.length > 0 && (
        <section>
          <SectionTitle>
            捐款明細（最近 {org.donations.length} 筆）
          </SectionTitle>
          <DonationList
            items={org.donations.map((d) => ({
              id: d.id,
              when: formatDonationWhen(d),
              amount: d.amount_note || formatMoney(d.amount),
              name: d.donor_id ? <TextLink href={`/donors/${d.donor_id}`}>{d.donor_name}</TextLink> : d.donor_name,
              purpose: d.purpose,
              source: d.source_url ? (
                <TextLink href={d.source_url}>{shortSourceName(d.source_name) || "原始資料"}</TextLink>
              ) : (
                shortSourceName(d.source_name)
              ),
            }))}
          />
          <Card className="hidden overflow-x-auto p-0 sm:p-0 md:block">
            <table className="w-full text-sm">
              <thead className="bg-ink-50 text-ink-700">
                <tr>
                  <th
                    scope="col"
                    className="px-3 py-2 text-left font-medium whitespace-nowrap"
                  >
                    日期
                  </th>
                  <th scope="col" className="px-3 py-2 text-left font-medium">
                    捐款人
                  </th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">
                    金額
                  </th>
                  <th scope="col" className="px-3 py-2 text-left font-medium">
                    用途
                  </th>
                  <th scope="col" className="px-3 py-2 text-left font-medium">
                    來源
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-100">
                {org.donations.map((d) => (
                  <tr key={d.id}>
                    <td className="px-3 py-2 tabular-nums whitespace-nowrap">
                      {formatDonationWhen(d)}
                    </td>
                    <td className="px-3 py-2">
                      {d.donor_id ? (
                        <TextLink href={`/donors/${d.donor_id}`}>
                          {d.donor_name}
                        </TextLink>
                      ) : (
                        d.donor_name
                      )}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">
                      {d.amount_note || formatMoney(d.amount)}
                    </td>
                    <td className="px-3 py-2 text-ink-700">
                      {d.purpose || "—"}
                    </td>
                    <td className="px-3 py-2">
                      {d.source_url ? (
                        <TextLink href={d.source_url}>
                          {shortSourceName(d.source_name) || "原始資料"}
                        </TextLink>
                      ) : (
                        shortSourceName(d.source_name) || "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </section>
      )}

      <PeerFunders ubn={org.ubn} />
    </div>
  );
}

function DonorRankings({ org }: { org: OrgDetail }) {
  const summary = org.donor_summary;
  // 個人只給人次與金額，不列姓名（LK-281）
  const individual = org.individual_donations;
  // 政府機關不算捐款人（LK-335），名稱被清冊遮住的看不出是誰（LK-332）：都不進排行，只交代筆數與合計
  const agencies = agencyNote(org.agency_donations);
  const masked = org.masked_donations;
  if (!org.corporate_donors.length && !individual && !summary && !agencies && !masked) {
    return (
      <section>
        <SectionTitle>捐款人</SectionTitle>
        <EmptyState title="目前沒有收錄到具名的捐款人">
          這個組織還沒有公開勸募活動的捐贈人清冊或年度捐贈名單清冊，或還沒有抓取。
        </EmptyState>
      </section>
    );
  }
  return (
    <>
      <section>
        <SectionTitle>企業與團體捐款人</SectionTitle>
        {org.corporate_donors.length === 0 ? (
          masked ? (
            <EmptyState title="清冊上的企業或團體名稱都被遮住">{formatCountAndTotal(masked)}。</EmptyState>
          ) : (
            <EmptyState title="清冊上沒有企業或團體捐款人" />
          )
        ) : (
          <Card className="p-0 sm:p-0">
            <ol className="divide-y divide-ink-100">
              {org.corporate_donors.map((d, i) => (
                <li
                  key={d.donor_id}
                  className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm"
                >
                  <span className="w-6 text-right font-semibold tabular-nums text-ink-500">
                    {i + 1}
                  </span>
                  <span className="min-w-0 flex-1 break-words">
                    <TextLink href={`/donors/${d.donor_id}`}>{d.name}</TextLink>
                    <span className="ml-2 inline-block rounded bg-ink-100 px-1.5 text-xs text-ink-700">
                      {d.kind_label}
                    </span>
                    {d.sources.length > 0 && (
                      <span className="block text-xs text-ink-600">
                        {d.sources.map(shortSourceName).join("、")}
                      </span>
                    )}
                  </span>
                  <span className="tabular-nums font-medium">
                    {/* 只有範圍金額（LK-49）的捐款人加總是 0：原文在捐款明細 */}
                    {d.total > 0 ? formatMoney(d.total) : "金額見明細"}
                  </span>
                </li>
              ))}
            </ol>
            {agencies && <p className="border-t border-ink-100 px-4 py-2.5 text-sm tabular-nums text-ink-600">{agencies}</p>}
            {masked && (
              <p className="border-t border-ink-100 px-4 py-2.5 text-sm tabular-nums text-ink-600">
                另有名稱被遮住的企業與團體捐款 {formatCountAndTotal(masked)}
              </p>
            )}
          </Card>
        )}
        {agencies && !org.corporate_donors.length && <p className="mt-2 text-sm text-ink-600">{agencies}</p>}
      </section>

      {summary ? (
        <section>
          <SectionTitle help="/guides/check-before-donating#donor-lists">捐贈人清冊摘要</SectionTitle>
          <Card>
            <dl className="grid gap-3 text-sm sm:grid-cols-3">
              <div>
                <dt className="text-ink-600">
                  勸募清冊合計（{formatNumber(summary.lists)} 份）
                </dt>
                <dd className="font-semibold tabular-nums">
                  {formatNumber(summary.total_rows)} 筆，
                  {formatMoney(summary.total_amount)}
                </dd>
              </div>
              <div>
                <dt className="text-ink-600">個人捐款（含年度捐贈清冊，不公開姓名）</dt>
                <dd className="font-semibold tabular-nums">
                  {formatNumber(individual?.count ?? 0)} 人次，
                  {formatMoney(individual?.amount ?? 0)}
                </dd>
              </div>
              <div>
                <dt className="text-ink-600">匿名或不公開</dt>
                <dd className="font-semibold tabular-nums">
                  {formatNumber(summary.anonymous_rows)} 筆，
                  {formatMoney(summary.anonymous_amount)}
                </dd>
              </div>
            </dl>
            {/* 兩格算的清冊不同，不說明會像算錯（LK-288）；算法見 server/orgs/donor_rules.py 的 individual_donations */}
            <p className="mt-3 border-t border-ink-100 pt-3 text-xs text-ink-600">
              勸募清冊合計只算衛福部公益勸募活動的清冊；個人捐款另外算進組織公開的年度捐贈清冊，所以可能比勸募清冊合計大。
            </p>
          </Card>
        </section>
      ) : (
        individual && (
          <section>
            <SectionTitle>個人捐款</SectionTitle>
            <Card>
              <p className="text-sm font-semibold tabular-nums">
                {formatNumber(individual.count)} 人次，合計 {formatMoney(individual.amount)}
              </p>
              <p className="mt-1 text-xs text-ink-600">數字來自勸募活動的清冊與組織公開的年度捐贈清冊。個人捐款人的姓名不公開。</p>
            </Card>
          </section>
        )
      )}
    </>
  );
}

const FIN_COLUMNS = [
  { key: "total_revenue", label: "總收入" },
  { key: "contributions", label: "捐款收入" },
  { key: "government_grants", label: "政府補助" },
  { key: "total_expenses", label: "總支出" },
  { key: "program_expense_ratio", label: "業務支出占比" },
  { key: "net_assets", label: "年底淨資產" },
] as const;

type Financial = OrgDetail["financials"][number];

/** 一格財務數字：占比加 %、其餘千分位，沒有的顯示「—」。桌機表格與手機卡片共用，確保數字口徑一致 */
function finCell(f: Financial, c: (typeof FIN_COLUMNS)[number]) {
  const v = f[c.key];
  return v === null ? "—" : c.key === "program_expense_ratio" ? `${v}%` : formatNumber(v);
}

/** 年度格：年度數字＋「原始報告」連結＋影像辨識／AI 讀取標。桌機表格的年度欄與手機卡片的卡頭共用 */
function FinYearCell({ f }: { f: Financial }) {
  return (
    <>
      {f.year}
      {f.document_url && (
        <span className="block text-xs">
          <TextLink href={f.document_url}>原始報告</TextLink>
        </span>
      )}
      {f.method === "ocr" && <span className="mt-0.5 inline-block rounded bg-ink-100 px-1.5 text-xs text-ink-700">影像辨識</span>}
      {f.method === "ai" && <span className="mt-0.5 inline-block rounded bg-ink-100 px-1.5 text-xs text-ink-700">AI 讀取</span>}
    </>
  );
}

/** 財務與年報（LK-17）：組織在官網、主管機關或募款平台（LK-270）公開的報告；數字由程式或 AI 讀出、自動對帳後直接上架（LK-61） */
function FinanceTab({ org }: { org: OrgDetail }) {
  const years = [...org.financials].sort((a, b) => b.year - a.year);
  const lists = org.annual_donor_lists ?? [];
  const docYears = [...new Set([...org.documents, ...lists].map((d) => d.year))].sort((a, b) => b - a);
  const hasDocs = org.documents.length > 0 || lists.length > 0;
  const spending = org.spending ?? [];
  const income = latestIncomeYear(years);

  if (years.length === 0 && !hasDocs && spending.length === 0) {
    return (
      <EmptyState title="還沒有收錄到這個組織公開的財務報告">
        {org.website ? "我們會定期到組織官網找年報與財務報告。" : "目前沒有可以自動收錄的官網。"}
      </EmptyState>
    );
  }

  return (
    <div className="space-y-6">
      <section>
        <SectionTitle help="/guides/read-financial-reports#spending">每 100 元花在哪</SectionTitle>
        {spending.length === 0 ? (
          <EmptyState title="尚無資料">公開的財報或勸募結案報告裡，還沒有讀到可以分類的支出。</EmptyState>
        ) : (
          <Card>
            <SpendingBar years={spending} />
          </Card>
        )}
      </section>

      {income && (
        <section>
          <SectionTitle>收入從哪裡來</SectionTitle>
          <IncomeSources f={income} />
        </section>
      )}

      {(years.length > 0 || hasDocs) && (
      <section>
        <SectionTitle>收入、支出與淨資產</SectionTitle>
        {years.length === 0 ? (
          <EmptyState title="報告裡的數字還沒整理上架">下方可以先看組織公開的原始報告。</EmptyState>
        ) : (
          <div className="space-y-3">
            {years.length >= 2 && (
              <Card>
                <FinancialChart
                  rows={years.map((f) => ({ year: f.year, revenue: f.total_revenue, expenses: f.total_expenses, netAssets: f.net_assets }))}
                />
              </Card>
            )}
            {/* 桌機（md 以上）維持原本的歷年表格，外觀不變 */}
            <Card className="hidden overflow-x-auto p-0! sm:p-0! md:block">
              <table className="w-full text-sm">
                <thead className="bg-ink-50 text-ink-700">
                  <tr>
                    <th scope="col" className="sticky left-0 bg-ink-50 px-2.5 py-2 text-left font-medium whitespace-nowrap">年度</th>
                    {FIN_COLUMNS.map((c) => (
                      <th key={c.key} scope="col" className="px-2.5 py-2 text-right font-medium whitespace-nowrap">{c.label}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-ink-100 tabular-nums">
                  {years.map((f) => (
                    <tr key={f.year}>
                      <td className="sticky left-0 bg-white px-2.5 py-2 whitespace-nowrap">
                        <FinYearCell f={f} />
                      </td>
                      {FIN_COLUMNS.map((c) => (
                        <td key={c.key} className="px-2.5 py-2 text-right align-top whitespace-nowrap">
                          {finCell(f, c)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
            {/* 手機（md 以下）：一年一張卡，六欄全保留、不用左右滑就讀得到每年數字 */}
            <div className="space-y-3 md:hidden">
              {years.map((f) => (
                <Card key={f.year}>
                  <div className="border-b border-ink-100 pb-2 font-num text-base font-semibold tabular-nums text-ink-900">
                    <FinYearCell f={f} />
                  </div>
                  <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5 text-sm tabular-nums">
                    {FIN_COLUMNS.map((c) => (
                      <div key={c.key}>
                        <dt className="text-ink-600">{c.label}</dt>
                        <dd className="font-num text-ink-900">{finCell(f, c)}</dd>
                      </div>
                    ))}
                  </dl>
                </Card>
              ))}
            </div>
            <ul className="space-y-1">
              {years.map((f) => (
                <li key={f.year}>
                  <FinancialSourceLine f={f} />
                </li>
              ))}
            </ul>
            <p className="text-xs text-ink-600">金額單位：元。業務支出占比＝業務（服務）支出 ÷ 總支出。報告沒有列的項目顯示「—」。
              {years.some((f) => f.method === "ocr" || f.method === "ai") &&
                "標「影像辨識」「AI 讀取」的年度是程式從報告讀出、自動對帳過的數字，沒有人工核對，可能有誤，請以原始報告為準。"}
            </p>
          </div>
        )}
      </section>
      )}

      {hasDocs && (
        <section>
          <SectionTitle>公開的報告</SectionTitle>
          <Card className="p-0 sm:p-0">
            <ul className="divide-y divide-ink-100">
              {docYears.map((y) => (
                <li key={y} className="flex flex-col gap-1 px-4 py-3 text-sm sm:flex-row sm:gap-4">
                  <span className="w-16 shrink-0 font-semibold tabular-nums text-ink-700">{y} 年</span>
                  <ul className="min-w-0 flex-1 space-y-1">
                    <DocumentItems docs={org.documents.filter((d) => d.year === y)} />
                    {lists
                      .filter((d) => d.year === y)
                      .map((d) => (
                        <li key={d.url} className="flex flex-wrap items-baseline gap-x-2 break-words">
                          <span className="rounded bg-ink-100 px-1.5 text-xs text-ink-700">
                            {d.direction_label}捐贈名單
                          </span>
                          <TextLink href={d.url}>{d.title}</TextLink>
                          {d.scanned && (
                            <span className="rounded bg-ink-100 px-1.5 text-xs text-ink-700">掃描檔，尚未讀取</span>
                          )}
                        </li>
                      ))}
                  </ul>
                </li>
              ))}
            </ul>
          </Card>
        </section>
      )}
    </div>
  );
}

function ProjectsTab({ org }: { org: OrgDetail }) {
  if (org.projects.length === 0) {
    return (
      <EmptyState title="近 5 年沒有收錄到捐款專案">
        這個組織可能近年沒有經許可的勸募活動，或專案資料尚未整理上架。
      </EmptyState>
    );
  }
  return (
    <ul className="space-y-3">
      <HashHighlight />
      {org.projects.map((p) => (
        <li
          key={p.id}
          id={p.external_id ? `p-${p.external_id}` : undefined}
          className="scroll-mt-24 rounded-2xl data-highlight:ring-2 data-highlight:ring-brand-600 data-highlight:ring-offset-2"
        >
          {p.channel === "crowdfunding" ? (
            <CrowdfundingCard p={p} />
          ) : (
            <Card>
              {p.authority && (
                <p className="mb-1 text-xs font-medium text-brand-700">{p.authority}核准</p>
              )}
              <h3 className="font-semibold break-words text-ink-900">
                {p.name}
              </h3>
              {p.category && (
                <p className="mt-1 text-xs text-ink-600">{p.category}</p>
              )}
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-4">
                <div>
                  <dt className="text-ink-600">預募金額</dt>
                  <dd className="tabular-nums">{formatMoney(p.target)}</dd>
                </div>
                <div>
                  <dt className="text-ink-600">實募金額</dt>
                  <dd className="tabular-nums">
                    {p.raised == null && p.authority ? "未提供" : formatMoney(p.raised)}
                  </dd>
                </div>
                <div>
                  <dt className="text-ink-600">成果備查</dt>
                  <FilingStatus filedOn={p.result_filed_on} done={p.result_done} late={p.result_late} dueOn={p.result_due_on} local={!!p.authority} />
                </div>
                <div>
                  <dt className="text-ink-600">結案備查</dt>
                  <FilingStatus filedOn={p.closed_filed_on} done={p.closed_done} late={p.closed_late} dueOn={p.closed_due_on} local={!!p.authority} />
                </div>
                {(p.start_date || p.end_date) && (
                  <div className="col-span-2">
                    <dt className="text-ink-600">活動期間</dt>
                    <dd className="tabular-nums">
                      {formatRocDate(p.start_date)} ～{" "}
                      {formatRocDate(p.end_date)}
                    </dd>
                  </div>
                )}
                {p.region && (
                  <div className="col-span-2">
                    <dt className="text-ink-600">活動地區</dt>
                    <dd>{p.region}</dd>
                  </div>
                )}
                {p.permit_no && (
                  <div className="col-span-2">
                    <dt className="text-ink-600">許可文號</dt>
                    <dd className="break-words">{p.permit_no}</dd>
                  </div>
                )}
              </dl>
              {p.description && (
                <p className="mt-3 text-sm whitespace-pre-line text-ink-800">
                  {p.description}
                </p>
              )}
              {p.authority && p.raised == null && (
                <p className="mt-3 text-xs text-ink-600">
                  社會局的許可案件表還沒寫實募金額，所以顯示「未提供」，也不算進近 5 年公開募款。
                </p>
              )}
              <p className="mt-3">
                <SourceNote name={p.source_name} url={p.source_url} />
              </p>
            </Card>
          )}
        </li>
      ))}
    </ul>
  );
}

/** 群眾集資專案（LK-15）：沒有許可文號與備查，金額是平台的即時數字；定期定額是每月的，不跟一次性的相加。 */
function CrowdfundingCard({ p }: { p: Project }) {
  const monthly = p.monthly_raised != null;
  return (
    <Card>
      <p className="text-xs font-medium text-brand-700">群眾集資・挖貝</p>
      <h3 className="mt-1 font-semibold break-words text-ink-900">{p.name}</h3>
      {p.category && <p className="mt-1 text-xs text-ink-600">{p.category}</p>}
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-4">
        {p.target != null && (
          <div>
            <dt className="text-ink-600">目標金額</dt>
            <dd className="tabular-nums">{formatMoney(p.target)}</dd>
          </div>
        )}
        <div>
          <dt className="text-ink-600">{monthly ? "單次贊助" : "已募集"}</dt>
          <dd className="tabular-nums">{formatMoney(p.raised)}</dd>
        </div>
        {monthly && (
          <div>
            <dt className="text-ink-600">定期定額</dt>
            <dd className="tabular-nums">
              {formatMoney(p.monthly_raised)} / 月
            </dd>
          </div>
        )}
        <div>
          <dt className="text-ink-600">參與人次</dt>
          <dd className="tabular-nums">
            {p.backers != null ? formatNumber(p.backers) : "—"}
          </dd>
        </div>
        <div className="col-span-2">
          <dt className="text-ink-600">集資期間</dt>
          <dd className="tabular-nums">
            {formatRocDate(p.start_date)} ～{" "}
            {p.end_date ? formatRocDate(p.end_date) : "長期集資"}
          </dd>
        </div>
      </dl>
      <p className="mt-3 text-xs text-ink-600">
        金額為挖貝頁面顯示的即時數字；當年度的公益勸募還沒申報時，會計入近 5 年公開募款。
      </p>
      <p className="mt-2">
        <SourceNote name={p.source_name} url={p.source_url} />
      </p>
    </Card>
  );
}

/** 政府補助（LK-19）：依年度分組，組內金額大的在前；附設單位的補助標出是哪個單位。 */
function GrantsTab({ grants }: { grants: Grant[] }) {
  if (grants.length === 0) {
    return (
      <EmptyState title="近 5 年沒有收錄到政府補助">
        目前收錄{GRANT_AGENCIES}公開的補助名單；名單上的名稱要跟組織登記名稱相同才對得到。
      </EmptyState>
    );
  }
  const years = [...new Set(grants.map((g) => g.year))].sort((a, b) => b - a);
  const total = (ys: Grant[]) => ys.reduce((sum, g) => sum + g.amount, 0);
  return (
    <div className="space-y-6">
      {years.map((year) => {
        const rows = grants.filter((g) => g.year === year);
        const quarter = Math.max(...rows.map((g) => g.quarter));
        return (
          <section key={year} aria-labelledby={`grants-${year}`}>
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-ink-200 pb-2">
              <h3 id={`grants-${year}`} className="font-semibold text-ink-900">
                民國 {year} 年
                {quarter < 4 && (
                  <span className="ml-1 text-sm font-normal text-ink-600">
                    （截至第 {quarter} 季）
                  </span>
                )}
              </h3>
              <p className="font-num text-sm font-semibold tabular-nums text-ink-900">
                {formatNumber(rows.length)} 筆・{formatMoney(total(rows))}
              </p>
            </div>
            <ul className="divide-y divide-ink-100">
              {rows.map((g) => (
                <li
                  key={g.id}
                  className="flex items-start justify-between gap-4 py-3"
                >
                  <div className="min-w-0">
                    <p className="break-words text-ink-900">{g.purpose}</p>
                    <p className="mt-1 text-xs text-ink-600">
                      {g.agency}
                      {g.approved_on && (
                        <>・核准 {formatRocDate(g.approved_on)}</>
                      )}
                      {g.facility && <>・附設單位：{g.facility}</>}
                    </p>
                  </div>
                  <p className="shrink-0 font-num text-sm font-semibold tabular-nums text-ink-900">
                    {formatMoney(g.amount)}
                  </p>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
      <ul className="space-y-1">
        {[
          ...new Map(
            grants.map((g) => [g.source_name, g.source_url]),
          ).entries(),
        ].map(([name, url]) => (
          <li key={name}>
            <SourceNote name={name} url={url} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function PenaltiesTab({ org }: { org: OrgDetail }) {
  const cases = org.control_yuan_cases ?? [];
  if (!cases.length) return <PenaltyList org={org} />;
  // 監察院案件（LK-173）：放在裁罰列表下方、用分隔線與自己的標題隔開，不算裁罰
  return (
    <div className="space-y-8">
      <PenaltyList org={org} />
      <ControlYuanSection cases={cases} />
    </div>
  );
}

function PenaltyList({ org }: { org: OrgDetail }) {
  if (org.penalties.length === 0) {
    return (
      // LK-183：查不到不等於沒有，寫出查了哪些來源
      <EmptyState title={noPenaltyText(false)}>
        刑事案件、法院判決與本站沒有收錄的機關公告不在內。<TextLink href={PENALTY_SOURCES_HREF}>查了哪些來源</TextLink>
      </EmptyState>
    );
  }
  // LK-57：重大（不限年份）在前、近 5 年的一般在後；輕微與更早的一般收進「其他紀錄」。後端排好新到舊，這裡只分組
  const shown = org.penalties.filter((p) => p.shown);
  const ordered = [...shown.filter((p) => p.level === "major"), ...shown.filter((p) => p.level !== "major")];
  const others = org.penalties.filter((p) => !p.shown);
  return (
    <div className="space-y-4">
      <p className="text-sm text-ink-700">
        紀錄分成重大、一般、輕微三級；輕微的與更早的一般紀錄收在最下面的「其他紀錄」。
        <Link href={PENALTY_LEVELS_HREF} className="ml-1 text-brand-800 underline underline-offset-2 hover:text-brand-950">
          怎麼分級
        </Link>
      </p>
      {/* LK-158：處分可能還在救濟中或已撤銷，旁邊就寫、並給被收錄的組織回報入口 */}
      <PenaltyNote ubn={org.ubn} />
      {ordered.length > 0 ? (
        <ul className="space-y-3">
          {ordered.map((p) => (
            <li key={p.id}>
              <PenaltyCard p={p} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="surface px-4 py-3 font-medium text-ink-900">{noPenaltyText(true)}</p>
      )}
      {others.length > 0 && (
        <details className="group/others surface px-4 py-3">
          <summary className="cursor-pointer font-medium text-brand-800 underline underline-offset-2">
            其他紀錄 {formatNumber(others.length)} 筆
            <span className="ml-1 text-sm font-normal text-ink-600 no-underline">（輕微、超過 5 年的一般）</span>
          </summary>
          <ul className="mt-3 space-y-3">
            {others.map((p) => (
              <li key={p.id}>
                <PenaltyCard p={p} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

const PENALTY_BORDER = { major: "border-l-red-700", general: "border-l-red-500", minor: "border-l-ink-300" } as const;

function PenaltyCard({ p }: { p: Penalty }) {
  return (
    <Card className={`border-l-4 ${PENALTY_BORDER[p.level]}`}>
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <PenaltyLevelTag level={p.level} />
        <span className="inline-flex items-center rounded-full bg-ink-100 px-2 py-0.5 text-xs font-medium text-ink-800 ring-1 ring-inset ring-ink-500/30">
          {PENALTY_CATEGORIES[p.category]}
        </span>
        <span className={`text-sm font-semibold tabular-nums ${p.level === "minor" ? "text-ink-700" : "text-red-900"}`}>
          處分日期 {formatRocDate(p.decided_on)}
        </span>
      </p>
      {p.level === "major" && p.level_note && (
        <p className="mt-2 font-semibold break-words text-red-800">狀況：{p.level_note}</p>
      )}
      <p className="mt-2 break-words text-ink-900">{p.content}</p>
      {p.fine_text && <p className="mt-2 text-sm font-medium text-ink-800">{p.fine_text}</p>}
      {(p.authority || p.document_no) && (
        <p className="mt-2 text-xs break-words text-ink-600">
          {p.authority && <>處分機關：{p.authority}</>}
          {p.authority && p.document_no && "　"}
          {p.document_no && <>文號：{p.document_no}</>}
        </p>
      )}
      {p.reason && (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-brand-800 underline underline-offset-2">處分理由</summary>
          <p className="mt-1 whitespace-pre-line text-ink-800">{p.reason}</p>
        </details>
      )}
      <p className="mt-3">
        <SourceNote name={p.source_name} url={p.source_url} />
      </p>
    </Card>
  );
}

/** 監察院案件（LK-173）：主詞是監察院、對象是主管機關（被糾正機關），組織是事件發生地。 */
function ControlYuanSection({ cases }: { cases: ControlYuanCase[] }) {
  return (
    <section aria-labelledby="control-yuan-title" className="space-y-3 border-t border-ink-200 pt-6">
      <SectionHeading id="control-yuan-title">監察院案件</SectionHeading>
      <p className="text-sm text-ink-700">
        監察院就這間機構發生的事件糾正或調查主管機關。糾正對象是主管機關，不等於法院認定機構違法；不算裁罰，也不影響上面的分級。
      </p>
      <ul className="space-y-3">
        {cases.map((c) => (
          <li key={c.id}>
            <ControlYuanCard c={c} />
          </li>
        ))}
      </ul>
    </section>
  );
}

const TAG = "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset";

function ControlYuanCard({ c }: { c: ControlYuanCase }) {
  const subject =
    c.case_type === "correction"
      ? "監察院就這間機構發生的事件，糾正主管機關"
      : c.case_type === "impeachment"
        ? "監察院就這間機構發生的事件提案彈劾"
        : "監察院調查報告寫到這間機構";
  return (
    <Card className="border-l-4 border-l-ink-300">
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className={`${TAG} bg-ink-100 text-ink-800 ring-ink-500/30`}>{c.case_type_label}</span>
        <span className={`${TAG} bg-ink-100 text-ink-800 ring-ink-500/30`}>{c.event_category_label}</span>
        {c.mention === "body" && (
          <span className={`${TAG} bg-white text-ink-700 ring-ink-300`}>調查報告提及</span>
        )}
        <span className="text-sm font-semibold text-ink-800 tabular-nums">審議日期 {formatRocDate(c.decided_on)}</span>
      </p>
      <p className="mt-2 font-medium break-words text-ink-900">{subject}</p>
      <dl className="mt-2 grid gap-x-4 gap-y-1 text-sm text-ink-700 md:grid-cols-[auto_1fr]">
        <dt className="text-ink-600">案號</dt>
        <dd className="tabular-nums">{c.case_no}</dd>
        {c.respondent && (
          <>
            <dt className="text-ink-600">被糾正機關</dt>
            <dd className="break-words">{c.respondent}</dd>
          </>
        )}
        {c.facility_name && (
          <>
            <dt className="text-ink-600">案文寫的機構</dt>
            <dd className="break-words">{c.facility_name}</dd>
          </>
        )}
      </dl>
      {(c.pdf_url || c.page_url) && (
        <p className="mt-3 text-xs text-ink-600">
          來源：<TextLink href={c.pdf_url || c.page_url}>監察院{c.case_type_label}案文（原文）</TextLink>
        </p>
      )}
    </Card>
  );
}

export function OrgDetailSkeleton() {
  return <PageLoader />;
}

/** 成果／結案備查一格（LK-43）：有日期寫日期；活動頁看得到已備查寫「已備查」；還沒備查寫期限，過了期限標紅字「逾期未備查」。
 * 逾期才補交的加註「逾期」。期限是公益勸募條例的法定期限（成果＝期滿後 30 日，結案＝財物用完後 30 日）。 */
/** local：地方核准的勸募（LK-170）只有社會局表上的備查文號，沒寫不代表沒備查，顯示「未提供」 */
function FilingStatus({ filedOn, done, late, dueOn, local = false }: { filedOn: string | null; done: boolean | null; late: boolean; dueOn: string | null; local?: boolean }) {
  const lateNote = late ? <span className="ml-1 text-xs text-ink-600">（逾期）</span> : null;
  if (filedOn || done) {
    return (
      <dd className="tabular-nums">
        {filedOn ? formatRocDate(filedOn) : "已備查"}
        {lateNote}
      </dd>
    );
  }
  if (dueOn) {
    const overdue = new Date(dueOn) < new Date(new Date().toDateString());
    return (
      <dd className="tabular-nums">
        {overdue ? (
          <span className="font-medium text-red-700">逾期未備查</span>
        ) : (
          <>還沒到期</>
        )}
        <span className="block text-xs text-ink-600">期限 {formatRocDate(dueOn)}</span>
      </dd>
    );
  }
  if (local && done === false) {
    // LK-296：地方社會局的年度表明寫「未報送」
    return <dd className="font-medium text-red-700">未報送（社會局表列）</dd>;
  }
  return <dd className="tabular-nums">{local ? "未提供" : "尚未備查"}</dd>;
}


/** 達成率：數字＋一條小進度條（滿 100% 換綠色，超過的部分不畫出框） */
function AchievementRate({ rate }: { rate: number }) {
  const full = rate >= 100;
  return (
    <span className="inline-flex items-center justify-end gap-2">
      <span aria-hidden className="hidden h-1.5 w-12 overflow-hidden rounded-full bg-ink-100 sm:block">
        <span
          style={{ width: `${Math.min(100, rate)}%` }}
          className={`animate-grow-x block h-full origin-left rounded-full ${full ? "bg-emerald-600" : "bg-brand-500"}`}
        />
      </span>
      <span className={full ? "font-semibold text-emerald-800" : ""}>{rate}%</span>
    </span>
  );
}

/** 頁首的組織名稱（LK-318）：手機把法人別拆成上面一行小字，名稱只在詞與詞之間換行；h1 的文字仍是完整全名 */
function OrgNameTitle({ name }: { name: string }) {
  const prefix = name.match(/^(?:財團|社團)法人(?=.)/)?.[0] ?? "";
  return (
    <>
      {prefix && <span className="max-md:block max-md:text-sm max-md:font-bold max-md:text-ink-600">{prefix}</span>}
      <Phrase text={name.slice(prefix.length)} />
    </>
  );
}

/** 頁尾接的指南（LK-318）：勸募許可、財報、裁罰的說明已經在各分頁裡連過，這裡放沒連過的 */
const NEXT_READS = ["check-before-donating", "foundation-vs-association", "donation-tax-deduction"];

const OVERVIEW_METRICS = 3;
const OVERVIEW_PROGRAMS = 2;
// 電腦版數字卡依張數撐滿整列（LK-318）；只有一張時不拉成整列寬
const METRIC_GRID = { 1: "md:grid-cols-[minmax(0,20rem)]", 2: "md:grid-cols-2", 3: "md:grid-cols-3" } as const;

/** 做了什麼的預覽：前幾個成果數字與服務計畫（中性灰卡，整列寬） */
function ImpactPreview({ org, index }: { org: OrgDetail; index: number }) {
  const metrics = org.impact?.metrics ?? [];
  const programs = org.impact?.programs ?? [];
  if (!metrics.length && !programs.length) return null;
  const shown = metrics.slice(0, OVERVIEW_METRICS);
  return (
    <HighlightCard
      tone="plain"
      icon="★"
      tag="做了什麼"
      wide
      index={index}
      title={programs.length ? `服務計畫 ${formatNumber(programs.length)} 個` : `官網公布的成果 ${formatNumber(metrics.length)} 項`}
      more={{ href: `/orgs/${org.ubn}?tab=impact`, label: "看所有成果與服務計畫" }}
    >
      <div className="space-y-4">
        {shown.length > 0 && (
          <ul className={`max-md:divide-y max-md:divide-ink-200 md:grid md:gap-3 ${METRIC_GRID[shown.length as 1 | 2 | 3]}`}>
            {shown.map((m) => (
              <li key={m.label} className="max-md:py-2.5 max-md:first:pt-0">
                <MetricCard m={m} row />
              </li>
            ))}
          </ul>
        )}
        {programs.length > 0 && (
          <ul className="grid gap-3 md:grid-cols-2">
            {programs.slice(0, OVERVIEW_PROGRAMS).map((p) => (
              <li key={p.name}>
                <p className="font-semibold text-ink-900">{p.name}</p>
                {p.description && <p className="mt-0.5 line-clamp-3 text-sm text-ink-700">{p.description}</p>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </HighlightCard>
  );
}

const SMALL_GRID = { 1: "", 2: "md:grid-cols-2", 3: "md:grid-cols-3" } as const;
type CardKind = "projects" | "finance" | "record" | "grants";

function KindCard({ kind, org, wide, index }: { kind: CardKind; org: OrgDetail; wide: boolean; index: number }) {
  if (kind === "projects") return <ProjectsCard org={org} wide={wide} index={index} />;
  if (kind === "finance") return <FinanceCard org={org} wide={wide} index={index} />;
  if (kind === "grants") return <GrantsCard org={org} wide={wide} index={index} />;
  return <RecordCard org={org} wide={wide} index={index} />;
}

/** 總覽（LK-104）：④ 主卡「錢從哪來」→ ⑤ 小卡（捐款專案、錢怎麼用、紀錄、政府補助）→ 做了什麼、新聞（有資料才出）
 * → 揭露檢核表 → 淺灰一列：層級補充、資料更新與回報、一句話重點（LK-79）→ 兒少安置機構評鑑（有資料才出，LK-174）→ 法院登記異動 */
function OverviewTab({ org }: { org: OrgDetail }) {
  const news = org.news ?? [];
  const newsGifts = org.news_gifts ?? [];
  const fundGifts = org.fund_gifts ?? [];
  const hasMoney = raisedByYear(org).some((r) => r.amount > 0);
  const hasFinance = org.documents.length > 0 || financeFigures(org.financials) !== null;
  const kinds: CardKind[] = [];
  if (org.projects.length) kinds.push("projects");
  if (hasFinance) kinds.push("finance");
  kinds.push("record");
  if (org.grants.length) kinds.push("grants");
  // 沒有募款資料：第一張有資料的卡升成主卡（整列寬）
  const promoted = hasMoney ? null : kinds[0];
  const small = kinds.filter((k) => k !== promoted);
  // 四張排成 2×2，不讓第四張自己占一整列（LK-318）
  const per = small.length === 4 ? 2 : 3;
  const rows: CardKind[][] = [];
  for (let i = 0; i < small.length; i += per) rows.push(small.slice(i, i + per));
  return (
    <div className="space-y-4">
      {hasMoney ? <MoneyCard org={org} index={0} /> : promoted && <KindCard kind={promoted} org={org} wide index={0} />}
      {rows.map((row, r) => (
        <div key={row.join()} className={`grid gap-4 ${SMALL_GRID[row.length as 1 | 2 | 3]}`}>
          {row.map((k, i) => (
            <KindCard key={k} kind={k} org={org} wide={false} index={1 + r * per + i} />
          ))}
        </div>
      ))}
      <ImpactPreview org={org} index={kinds.length + 1} />
      {news.length > 0 && <OrgNews news={news} />}
      {newsGifts.length > 0 && <OrgNewsGifts gifts={newsGifts} />}
      {fundGifts.length > 0 && <OrgFundGifts gifts={fundGifts} />}

      <DisclosureChecklist org={org} />
      <div className="grid gap-4 rounded-2xl bg-ink-100/70 p-4 sm:p-5 md:grid-cols-2">
        <LevelNotes org={org} />
        <div className="space-y-2 text-sm text-ink-700">
          <p>
            資料最後更新：民國 {formatRocDate(org.updated_at)}
            <span aria-hidden className="mx-1.5 text-ink-400">
              ·
            </span>
            <a href="#data-notice" className="text-brand-800 underline underline-offset-2">
              資料有誤？回報
            </a>
          </p>
          {/* 一句話講完這頁的重點（LK-79）：搜尋引擎與 AI 直接引用，文字要留在頁面裡 */}
          <p className="text-xs leading-relaxed text-pretty text-ink-600">{orgSummarySentence(org)}</p>
          <CiteCopy text={orgCitation(org, absoluteUrl(`/orgs/${org.ubn}`))} />
        </div>
      </div>
      <CareEvaluationsCard evals={org.care_evaluations ?? []} orgName={org.name} />
      <CourtRegistrationsCard regs={org.court_registrations} />
    </div>
  );
}
