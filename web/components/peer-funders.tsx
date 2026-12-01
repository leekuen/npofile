"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/client-api";
import { formatMoney, formatNumber, shortSourceName } from "@/lib/format";
import type { PeerFunder, PeerFunderRecords, PeerFunders as PeerFundersData } from "@/lib/types";

import { ErrorBox, Skeleton, TextLink } from "./ui";

// 每一組先列 10 個，其餘收在「再看 N 個」裡
const SHOWN = 10;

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
              <span className="ml-1 inline-block rounded bg-brand-50 px-1.5 text-xs text-brand-900 ring-1 ring-inset ring-brand-600/30">
                也資助本會
              </span>
            )}
            <span className="mt-0.5 block text-xs text-ink-600">
              {f.recent ? "近 3 年有資助" : "近 3 年沒有"}
              <span aria-hidden className="mx-1.5 text-ink-300">·</span>
              常見金額 {f.median_amount === null ? "—" : formatMoney(f.median_amount)}
            </span>
          </span>
          <span className="shrink-0 text-right">
            <span className="block font-num font-semibold tabular-nums text-ink-900">{formatNumber(f.org_count)} 家</span>
            <span className="block text-xs text-brand-800 group-open:hidden">看明細</span>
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

/** 同議題組織的資助者（LK-120）：「募款與捐款人」分頁最下面；資料不足時整段不出 */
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
        <ErrorBox title="同議題組織的資助者沒有載入">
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
    <section aria-labelledby="peer-funders-title">
      <h2 id="peer-funders-title" className="font-display text-xl font-bold text-ink-900">
        同議題組織的資助者
      </h2>
      <p className="mt-1 mb-3 text-sm text-ink-600">
        {field}領域另外 {formatNumber(data.peer_org_count)} 個組織，{data.since_roc_year} 年起被哪些企業、基金會與政府機關資助
      </p>
      <div className="space-y-5">
        {data.groups.map((g) => (
          <FunderGroup key={g.key} ubn={ubn} label={g.label} funders={g.funders} />
        ))}
      </div>
    </section>
  );
}
