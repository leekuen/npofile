"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";

import { ApiError, api } from "@/lib/client-api";
import type { OrgApplicationDetail, OrgSuggestion } from "@/lib/types";

import { useAuth } from "./auth-provider";
import { BusyLabel } from "./button-feedback";
import { DisplayNameForm } from "./display-name-form";
import { GoogleSignIn, LegalNotice } from "./google-sign-in";
import { TextLink } from "./ui";

/**
 * 申請收錄表單（LK-221）：沒登入 → Google 登入；沒設顯示名稱 → 先設；
 * 1 統編預查（已收錄／審核中／打錯 → 停在這一步）→ 2 組織資料 → 3 申請人 → 送出；
 * 送出後官網網域信箱要輸入驗證碼（同組織認領 LK-193）。
 * 必填與選填只標一邊：照站上既有表單，只標「（選填）」。
 *
 * ?edit=<id>（LK-223 退回後修改重送）：讀這筆申請預填、統編鎖住不預查，送出改 PATCH 同一筆，
 * 成功回到 /orgs/apply/mine 看進度（改了信箱、對得上官網網域的話，那裡輸入新的驗證碼）。
 */

const FIELD =
  "w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-sm focus:border-brand-600 focus:outline-none aria-[invalid=true]:border-red-700";
const PRIMARY =
  "min-h-11 rounded-xl bg-brand-400 px-4 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300 disabled:cursor-not-allowed disabled:bg-ink-300 disabled:text-ink-600";
const LINK_BTN = "text-sm text-brand-800 underline underline-offset-2 disabled:text-ink-500 disabled:no-underline";

// 同後端 community/models.py OrgApplication 與 community/applications.py CITIES
const ORG_TYPES = [
  ["foundation", "財團法人"],
  ["assoc_corp", "社團法人"],
  ["civic", "人民團體"],
  ["religious", "宗教團體"],
  ["other", "其他"],
] as const;
const RELATIONS = [
  ["staff", "承辦人"],
  ["board", "理監事／董事"],
  ["other", "其他"],
] as const;
const CITIES = [
  "臺北市", "新北市", "桃園市", "臺中市", "臺南市", "高雄市", "基隆市", "新竹市", "嘉義市",
  "新竹縣", "苗栗縣", "彰化縣", "南投縣", "雲林縣", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣", "臺東縣",
  "澎湖縣", "金門縣", "連江縣",
];
const NAME_MAX = 100;
const INTRO_MAX = 200;
const EVIDENCE_MAX = 3;

type Precheck =
  | { ubn: string; result: "available" | "pending" | "checksum" | "format" }
  | { ubn: string; result: "listed"; org: { ubn: string; name: string } };

interface Submitted {
  id: number;
  ubn: string;
  name: string;
  applicant_email: string;
  email_verified: boolean;
  code_pending: boolean;
  resend_wait: number;
}

const normalizeUbn = (v: string) => v.replace(/[\s\-－‐–—]/g, "");
const isEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v);
function isUrl(value: string) {
  try {
    const u = new URL(value);
    return u.protocol === "http:" || u.protocol === "https:";
  } catch {
    return false;
  }
}

function Field({
  label,
  optional,
  error,
  hint,
  children,
}: {
  label: string;
  optional?: boolean;
  error?: string;
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-medium text-ink-700">
        {label}
        {optional && <span className="font-normal text-ink-500">（選填）</span>}
      </span>
      {children}
      {hint && !error && <span className="mt-1 block text-xs text-ink-600">{hint}</span>}
      {error && <span className="mt-1 block text-xs text-red-800">{error}</span>}
    </label>
  );
}

function StepHeading({ n, children }: { n: number; children: ReactNode }) {
  return (
    <h2 className="flex items-center gap-2 font-semibold text-ink-900">
      <span aria-hidden className="font-num flex h-6 w-6 items-center justify-center rounded-full bg-brand-100 text-xs text-brand-900">
        {n}
      </span>
      {children}
    </h2>
  );
}

export function OrgApplyForm() {
  const { user, loading } = useAuth();
  const [submitted, setSubmitted] = useState<Submitted | null>(null);
  const editParam = useSearchParams().get("edit");
  const editId = editParam && /^\d+$/.test(editParam) ? Number(editParam) : null;

  if (loading) return <span className="skeleton-shine block h-40 w-full rounded-2xl bg-ink-100" aria-hidden />;

  if (!user) {
    return (
      <section className="surface space-y-4 p-4 sm:p-5">
        <h2 className="font-semibold text-ink-900">先用 Google 帳號登入</h2>
        <p className="text-sm text-ink-700">
          登入後填統一編號、組織資料與申請人。核准後你用同一個帳號管理組織頁。還沒看過
          <TextLink href="/orgs/apply" className="mx-1">
            申請收錄須知
          </TextLink>
          的話，建議先看要準備什麼。
        </p>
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

  if (editId !== null) return <EditApplication key={editId} id={editId} />;
  if (submitted) return <Done app={submitted} onChange={setSubmitted} />;
  return <ApplyForm onSubmitted={setSubmitted} />;
}

/** 退回後修改重送：讀本人這筆申請；不是退回狀態（已重送、審完、撤回）就只給回進度頁的路 */
function EditApplication({ id }: { id: number }) {
  const router = useRouter();
  const [app, setApp] = useState<OrgApplicationDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<OrgApplicationDetail>(`/api/org-applications/${id}`).then(setApp, (e) => setError((e as Error).message));
  }, [id]);

  if (error || (app && !app.can_edit)) {
    return (
      <section className="surface space-y-2 p-4 sm:p-5">
        <p role="alert" className="text-sm text-ink-800">
          {error || `「${app?.name}」目前是「${app?.status_label}」，不能修改。`}
        </p>
        <TextLink href="/orgs/apply/mine">看我的申請</TextLink>
      </section>
    );
  }
  if (!app) return <span className="skeleton-shine block h-40 w-full rounded-2xl bg-ink-100" aria-hidden />;
  return <ApplyForm edit={app} onSubmitted={() => router.push("/orgs/apply/mine")} />;
}

function ApplyForm({ onSubmitted, edit }: { onSubmitted: (s: Submitted) => void; edit?: OrgApplicationDetail }) {
  // 1 統編預查（修改重送時統編鎖住，不必再查）
  const [ubn, setUbn] = useState(edit?.ubn ?? "");
  const [check, setCheck] = useState<Precheck | null>(null);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState("");
  // 2 組織資料
  const [name, setName] = useState(edit?.name ?? "");
  const [orgType, setOrgType] = useState(edit?.org_type ?? "");
  const [authority, setAuthority] = useState(edit?.authority ?? "");
  const [registrationNo, setRegistrationNo] = useState(edit?.registration_no ?? "");
  const [foundedOn, setFoundedOn] = useState(edit?.founded_on ?? "");
  const [address, setAddress] = useState(edit?.address ?? "");
  const [city, setCity] = useState(edit?.city ?? "");
  const [website, setWebsite] = useState(edit?.website ?? "");
  const [publicContact, setPublicContact] = useState(edit?.public_contact ?? "");
  const [intro, setIntro] = useState(edit?.intro ?? "");
  const [reportUrl, setReportUrl] = useState(edit?.report_url ?? "");
  const [evidence, setEvidence] = useState<string[]>(edit?.evidence_urls.length ? edit.evidence_urls : [""]);
  // 3 申請人
  const [applicantName, setApplicantName] = useState(edit?.applicant_name ?? "");
  const [applicantEmail, setApplicantEmail] = useState(edit?.applicant_email ?? "");
  const [relation, setRelation] = useState(edit?.relation ?? "");
  const [relationNote, setRelationNote] = useState(edit?.relation_note ?? "");
  const [confirm, setConfirm] = useState(false);

  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [serverFields, setServerFields] = useState<Record<string, string[]>>({});
  // 查到的「你可能在找」連同是用哪個名稱查的，名稱改了舊結果就不顯示
  const [suggested, setSuggested] = useState<{ q: string; items: OrgSuggestion[] }>({ q: "", items: [] });

  const digits = normalizeUbn(ubn);
  const open = !!edit || (check?.result === "available" && check.ubn === digits);
  const suggestions = open && suggested.q === name.trim() ? suggested.items : [];

  // 你可能在找（LK-204 orgs-suggest）：用第 2 步填的名稱即時查，提醒可能已用別的統編收錄
  useEffect(() => {
    const q = name.trim();
    if (!open || q.length < 2) return;
    const t = setTimeout(() => {
      api<{ results: OrgSuggestion[] }>(`/api/orgs-suggest?q=${encodeURIComponent(q)}`)
        .then((r) => setSuggested({ q, items: r.results }))
        .catch(() => setSuggested({ q, items: [] }));
    }, 400);
    return () => clearTimeout(t);
  }, [name, open]);

  async function precheck(e: FormEvent) {
    e.preventDefault();
    if (checking) return;
    if (!/^\d{8}$/.test(digits)) {
      setCheck({ ubn: digits, result: "format" });
      return;
    }
    setChecking(true);
    setCheckError("");
    try {
      setCheck(await api<Precheck>(`/api/org-applications/precheck?ubn=${digits}`));
    } catch (err) {
      setCheck(null);
      setCheckError((err as Error).message);
    } finally {
      setChecking(false);
    }
  }

  const urlError = (v: string) => (v.trim() && !isUrl(v.trim()) ? "請貼完整的網址（http:// 或 https:// 開頭）" : "");
  const local: Record<string, string> = {};
  if (name.trim() && name.trim().length < 2) local.name = "正式全名至少 2 個字";
  if (urlError(website)) local.website = urlError(website);
  if (urlError(reportUrl)) local.report_url = urlError(reportUrl);
  const evidenceErrors = evidence.map(urlError);
  if (evidenceErrors.some(Boolean)) local.evidence_urls = "";
  if (applicantEmail.trim() && !isEmail(applicantEmail.trim())) local.applicant_email = "信箱格式不對";
  const err = (k: string) => local[k] || serverFields[k]?.[0];

  const missing = [
    !name.trim(),
    !orgType,
    !authority.trim(),
    !registrationNo.trim(),
    !address.trim(),
    !city,
    !evidence.some((v) => v.trim()),
    !applicantName.trim(),
    !applicantEmail.trim(),
    !relation,
    relation === "other" && !relationNote.trim(),
    !confirm,
  ].some(Boolean);
  const canSend = open && !missing && Object.keys(local).length === 0 && !sending;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSend) return;
    setSending(true);
    setError("");
    setServerFields({});
    try {
      const r = await api<Submitted>(edit ? `/api/org-applications/${edit.id}` : "/api/org-applications", {
        method: edit ? "PATCH" : "POST",
        body: {
          ...(edit ? {} : { ubn: digits }),
          name: name.trim(),
          org_type: orgType,
          authority: authority.trim(),
          registration_no: registrationNo.trim(),
          founded_on: foundedOn || null,
          address: address.trim(),
          city,
          website: website.trim(),
          public_contact: publicContact.trim(),
          intro: intro.trim(),
          report_url: reportUrl.trim(),
          evidence_urls: evidence.map((v) => v.trim()).filter(Boolean),
          applicant_name: applicantName.trim(),
          applicant_email: applicantEmail.trim(),
          relation,
          relation_note: relation === "other" ? relationNote.trim() : "",
          confirm,
        },
      });
      window.scrollTo({ top: 0 });
      onSubmitted(r);
    } catch (e) {
      if (e instanceof ApiError) {
        setServerFields(e.fields);
        // 送出鈕在最下面：捲到第一個出錯的欄位，不然看不到是哪一格
        setTimeout(() => document.querySelector<HTMLElement>("main [aria-invalid=true]")?.scrollIntoView({ block: "center" }), 0);
        // 送出前一刻統編狀態變了（別人剛送出、或剛收錄）：重查一次，第 1 步顯示新的結果
        if (e.status === 409 && !edit) {
          api<Precheck>(`/api/org-applications/precheck?ubn=${digits}`).then(setCheck, () => {});
        }
      }
      setError((e as Error).message);
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="space-y-6">
      {edit ? (
        <section className="surface space-y-3 p-4 sm:p-5">
          <StepHeading n={1}>統一編號</StepHeading>
          <p className="text-sm text-ink-800">
            <span className="font-num">{edit.ubn}</span>
            <span className="ml-2 text-xs text-ink-600">修改重送不能改統編；統編填錯請撤掉這筆、重新申請</span>
          </p>
          <p role="note" className="rounded-xl bg-red-50 p-3 text-sm whitespace-pre-line text-red-800 ring-1 ring-red-100">
            需要補正：{edit.reject_reason || "管理員沒有寫原因"}
          </p>
        </section>
      ) : (
      <section className="surface space-y-3 p-4 sm:p-5">
          <StepHeading n={1}>統一編號</StepHeading>
          <form onSubmit={precheck} className="flex flex-col gap-3 sm:flex-row sm:items-start" noValidate>
            <label className="block flex-1 text-sm">
              <span className="sr-only">統一編號</span>
              <input
                value={ubn}
                onChange={(e) => setUbn(e.target.value)}
                inputMode="numeric"
                maxLength={12}
                placeholder="8 碼數字"
                aria-invalid={check?.result === "format" || check?.result === "checksum" || undefined}
                className={`${FIELD} font-num`}
              />
            </label>
            <button type="submit" disabled={checking || !digits} className={PRIMARY}>
              {checking ? <BusyLabel>查詢中…</BusyLabel> : "查詢"}
            </button>
          </form>
          <PrecheckResult check={check && check.ubn === digits ? check : null} error={checkError} />
        </section>
      )}

      {open && (
        <form onSubmit={submit} className="space-y-6" noValidate>
          <section className="surface space-y-4 p-4 sm:p-5">
            <StepHeading n={2}>組織資料</StepHeading>
            <Field
              label="正式全名"
              error={err("name")}
              hint={
                err("name")?.includes("收錄範圍") ? undefined : "照立案證書或法人登記上的名稱，例：財團法人○○基金會"
              }
            >
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                maxLength={NAME_MAX}
                aria-invalid={!!err("name") || undefined}
                className={FIELD}
              />
            </Field>
            {err("name")?.includes("收錄範圍") && (
              <p className="-mt-2 text-xs">
                <TextLink href="/orgs/apply">看本站收錄哪些組織</TextLink>
              </p>
            )}
            {suggestions.length > 0 && <Suggestions items={suggestions} />}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="團體類型" error={err("org_type")}>
                <select value={orgType} onChange={(e) => setOrgType(e.target.value)} className={FIELD}>
                  <option value="">請選擇</option>
                  {ORG_TYPES.map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="主管機關" error={err("authority")}>
                <input value={authority} onChange={(e) => setAuthority(e.target.value)} maxLength={100} placeholder="例：衛生福利部" className={FIELD} />
              </Field>
              <Field label="立案或登記字號" error={err("registration_no")}>
                <input value={registrationNo} onChange={(e) => setRegistrationNo(e.target.value)} maxLength={100} className={FIELD} />
              </Field>
              <Field label="成立日期" optional error={err("founded_on")}>
                <input
                  type="date"
                  value={foundedOn}
                  onChange={(e) => setFoundedOn(e.target.value)}
                  max={new Date().toISOString().slice(0, 10)}
                  className={FIELD}
                />
              </Field>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_2fr]">
              <Field label="所在縣市" error={err("city")}>
                <select value={city} onChange={(e) => setCity(e.target.value)} className={FIELD}>
                  <option value="">請選擇</option>
                  {CITIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="登記地址" error={err("address")}>
                <input value={address} onChange={(e) => setAddress(e.target.value)} maxLength={300} autoComplete="street-address" className={FIELD} />
              </Field>
            </div>
            <fieldset className="space-y-2">
              <legend className="mb-1 text-sm font-medium text-ink-700">佐證網址</legend>
              <p className="text-xs text-ink-600">
                能證明組織存在的公開網頁，例如主管機關的立案公告、法院法人登記公告、財政部或衛福部的名冊頁。
              </p>
              {evidence.map((v, i) => (
                <div key={i} className="flex items-start gap-2">
                  <label className="block flex-1 text-sm">
                    <span className="sr-only">佐證網址 {i + 1}</span>
                    <input
                      type="url"
                      inputMode="url"
                      value={v}
                      onChange={(e) => setEvidence(evidence.map((x, j) => (j === i ? e.target.value : x)))}
                      maxLength={1000}
                      placeholder="https://"
                      aria-invalid={!!evidenceErrors[i] || undefined}
                      className={FIELD}
                    />
                    {evidenceErrors[i] && <span className="mt-1 block text-xs text-red-800">{evidenceErrors[i]}</span>}
                  </label>
                  {evidence.length > 1 && (
                    <button
                      type="button"
                      onClick={() => setEvidence(evidence.filter((_, j) => j !== i))}
                      className="min-h-11 px-2 text-sm text-ink-600 hover:text-red-800"
                      aria-label={`移除佐證網址 ${i + 1}`}
                    >
                      移除
                    </button>
                  )}
                </div>
              ))}
              {serverFields.evidence_urls?.[0] && <p className="text-xs text-red-800">{serverFields.evidence_urls[0]}</p>}
              {evidence.length < EVIDENCE_MAX && (
                <button type="button" onClick={() => setEvidence([...evidence, ""])} className={LINK_BTN}>
                  再加一個網址
                </button>
              )}
            </fieldset>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="官網" optional error={err("website")}>
                <input type="url" inputMode="url" value={website} onChange={(e) => setWebsite(e.target.value)} maxLength={500} placeholder="https://" aria-invalid={!!err("website") || undefined} className={FIELD} />
              </Field>
              <Field label="公開聯絡電話或信箱" optional error={err("public_contact")}>
                <input value={publicContact} onChange={(e) => setPublicContact(e.target.value)} maxLength={200} className={FIELD} />
              </Field>
            </div>
            <Field label="最近一年財報或年報網址" optional error={err("report_url")}>
              <input type="url" inputMode="url" value={reportUrl} onChange={(e) => setReportUrl(e.target.value)} maxLength={1000} placeholder="https://" aria-invalid={!!err("report_url") || undefined} className={FIELD} />
            </Field>
            <Field label="組織介紹" optional error={err("intro")} hint={`${intro.length}／${INTRO_MAX} 字`}>
              <textarea value={intro} onChange={(e) => setIntro(e.target.value)} maxLength={INTRO_MAX} rows={3} className={`${FIELD} field-sizing-content`} />
            </Field>
          </section>

          <section className="surface space-y-4 p-4 sm:p-5">
            <StepHeading n={3}>申請人</StepHeading>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="姓名" error={err("applicant_name")}>
                <input value={applicantName} onChange={(e) => setApplicantName(e.target.value)} maxLength={30} autoComplete="name" className={FIELD} />
              </Field>
              <Field label="單位信箱" error={err("applicant_email")}>
                <input
                  type="email"
                  value={applicantEmail}
                  onChange={(e) => setApplicantEmail(e.target.value)}
                  maxLength={254}
                  autoComplete="email"
                  aria-invalid={!!err("applicant_email") || undefined}
                  className={FIELD}
                />
              </Field>
            </div>
            <p className="-mt-2 text-xs text-ink-600">
              用官網網域的信箱會收到驗證碼，驗證後核准時就直接成為組織頁的管理者；其他信箱也能送，管理者由管理員另外確認。
            </p>
            <fieldset>
              <legend className="mb-2 text-sm font-medium text-ink-700">跟組織的關係</legend>
              <div className="flex flex-wrap gap-2">
                {RELATIONS.map(([v, l]) => (
                  <label
                    key={v}
                    className="flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border border-ink-300 bg-white px-3 py-2 text-sm has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50"
                  >
                    <input type="radio" name="relation" value={v} checked={relation === v} onChange={() => setRelation(v)} />
                    {l}
                  </label>
                ))}
              </div>
              {err("relation") && <p className="mt-1 text-xs text-red-800">{err("relation")}</p>}
            </fieldset>
            {relation === "other" && (
              <Field label="說明你跟組織的關係" error={err("relation_note")}>
                <input value={relationNote} onChange={(e) => setRelationNote(e.target.value)} maxLength={100} placeholder="例：志工隊長" className={FIELD} />
              </Field>
            )}
            <p className="text-xs text-ink-600">
              申請人的姓名、信箱與關係只有你和本站管理員看得到，不會公開（見
              <TextLink href="/privacy#data" className="mx-1">
                隱私權政策
              </TextLink>
              ）。
            </p>
            <label className="flex items-start gap-2 text-sm text-ink-800">
              <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} className="mt-1" />
              <span>我確認以上資料正確，且有權代表組織申請</span>
            </label>
            {err("confirm") && <p className="text-xs text-red-800">{err("confirm")}</p>}
            <div className="flex justify-end">
              <button type="submit" disabled={!canSend} className={PRIMARY}>
                {sending ? <BusyLabel>送出中…</BusyLabel> : edit ? "重新送出" : "送出申請"}
              </button>
            </div>
            {error && (
              <p role="alert" className="text-sm text-red-800">
                {error}
              </p>
            )}
          </section>
        </form>
      )}
    </div>
  );
}

function PrecheckResult({ check, error }: { check: Precheck | null; error: string }) {
  if (error) {
    return (
      <p role="alert" className="text-sm text-red-800">
        {error}
      </p>
    );
  }
  if (!check) return null;
  switch (check.result) {
    case "format":
      return (
        <p role="alert" className="text-sm text-red-800">
          統一編號是 8 碼數字，你打了 {check.ubn.length} 碼。
        </p>
      );
    case "checksum":
      return (
        <p role="alert" className="text-sm text-red-800">
          統一編號好像打錯了，請再核對一次。
        </p>
      );
    case "listed":
      return (
        <div role="status" className="space-y-2 rounded-xl bg-brand-50 p-3 text-sm text-ink-800 ring-1 ring-brand-100">
          <p className="font-medium">這個組織已經收錄，不用再申請。</p>
          <p className="flex flex-wrap gap-x-5 gap-y-2">
            <TextLink href={`/orgs/${check.org.ubn}`}>看 {check.org.name} 的組織頁</TextLink>
            <TextLink href={`/orgs/${check.org.ubn}/manage`}>認領這個組織頁</TextLink>
          </p>
        </div>
      );
    case "pending":
      return (
        <p role="status" className="rounded-xl bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-amber-100">
          這個組織已有人申請、審核中，不能重複申請。
        </p>
      );
    case "available":
      return (
        <p role="status" className="text-sm text-emerald-800">
          <span aria-hidden className="mr-1">
            ✓
          </span>
          站上還沒有這個統編，請往下填組織資料。
        </p>
      );
  }
}

function Suggestions({ items }: { items: OrgSuggestion[] }) {
  return (
    <section aria-labelledby="apply-suggest" className="rounded-xl border border-dashed border-ink-300 bg-white/60 p-3">
      <h3 id="apply-suggest" className="text-sm font-medium text-ink-700">
        你可能在找
      </h3>
      <p className="mt-0.5 text-xs text-ink-600">如果其中一個就是你的組織，不用申請，到組織頁認領就好。</p>
      <ul className="mt-2 space-y-1.5">
        {items.map((o) => (
          <li key={o.ubn} className="text-sm">
            {/* 開新分頁：不要讓填到一半的表單被換掉 */}
            <Link
              href={`/orgs/${o.ubn}`}
              target="_blank"
              rel="noopener"
              className="text-brand-800 underline underline-offset-2"
            >
              {o.name}
            </Link>
            <span className="ml-2 text-xs text-ink-600 tabular-nums">{[o.city, `統編 ${o.ubn}`].filter(Boolean).join("｜")}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Done({ app, onChange }: { app: Submitted; onChange: (s: Submitted) => void }) {
  return (
    <div className="space-y-4">
      <section role="status" className="surface space-y-2 p-4 sm:p-5">
        <h2 className="font-semibold text-ink-900">
          <span aria-hidden className="mr-1 text-emerald-700">
            ✓
          </span>
          申請已送出
        </h2>
        <p className="text-sm text-ink-700">
          管理員會核對「{app.name}」（統編 {app.ubn}）的資料與佐證，約 5 個工作天。核准後就會建立組織頁。
        </p>
        {app.email_verified && <p className="text-sm text-emerald-800">信箱 {app.applicant_email} 已驗證。</p>}
        <p className="text-sm">
          <TextLink href="/orgs/apply/mine">查看進度</TextLink>
          <span className="ml-2 text-ink-600">之後也可以從右上角帳號旁的「我的申請」進去。</span>
        </p>
      </section>
      {app.code_pending && <CodeForm app={app} onChange={onChange} />}
    </div>
  );
}

function CodeForm({ app, onChange }: { app: Submitted; onChange: (s: Submitted) => void }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [wait, setWait] = useState(app.resend_wait);
  const url = `/api/org-applications/${app.id}`;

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
      onChange(await api<Submitted>(`${url}/verify`, { method: "POST", body: { code } }));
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
      const next = await api<Submitted>(`${url}/resend`, { method: "POST" });
      setNotice(`已重寄到 ${app.applicant_email}`);
      setWait(next.resend_wait);
      setCode("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="surface space-y-4 p-4 sm:p-5">
      <h2 className="font-semibold text-ink-900">輸入信箱驗證碼</h2>
      <p className="text-sm text-ink-700">
        驗證碼已寄到 {app.applicant_email}，30 分鐘內有效。驗證後，核准時你就直接成為這個組織頁的管理者；不驗證申請照樣在審核。
      </p>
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
      <button type="button" onClick={resend} disabled={busy || wait > 0} className={LINK_BTN}>
        {wait > 0 ? `重寄驗證碼（${wait} 秒後）` : "重寄驗證碼"}
      </button>
    </section>
  );
}
