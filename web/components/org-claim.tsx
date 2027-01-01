"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

import { api } from "@/lib/client-api";
import type { OrgClaimState } from "@/lib/types";

import { useAuth } from "./auth-provider";
import { BusyLabel } from "./button-feedback";
import { DisplayNameForm } from "./display-name-form";
import { GoogleSignIn, LegalNotice } from "./google-sign-in";

/**
 * 組織認領（LK-193）：沒登入 → Google 登入；沒申請 → 填姓名與單位信箱；
 * 等驗證碼 → 輸入；等管理員 → 說明；暫停認領 → 說明（LK-319）；已核准 → children（管理功能）；退回／撤銷 → 原因＋重新申請。
 */
const FIELD =
  "w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-sm focus:border-brand-600 focus:outline-none";
const PRIMARY =
  "rounded-xl bg-brand-400 px-4 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300 disabled:cursor-not-allowed disabled:bg-ink-300 disabled:text-ink-600";
const LINK_BTN = "text-sm text-brand-800 underline underline-offset-2 disabled:text-ink-500 disabled:no-underline";

export function ClaimPanel({ ubn, website, children }: { ubn: string; website: string; children?: ReactNode }) {
  const { user, loading } = useAuth();
  const [state, setState] = useState<OrgClaimState | null>(null);
  const [loadError, setLoadError] = useState("");
  const url = `/api/orgs/${ubn}/claim`;

  const load = useCallback(() => {
    api<OrgClaimState>(url)
      .then((s) => {
        setState(s);
        setLoadError("");
      })
      .catch((e) => setLoadError((e as Error).message));
  }, [url]);

  useEffect(() => {
    if (user && !user.needs_display_name && !user.is_staff) load();
  }, [user, load]);

  if (loading || (user && !user.needs_display_name && !user.is_staff && !state && !loadError)) {
    return <span className="skeleton-shine block h-32 w-full rounded-2xl bg-ink-100" aria-hidden />;
  }

  if (!user) {
    return (
      <section className="surface space-y-4 p-4 sm:p-5">
        <h2 className="font-semibold text-ink-900">先用 Google 帳號登入</h2>
        <p className="text-sm text-ink-700">登入後填姓名與單位信箱，確認你是這個組織的承辦人。</p>
        <GoogleSignIn />
        <LegalNotice />
      </section>
    );
  }

  if (user.is_staff) {
    // 本站管理員不用認領，就能管理每個組織頁
    return (
      <div className="space-y-6">
        <p className="surface p-4 text-sm text-ink-800 sm:p-5">你是本站管理員，不用認領就能管理這個組織頁；認領申請在後台「組織認領」處理。</p>
        {children}
      </div>
    );
  }

  if (user.needs_display_name) {
    return (
      <section className="surface space-y-3 p-4 sm:p-5">
        <h2 className="font-semibold text-ink-900">設定顯示名稱</h2>
        <DisplayNameForm />
      </section>
    );
  }

  if (loadError || !state) {
    return (
      <p role="alert" className="text-sm text-red-800">
        {loadError}{" "}
        <button type="button" onClick={load} className={LINK_BTN}>
          再試一次
        </button>
      </p>
    );
  }

  const claim = state.claim;
  const withdraw = async (confirmText: string) => {
    if (!window.confirm(confirmText)) return;
    setState(await api<OrgClaimState>(url, { method: "DELETE" }));
  };

  if (claim?.status === "approved") {
    return (
      <div className="space-y-6">
        <section className="surface flex flex-wrap items-center justify-between gap-3 p-4 sm:p-5">
          <p className="text-sm text-ink-800">
            <span aria-hidden className="mr-1 text-emerald-700">
              ✓
            </span>
            你是這個組織頁的管理者（{claim.name}，{claim.email}）
          </p>
          <button type="button" onClick={() => withdraw("不再管理這個組織頁？你的姓名與信箱會一起刪除。")} className={LINK_BTN}>
            不再管理
          </button>
        </section>
        {children}
      </div>
    );
  }

  if (state.paused) {
    return (
      <section className="surface space-y-3 p-4 sm:p-5" role="status">
        <h2 className="font-semibold text-ink-900">這個組織頁目前暫停認領</h2>
        <p className="text-sm text-ink-700">
          我們目前無法確認這個組織的官網。請用
          <Link href={`/orgs/${ubn}?report=wrong`} className={LINK_BTN}>
            資料回報
          </Link>
          告訴我們現在使用的官網網址，確認後就開放認領。
        </p>
        {claim && (
          <button type="button" onClick={() => withdraw("撤回這筆申請？你的姓名與信箱會一起刪除。")} className={LINK_BTN}>
            撤回申請
          </button>
        )}
      </section>
    );
  }

  if (claim?.status === "pending_code") {
    return <CodeForm url={url} state={state} onChange={setState} onWithdraw={() => withdraw("撤回這筆申請？")} />;
  }

  if (claim?.status === "pending_review") {
    return (
      <section className="surface space-y-3 p-4 sm:p-5" role="status">
        <h2 className="font-semibold text-ink-900">申請已送出，等管理員確認</h2>
        <p className="text-sm text-ink-700">
          管理員會用衛福部登記的電話或官網公開的聯絡方式，跟貴單位確認「{claim.name}（{claim.email}）」是承辦人，約 3 個工作天。確認後再回到這一頁就能開始管理。
        </p>
        <button type="button" onClick={() => withdraw("撤回這筆申請？你的姓名與信箱會一起刪除。")} className={LINK_BTN}>
          撤回申請
        </button>
      </section>
    );
  }

  return (
    <ApplyForm url={url} website={website} state={state} onChange={setState}>
      {claim && (claim.status === "rejected" || claim.status === "revoked") && (
        <p role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-800 ring-1 ring-red-100">
          上一次的申請{claim.status_label}：{claim.reason}
        </p>
      )}
    </ApplyForm>
  );
}

function ApplyForm({
  url,
  website,
  state,
  onChange,
  children,
}: {
  url: string;
  website: string;
  state: OrgClaimState;
  onChange: (s: OrgClaimState) => void;
  children?: ReactNode;
}) {
  const [name, setName] = useState(state.claim?.name ?? "");
  const [email, setEmail] = useState(state.claim?.email ?? "");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const emailOk = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim());
  const canSend = name.trim().length > 0 && emailOk && !sending;
  const byCode = state.mail_enabled && !!state.domain;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSend) return;
    setSending(true);
    setError("");
    try {
      // LK-255：從哪裡點進管理頁（?from=peer-funders／kit），只給管理員看認領從哪來；登入來回網址會保留
      const source = new URLSearchParams(window.location.search).get("from") ?? "";
      onChange(await api<OrgClaimState>(url, { method: "POST", body: { name: name.trim(), email: email.trim(), source } }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="surface space-y-4 p-4 sm:p-5">
      <h2 className="font-semibold text-ink-900">認領這個組織頁</h2>
      {children}
      <form onSubmit={submit} className="space-y-3">
        <label className="block text-sm">
          <span className="mb-1 block font-medium text-ink-700">姓名</span>
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={30} autoComplete="name" className={FIELD} />
        </label>
        <label className="block text-sm">
          <span className="mb-1 block font-medium text-ink-700">單位信箱</span>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            maxLength={254}
            autoComplete="email"
            placeholder={state.domain ? `name@${state.domain}` : undefined}
            aria-invalid={email.trim() && !emailOk ? true : undefined}
            className={FIELD}
          />
          <span className="mt-1 block text-xs text-ink-600">
            {byCode
              ? `用 @${state.domain} 的信箱會收到驗證碼，輸入後立即生效；其他信箱由管理員確認，約 3 個工作天。`
              : website && !state.domain
                ? "這個組織的官網不在自己的網域上，由管理員用衛福部登記的電話確認，約 3 個工作天。"
                : "由管理員用衛福部登記的電話或官網公開的聯絡方式確認，約 3 個工作天。"}
          </span>
        </label>
        <p className="text-xs text-ink-600">姓名與信箱只有你和本站管理員看得到，不會公開；撤回申請就刪除。</p>
        <div className="flex justify-end">
          <button type="submit" disabled={!canSend} className={PRIMARY}>
            {sending ? <BusyLabel>送出中…</BusyLabel> : "送出申請"}
          </button>
        </div>
        {error && (
          <p role="alert" className="text-sm text-red-800">
            {error}
          </p>
        )}
      </form>
    </section>
  );
}

function CodeForm({
  url,
  state,
  onChange,
  onWithdraw,
}: {
  url: string;
  state: OrgClaimState;
  onChange: (s: OrgClaimState) => void;
  onWithdraw: () => void;
}) {
  const claim = state.claim!;
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [wait, setWait] = useState(claim.resend_wait);

  useEffect(() => {
    if (wait <= 0) return;
    const t = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);

  const canSend = /^\d{6}$/.test(code) && !busy;

  async function verify(e: FormEvent) {
    e.preventDefault();
    if (!canSend) return;
    setBusy(true);
    setError("");
    try {
      onChange(await api<OrgClaimState>(`${url}/verify`, { method: "POST", body: { code } }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function resend() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const next = await api<OrgClaimState>(url, { method: "POST", body: { name: claim.name, email: claim.email } });
      if (next.claim?.status === "pending_code") {
        setNotice(`已重寄到 ${claim.email}`);
        setWait(next.claim.resend_wait);
        setCode("");
      } else {
        onChange(next);
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="surface space-y-4 p-4 sm:p-5">
      <h2 className="font-semibold text-ink-900">輸入驗證碼</h2>
      <p className="text-sm text-ink-700">驗證碼已寄到 {claim.email}，30 分鐘內有效。</p>
      <form onSubmit={verify} className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <label className="block text-sm sm:w-48">
          <span className="mb-1 block font-medium text-ink-700">6 位數驗證碼</span>
          <input
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
            inputMode="numeric"
            autoComplete="one-time-code"
            className={`${FIELD} font-num tracking-[0.3em]`}
          />
        </label>
        <button type="submit" disabled={!canSend} className={PRIMARY}>
          {busy ? <BusyLabel>確認中…</BusyLabel> : "確認"}
        </button>
      </form>
      {error && (
        <p role="alert" className="text-sm text-red-800">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="text-sm text-emerald-800">
          {notice}
        </p>
      )}
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        <button type="button" onClick={resend} disabled={busy || wait > 0} className={LINK_BTN}>
          {wait > 0 ? `重寄驗證碼（${wait} 秒後）` : "重寄驗證碼"}
        </button>
        <button type="button" onClick={onWithdraw} className={LINK_BTN}>
          撤回申請
        </button>
      </div>
    </section>
  );
}
