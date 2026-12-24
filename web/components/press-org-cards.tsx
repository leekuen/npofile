"use client";

import Link from "next/link";
import { type KeyboardEvent, useId, useRef, useState } from "react";

import { FIELD_PHOTOS } from "@/lib/field-about";
import type { OrgCardGroup, PressOrg } from "@/lib/press";

import { OrgAvatar } from "./org-avatar";

/** 新聞稿的組織卡片（LK-315）：選一個領域，下面的資料夾換成那個領域的組織。
 *  沒打開的領域只是藏起來，內容都在網頁原始碼裡，搜尋引擎讀得到。 */
export function PressOrgCards({ groups, orgs }: { groups: OrgCardGroup[]; orgs: PressOrg[] }) {
  const [active, setActive] = useState(0);
  const id = useId();
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);

  function onKey(e: KeyboardEvent) {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = (active + step + groups.length) % groups.length;
    setActive(next);
    tabs.current[next]?.focus();
  }

  return (
    <div className="py-2">
      <div role="tablist" aria-label="領域" onKeyDown={onKey} className="grid grid-cols-2 gap-2.5 md:grid-cols-4 md:gap-3">
        {groups.map((g, i) => (
          <button
            key={g.code}
            ref={(el) => {
              tabs.current[i] = el;
            }}
            type="button"
            role="tab"
            id={`${id}-tab-${g.code}`}
            aria-selected={i === active}
            aria-controls={`${id}-panel-${g.code}`}
            tabIndex={i === active ? 0 : -1}
            onClick={() => setActive(i)}
            className={`relative isolate flex h-18 cursor-pointer items-end overflow-hidden rounded-2xl rounded-tl-none bg-brand-900 px-3 pb-2 text-left font-display text-lg font-bold text-white transition-transform duration-200 hover:-translate-y-0.5 motion-reduce:transition-none md:h-28 md:px-3.5 md:pb-2.5 ${
              i === active ? "ring-4 ring-brand-600 ring-offset-2" : ""
            }`}
          >
            {/* eslint-disable-next-line @next/next/no-img-element -- 站內已縮好的領域照片，純裝飾 */}
            <img
              src={`/fields/${g.code}.jpg`}
              alt=""
              loading="lazy"
              decoding="async"
              style={{ objectPosition: FIELD_PHOTOS[g.code]?.pos }}
              className="absolute inset-0 -z-20 size-full object-cover opacity-75"
            />
            <span aria-hidden className="absolute inset-0 -z-10 bg-linear-to-t from-brand-900 to-brand-900/10" />
            {g.label}
          </button>
        ))}
      </div>

      {groups.map((g, i) => (
        <div
          key={g.code}
          role="tabpanel"
          id={`${id}-panel-${g.code}`}
          aria-labelledby={`${id}-tab-${g.code}`}
          hidden={i !== active}
          className="animate-rise mt-4"
        >
          <p className="inline-block rounded-t-2xl bg-brand-100 px-5 pt-2.5 pb-1 font-display text-lg font-bold text-brand-800">
            {g.label}：{g.tagline}
          </p>
          <ul className="grid gap-3.5 rounded-3xl rounded-tl-none bg-brand-100 p-3.5 md:grid-cols-3 md:p-5">
            {g.items.map((item) => {
              const org = orgs.find((o) => o.ubn === item.ubn);
              if (!org) return null;
              return (
                <li key={item.ubn} className="flex">
                  <Link
                    href={`/orgs/${org.ubn}`}
                    className="group flex w-full flex-col rounded-2xl rounded-tl-none bg-white p-4 transition duration-200 hover:-translate-y-1 hover:shadow-lg motion-reduce:transition-none"
                  >
                    <span className="font-display text-xl leading-snug font-bold text-balance text-brand-900">{item.question}</span>
                    <span className="mt-2 mb-4 text-[15px] text-ink-700">{item.intro}</span>
                    <span className="mt-auto flex flex-col items-start gap-2 border-t-2 border-dashed border-ink-200 pt-3.5">
                      <OrgAvatar name={org.name} field={g.code} logoUrl={org.logo_url} variant="tile" />
                      <span className="text-[15px] leading-snug font-bold text-ink-900">{org.name}</span>
                      <span className="text-sm text-brand-800 underline underline-offset-2 group-hover:text-brand-900">翻它的檔案</span>
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}
