"use client";

import { useId, useState } from "react";

import { CHECKLIST_ID } from "@/lib/disclosure-checklist";
import type { LevelCheck, LevelLayer, OrgDetail } from "@/lib/types";

import { PenaltyLevelTag } from "./penalty-level";
import { TextLink } from "./ui";

/** 卡片上用的短名稱；表格裡用後端給的完整名稱 */
const SHORT_LABEL: Record<string, string> = {
  active: "營運中",
  ubn: "統一編號",
  org_type: "團體類型",
  address: "地址",
  purpose: "宗旨或勸募用途",
  contact: "電話或官網",
  activity: "近年的活動",
  results_filed: "成果備查",
  financial_recent: "近年的財務報告",
  financial_consecutive: "連續 3 年財報",
  report: "年報或成果報告",
};

// 官網讀不到時（LK-146），這幾項沒找到要多一行提示：本站沒找到不等於組織沒公開
const SITE_REPORT_CHECKS = new Set(["financial_recent", "report"]);
const SITE_NOTE: Record<string, string> = {
  blocked: "這個組織的官網擋自動讀取，本站讀不到；組織可以到",
  unreachable: "本站最近連不上這個組織的官網，讀不到報告；組織可以到",
};

// 沒達到時，點過去看得到相關資料的分頁（跟右欄層級卡同一套）
const CHECK_TAB: Record<string, string> = {
  results_filed: "projects",
  financial_recent: "finance",
  financial_consecutive: "finance",
  report: "finance",
};

/** 四點：這一層的檢核項目公開了幾項（LK-91〈需求細節〉四點規則）。只講公開程度，不是好壞 */
export function dotCount(met: number, total: number) {
  if (total <= 0 || met <= 0) return 0;
  if (met >= total) return 4;
  if (met * 4 >= total * 3) return 3;
  if (met * 2 >= total) return 2;
  return 1;
}

const DOT_WORDS = ["沒找到", "少部分", "約一半", "大部分", "齊全"];

function Dots({ n, className = "" }: { n: number; className?: string }) {
  return (
    <span aria-hidden className={`inline-flex gap-0.5 ${className}`}>
      {[0, 1, 2, 3].map((i) => (
        <span
          key={i}
          className={`h-2 w-2 rounded-full ${i < n ? "bg-brand-600" : "bg-transparent ring-1 ring-inset ring-ink-300"}`}
        />
      ))}
    </span>
  );
}

function layerDots(layer: LevelLayer) {
  const met = layer.checks.filter((c) => c.met).length;
  return { met, total: layer.checks.length, dots: dotCount(met, layer.checks.length) };
}

function Mark({ met }: { met: boolean }) {
  return (
    <>
      <span aria-hidden className={`w-4 shrink-0 text-center font-bold ${met ? "text-emerald-700" : "text-ink-400"}`}>
        {met ? "✓" : "○"}
      </span>
      <span className="sr-only">{met ? "已公開：" : "本站沒找到："}</span>
    </>
  );
}

const CARD =
  "flex h-full w-full flex-col rounded-xl p-3 text-left text-sm ring-1 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600";

/** 一行檢核：狀態、名稱與值；展開看為什麼重要和來源年度 */
function CheckRow({ check, ubn, siteUnreadable }: { check: LevelCheck; ubn: string; siteUnreadable: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  // 有補充說明（例如「已備查 4／4」）就拿它當值，沒有才寫年度
  const hintAsValue = check.met && Boolean(check.hint);
  const value = !check.met ? "本站沒找到" : check.hint || (check.year ? `民國 ${check.year} 年度` : "已公開");
  const tab = !check.met ? CHECK_TAB[check.key] : undefined;
  const siteNote = !check.met && SITE_REPORT_CHECKS.has(check.key) ? SITE_NOTE[siteUnreadable] : undefined;
  return (
    <li className="border-t border-ink-100 py-3 first:border-t-0">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((v) => !v)}
        className="flex min-h-11 w-full items-start gap-1.5 text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600"
      >
        <Mark met={check.met} />
        <span className="min-w-0 flex-1">
          <span className="text-ink-900">{check.label}：</span>
          <span className={check.met ? "font-semibold text-ink-900" : "font-semibold text-ink-600"}>{value}</span>
          {check.hint && !hintAsValue && <span className="block text-xs text-ink-600">{check.hint}</span>}
        </span>
        <span aria-hidden className="w-5 shrink-0 text-center text-lg leading-5 text-brand-800">
          {open ? "−" : "+"}
        </span>
        <span className="sr-only">{open ? "收起說明" : "看說明與來源"}</span>
      </button>
      {siteNote && (
        <p className="pl-5.5 text-xs text-ink-600">
          {siteNote}
          <TextLink href={`/orgs/${ubn}/kit#submit-report`}>組織工具包</TextLink>貼上報告網址。
        </p>
      )}
      <div id={id} hidden={!open} className="mt-1 space-y-1 pl-5.5 text-sm">
        {check.why && <p className="text-ink-700">{check.why}</p>}
        <p className="text-xs text-ink-600">
          來源：
          {check.source_name ? (
            check.source_url ? (
              <TextLink href={check.source_url}>{check.source_name}</TextLink>
            ) : (
              check.source_name
            )
          ) : (
            "本站收錄的公開資料裡沒有找到"
          )}
          {check.source_name && check.year ? `，民國 ${check.year} 年度` : ""}
          {tab && (
            <>
              {"　"}
              <TextLink href={`/orgs/${ubn}?tab=${tab}`} scroll={false}>
                看相關資料
              </TextLink>
            </>
          )}
        </p>
      </div>
    </li>
  );
}

/** 揭露檢核表（LK-91，參照 Charity Navigator 的 Beacon Report）：
 * 上排每層一張卡（四點＝公開了幾項）＋合規紀錄卡；點卡片，下面逐項列出狀態、值、說明與來源年度 */
export function DisclosureChecklist({ org }: { org: OrgDetail }) {
  const lv = org.levels;
  const firstGap = lv.layers.find((l) => !l.met) ?? lv.layers[lv.layers.length - 1];
  const [selected, setSelected] = useState<number | "penalty">(firstGap?.level ?? 1);
  // 手機（LK-310）：說明面板先收起，點了某一層（或「看逐項說明與來源」）才打開；電腦版一進來就打開，照舊
  const [touched, setTouched] = useState(false);
  const pick = (v: number | "penalty") => {
    setSelected(v);
    setTouched(true);
  };
  // 手機還沒點之前，預選的那一層不畫選取框（面板沒打開，框起來會讓人以為下面該有東西）
  const pickedCls = `bg-brand-50 ring-2 ring-brand-600${touched ? "" : " max-md:bg-white max-md:ring-1 max-md:ring-ink-200"}`;
  const panelId = useId();
  const major = org.penalty_major_count;
  const general = Math.max(0, org.penalty_count_5y - major);
  const layer = typeof selected === "number" ? lv.layers.find((l) => l.level === selected) : undefined;

  return (
    <section id={CHECKLIST_ID} aria-labelledby={`${CHECKLIST_ID}-title`} className="surface scroll-mt-24 p-4 sm:p-5">
      <h2 id={`${CHECKLIST_ID}-title`} className="font-display text-lg font-bold text-ink-900">
        揭露檢核表
      </h2>
      {/* 手機不出圖例：每張卡上已經寫了「全公開 6／6」這類字 */}
      <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-600 max-md:hidden">
        <span>四點表示這一層的項目公開了多少：</span>
        {[4, 3, 2, 1, 0].map((n) => (
          <span key={n} className="inline-flex items-center gap-1 whitespace-nowrap">
            <Dots n={n} />
            {DOT_WORDS[n]}
          </span>
        ))}
      </p>
      {!lv.active && <p className="mt-2 text-sm text-ink-700">{org.status_label}的組織不分層級，下面只列出公開了哪些資料。</p>}

      {/* 手機左右滑；寬一點就依欄寬排成多欄。relative：裡面 sr-only 的字才會被捲動框裁住，不撐寬整頁 */}
      <ul className="relative -mx-1 mt-3 flex snap-x gap-2 overflow-x-auto px-1 pb-1 sm:grid sm:grid-cols-[repeat(auto-fill,minmax(9.5rem,1fr))] sm:overflow-visible">
        {lv.layers.map((l) => {
          const d = layerDots(l);
          const on = selected === l.level;
          return (
            <li key={l.level} className="w-40 shrink-0 snap-start sm:w-auto">
              <button
                type="button"
                aria-pressed={on}
                aria-controls={panelId}
                onClick={() => pick(l.level)}
                className={`${CARD} ${on ? pickedCls : "bg-white ring-ink-200 hover:ring-brand-400"}`}
              >
                <span className="font-semibold text-ink-900">
                  {l.medal}　<span className="font-medium">{l.name}</span>
                </span>
                <span className="mt-1 flex items-center gap-1.5 text-xs text-ink-700">
                  <Dots n={d.dots} />
                  <span>
                    {DOT_WORDS[d.dots]} {d.met}／{d.total}
                  </span>
                </span>
                <ul className="mt-2 space-y-0.5 text-xs">
                  {l.checks.map((c) => (
                    <li key={c.key} className={`flex gap-1 ${c.met ? "text-ink-800" : "text-ink-500"}`}>
                      <Mark met={c.met} />
                      {SHORT_LABEL[c.key] ?? c.label}
                    </li>
                  ))}
                </ul>
              </button>
            </li>
          );
        })}
        <li className="w-40 shrink-0 snap-start sm:w-auto">
          <button
            type="button"
            aria-pressed={selected === "penalty"}
            aria-controls={panelId}
            onClick={() => pick("penalty")}
            className={`${CARD} ${selected === "penalty" ? pickedCls : "bg-white ring-ink-200 hover:ring-brand-400"}`}
          >
            <span className="font-semibold text-ink-900">合規紀錄</span>
            <span className="mt-1 text-xs text-ink-600">不影響層級</span>
            <span className={`mt-2 text-xs ${major + general > 0 ? "font-semibold text-red-800" : "text-ink-800"}`}>
              {major + general > 0 ? (
                <>
                  {major > 0 && <span className="block">重大 {major} 筆</span>}
                  {general > 0 && <span className="block">一般 {general} 筆</span>}
                </>
              ) : (
                "近 5 年沒有重大或一般行政裁罰"
              )}
            </span>
          </button>
        </li>
      </ul>

      {!touched && (
        <button
          type="button"
          aria-controls={panelId}
          aria-expanded={false}
          onClick={() => setTouched(true)}
          className="mt-2 inline-flex min-h-11 items-center text-sm font-medium text-brand-800 hover:text-brand-950 md:hidden"
        >
          看逐項說明與來源 ›
        </button>
      )}
      <div id={panelId} className={`mt-4 rounded-xl bg-ink-50/60 px-3 py-2 sm:px-4 ${touched ? "" : "max-md:hidden"}`}>
        {layer ? (
          <>
            <p className="pt-1 text-sm font-semibold text-ink-900">
              {layer.medal}　{layer.name}：公開 {layerDots(layer).met}／{layer.checks.length} 項
            </p>
            <ul className="mt-1">
              {layer.checks.map((c) => (
                <CheckRow key={c.key} check={c} ubn={org.ubn} siteUnreadable={org.site_unreadable ?? ""} />
              ))}
            </ul>
          </>
        ) : (
          <div className="space-y-2 py-2 text-sm">
            <p className="font-semibold text-ink-900">合規紀錄（受裁罰，不影響層級）</p>
            {major + general > 0 ? (
              <ul className="space-y-1">
                {major > 0 && (
                  <li className="flex items-center gap-2">
                    <PenaltyLevelTag level="major" /> {major} 筆（不論多久以前）
                  </li>
                )}
                {general > 0 && (
                  <li className="flex items-center gap-2">
                    <PenaltyLevelTag level="general" /> {general} 筆（近 5 年）
                  </li>
                )}
              </ul>
            ) : (
              <p className="text-ink-800">近 5 年沒有重大或一般行政裁罰。</p>
            )}
            <p>
              <TextLink href={`/orgs/${org.ubn}?tab=penalties`} scroll={false}>
                看受裁罰紀錄 ›
              </TextLink>
            </p>
          </div>
        )}
      </div>
    </section>
  );
}
