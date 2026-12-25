"use client";

import Link from "next/link";
import { useEffect, useMemo, useSyncExternalStore } from "react";

import { addRecent, readRecent, RECENT_KEY } from "@/lib/recent-orgs";

// 同一個分頁裡改了 localStorage 不會觸發 storage 事件，自己補一個
const CHANGED = "npofile:recent-orgs-changed";

function load(): string | null {
  try {
    return localStorage.getItem(RECENT_KEY);
  } catch {
    return null; // 無痕或封鎖儲存：當作沒看過
  }
}

function save(raw: string | null) {
  try {
    if (raw === null) localStorage.removeItem(RECENT_KEY);
    else localStorage.setItem(RECENT_KEY, raw);
  } catch {
    return;
  }
  window.dispatchEvent(new Event(CHANGED));
}

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(CHANGED, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(CHANGED, onChange);
  };
}

/** 放在組織頁：記下看過這個組織 */
export function RecentOrgRecorder({ ubn, name }: { ubn: string; name: string }) {
  useEffect(() => {
    save(JSON.stringify(addRecent(readRecent(load()), { ubn, name })));
  }, [ubn, name]);
  return null;
}

/** 首頁主視覺的「最近看過」（LK-318）：再回來的人接著看。沒看過任何組織就整塊不出現，第一次來的人畫面不變；手機只列 2 個 */
export function RecentOrgs() {
  const raw = useSyncExternalStore(subscribe, load, () => null);
  const orgs = useMemo(() => readRecent(raw), [raw]);
  if (orgs.length === 0) return null;
  return (
    <section aria-label="最近看過的組織" className="mt-4 max-w-[33rem]">
      <div className="flex items-center justify-between text-sm text-white/85">
        <p className="font-medium">最近看過</p>
        <button
          type="button"
          onClick={() => save(null)}
          className="-mr-3 inline-flex min-h-11 items-center px-3 text-white/75 underline-offset-2 hover:text-white hover:underline md:min-h-9"
        >
          清除
        </button>
      </div>
      <ul className="flex flex-wrap gap-2">
        {orgs.map((o) => (
          <li key={o.ubn} className="max-w-full min-w-0 max-md:nth-[n+3]:hidden">
            <Link
              href={`/orgs/${o.ubn}`}
              className="inline-flex min-h-11 max-w-full items-center rounded-full border border-white/25 px-4 text-[0.9375rem] font-medium text-white transition-colors hover:border-brand-400 hover:bg-white/10 md:min-h-9"
            >
              <span className="truncate">{o.name.replace(/^(?:財團|社團)法人(?=.)/, "")}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
