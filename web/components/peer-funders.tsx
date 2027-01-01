"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useState } from "react";

import { api } from "@/lib/client-api";
import { formatMoney, formatNumber, shortSourceName } from "@/lib/format";
import { FUNDER_LIST_EDITION, FUNDER_LIST_NAME } from "@/lib/funder-list";
import type { PeerFunder, PeerFunderRecords, PeerFunders as PeerFundersData } from "@/lib/types";

import { ErrorBox, Skeleton, TextLink } from "./ui";

// 每一組先列 3 個，其餘收在「再看 N 個」裡（LK-140：這段是延伸參考，份量壓低）。
// 沒認領的人後端本來就只給前 3 個，其餘換成下面的解鎖卡（LK-255）；認領後企業與基金會給到前 10 個（LK-387）。
const SHOWN = 3;

function FunderName({ f }: { f: PeerFunder }) {
  // 政府機關沒有自己的頁面（票的邊界：不做機關頁），只寫名稱
  return f.donor_id ? <TextLink href={`/donors/${f.donor_id}`}>{f.name}</TextLink> : <>{f.name}</>;
}

function Records({ ubn, funder }: { ubn: string; funder: string }) {
  const [data, setData] = useState<PeerFunderRecords | null>(null);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  useEffect(() => {
    let cancelled = false;
    api<PeerFunderRecords>(`/api/orgs/${ubn}/peer-funders/records?funder=${encodeURIComponent(funder)}`)
      .then((r) => !cancelled && setData(r))
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [ubn, funder, reloadKey]);

  if (error) {
    return (
      <p className="text-sm text-red-800">
        {error}
        <button
          type="button"
          className="ml-2 min-h-11 font-medium text-brand-800 underline underline-offset-2"
          onClick={() => {
            setError("");
            setReloadKey((k) => k + 1);
          }}
        >
          再試一次
        </button>
      </p>
    );
  }
  if (!data) {
    return (
      <div className="space-y-2" aria-busy="true">
        <Skeleton className="h-4 w-2/3" />
        <Skeleton className="h-4 w-1/2" />
      </div>
    );
  }
  return (
    <>
      <p className="mb-2 text-xs font-semibold text-ink-600">收到這筆資助的組織（不含本會）</p>
      <ul className="space-y-3">
        {data.orgs.map((o) => (
          <li key={o.ubn}>
            {/* 手機（md 以下）連結點擊區撐到 44px；電腦版不變 */}
            <TextLink
              href={`/orgs/${o.ubn}?tab=donations`}
              className="break-words max-md:inline-flex max-md:min-h-11 max-md:items-center"
            >
              {o.name}
            </TextLink>
            <ul className="mt-1 space-y-0.5 text-xs text-ink-700 max-md:mt-0 max-md:space-y-0">
              {o.records.map((r, i) => (
                <li key={i} className="flex flex-wrap gap-x-2 max-md:items-center">
                  <span className="font-num tabular-nums">{r.year ? `${r.year} 年度` : "—"}</span>
                  <span className="font-num font-medium tabular-nums text-ink-900">
                    {r.amount_note || formatMoney(r.amount)}
                  </span>
                  {r.source_url ? (
                    <TextLink href={r.source_url} className="max-md:inline-flex max-md:min-h-11 max-md:items-center">
                      {shortSourceName(r.source_name) || "原始資料"}
                    </TextLink>
                  ) : (
                    <span>{shortSourceName(r.source_name)}</span>
                  )}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </>
  );
}

function FunderRow({ ubn, f, rank }: { ubn: string; f: PeerFunder; rank: number }) {
  const [open, setOpen] = useState(false);
  return (
    <li>
      <details onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} className="group">
        <summary className="flex min-h-11 cursor-pointer list-none items-start gap-x-3 px-4 py-2.5 text-sm hover:bg-ink-50">
          <span className="w-6 shrink-0 text-right font-semibold tabular-nums text-ink-500">{rank}</span>
          <span className="min-w-0 flex-1">
            <span className="break-words font-medium text-ink-900">
              <FunderName f={f} />
            </span>
            <span className="ml-2 inline-block rounded bg-ink-100 px-1.5 text-xs text-ink-700">{f.type_label}</span>
            {f.funded_self && (
              <span className="ml-1 inline-block rounded bg-emerald-50 px-1.5 text-xs text-emerald-800 ring-1 ring-inset ring-emerald-600/30">
                也資助本會
              </span>
            )}
            <span className="mt-0.5 block text-xs text-ink-600">
              {f.recent ? "近 3 年有資助其他組織" : "近 3 年沒有資助其他組織"}
              <span aria-hidden className="mx-1.5 text-ink-300">·</span>
              給其他組織常見一筆 {f.median_amount === null ? "—" : formatMoney(f.median_amount)}
            </span>
          </span>
          <span className="shrink-0 text-right">
            <span className="block font-num font-semibold tabular-nums text-ink-900">{formatNumber(f.org_count)} 個組織</span>
            <span className="block text-xs text-brand-800 group-open:hidden">看是哪些組織</span>
            <span className="hidden text-xs text-brand-800 group-open:block">收起</span>
          </span>
        </summary>
        <div className="border-t border-ink-100 bg-ink-50/60 px-4 py-3 sm:pl-13">
          {open && <Records ubn={ubn} funder={f.key} />}
        </div>
      </details>
    </li>
  );
}

function FunderGroup({ ubn, label, funders }: { ubn: string; label: string; funders: PeerFunder[] }) {
  const shown = funders.slice(0, SHOWN);
  const more = funders.slice(SHOWN);
  return (
    <div>
      <h3 className="mb-2 font-semibold text-ink-800">{label}</h3>
      <div className="surface overflow-hidden p-0">
        <div aria-hidden className="flex justify-between gap-3 border-b border-ink-100 px-4 py-1.5 text-xs text-ink-500">
          <span className="pl-9">資助者</span>
          <span>資助了幾個其他組織</span>
        </div>
        <ol className="divide-y divide-ink-100">
          {shown.map((f, i) => (
            <FunderRow key={f.key} ubn={ubn} f={f} rank={i + 1} />
          ))}
        </ol>
        {more.length > 0 && (
          <details className="group/more border-t border-ink-100">
            <summary className="flex min-h-11 cursor-pointer list-none items-center px-4 text-sm font-medium text-brand-800 hover:text-brand-950">
              <span className="group-open/more:hidden">再看 {more.length} 個</span>
              <span className="hidden group-open/more:inline">收起</span>
            </summary>
            <ol className="divide-y divide-ink-100 border-t border-ink-100">
              {more.map((f, i) => (
                <FunderRow key={f.key} ubn={ubn} f={f} rank={SHOWN + i + 1} />
              ))}
            </ol>
          </details>
        )}
      </div>
    </div>
  );
}

/** 沒認領的人看完前 3 名之後（LK-255）：還有幾家、認領後多看得到什麼 */
function UnlockCard({ ubn, locked }: { ubn: string; locked: { private: number; government: number } }) {
  const total = locked.private + locked.government;
  const parts = [
    locked.private > 0 && `企業與基金會 ${formatNumber(locked.private)} 家`,
    locked.government > 0 && `政府補助 ${formatNumber(locked.government)} 家`,
  ].filter(Boolean);
  return (
    <div className="surface flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5">
      <div className="min-w-0">
        <p className="font-semibold text-ink-900">
          還有 <span className="font-num tabular-nums">{formatNumber(total)}</span> 家資助者
          {parts.length > 0 && <span className="font-normal text-ink-700">（{parts.join("、")}）</span>}
        </p>
        <p className="mt-1 text-sm text-ink-700">認領這個組織頁後，可以看企業與基金會前 10 家、全部的政府補助機關，以及每一筆紀錄。</p>
      </div>
      <div className="shrink-0 sm:text-right">
        <Link
          href={`/orgs/${ubn}/manage?from=peer-funders`}
          data-track-unlock=""
          className="inline-flex min-h-11 items-center justify-center rounded-xl bg-brand-400 px-4 text-sm font-semibold text-brand-900 hover:bg-brand-300 max-sm:w-full"
        >
          認領這個組織頁
        </Link>
        <p className="mt-1.5 text-xs text-ink-600">只開放給這個組織的承辦人認領</p>
      </div>
    </div>
  );
}

/** 認領的組織看完前 10 家之後（LK-387）：想找更多企業就買名單。檔案是挑選過的，不能寫成買了就看得到剩下的全部 */
function MoreCompanies({ count }: { count: number }) {
  return (
    <div className="surface flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5">
      <div className="min-w-0">
        <p className="font-semibold text-ink-900">
          還有 <span className="font-num tabular-nums">{formatNumber(count)}</span> 家企業與基金會，想找更多贊助對象？
        </p>
        <p className="mt-1 text-sm text-ink-700">
          {FUNDER_LIST_NAME} {FUNDER_LIST_EDITION}：每個領域挑好 30 家優先開發的對象，附聯絡窗口，再加捐款金額前 200 大。檔案是挑選過的，不是上面的全部家數。
        </p>
      </div>
      <Link
        href="/funder-list"
        className="inline-flex min-h-11 shrink-0 items-center justify-center rounded-xl bg-brand-400 px-4 text-sm font-semibold text-brand-900 hover:bg-brand-300 max-sm:w-full"
      >
        看{FUNDER_LIST_NAME}
      </Link>
    </div>
  );
}

/** 同議題組織的資助者（LK-120；LK-140 改成延伸參考區）：「募款與捐款人」分頁最下面；資料不足時整段不出 */
export function PeerFunders({ ubn }: { ubn: string }) {
  const [data, setData] = useState<PeerFundersData | null | undefined>(undefined);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api<{ peer_funders: PeerFundersData | null }>(`/api/orgs/${ubn}/peer-funders`)
      .then((r) => !cancelled && setData(r.peer_funders))
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [ubn, reloadKey]);

  const retry = useCallback(() => {
    setError("");
    setData(undefined);
    setReloadKey((k) => k + 1);
  }, []);

  if (error) {
    return (
      <section>
        <ErrorBox title="其他同議題組織的資助者沒有載入">
          {error}
          <button type="button" onClick={retry} className="ml-2 min-h-11 font-medium underline underline-offset-2">
            再試一次
          </button>
        </ErrorBox>
      </section>
    );
  }
  if (data === undefined) {
    return (
      <section aria-busy="true" className="space-y-2">
        <Skeleton className="h-6 w-48" />
        <Skeleton className="h-24 w-full" />
      </section>
    );
  }
  if (data === null) return null;

  const field = data.field.parent_label ? `${data.field.label}（${data.field.parent_label}）` : data.field.label;
  return (
    // LK-140：延伸參考區——分隔線＋淡底框，和上面本會自己的捐款資料分開
    <section aria-labelledby="peer-funders-title" className="border-t border-ink-200 pt-8 max-md:pt-6">
      <div className="rounded-xl bg-ink-50 p-5 ring-1 ring-ink-200 ring-inset max-md:-mx-1 max-md:p-3">
        <span className="inline-block rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-900 ring-1 ring-amber-600/30 ring-inset">
          延伸參考 · 不是本會收到的捐款
        </span>
        <h2 id="peer-funders-title" className="mt-2 font-display text-xl font-bold text-ink-900">
          誰在資助其他{field}組織
          {data.tier !== "public" && (
            <span className="ml-2 inline-block rounded-full bg-emerald-50 px-2.5 py-0.5 align-middle font-sans text-xs font-semibold text-emerald-800 ring-1 ring-emerald-600/30 ring-inset">
              {data.tier === "claimed" ? "已認領" : "管理員：全部名單"}
            </span>
          )}
        </h2>
        <p className="mt-1 mb-4 text-sm text-ink-600">
          以下是另外 {formatNumber(data.peer_org_count)} 個{field}組織，{data.since_roc_year} 年起公開紀錄裡的資助者。金額是給那些組織的，不是給本會的；有資助本會的會另外標「也資助本會」。
        </p>
        <div className="space-y-5">
          {data.groups.map((g) => (
            <Fragment key={g.key}>
              <FunderGroup ubn={ubn} label={g.label} funders={g.funders} />
              {g.key === "private" && data.tier === "claimed" && data.locked && data.locked.private > 0 && (
                <MoreCompanies count={data.locked.private} />
              )}
            </Fragment>
          ))}
          {data.tier === "public" && data.locked && data.locked.private + data.locked.government > 0 && (
            <UnlockCard ubn={ubn} locked={data.locked} />
          )}
          {data.tier === "public" && data.locked && data.locked.private > 0 && (
            <Link
              href="/funder-list"
              className="group flex min-h-11 items-center justify-between gap-3 rounded-xl bg-brand-900 px-4 py-3 text-white"
            >
              <span>
                <span className="block font-bold">正在找企業贊助？</span>
                <span className="mt-0.5 block text-sm text-white/85">
                  {FUNDER_LIST_NAME} {FUNDER_LIST_EDITION}：各領域挑好 30 家優先開發的對象，附聯絡窗口
                </span>
              </span>
              <span aria-hidden className="shrink-0 font-bold text-brand-400 transition-transform group-hover:translate-x-1">→</span>
            </Link>
          )}
        </div>
      </div>
    </section>
  );
}
