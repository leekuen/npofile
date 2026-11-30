"use client";

import { useState } from "react";

import { formatRocDate } from "@/lib/format";
import type { OrgSocial, OrgUpdates } from "@/lib/types";

import { REPORT_EVENT, type ReportPrefill } from "./report-form";
import { TextLink } from "./ui";

/** 「申請移除」：打開本頁的資料回報表單，類型選「希望下架」並帶好是哪一則（LK-69，同 LK-61 的回報） */
export function RemovalLink({ what }: { what: string }) {
  function open() {
    const detail: ReportPrefill = { kind: "remove", message: `申請移除：${what}` };
    window.dispatchEvent(new CustomEvent(REPORT_EVENT, { detail }));
  }
  return (
    <button type="button" onClick={open} className="text-ink-600 underline underline-offset-2 hover:text-ink-900">
      申請移除
    </button>
  );
}

const SOCIAL_LABELS: { key: keyof Omit<OrgSocial, "youtube_channel_id">; label: string }[] = [
  { key: "facebook", label: "Facebook" },
  { key: "instagram", label: "Instagram" },
  { key: "youtube", label: "YouTube" },
];

/** 社群帳號連結（另開分頁）；基本資料與近期動態共用 */
export function SocialLinks({ social }: { social: OrgSocial }) {
  const links = SOCIAL_LABELS.filter((s) => social[s.key]);
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1">
      {links.map((s) => (
        <li key={s.key}>
          <TextLink href={social[s.key]}>{s.label}</TextLink>
        </li>
      ))}
    </ul>
  );
}

/** YouTube 最新影片：按了才向 YouTube 載入（之前不發任何請求、不放縮圖） */
function YouTubeLatest({ channelId, channelUrl }: { channelId: string; channelUrl: string }) {
  const [loaded, setLoaded] = useState(false);
  // 「上傳的影片」播放清單＝頻道 ID 的 UC 換成 UU；用不留 Cookie 的網域
  const src = `https://www.youtube-nocookie.com/embed/videoseries?list=UU${channelId.slice(2)}`;
  return (
    <div>
      {loaded ? (
        <div className="aspect-video w-full max-w-2xl overflow-hidden rounded-xl bg-ink-900">
          <iframe
            src={src}
            title="YouTube 最新影片"
            className="h-full w-full"
            allow="encrypted-media; picture-in-picture; fullscreen"
            referrerPolicy="strict-origin-when-cross-origin"
            loading="lazy"
          />
        </div>
      ) : (
        <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-ink-300 bg-ink-50 px-4 py-6 text-center">
          <button
            type="button"
            onClick={() => setLoaded(true)}
            className="rounded-xl bg-brand-400 px-4 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300"
          >
            載入 YouTube 最新影片
          </button>
          <p className="text-xs text-ink-600">按下後才會連到 YouTube，影片由 YouTube 提供</p>
        </div>
      )}
      <p className="mt-2 flex flex-wrap gap-x-3 text-xs text-ink-600">
        <span>來源：組織的 YouTube 頻道</span>
        <TextLink href={channelUrl}>到 YouTube 看全部</TextLink>
        <RemovalLink what={`YouTube 影片嵌入（${channelUrl}）`} />
      </p>
    </div>
  );
}

/** 近期動態（LK-69）：官網文章標題＋YouTube 最新影片（按了才載入）＋社群帳號連結。圖片一律不轉存。 */
export function OrgUpdatesSection({ updates }: { updates: OrgUpdates }) {
  const { social, posts } = updates;
  const channel = social?.youtube && social.youtube_channel_id;
  return (
    <section>
      <h2 className="mb-3 font-display text-xl font-bold text-ink-900">近期動態</h2>
      <div className="space-y-4">
        {posts.length > 0 && (
          <div className="surface p-4 sm:p-5">
            <h3 className="font-semibold text-ink-900">官網最新消息</h3>
            <ul className="mt-2 divide-y divide-ink-100">
              {posts.map((p) => (
                <li key={p.url} className="py-2.5 last:pb-0">
                  <TextLink href={p.url} className="break-words">
                    {p.title}
                  </TextLink>
                  {p.summary && <p className="mt-0.5 line-clamp-2 text-sm break-words text-ink-700">{p.summary}</p>}
                  <p className="mt-0.5 flex flex-wrap gap-x-1.5 text-xs text-ink-600">
                    <span className="font-num tabular-nums">{formatRocDate(p.published_on)}</span>
                    <span aria-hidden className="text-ink-300">·</span>
                    <span>組織官網</span>
                    <span aria-hidden className="text-ink-300">·</span>
                    <RemovalLink what={`「${p.title}」（${p.url}）`} />
                  </p>
                </li>
              ))}
            </ul>
          </div>
        )}
        {channel && <YouTubeLatest channelId={social.youtube_channel_id} channelUrl={social.youtube} />}
        {social && (
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
            <span className="text-ink-700">到組織的社群看更多：</span>
            <SocialLinks social={social} />
          </div>
        )}
      </div>
    </section>
  );
}
