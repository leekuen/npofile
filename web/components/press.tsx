import Link from "next/link";
import { notFound } from "next/navigation";
import type { CSSProperties, ReactNode } from "react";

import { jsonLdString } from "@/lib/org-seo";
import { type Inline, type PressImage, type PressKit, type PressOrg, parseBody, plainBody, pressDate, updatedLater } from "@/lib/press";
import { ApiUnavailableError, getPressIndex, getPressRelease } from "@/lib/server-api";
import { absoluteUrl, SITE_EMAIL } from "@/lib/site";
import { pressArticleJsonLd } from "@/lib/structured-data";

import { PressCopy } from "./press-copy";
import { PressOrgCards } from "./press-org-cards";
import { EmptyState, ErrorBox, LoadingHint, PageHeader, SectionHeading, Skeleton, TextLink } from "./ui";

const LINK = "text-brand-800 underline underline-offset-2 [overflow-wrap:anywhere] hover:text-brand-900";

function InlineText({ parts }: { parts: Inline[] }) {
  return (
    <>
      {parts.map((p, i) =>
        p.kind === "link" ? (
          <a key={i} href={p.href} className={LINK} {...(p.href.startsWith("http") ? { rel: "noopener" } : {})}>
            {p.text}
          </a>
        ) : (
          <span key={i}>{p.text}</span>
        ),
      )}
    </>
  );
}

/** 圖在電腦版最高幾 px：直式圖才不會占滿好幾個畫面 */
const IMAGE_MAX_HEIGHT = 640;

/** 內文的圖（LK-314）：先算好寬度，載入時文字不跳動；點圖開原尺寸 */
function PressFigure({ image }: { image: PressImage }) {
  const capped = Math.min(image.width, Math.round((IMAGE_MAX_HEIGHT * image.width) / image.height));
  const width = { "--w": `${image.width}px`, "--w-md": `${capped}px` } as CSSProperties;
  return (
    <figure className="space-y-2 py-2">
      <a
        href={image.url}
        target="_blank"
        rel="noopener"
        style={width}
        className="mx-auto block w-[min(100%,var(--w))] md:w-[min(100%,var(--w-md))]"
      >
        {/* eslint-disable-next-line @next/next/no-img-element -- 同源 API 的 WebP，已縮好 */}
        <img src={image.url} alt={image.alt} width={image.width} height={image.height} className="h-auto w-full rounded-xl" />
      </a>
      {image.caption && <figcaption className="text-center text-sm text-ink-600">{image.caption}</figcaption>}
    </figure>
  );
}

/** 新聞稿內文：段落、小標、條列、圖、組織卡片（寫法見 lib/press.ts）；全部當文字輸出，不吃 HTML */
export function PressBody({ body, images = [], orgs = [] }: { body: string; images?: PressImage[]; orgs?: PressOrg[] }) {
  return (
    <div className="space-y-4 leading-relaxed text-ink-800">
      {parseBody(body).map((b, i) => {
        if (b.kind === "heading") {
          return (
            <h2 key={i} className="pt-2 font-display text-xl font-bold text-ink-900">
              {b.text}
            </h2>
          );
        }
        if (b.kind === "image") {
          const image = images.find((x) => x.number === b.number);
          return image ? <PressFigure key={i} image={image} /> : null;
        }
        if (b.kind === "orgs") return <PressOrgCards key={i} groups={b.groups} orgs={orgs} />;
        if (b.kind === "list") {
          return (
            <ul key={i} className="list-disc space-y-1.5 pl-5">
              {b.items.map((item, j) => (
                <li key={j}>
                  <InlineText parts={item} />
                </li>
              ))}
            </ul>
          );
        }
        return (
          <p key={i}>
            {b.lines.map((line, j) => (
              <span key={j}>
                {j > 0 && <br />}
                <InlineText parts={line} />
              </span>
            ))}
          </p>
        );
      })}
    </div>
  );
}

/** 媒體聯絡：後台沒填就請記者寫信到官方信箱或用回報表單（LK-276） */
export function PressContact({ contact }: { contact: string }) {
  if (!contact) {
    return (
      <p className="text-ink-700">
        採訪或其他問題，請寫信到
        <TextLink href={`mailto:${SITE_EMAIL}`} className="mx-1">
          {SITE_EMAIL}
        </TextLink>
        ，或用
        <TextLink href="/about#report" className="mx-1">
          資料說明的回報表單
        </TextLink>
        留言（不用登入）。
      </p>
    );
  }
  return <PressBody body={contact} />;
}

function Unavailable() {
  return <ErrorBox title="目前讀不到新聞室">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="space-y-3">
      <SectionHeading id={id}>{title}</SectionHeading>
      {children}
    </section>
  );
}

const DOWNLOADS = [
  { href: "/brand/npofile-wordmark.svg", label: "字標", what: "SVG 向量檔" },
  { href: "/brand/npofile-icon.svg", label: "圖示", what: "SVG 向量檔" },
  { href: "/brand/og-default.png", label: "分享圖", what: "PNG，1200 × 630" },
];

function MediaKit({ kit }: { kit: PressKit }) {
  return (
    <>
      <Section id="logo" title="Logo">
        <ul className="surface divide-y divide-ink-100">
          {DOWNLOADS.map((d) => (
            <li key={d.href} className="flex flex-wrap items-center gap-x-4 gap-y-0.5 px-4 py-3 text-sm sm:px-5">
              <a href={d.href} download className={`${LINK} inline-flex min-h-11 items-center font-medium md:min-h-0`}>
                下載{d.label}
              </a>
              <span className="text-ink-600">{d.what}</span>
            </li>
          ))}
        </ul>
      </Section>
      <Section id="about-npofile" title="關於 NPOFile">
        <PressCopy text={kit.about} />
      </Section>
      <Section id="contact" title="媒體聯絡">
        <PressContact contact={kit.contact} />
      </Section>
    </>
  );
}

/** 新聞室列表＋媒體素材（LK-189） */
export async function PressIndexView() {
  let data;
  try {
    data = await getPressIndex();
  } catch (e) {
    if (e instanceof ApiUnavailableError) return <Unavailable />;
    throw e;
  }
  return (
    <div className="space-y-10">
      <Section id="releases" title="新聞稿">
        {data.releases.length === 0 ? (
          <EmptyState title="還沒有新聞稿" />
        ) : (
          <ul className="surface divide-y divide-ink-100">
            {data.releases.map((r) => (
              <li key={r.slug} className="px-4 py-4 sm:px-5">
                <p className="text-sm text-ink-600">
                  <time dateTime={r.published_at}>{pressDate(r.published_at)}</time>
                </p>
                <h3 className="mt-1 text-lg font-semibold text-ink-900">
                  <Link href={`/press/${r.slug}`} className="underline-offset-2 hover:text-brand-800 hover:underline">
                    {r.title}
                  </Link>
                </h3>
                <p className="mt-1 text-ink-700">{r.summary}</p>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <MediaKit kit={data.kit} />
    </div>
  );
}

export function PressIndexSkeleton() {
  return (
    <div className="space-y-4">
      <LoadingHint />
      <Skeleton className="h-28 w-full" />
      <Skeleton className="h-28 w-full" />
    </div>
  );
}

/** 單篇新聞稿（LK-189）：草稿或不存在 404 */
export async function PressArticleView({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  let r;
  try {
    r = await getPressRelease(slug);
  } catch (e) {
    if (e instanceof ApiUnavailableError) return <Unavailable />;
    throw e;
  }
  if (!r) notFound();
  const pageUrl = absoluteUrl(`/press/${r.slug}`);
  // 只算內文真的放出來的圖
  const imageUrls = parseBody(r.body).flatMap((b) =>
    b.kind === "image" ? r.images.filter((x) => x.number === b.number).map((x) => x.url) : [],
  );
  return (
    <article className="mx-auto max-w-3xl space-y-8">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(pressArticleJsonLd(pageUrl, { ...r, body: plainBody(r.body, r.orgs), imageUrls })) }}
      />
      <PageHeader
        crumbs={[{ href: "/", label: "首頁" }, { href: "/press", label: "新聞室" }, { label: "新聞稿" }]}
        title={r.title}
        description={
          <div className="space-y-3">
            <p className="text-sm text-ink-600">
              <time dateTime={r.published_at}>{pressDate(r.published_at)}</time> 發布
              {updatedLater(r) && (
                <>
                  ・<time dateTime={r.updated_at}>{pressDate(r.updated_at)}</time> 更新
                </>
              )}
            </p>
            <p className="text-lg leading-relaxed text-ink-800">{r.summary}</p>
          </div>
        }
      />
      <PressBody body={r.body} images={r.images} orgs={r.orgs} />
      <footer className="space-y-6 border-t border-ink-200 pt-6">
        <Section id="about-npofile" title="關於 NPOFile">
          <p className="leading-relaxed text-ink-800">{r.kit.about}</p>
        </Section>
        <Section id="contact" title="媒體聯絡">
          <PressContact contact={r.kit.contact} />
        </Section>
        <p>
          <TextLink href="/press">回新聞室</TextLink>
        </p>
      </footer>
    </article>
  );
}

export function PressArticleSkeleton() {
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <LoadingHint />
      <Skeleton className="h-10 w-3/4" />
      <Skeleton className="h-40 w-full" />
    </div>
  );
}
