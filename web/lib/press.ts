// 新聞室（LK-189）：新聞稿內文的簡易排版、RSS、結構化資料。純函式，方便 make test-web。
// 內文只認五種寫法：空一行分段、「## 」小標、「- 」條列、單獨一行「[圖1]」放圖（LK-314）、「[組織卡片]」到「[/組織卡片]」是組織卡片（LK-315）；網址與信箱自動變連結。不收 HTML（照字面顯示）。

export type PressRow = {
  slug: string;
  title: string;
  summary: string;
  published_at: string;
  updated_at: string;
};

export type PressKit = { about: string; contact: string };

export type PressIndex = { releases: PressRow[]; kit: PressKit };

export type PressImage = { number: number; url: string; width: number; height: number; alt: string; caption: string };

/** 組織卡片用到的組織（LK-315）：名稱已去掉開頭的法人別 */
export type PressOrg = { ubn: string; name: string; logo_url: string | null };

export type PressDetail = PressRow & { body: string; images: PressImage[]; orgs?: PressOrg[]; kit: PressKit };

export type OrgCardGroup = {
  code: string;
  label: string;
  tagline: string;
  items: { ubn: string; question: string; intro: string }[];
};

export type Inline = { kind: "text"; text: string } | { kind: "link"; text: string; href: string };

export type Block =
  | { kind: "heading"; text: string }
  | { kind: "paragraph"; lines: Inline[][] }
  | { kind: "list"; items: Inline[][] }
  | { kind: "image"; number: number }
  | { kind: "orgs"; groups: OrgCardGroup[] };

// 跟後台 server/press/admin.py 的 IMAGE_LINE 同一個規則：單獨一行才算
const IMAGE_RE = /^\[圖([1-9][0-9]?)\]$/;

// http(s) 網址或信箱；網址結尾的中文標點、括號、句點不算進去
const LINK_RE = /(https?:\/\/[^\s<>"'（）「」，。、；！？]+)|([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})/g;

/** 一行字切成文字與連結 */
export function inline(text: string): Inline[] {
  const out: Inline[] = [];
  let last = 0;
  for (const m of text.matchAll(LINK_RE)) {
    let raw = m[0];
    const trail = raw.match(/[.,:;!?)]+$/);
    if (trail) raw = raw.slice(0, -trail[0].length);
    const start = m.index ?? 0;
    if (start > last) out.push({ kind: "text", text: text.slice(last, start) });
    out.push({ kind: "link", text: raw, href: m[1] ? raw : `mailto:${raw}` });
    last = start + raw.length;
  }
  if (last < text.length) out.push({ kind: "text", text: text.slice(last) });
  return out;
}

// 組織卡片：跟後台 server/press/org_cards.py 同一個規則，後台存檔時已擋掉寫錯的，這裡看不懂的行直接略過
const ORG_CARDS_RE = /^[^\S\n]*\[組織卡片\][^\S\n]*\n([\s\S]*?)^[^\S\n]*\[\/組織卡片\][^\S\n]*$/m;

const FIELD_CODES: Record<string, string> = {
  社會福利: "welfare",
  教育: "education",
  文化藝術: "culture",
  醫療健康: "health",
  環境保護: "environment",
  動物保護: "animal",
  國際援助: "international",
  人權與公民: "rights",
};

/** 「[組織卡片]」中間那幾行：領域｜一句話、統編｜問題｜介紹 */
export function parseOrgCards(text: string): OrgCardGroup[] {
  const groups: OrgCardGroup[] = [];
  for (const line of text.split("\n")) {
    const cells = line.split(/[｜|]/).map((c) => c.trim());
    if (cells.length === 3 && /^[0-9]{8}$/.test(cells[0])) {
      groups.at(-1)?.items.push({ ubn: cells[0], question: cells[1], intro: cells[2] });
    } else if (cells.length === 2 && FIELD_CODES[cells[0]]) {
      groups.push({ code: FIELD_CODES[cells[0]], label: cells[0], tagline: cells[1], items: [] });
    }
  }
  return groups.filter((g) => g.items.length > 0);
}

/** 內文切成段落、小標、條列、圖、組織卡片 */
export function parseBody(body: string): Block[] {
  // split 帶一個括號群組：單數位置是卡片裡的文字，其他是一般內文
  return body
    .replace(/\r\n?/g, "\n")
    .split(new RegExp(ORG_CARDS_RE, "gm"))
    .flatMap((part, i): Block[] => {
      if (i % 2 === 0) return parseText(part);
      const groups = parseOrgCards(part);
      return groups.length ? [{ kind: "orgs", groups }] : [];
    });
}

function parseText(body: string): Block[] {
  const blocks: Block[] = [];
  for (const chunk of body.split(/\n\s*\n/)) {
    const lines = chunk.split("\n").map((l) => l.trim()).filter(Boolean);
    let para: string[] = [];
    let list: string[] = [];
    const flush = () => {
      if (para.length) blocks.push({ kind: "paragraph", lines: para.map(inline) });
      if (list.length) blocks.push({ kind: "list", items: list.map(inline) });
      para = [];
      list = [];
    };
    for (const line of lines) {
      const image = line.match(IMAGE_RE);
      if (image) {
        flush();
        blocks.push({ kind: "image", number: Number(image[1]) });
      } else if (line.startsWith("## ")) {
        flush();
        blocks.push({ kind: "heading", text: line.slice(3).trim() });
      } else if (/^[-•]\s/.test(line)) {
        if (para.length) {
          blocks.push({ kind: "paragraph", lines: para.map(inline) });
          para = [];
        }
        list.push(line.replace(/^[-•]\s+/, ""));
      } else {
        if (list.length) {
          blocks.push({ kind: "list", items: list.map(inline) });
          list = [];
        }
        para.push(line);
      }
    }
    flush();
  }
  return blocks;
}

/** 內文轉成純文字（結構化資料 articleBody 用）；orgs 給組織卡片換上名稱 */
export function plainBody(body: string, orgs: PressOrg[] = []): string {
  const text = (l: Inline[]) => l.map((x) => x.text).join("");
  return parseBody(body)
    .flatMap((b): string[] => {
      switch (b.kind) {
        case "image":
          return [];
        case "heading":
          return [b.text];
        case "paragraph":
          return [b.lines.map(text).join("\n")];
        case "list":
          return [b.items.map((l) => `・${text(l)}`).join("\n")];
        case "orgs":
          return b.groups.map((g) =>
            [
              `${g.label}：${g.tagline}`,
              ...g.items.flatMap((x) => {
                const org = orgs.find((o) => o.ubn === x.ubn);
                return org ? [`・${org.name}：${x.question}${x.intro}`] : [];
              }),
            ].join("\n"),
          );
      }
    })
    .join("\n\n");
}

/** 台灣時間的日期：2026 年 12 月 2 日 */
export function pressDate(iso: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Taipei",
    year: "numeric",
    month: "numeric",
    day: "numeric",
  }).formatToParts(new Date(iso));
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return `${get("year")} 年 ${Number(get("month"))} 月 ${Number(get("day"))} 日`;
}

/** 修改日跟發布日不是同一天，才另外寫更新日期 */
export function updatedLater(row: Pick<PressRow, "published_at" | "updated_at">): boolean {
  return pressDate(row.updated_at) !== pressDate(row.published_at);
}

function xml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;")
    // XML 1.0 不允許的控制字元直接拿掉
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "");
}

/** RSS 2.0：新聞稿列表（最多 20 篇） */
export function pressRss(siteUrl: string, siteName: string, rows: PressRow[]): string {
  const items = rows
    .slice(0, 20)
    .map((r) => {
      const url = `${siteUrl}/press/${r.slug}`;
      return [
        "    <item>",
        `      <title>${xml(r.title)}</title>`,
        `      <link>${xml(url)}</link>`,
        `      <guid isPermaLink="true">${xml(url)}</guid>`,
        `      <pubDate>${new Date(r.published_at).toUTCString()}</pubDate>`,
        `      <description>${xml(r.summary)}</description>`,
        "    </item>",
      ].join("\n");
    })
    .join("\n");
  const last = rows[0] ? `\n    <lastBuildDate>${new Date(rows[0].published_at).toUTCString()}</lastBuildDate>` : "";
  return `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>${xml(`${siteName} 新聞室`)}</title>
    <link>${xml(`${siteUrl}/press`)}</link>
    <atom:link href="${xml(`${siteUrl}/press/feed.xml`)}" rel="self" type="application/rss+xml" />
    <description>${xml(`${siteName} 發布的新聞稿`)}</description>
    <language>zh-TW</language>${last}
${items}
  </channel>
</rss>
`;
}
