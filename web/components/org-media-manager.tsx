"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

import { api, ApiError } from "@/lib/client-api";
import type { OrgMediaItem, OrgMediaListing } from "@/lib/types";

import { BusyLabel, DoneTick } from "./button-feedback";

/**
 * 組織管理頁的「標誌」「活動照片」（LK-70）：只在已核准的管理者看得到（LK-193 ClaimPanel 的 children）。
 * 上傳必勾兩個授權聲明；伺服器會檢查格式大小、去掉 EXIF（定位）。
 */
const MAX_MB = 5;
const ACCEPT = "image/jpeg,image/png,image/webp";
const FIELD =
  "w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-sm focus:border-brand-600 focus:outline-none";
const PRIMARY =
  "rounded-xl bg-brand-400 px-4 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300 disabled:cursor-not-allowed disabled:bg-ink-300 disabled:text-ink-600";
const LINK_BTN = "text-sm text-brand-800 underline underline-offset-2 disabled:text-ink-500 disabled:no-underline";

function csrfToken(): string {
  return document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/)?.[1] ?? "";
}

async function uploadForm(url: string, form: FormData): Promise<OrgMediaListing> {
  await fetch("/api/auth/csrf", { credentials: "same-origin" });
  let res: Response;
  try {
    res = await fetch(url, {
      method: "POST",
      body: form,
      credentials: "same-origin",
      headers: { Accept: "application/json", "X-CSRFToken": csrfToken() },
    });
  } catch {
    throw new ApiError("連線失敗，請確認網路後再試一次", 0);
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const message =
      res.status === 413 ? `檔案太大，請小於 ${MAX_MB} MB` : data?.error?.message || `上傳失敗（${res.status}），請稍後再試`;
    throw new ApiError(message, res.status);
  }
  return data as OrgMediaListing;
}

export function OrgMediaManager({ ubn }: { ubn: string }) {
  const url = `/api/orgs/${ubn}/media`;
  const [listing, setListing] = useState<OrgMediaListing | null>(null);
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    api<OrgMediaListing>(url)
      .then(setListing)
      .catch((e) => setLoadError((e as Error).message));
  }, [url]);

  if (loadError) {
    return (
      <p role="alert" className="text-sm text-red-800">
        {loadError}
      </p>
    );
  }
  if (!listing) return <span className="skeleton-shine block h-40 w-full rounded-2xl bg-ink-100" aria-hidden />;

  const remove = async (item: OrgMediaItem) => {
    const what = item.kind === "logo" ? "上傳的標誌（之後改顯示官網抓的）" : "這張照片";
    if (!window.confirm(`刪除${what}？`)) return;
    setListing(await api<OrgMediaListing>(`${url}/${item.id}`, { method: "DELETE" }));
  };

  const photosFull = listing.photos.length >= listing.max_photos;

  return (
    <div className="space-y-6">
      <section aria-labelledby="media-logo" className="surface space-y-4 p-4 sm:p-5">
        <h2 id="media-logo" className="font-semibold text-ink-900">
          標誌
        </h2>
        {listing.logo ? (
          <MediaRow item={listing.logo} onRemove={remove} />
        ) : (
          <p className="text-sm text-ink-700">還沒有上傳標誌，組織頁目前顯示從官網抓的（沒有就是字母章）。</p>
        )}
        <UploadForm url={url} kind="logo" label={listing.logo ? "換一張標誌" : "上傳標誌"} onDone={setListing} />
      </section>

      <section aria-labelledby="media-photos" className="surface space-y-4 p-4 sm:p-5">
        <div className="flex items-baseline justify-between gap-3">
          <h2 id="media-photos" className="font-semibold text-ink-900">
            活動照片
          </h2>
          <span className="text-xs text-ink-600">
            {listing.photos.length}／{listing.max_photos} 張
          </span>
        </div>
        {listing.photos.length === 0 ? (
          <p className="text-sm text-ink-700">還沒有照片。上傳後會出現在組織頁「做了什麼」分頁最上面。</p>
        ) : (
          <ul className="divide-y divide-ink-100">
            {listing.photos.map((p) => (
              <li key={p.id} className="py-3 first:pt-0">
                <MediaRow item={p} onRemove={remove} />
              </li>
            ))}
          </ul>
        )}
        {photosFull ? (
          <p className="text-sm text-ink-700">已經 {listing.max_photos} 張了，要放新的請先刪掉一張。</p>
        ) : (
          <UploadForm url={url} kind="photo" label="上傳照片" onDone={setListing} />
        )}
      </section>
    </div>
  );
}

function MediaRow({ item, onRemove }: { item: OrgMediaItem; onRemove: (item: OrgMediaItem) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <div className="flex items-start gap-3">
      {/* eslint-disable-next-line @next/next/no-img-element -- 同源 API 的 WebP，已縮好 */}
      <img
        src={item.url}
        alt={item.caption || (item.kind === "logo" ? "標誌" : "活動照片")}
        className={`shrink-0 rounded-lg bg-ink-100 object-contain ${item.kind === "logo" ? "h-16 w-16" : "h-20 w-28 object-cover"}`}
      />
      <div className="min-w-0 flex-1 space-y-1 text-sm">
        {item.caption && <p className="break-words text-ink-900">{item.caption}</p>}
        {item.photographer && <p className="text-xs text-ink-600">攝影：{item.photographer}</p>}
        <button
          type="button"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setError("");
            try {
              await onRemove(item);
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
          className={LINK_BTN}
        >
          {busy ? <BusyLabel>刪除中…</BusyLabel> : "刪除"}
        </button>
        {error && (
          <p role="alert" className="text-xs text-red-800">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}

function UploadForm({
  url,
  kind,
  label,
  onDone,
}: {
  url: string;
  kind: "logo" | "photo";
  label: string;
  onDone: (l: OrgMediaListing) => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [caption, setCaption] = useState("");
  const [photographer, setPhotographer] = useState("");
  const [rights, setRights] = useState(false);
  const [people, setPeople] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");

  const tooBig = !!file && file.size > MAX_MB * 1024 * 1024;
  const canSend = !!file && !tooBig && rights && people && !sending;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSend || !file) return;
    setSending(true);
    setError("");
    setDone("");
    const form = new FormData();
    form.append("kind", kind);
    form.append("file", file);
    form.append("caption", caption.trim());
    form.append("photographer", photographer.trim());
    form.append("consent_rights", "true");
    form.append("consent_people", "true");
    try {
      onDone(await uploadForm(url, form));
      setFile(null);
      setCaption("");
      setPhotographer("");
      setRights(false);
      setPeople(false);
      if (fileRef.current) fileRef.current.value = "";
      setDone(kind === "logo" ? "標誌已更新，組織頁會顯示這一張" : "照片已上傳，組織頁看得到了");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3 border-t border-ink-100 pt-4">
      <label className="block text-sm">
        <span className="mb-1 block font-medium text-ink-700">{label}</span>
        <input
          ref={fileRef}
          type="file"
          accept={ACCEPT}
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          className="block w-full text-sm text-ink-700 file:mr-3 file:rounded-lg file:border-0 file:bg-brand-50 file:px-3 file:py-2 file:text-sm file:font-medium file:text-brand-900"
        />
        <span className={`mt-1 block text-xs ${tooBig ? "text-red-800" : "text-ink-600"}`}>
          {tooBig ? `這個檔案超過 ${MAX_MB} MB，請縮小後再上傳` : `JPG、PNG 或 WebP，${MAX_MB} MB 以內；定位等拍攝資訊會自動去掉`}
        </span>
      </label>
      {kind === "photo" && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-[2fr_1fr]">
          <label className="block text-sm">
            <span className="mb-1 block font-medium text-ink-700">
              說明 <span className="font-normal text-ink-500">（選填）</span>
            </span>
            <input value={caption} onChange={(e) => setCaption(e.target.value)} maxLength={100} className={FIELD} />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block font-medium text-ink-700">
              攝影者 <span className="font-normal text-ink-500">（選填）</span>
            </span>
            <input value={photographer} onChange={(e) => setPhotographer(e.target.value)} maxLength={50} className={FIELD} />
          </label>
        </div>
      )}
      <fieldset className="space-y-2 text-sm text-ink-800">
        <legend className="sr-only">授權聲明</legend>
        <label className="flex items-start gap-2">
          <input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} className="mt-1 h-4 w-4" />
          <span>本單位有權授權本站使用這些圖片</span>
        </label>
        <label className="flex items-start gap-2">
          <input type="checkbox" checked={people} onChange={(e) => setPeople(e.target.checked)} className="mt-1 h-4 w-4" />
          <span>照片中可辨識的人已同意公開；未成年人已取得法定代理人同意</span>
        </label>
      </fieldset>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-ink-500">勾選紀錄（帳號、時間、IP）只有本站管理員看得到</span>
        <button type="submit" disabled={!canSend} className={PRIMARY}>
          {sending ? <BusyLabel>上傳中…</BusyLabel> : "上傳"}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-sm text-red-800">
          {error}
        </p>
      )}
      {done && (
        <p role="status" className="text-sm text-emerald-800">
          <DoneTick />
          {done}
        </p>
      )}
    </form>
  );
}
