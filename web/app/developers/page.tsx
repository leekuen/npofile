import type { Metadata } from "next";
import type { ReactNode } from "react";

import { DocPage, DocSection } from "@/components/doc-page";
import { TextLink } from "@/components/ui";
import { API_ENDPOINTS, curlCommand, type ApiEndpoint } from "@/lib/api-docs";
import { absoluteUrl, SITE_URL } from "@/lib/site";

// LK-176：公開唯讀 API v1 的中文文件。端點、參數、回應範例在 lib/api-docs.json（後端測試拿它跟 openapi.json 比對）。
export const metadata: Metadata = {
  title: "公開 API",
  description:
    "非營利檔案 NPOFile 的公開 API：免申請、免金鑰，用統一編號或名稱查台灣非營利組織的公開募款、裁罰、政府補助與企業捐款，回傳 JSON，附 OpenAPI 規格。",
  alternates: { canonical: "/developers" },
};

const TOC = [
  ["start", "快速開始"],
  ["limits", "限次"],
  ["license", "授權與引用"],
  ["endpoints", "端點"],
  ["errors", "錯誤碼"],
  ["versioning", "版本承諾"],
  ["open-data", "整批資料"],
  ["mcp", "給 AI 助理（MCP）"],
] as const;

const ERRORS = [
  ["400", "bad_request", "參數錯誤，例如統一編號不是 8 碼、level 不在 0～4"],
  ["404", "not_found", "查無這個組織、捐款人或端點"],
  ["405", "method_not_allowed", "只接受 GET"],
  ["429", "rate_limited", "超過限次；Retry-After 標頭是幾秒後再試"],
  ["503", "unavailable", "服務暫時無法使用，請稍後再試"],
] as const;

function Code({ children }: { children: ReactNode }) {
  return <code className="rounded bg-ink-100 px-1.5 py-0.5 font-mono text-[0.85em] break-all text-ink-900">{children}</code>;
}

/** 程式碼區：長的一行左右捲動，不換行（curl 指令換行就不能照貼）。
 * contain:inline-size：不讓長的那一行把整頁撐寬（手機上會整頁變寬、頁首只剩半邊） */
function CodeBlock({ children, label }: { children: string; label: string }) {
  return (
    <pre
      aria-label={label}
      tabIndex={0}
      className="overflow-x-auto rounded-lg bg-ink-900 [contain:inline-size] px-4 py-3 font-mono text-xs leading-6 whitespace-pre text-ink-50 sm:text-[0.8rem]"
    >
      <code>{children}</code>
    </pre>
  );
}

function withSite(value: unknown): string {
  return JSON.stringify(value, null, 2).replaceAll("{SITE}", SITE_URL);
}

function Endpoint({ e }: { e: ApiEndpoint }) {
  return (
    <section id={e.id} aria-labelledby={`${e.id}-title`} className="scroll-mt-24 space-y-3 border-t border-ink-200 pt-6">
      <div className="space-y-1">
        <h3 id={`${e.id}-title`} className="text-lg font-bold text-ink-900">
          {e.title}
        </h3>
        <p className="font-mono text-sm break-all text-brand-900">GET {e.path}</p>
      </div>
      <p>{e.purpose}</p>
      {e.params.length > 0 && (
        <dl className="grid gap-x-4 gap-y-1.5 text-sm sm:grid-cols-[7rem_minmax(0,1fr)]">
          {e.params.map((p) => (
            <div key={p.name} className="contents">
              <dt className="font-mono text-ink-900">{p.name}</dt>
              <dd className="break-all text-ink-700">{p.desc}</dd>
            </div>
          ))}
        </dl>
      )}
      <CodeBlock label={`${e.title}的 curl 範例`}>{curlCommand(SITE_URL, e.example)}</CodeBlock>
      <details className="rounded-lg border border-ink-200 bg-white">
        <summary className="min-h-11 cursor-pointer px-4 py-2.5 text-sm font-medium text-ink-800">回應範例</summary>
        <div className="px-4 pb-4">
          <CodeBlock label={`${e.title}的回應範例`}>{withSite(e.response)}</CodeBlock>
        </div>
      </details>
    </section>
  );
}

// LK-178：可以在 AI 助理裡問的例句
const MCP_EXAMPLES = [
  "臺北市兒少領域，近 5 年公開募款最多的是哪幾個組織？",
  "均一平台教育基金會有沒有被裁罰？",
  "台積電近 5 年捐給哪些組織？",
] as const;

export default function DevelopersPage() {
  const base = absoluteUrl("/api/v1/");
  const mcp = absoluteUrl("/mcp");
  const spec = absoluteUrl("/api/v1/openapi.json");
  return (
    <DocPage
      eyebrow="給開發者"
      title="公開 API"
      lead="免申請、免金鑰。用統一編號或名稱查組織的公開募款、裁罰、政府補助與企業捐款，回傳 JSON。"
      updated="2026 年 12 月 2 日"
      toc={TOC}
    >
      <DocSection id="start" title="快速開始">
        <ul className="list-disc space-y-2 pl-5">
          <li>
            網址開頭：<Code>{base}</Code>，全部用 GET，回傳 UTF-8 的 JSON。
          </li>
          <li>
            OpenAPI 3.1 規格：<TextLink href={spec}>{spec}</TextLink>，可直接匯入 GPTs Actions、Postman 或程式產生器。
          </li>
          <li>任何網站的網頁都能直接用瀏覽器呼叫（已開放跨網域），不帶 cookie。</li>
        </ul>
        <CodeBlock label="快速開始的 curl 範例">{curlCommand(SITE_URL, API_ENDPOINTS[0].example)}</CodeBlock>
        <p>
          每個回應都有 <Code>meta</Code>：資料日期 <Code>data_date</Code>、本站對應頁 <Code>source_url</Code>、授權{" "}
          <Code>license</Code>、出處文字 <Code>attribution</Code>。數字的算法跟站上同名的數字相同，口徑見
          <TextLink href="/about" className="ml-1">
            資料說明
          </TextLink>
          。
        </p>
      </DocSection>

      <DocSection id="limits" title="限次">
        <ul className="list-disc space-y-2 pl-5">
          <li>每個 IP 每分鐘 60 次、每天 5,000 次。</li>
          <li>
            捐款類（<Code>{"/orgs/{ubn}/donors"}</Code>、<Code>/donors</Code>、<Code>{"/donors/{id}"}</Code>）另計每天 500 次；
            <Code>{"/donors/{id}"}</Code> 只回捐款最多的 10 個受贈組織，完整名單看捐款企業頁。
          </li>
          <li>
            超過回 429，<Code>Retry-After</Code> 標頭是幾秒後再試。
          </li>
          <li>
            回應標頭 <Code>X-RateLimit-Remaining</Code> 是這一分鐘還剩幾次，<Code>X-RateLimit-Reset</Code> 是幾秒後重新計算；
            <Code>X-RateLimit-Remaining-Day</Code> 是今天還剩幾次，捐款類另看 <Code>X-RateLimit-Remaining-Donors-Day</Code>。
          </li>
        </ul>
      </DocSection>

      <DocSection id="license" title="授權與引用">
        <ul className="list-disc space-y-2 pl-5">
          <li>
            本站整理的部分採
            <TextLink href="https://creativecommons.org/licenses/by/4.0/deed.zh-hant" className="mx-1">
              CC BY 4.0
            </TextLink>
            授權；原始政府資料依《政府資料開放授權條款－第 1 版》，並以原提供機關的公告為準。
          </li>
          <li>
            引用時請寫「資料來源：非營利檔案 NPOFile」與資料日期，並連回回應裡的 <Code>source_url</Code>。
          </li>
          <li>個人捐款人不在 API 裡，只有企業與團體；個人姓名本站任何地方都不公開。政府機關不算捐款人，名稱被政府清冊遮住的企業與團體也不列，兩種都不在捐款人的資料裡。</li>
        </ul>
      </DocSection>

      <DocSection id="endpoints" title="端點">
        <div className="space-y-8">
          {API_ENDPOINTS.map((e) => (
            <Endpoint key={e.id} e={e} />
          ))}
        </div>
      </DocSection>

      <DocSection id="errors" title="錯誤碼">
        <p>
          錯誤一律回 <Code>{'{"error": {"code", "message"}}'}</Code>，程式請依 <Code>code</Code> 判斷。
        </p>
        <div className="overflow-x-auto [contain:inline-size]">
          <table className="w-full min-w-[32rem] text-left text-sm">
            <thead className="border-b border-ink-300 text-ink-700">
              <tr>
                <th className="py-2 pr-4 font-semibold whitespace-nowrap">狀態碼</th>
                <th className="py-2 pr-4 font-semibold">code</th>
                <th className="py-2 font-semibold">什麼時候</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ink-200">
              {ERRORS.map(([status, code, when]) => (
                <tr key={status}>
                  <td className="py-2 pr-4 font-mono">{status}</td>
                  <td className="py-2 pr-4 font-mono">{code}</td>
                  <td className="py-2 text-ink-800">{when}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DocSection>

      <DocSection id="versioning" title="版本承諾">
        <ul className="list-disc space-y-2 pl-5">
          <li>v1 的欄位只加不刪，也不改意思；程式請忽略看不懂的新欄位。</li>
          <li>要刪欄位或改格式會開 v2，並提前 3 個月在這一頁公告；v1 在那之前照常服務。</li>
        </ul>
      </DocSection>

      <DocSection id="open-data" title="整批資料">
        <p>
          要整批分析，請下載
          <TextLink href="/data" className="mx-1">
            開放資料
          </TextLink>
          （CSV、JSON，每天更新），不必一頁一頁打 API。企業捐款明細不提供整批下載，請看各組織頁與捐款企業頁。
        </p>
      </DocSection>

      <DocSection id="mcp" title="給 AI 助理（MCP）">
        <p>
          把下面的網址加進 Claude、ChatGPT 這類支援 MCP 的 AI 助理，它回答時就能查本站的即時資料，並附上組織頁連結。不用登入、只能讀。
        </p>
        <CodeBlock label="MCP 伺服器網址">{mcp}</CodeBlock>
        <ul className="list-disc space-y-2 pl-5">
          <li>Claude：設定 → 連接器 → 新增自訂連接器，名稱填「NPOFile」，網址貼上面那一行。</li>
          <li>ChatGPT：設定 → 應用程式與連接器 → 進階設定，開啟開發者模式 → 建立連接器，網址貼上面那一行，驗證方式選「不需要」。</li>
          <li>其他支援遠端 MCP（Streamable HTTP）的工具：伺服器網址同上，不用金鑰。</li>
        </ul>
        <p>可以這樣問：</p>
        <ul className="list-disc space-y-2 pl-5">
          {MCP_EXAMPLES.map((q) => (
            <li key={q}>{q}</li>
          ))}
        </ul>
        <p>
          可用的查詢：搜尋組織、查組織資料（內容同組織頁的 Markdown 版）、搜尋捐款企業與團體、查捐款企業、領域清單。每次查詢算進上面的限次；本站只列事實，不替組織打分數或背書。
        </p>
      </DocSection>
    </DocPage>
  );
}
