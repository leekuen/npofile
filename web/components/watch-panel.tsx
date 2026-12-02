"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { api, ApiError } from "@/lib/client-api";
import { formatRocDate } from "@/lib/format";
import type { WatchFrequency, WatchInfo } from "@/lib/types";

import { useAuth } from "./auth-provider";
import { Card, EmptyState, ErrorBox, Skeleton, TextLink } from "./ui";

const FREQUENCIES: { value: WatchFrequency; label: string }[] = [
  { value: "weekly", label: "每週一封" },
  { value: "daily", label: "每天一封" },
  { value: "off", label: "不寄信" },
];

/** 存的是 UTC 時間：換成台灣的日期再寫成民國 */
function rocDay(iso: string) {
  return formatRocDate(new Date(iso).toLocaleDateString("sv-SE", { timeZone: "Asia/Taipei" }));
}

/** 「我的關注」（LK-187）：只拿得到自己的清單；改寄信頻率、取消關注。 */
export function WatchPanel() {
  const { user, loading } = useAuth();
  const [data, setData] = useState<WatchInfo | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState<string | null>(null);
  const [actionError, setActionError] = useState("");

  useEffect(() => {
    if (!user) return;
    api<WatchInfo>("/api/watch")
      .then(setData)
      .catch((e) => setError(e instanceof ApiError ? e.message : "讀取失敗"));
  }, [user]);

  if (loading || (user && !data && !error)) return <Skeleton className="h-40 w-full rounded-2xl" />;

  if (!user) {
    return (
      <Card>
        <p className="text-ink-800">登入後可以看你關注的組織。</p>
        <Link
          href="/login?next=%2Fwatch"
          className="mt-3 inline-flex min-h-11 items-center rounded-full bg-brand-800 px-5 text-sm font-semibold text-white hover:bg-brand-900"
        >
          登入
        </Link>
      </Card>
    );
  }

  if (error || !data) return <ErrorBox title="讀不到你的關注">{error || "請重新整理再試一次"}</ErrorBox>;

  const setFrequency = async (frequency: WatchFrequency) => {
    if (frequency === data.frequency) return;
    setSaving("frequency");
    setActionError("");
    try {
      setData(await api<WatchInfo>("/api/watch/settings", { method: "POST", body: { frequency } }));
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : "沒有存到，請再試一次");
    } finally {
      setSaving(null);
    }
  };

  const unfollow = async (ubn: string) => {
    setSaving(ubn);
    setActionError("");
    try {
      await api(`/api/orgs/${ubn}/follow`, { method: "DELETE" });
      setData({ ...data, follows: data.follows.filter((f) => f.ubn !== ubn) });
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : "沒有成功，請再試一次");
    } finally {
      setSaving(null);
    }
  };

  return (
    <div className="space-y-5">
      <Card>
        <fieldset disabled={saving === "frequency"}>
          <legend className="font-semibold text-ink-900">寄信到 {data.email}</legend>
          <div className="mt-3 flex flex-wrap gap-2">
            {FREQUENCIES.map((f) => (
              <label
                key={f.value}
                className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full px-4 text-sm font-medium text-ink-800 ring-1 ring-ink-300 ring-inset has-[:checked]:bg-brand-50 has-[:checked]:text-brand-900 has-[:checked]:ring-brand-400 sm:min-h-9"
              >
                <input
                  type="radio"
                  name="frequency"
                  value={f.value}
                  checked={data.frequency === f.value}
                  onChange={() => setFrequency(f.value)}
                  className="accent-brand-800"
                />
                {f.label}
              </label>
            ))}
          </div>
          {data.frequency !== "off" && (
            <p className="mt-2 text-sm text-ink-600">重大裁罰當天就寄。</p>
          )}
        </fieldset>
      </Card>

      {actionError && <ErrorBox title={actionError} />}

      {data.follows.length === 0 ? (
        <EmptyState title="還沒有關注任何組織">
          到組織頁按「關注」，有新裁罰、新清冊或報告、新勸募許可時寄信給你。
        </EmptyState>
      ) : (
        <ul className="surface divide-y divide-ink-100">
          {data.follows.map((f) => (
            <li key={f.ubn} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3 sm:px-5">
              <div className="min-w-0">
                <TextLink href={`/orgs/${f.ubn}`} className="font-medium break-words">
                  {f.name}
                </TextLink>
                <p className="text-sm text-ink-600">
                  {f.last_notified_at ? `最後通知 ${rocDay(f.last_notified_at)}` : "還沒有通知過"}
                </p>
              </div>
              <button
                type="button"
                onClick={() => unfollow(f.ubn)}
                disabled={saving === f.ubn}
                className="min-h-11 rounded-full px-4 text-sm font-medium text-ink-700 ring-1 ring-ink-300 ring-inset hover:bg-ink-50 disabled:opacity-50 sm:min-h-9"
              >
                取消關注
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

type UnsubResult = { scope: "org"; name: string } | { scope: "all" };

/** 信裡的一鍵取消（LK-187）：打開頁面就送出，不用登入；連結只會被信箱掃描「打開」不會觸發（取消要瀏覽器執行這段）。 */
export function UnsubscribePanel() {
  const token = useSearchParams().get("token") ?? "";
  const [result, setResult] = useState<UnsubResult | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!token) return;
    api<UnsubResult>("/api/watch/unsubscribe", { method: "POST", body: { token } })
      .then(setResult)
      .catch((e) => setError(e instanceof ApiError ? e.message : "沒有成功，請再試一次"));
  }, [token]);

  const problem = token ? error : "這個取消連結不完整";
  if (problem) {
    return (
      <div className="space-y-3">
        <ErrorBox title={problem} />
        <TextLink href="/watch">到「我的關注」調整</TextLink>
      </div>
    );
  }
  if (!result) return <Skeleton className="h-10 w-full" />;

  return (
    <div role="status" className="space-y-3">
      <p className="font-semibold text-ink-900">
        {result.scope === "org" ? `已取消關注${result.name ? `「${result.name}」` : ""}` : "已停止寄送關注通知信"}
      </p>
      <TextLink href="/watch">到「我的關注」調整</TextLink>
    </div>
  );
}
