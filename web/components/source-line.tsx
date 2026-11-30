import type { ReactNode } from "react";
import type { FinancialYear } from "@/lib/types";
import { TextLink } from "./ui";

/** 數字下方的一行來源（LK-92，參照 Charity Navigator 每個數字下的「Source: … Fiscal Year 2025.」）。
 * 灰色小字；內容由呼叫端組，這裡只管長相一致。 */
export function SourceLine({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <p className={`text-xs text-ink-600 ${className}`}>來源：{children}</p>;
}

/** 程式讀出來的數字要標出來（AI 讀取／影像辨識），連到既有的「怎麼產生的」說明 */
export function MethodTag({ method }: { method: FinancialYear["method"] }) {
  const label = method === "ai" ? "AI 讀取" : method === "ocr" ? "影像辨識" : null;
  if (!label) return null;
  return (
    <>
      <span className="ml-1.5 inline-block rounded bg-ink-100 px-1.5 whitespace-nowrap text-ink-700">{label}</span>
      <TextLink href="/about#ai" className="ml-1.5 whitespace-nowrap">
        怎麼產生的
      </TextLink>
    </>
  );
}

/** 一個財務年度的來源：報告標題（有網址就連過去）、民國年度、讀取方式 */
export function FinancialSourceLine({ f, className = "" }: { f: FinancialYear; className?: string }) {
  const title = f.document_title || "組織公開的財務報告";
  return (
    <SourceLine className={className}>
      {f.document_url ? <TextLink href={f.document_url}>{title}</TextLink> : title}，民國 {f.year} 年度
      <MethodTag method={f.method} />
    </SourceLine>
  );
}
