"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api } from "@/lib/client-api";
import { formatRocDate } from "@/lib/format";
import type { OrgApplicationRow } from "@/lib/types";

import { useAuth } from "./auth-provider";
import { BusyLabel } from "./button-feedback";
import { DisplayNameForm } from "./display-name-form";
import { GoogleSignIn, LegalNotice } from "./google-sign-in";
import { EmptyState } from "./ui";

/**
 * 申請收錄的進度（LK-223）：待審核 → 可撤回、信箱沒驗證可在這裡驗；已核准 → 組織頁與管理頁；
 * 退回 → 原因＋修改後重新送出（帶原資料回 LK-221 表單 /orgs/apply/new?edit=<id>）；撤回 → 只留紀錄。
 */
const FIELD =
  "w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-sm focus:border-brand-600 focus:outline-none";
const PRIMARY =
  "inline-flex min-h-[44px] items-center rounded-xl bg-brand-400 px-4 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300 disabled:cursor-not-allowed disabled:bg-ink-300 disabled:text-ink-600 sm:min-h-0";
const LINK_BTN = "text-sm text-brand-800 underline underline-offset-2 disabled:text-ink-500 disabled:no-underline";

const BADGE: Record<OrgApplicationRow["status"], string> = {
  pending: "bg-amber-50 text-amber-900 ring-amber-200",
  approved: "bg-emerald-50 text-emerald-900 ring-emerald-200",
  rejected: "bg-red-50 text-red-900 ring-red-200",
  withdrawn: "bg-ink-100 text-ink-700 ring-ink-200",
};
const BADGE_ICON: Record<OrgApplicationRow["status"], string> = {
  pending: "⏳",
  approved: "✓",
  rejected: "!",
  withdrawn: "—",
};

export function OrgApplicationsMine() {
  const { user, loading } = useAuth();
  const [rows, setRows] = useState<OrgApplicationRow[] | null>(null);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(() => {
    api<{ results: OrgApplicationRow[] }>("/api/org-applications/mine")
      .then((d) => {
        setRows(d.results);
        setLoadError("");
      })
      .catch((e) => setLoadError((e as Error).message));
  }, []);

  useEffect(() => {
    if (user && !user.needs_display_name) load();
  }, [user, load]);

  const replace = (row: OrgApplicationRow) => setRows((rs) => rs?.map((r) => (r.id === row.id ? row : r)) ?? null);

  if (loading || (user && !user.needs_display_name && !rows && !loadError)) {
    return <span className="skeleton-shine block h-32 w-full rounded-2xl bg-ink-100" aria-hidden />;
  }

  if (!user) {
    return (
      <section className="surface space-y-4 p-4 sm:p-5">
        <h2 className="font-semibold text-ink-900">先用 Google 帳號登入</h2>
        <p className="text-sm text-ink-700">用送出申請的那個帳號登入，就看得到審核進度。</p>
        <GoogleSignIn />
        <LegalNotice />
      </section>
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

  if (loadError || !rows) {
    return (
      <p role="alert" className="text-sm text-red-800">
        {loadError}{" "}
        <button type="button" onClick={load} className={LINK_BTN}>
          再試一次
        </button>
      </p>
    );
  }

  if (rows.length === 0) {
    return (
      <EmptyState title="這個帳號還沒有申請收錄">
        找不到自己的組織？{" "}
        <Link href="/orgs/apply/new" className="text-brand-800 underline underline-offset-2">
          申請收錄
        </Link>
      </EmptyState>
    );
  }

  return (
    <ul className="space-y-4">
      {rows.map((row) => (
        <li key={row.id}>
          <ApplicationCard row={row} onChange={replace} />
        </li>
      ))}
    </ul>
  );
}

function ApplicationCard({ row, onChange }: { row: OrgApplicationRow; onChange: (r: OrgApplicationRow) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function withdraw() {
    if (!window.confirm(`撤回「${row.name}」的申請？你填的姓名與信箱會一起刪除，之後要收錄得重新申請。`)) return;
    setBusy(true);
    setError("");
    try {
      onChange(await api<OrgApplicationRow>(`/api/org-applications/${row.id}`, { method: "DELETE" }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="surface space-y-3 p-4 sm:p-5" aria-label={row.name}>
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
        <div className="min-w-0">
          <h2 className="font-semibold break-words text-ink-900">{row.name}</h2>
          <p className="mt-0.5 text-sm text-ink-600">
            統編 <span className="font-num">{row.ubn}</span>・{formatRocDate(row.created_at)} 送出
          </p>
        </div>
        <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ${BADGE[row.status]}`}>
          <span aria-hidden className="mr-1">
            {BADGE_ICON[row.status]}
          </span>
          {row.status === "approved" ? "已上架" : row.status === "pending" ? "審核中" : row.status_label}
        </span>
      </div>

      {row.status === "pending" && (
        <>
          <p className="text-sm text-ink-700">管理員會核對組織資料，約 5 個工作天。審完會寄信到 {row.applicant_email}。</p>
          {row.needs_verification && <VerifyEmail row={row} onVerified={() => onChange({ ...row, email_verified: true, needs_verification: false })} />}
          <button type="button" onClick={withdraw} disabled={busy} className={LINK_BTN}>
            {busy ? <BusyLabel>撤回中…</BusyLabel> : "撤回申請"}
          </button>
        </>
      )}

      {row.status === "approved" && (
        <div className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
          {row.org_url && (
            <Link href={row.org_url} className="text-brand-800 underline underline-offset-2">
              看組織頁
            </Link>
          )}
          {row.manage_url && (
            <Link href={row.manage_url} className="text-brand-800 underline underline-offset-2">
              管理組織頁
            </Link>
          )}
        </div>
      )}

      {row.status === "rejected" && (
        <>
          <p role="note" className="rounded-xl bg-red-50 p-3 text-sm whitespace-pre-line text-red-800 ring-1 ring-red-100">
            需要補正：{row.reject_reason || "管理員沒有寫原因"}
          </p>
          <div className="flex justify-end">
            <Link href={`/orgs/apply/new?edit=${row.id}`} className={PRIMARY}>
              修改後重新送出
            </Link>
          </div>
        </>
      )}

      {row.status === "withdrawn" && <p className="text-sm text-ink-600">你已撤回這筆申請，姓名與信箱已刪除。</p>}

      {error && (
        <p role="alert" className="text-sm text-red-800">
          {error}
        </p>
      )}
    </section>
  );
}

/** 信箱還沒驗證：重寄或輸入驗證碼（端點由 LK-221 提供，規則同組織認領：30 分鐘、60 秒內不能重寄） */
function VerifyEmail({ row, onVerified }: { row: OrgApplicationRow; onVerified: () => void }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const base = `/api/org-applications/${row.id}`;
  const canSend = /^\d{6}$/.test(code) && !busy;

  async function verify(e: FormEvent) {
    e.preventDefault();
    if (!canSend) return;
    setBusy(true);
    setError("");
    try {
      await api(`${base}/verify`, { method: "POST", body: { code } });
      onVerified();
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
      await api(`${base}/resend`, { method: "POST" });
      setNotice(`已重寄到 ${row.applicant_email}`);
      setCode("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3 rounded-xl bg-ink-50 p-3 ring-1 ring-ink-200">
      <p className="text-sm text-ink-800">信箱還沒驗證：輸入寄到 {row.applicant_email} 的 6 位數驗證碼。</p>
      <form onSubmit={verify} className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <label className="block text-sm sm:w-48">
          <span className="mb-1 block font-medium text-ink-700">驗證碼</span>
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
      <button type="button" onClick={resend} disabled={busy} className={LINK_BTN}>
        重寄驗證碼
      </button>
    </div>
  );
}
