"use client";

import { useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError } from "@/lib/client-api";
import { BusyLabel, DoneTick } from "./button-feedback";
import { useTurnstile } from "./turnstile";

/**
 * 捐款方或受贈方提供一筆捐贈（LK-149）。不用登入；送出後進後台待審核，管理員對照佐證核對後才上架。
 * 必填與選填只標一邊：照站上既有表單，只標「（選填）」。
 */
const ROLES = [
  { value: "donor", label: "捐款的企業或團體" },
  { value: "recipient", label: "收到捐款的組織" },
] as const;
const FORMS = [
  { value: "cash", label: "現金" },
  { value: "goods", label: "物資" },
  { value: "other", label: "服務或其他" },
] as const;

/** 本站只收近 5 年（同後端 orgs/period.py YEARS） */
const YEARS = 5;
const FIELD =
  "w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-sm focus:border-brand-600 focus:outline-none aria-[invalid=true]:border-red-700";

type Role = (typeof ROLES)[number]["value"];
type Form = (typeof FORMS)[number]["value"];

function isUrl(value: string) {
  try {
    const u = new URL(value);
    return u.protocol === "http:" || u.protocol === "https:";
  } catch {
    return false;
  }
}

const isUbn = (v: string) => v === "" || /^\d{8}$/.test(v);
const isEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v);

function Field({
  label,
  srPrefix,
  optional,
  error,
  children,
}: {
  label: string;
  /** 畫面上省略、但螢幕報讀要聽到的前綴（兩格都叫「統一編號」時分得出是誰的） */
  srPrefix?: string;
  optional?: string;
  error?: string;
  children: ReactNode;
}) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-medium text-ink-700">
        {srPrefix && <span className="sr-only">{srPrefix}</span>}
        {label}
        {optional && <span className="font-normal text-ink-500">（選填{optional === "選填" ? "" : `，${optional}`}）</span>}
      </span>
      {children}
      {error && <span className="mt-1 block text-xs text-red-800">{error}</span>}
    </label>
  );
}

export function DonationSubmitForm() {
  const latest = new Date().getFullYear() - 1911;
  const years = Array.from({ length: YEARS }, (_, i) => latest - i);
  const [role, setRole] = useState<Role | "">("");
  const [donorName, setDonorName] = useState("");
  const [donorUbn, setDonorUbn] = useState("");
  const [recipientName, setRecipientName] = useState("");
  const [recipientUbn, setRecipientUbn] = useState("");
  const [year, setYear] = useState(latest - 1);
  const [amount, setAmount] = useState("");
  const [form, setForm] = useState<Form>("cash");
  const [evidence, setEvidence] = useState("");
  const [note, setNote] = useState("");
  const [contact, setContact] = useState("");
  const [consent, setConsent] = useState(false);
  const [website, setWebsite] = useState(""); // 給機器人填的陷阱，畫面上藏起來
  const human = useTurnstile(); // LK-152
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [serverFields, setServerFields] = useState<Record<string, string[]>>({});
  const [sent, setSent] = useState(false);

  const amountDigits = amount.replace(/[,\s]/g, "");
  const local: Record<string, string> = {};
  if (donorUbn && !isUbn(donorUbn.trim())) local.donor_ubn = "統一編號是 8 位數字；不知道可以不填";
  if (recipientUbn && !isUbn(recipientUbn.trim())) local.recipient_ubn = "統一編號是 8 位數字；不知道可以不填";
  if (amountDigits && !/^[1-9]\d*$/.test(amountDigits)) local.amount = "請填數字（元）；金額沒公開就留空";
  if (evidence.trim() && !isUrl(evidence.trim())) local.evidence_url = "請貼完整網址（https:// 開頭）";
  if (contact.trim() && !isEmail(contact.trim())) local.contact = "Email 格式不對";
  const err = (k: string) => local[k] ?? serverFields[k]?.[0];

  const missing = [
    !role && "你的身分",
    !donorName.trim() && "捐款方名稱",
    !recipientName.trim() && "受贈組織名稱",
    !evidence.trim() && "佐證網址",
    !contact.trim() && "聯絡 Email",
    !consent && "確認勾選",
  ].filter(Boolean) as string[];
  const canSend = missing.length === 0 && Object.keys(local).length === 0 && !sending && human.ready;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSend) return;
    setSending(true);
    setError("");
    setServerFields({});
    try {
      await api("/api/donation-submissions", {
        method: "POST",
        body: {
          role,
          donor_name: donorName.trim(),
          donor_ubn: donorUbn.trim(),
          recipient_name: recipientName.trim(),
          recipient_ubn: recipientUbn.trim(),
          year,
          amount: amountDigits ? Number(amountDigits) : null,
          form,
          evidence_url: evidence.trim(),
          note: note.trim(),
          contact: contact.trim(),
          consent,
          website,
          turnstile: human.token,
        },
      });
      setSent(true);
    } catch (e) {
      if (e instanceof ApiError) setServerFields(e.fields);
      setError((e as Error).message);
    } finally {
      setSending(false);
      human.reset(); // token 只能用一次
    }
  }

  function reset() {
    setDonorName("");
    setDonorUbn("");
    setRecipientName("");
    setRecipientUbn("");
    setAmount("");
    setEvidence("");
    setNote("");
    setConsent(false);
    setSent(false);
  }

  if (sent) {
    return (
      <div role="status" className="space-y-2 text-sm text-emerald-800">
        <p className="font-semibold">
          <DoneTick />
          收到了，謝謝。
        </p>
        <p>管理員會對照佐證核對，通過後就會出現在捐款企業頁與組織頁，出處標「當事方提供」。有問題會寫信到你留的 Email。</p>
        <button type="button" onClick={reset} className="text-brand-800 underline underline-offset-2">
          再提供一筆
        </button>
      </div>
    );
  }

  return (
    <form onSubmit={submit} className="space-y-5" noValidate>
      <fieldset>
        <legend className="mb-2 text-sm font-medium text-ink-700">你是</legend>
        <div className="flex flex-wrap gap-2">
          {ROLES.map((r) => (
            <label
              key={r.value}
              className="flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border border-ink-300 bg-white px-3 py-2 text-sm has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50"
            >
              <input type="radio" name="role" value={r.value} checked={role === r.value} onChange={() => setRole(r.value)} />
              {r.label}
            </label>
          ))}
        </div>
        {err("role") && <p className="mt-1 text-xs text-red-800">{err("role")}</p>}
      </fieldset>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-[2fr_1fr]">
        <Field label="捐款方名稱" error={err("donor_name")}>
          <input value={donorName} onChange={(e) => setDonorName(e.target.value)} maxLength={200} placeholder="例：○○股份有限公司" className={FIELD} />
        </Field>
        <Field label="統一編號" srPrefix="捐款方" optional="選填" error={err("donor_ubn")}>
          <input value={donorUbn} onChange={(e) => setDonorUbn(e.target.value)} inputMode="numeric" maxLength={8} className={FIELD} aria-invalid={!!err("donor_ubn") || undefined} />
        </Field>
        <Field label="受贈組織名稱" error={err("recipient_name")}>
          <input value={recipientName} onChange={(e) => setRecipientName(e.target.value)} maxLength={200} placeholder="例：財團法人○○基金會" className={FIELD} />
        </Field>
        <Field label="統一編號" srPrefix="受贈組織" optional="選填" error={err("recipient_ubn")}>
          <input value={recipientUbn} onChange={(e) => setRecipientUbn(e.target.value)} inputMode="numeric" maxLength={8} className={FIELD} aria-invalid={!!err("recipient_ubn") || undefined} />
        </Field>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Field label="年度" error={err("year")}>
          <select value={year} onChange={(e) => setYear(Number(e.target.value))} className={FIELD}>
            {years.map((y) => (
              <option key={y} value={y}>
                {y} 年度
              </option>
            ))}
          </select>
        </Field>
        <Field label="金額（元）" optional="選填" error={err("amount")}>
          <input value={amount} placeholder="沒公開就留空" onChange={(e) => setAmount(e.target.value)} inputMode="numeric" maxLength={15} className={FIELD} aria-invalid={!!err("amount") || undefined} />
        </Field>
        <Field label="捐贈形式" error={err("form")}>
          <select value={form} onChange={(e) => setForm(e.target.value as Form)} className={FIELD}>
            {FORMS.map((f) => (
              <option key={f.value} value={f.value}>
                {f.label}
              </option>
            ))}
          </select>
        </Field>
      </div>

      <Field label="佐證網址" error={err("evidence_url")}>
        <input
          type="url"
          inputMode="url"
          value={evidence}
          onChange={(e) => setEvidence(e.target.value)}
          maxLength={1000}
          placeholder="https://… 永續報告書、年報、新聞稿或徵信頁"
          className={FIELD}
          aria-invalid={!!err("evidence_url") || undefined}
        />
      </Field>

      <Field label="補充說明" optional="例：在報告第幾頁、捐了哪些物資" error={err("note")}>
        <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} rows={2} className={`${FIELD} field-sizing-content`} />
      </Field>

      <Field label="聯絡 Email" error={err("contact")}>
        <input type="email" value={contact} onChange={(e) => setContact(e.target.value)} maxLength={200} className={FIELD} aria-invalid={!!err("contact") || undefined} />
        <span className="mt-1 block text-xs text-ink-500">不會公開，只在核對資料時聯絡你。</span>
      </Field>

      <label className="flex items-start gap-2 text-sm text-ink-700">
        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1" />
        <span>我是捐款方或受贈方的人員，上面的資料都已經公開，同意本站核對後公開。</span>
      </label>
      {err("consent") && <p className="text-xs text-red-800">{err("consent")}</p>}

      <label aria-hidden className="hidden">
        網站
        <input tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
      </label>

      {human.widget}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-ink-500">{missing.length ? `還沒填：${missing.join("、")}` : "管理員核對後才會上架"}</span>
        <button
          type="submit"
          disabled={!canSend}
          className="min-h-11 rounded-xl bg-brand-400 px-5 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300 disabled:cursor-not-allowed disabled:bg-ink-300 disabled:text-ink-600"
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
