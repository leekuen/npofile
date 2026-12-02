import Link from "next/link";

import type { OrgMediaItem } from "@/lib/types";

/** 活動照片（LK-70）：組織自己上傳、聲明有權授權的照片。沒照片整區不出現。 */
export function OrgPhotos({ ubn, photos }: { ubn: string; photos: OrgMediaItem[] }) {
  if (!photos.length) return null;
  return (
    <section aria-labelledby="org-photos">
      <h2 id="org-photos" className="mb-3 font-display text-xl font-bold text-ink-900">
        活動照片
      </h2>
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {photos.map((p) => (
          <li key={p.id}>
            <figure className="space-y-1.5">
              <a href={p.url} target="_blank" rel="noopener" className="block overflow-hidden rounded-xl bg-ink-100">
                {/* eslint-disable-next-line @next/next/no-img-element -- 同源 API 的 WebP，已縮好 */}
                <img
                  src={p.url}
                  alt={p.caption || "活動照片"}
                  width={p.width}
                  height={p.height}
                  loading="lazy"
                  className="aspect-[4/3] h-auto w-full object-cover"
                />
              </a>
              {(p.caption || p.photographer) && (
                <figcaption className="text-xs text-ink-700">
                  {p.caption}
                  {p.photographer && <span className="text-ink-500">{p.caption ? "｜" : ""}攝影：{p.photographer}</span>}
                </figcaption>
              )}
            </figure>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-ink-500">
        照片由組織提供
        <span aria-hidden className="mx-1.5 text-ink-300">
          ·
        </span>
        <Link
          href={`/orgs/${ubn}?tab=impact&report=image#data-notice`}
          scroll={false}
          className="text-brand-800 underline underline-offset-2 hover:text-brand-900"
        >
          申請移除
        </Link>
      </p>
    </section>
  );
}
