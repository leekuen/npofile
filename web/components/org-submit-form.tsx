"use client";

import { useState, type FormEvent } from "react";
import { api } from "@/lib/client-api";
import { BusyLabel, DoneTick } from "./button-feedback";
import { useTurnstile } from "./turnstile";

/**
 * 組織工具包：「已經放上官網了？」（LK-106）。組織貼報告網址，系統先讀一遍放進審核佇列，管理員核准後上架、層級重算。
 * 不用登入；跟資料回報共用送出次數上限。
 */
const KINDS = [
  { value: "financial", label: "財務報告" },
  { value: "annual", label: "年報" },
  { value: "work", label: "工作／成果報告" },
] as const;
export type SubmitKind = (typeof KINDS)[number]["value"];

/** 本站收近 5 年的報告（同後端 orgs/period.py YEARS） */
const YEARS = 5;
const FIELD =
  "w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-sm focus:border-brand-600 focus:outline-none";

function isUrl(value: string) {
  try {
    const u = new URL(value);
    return u.protocol === "http:" || u.protocol === "https:";
  } catch {
    return false;
  }
}

export function OrgSubmitForm({ ubn, defaultKind = "work" }: { ubn: string; defaultKind?: SubmitKind }) {
  const latest = new Date().getFullYear() - 1911;
  const years = Array.from({ length: YEARS }, (_, i) => latest - i);
  const [url, setUrl] = useState("");
  const [kind, setKind] = useState<SubmitKind>(defaultKind);
  const [year, setYear] = useState(latest - 1);
  const [contact, setContact] = useState("");
  const [website, setWebsite] = useState(""); // 給機器人填的陷阱，畫面上藏起來
  const human = useTurnstile(); // LK-152
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);

  const trimmed = url.trim();
  const urlOk = isUrl(trimmed);
  const canSend = urlOk && !sending && human.ready;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSend) return;
    setSending(true);
    setError("");
    try {
      await api(`/api/orgs/${ubn}/submissions`, {
        method: "POST",
        body: { url: trimmed, kind, year, contact: contact.trim(), website, turnstile: human.token },
      });
      setSent(true);
      setUrl("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
      human.reset(); // token 只能用一次
    }
  }

  if (sent) {
    return (
      <div role="status" className="space-y-2 text-sm text-emerald-800">
        <p>
          <DoneTick />
          收到了。系統幾分鐘內會讀完這個網址，管理員確認後就會上架，層級跟著更新。
        </p>
        <button type="button" onClick={() => setSent(false)} className="text-brand-800 underline underline-offset-2">
          再送一份
        </button>
      </div>
    );
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <label className="block text-sm">
        <span className="mb-1 block font-medium text-ink-700">報告網址</span>
        <input
          type="url"
          inputMode="url"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          maxLength={1000}
          placeholder="https://… 報告 PDF，或放報告的那一頁"
          className={FIELD}
          aria-invalid={trimmed && !urlOk ? true : undefined}
        />
      </label>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="block text-sm">
          <span className="mb-1 block font-medium text-ink-700">種類</span>
          <select value={kind} onChange={(e) => setKind(e.target.value as SubmitKind)} className={FIELD}>
            {KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-sm">
          <span className="mb-1 block font-medium text-ink-700">年度</span>
          <select value={year} onChange={(e) => setYear(Number(e.target.value))} className={FIELD}>
            {years.map((y) => (
              <option key={y} value={y}>
                {y} 年度
              </option>
            ))}
          </select>
        </label>
      </div>
      <label className="block text-sm">
        <span className="mb-1 block font-medium text-ink-700">
          聯絡 Email <span className="font-normal text-ink-500">（選填，不會公開；有問題時聯絡你）</span>
        </span>
        <input
          type="email"
          value={contact}
          onChange={(e) => setContact(e.target.value)}
          maxLength={200}
          className={FIELD}
        />
      </label>
      <label aria-hidden className="hidden">
        網站
        <input tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
      </label>
      {human.widget}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-ink-500">
          {trimmed && !urlOk ? "請貼完整網址（https:// 開頭）" : "管理員確認後才會上架"}
        </span>
        <button
          type="submit"
          disabled={!canSend}
          className="rounded-xl bg-brand-400 px-4 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300 disabled:cursor-not-allowed disabled:bg-ink-300 disabled:text-ink-600"
        >
          {sending ? <BusyLabel>送出中…</BusyLabel> : "送出"}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-sm text-red-800">
          {error}
        </p>
      )}
    </form>
  );
}
