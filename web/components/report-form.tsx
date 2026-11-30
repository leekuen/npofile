"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { usePathname } from "next/navigation";
import { api } from "@/lib/client-api";

/** 資料有誤回報（LK-61）：資料直接上架、沒有人工逐筆核對，靠看到的人告訴我們。不用登入。 */
const KINDS = [
  { value: "wrong", label: "資料有錯" },
  { value: "ai", label: "AI 摘要或讀出的數字不對" },
  { value: "missing", label: "少了資料" },
  { value: "remove", label: "希望下架（例如個人資料）" },
  { value: "image", label: "圖片（標誌）有誤或希望移除" },
  { value: "other", label: "其他" },
] as const;

const MAX = 2000;

/** 頁面上別處的「申請移除」按鈕（LK-69）用這個事件打開表單並帶好內容 */
export const REPORT_EVENT = "npofile:report";
export type ReportPrefill = { kind: string; message: string };
const FIELD =
  "w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-sm focus:border-brand-600 focus:outline-none";

export function ReportForm({ ubn = "", initialKind }: { ubn?: string; initialKind?: string }) {
  const pathname = usePathname();
  const [kind, setKind] = useState<string>(initialKind ?? "wrong");
  const [message, setMessage] = useState("");
  const [contact, setContact] = useState("");
  const [website, setWebsite] = useState(""); // 給機器人填的陷阱，畫面上藏起來
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState<"" | "with-contact" | "anonymous">("");
  const formRef = useRef<HTMLFormElement>(null);
  const messageRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    function prefill(e: Event) {
      const { kind: k, message: m } = (e as CustomEvent<ReportPrefill>).detail;
      setKind(k);
      setMessage(m);
      setSent("");
      // 表單收在「回報這個組織的資料問題」裡：打開、捲過去、游標放在內容欄讓他補一句
      requestAnimationFrame(() => {
        const details = formRef.current?.closest("details");
        if (details) details.open = true;
        formRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
        messageRef.current?.focus({ preventScroll: true });
      });
    }
    window.addEventListener(REPORT_EVENT, prefill);
    return () => window.removeEventListener(REPORT_EVENT, prefill);
  }, []);
  const trimmed = message.trim();
  const canSend = trimmed.length >= 5 && !sending;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSend) return;
    setSending(true);
    setError("");
    try {
      await api("/api/reports", {
        method: "POST",
        body: { ubn, page_url: pathname, kind, message: trimmed, contact: contact.trim(), website },
      });
      setSent(contact.trim() ? "with-contact" : "anonymous");
      setMessage("");
      setContact("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
    }
  }

  if (sent) {
    return (
      <div role="status" className="space-y-2 text-sm text-emerald-800">
        <p>已收到，謝謝你。我們會對照原始來源修正{sent === "with-contact" ? "，需要時會聯絡你" : ""}。</p>
        <button type="button" onClick={() => setSent("")} className="text-brand-800 underline underline-offset-2">
          再回報一筆
        </button>
      </div>
    );
  }

  return (
    <form ref={formRef} onSubmit={submit} className="space-y-3">
      <label className="block text-sm">
        <span className="mb-1 block font-medium text-ink-700">問題類型</span>
        <select value={kind} onChange={(e) => setKind(e.target.value)} className={FIELD}>
          {KINDS.map((k) => (
            <option key={k.value} value={k.value}>
              {k.label}
            </option>
          ))}
        </select>
      </label>
      <label className="block text-sm">
        <span className="mb-1 block font-medium text-ink-700">哪裡有問題</span>
        <textarea
          ref={messageRef}
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          rows={3}
          maxLength={MAX}
          placeholder={
            kind === "image"
              ? "例：這不是本會的標誌／本會不同意使用標誌，請移除"
              : "例：113 年總收入多了一個零，原始報告寫 3,691 萬"
          }
          className={`field-sizing-content min-h-24 ${FIELD}`}
          aria-invalid={error ? true : undefined}
        />
      </label>
      <label className="block text-sm">
        <span className="mb-1 block font-medium text-ink-700">
          Email 或其他聯絡方式 <span className="font-normal text-ink-500">（選填，不會公開）</span>
        </span>
        <input value={contact} onChange={(e) => setContact(e.target.value)} maxLength={200} className={FIELD} />
      </label>
      <label aria-hidden className="hidden">
        網站
        <input tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
      </label>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-ink-500 tabular-nums">
          {trimmed.length < 5 ? "至少寫 5 個字，讓我們找得到是哪一筆" : `${trimmed.length} / ${MAX}`}
        </span>
        <button
          type="submit"
          disabled={!canSend}
          className="rounded-xl bg-brand-400 px-4 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300 disabled:cursor-not-allowed disabled:bg-ink-300 disabled:text-ink-600"
        >
          {sending ? "送出中…" : "送出回報"}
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
