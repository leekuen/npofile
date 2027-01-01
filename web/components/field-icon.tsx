import type { ReactNode } from "react";

import { avatarColor } from "@/lib/org-avatar";

/** 領域小圖示（LK-78）：首頁領域方塊與領域標題用。線條圖、純裝飾（領域名稱一定寫在旁邊）。 */
const PATHS: Record<string, ReactNode> = {
  // 企業捐款名單的服務對象（LK-383）
  children: (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="M9 10.5v.01M15 10.5v.01M9 14.5c1.6 1.8 4.4 1.8 6 0M12 4c-.5-1.5.5-2.5 2-2" />
    </>
  ),
  disability: (
    <>
      <circle cx="10" cy="4.5" r="1.5" />
      <path d="M10 8v6h5l2.5 5M10 10.5h4" />
      <path d="M7.5 12a5 5 0 1 0 6.5 6" />
    </>
  ),
  elderly: (
    <>
      <circle cx="10" cy="5" r="2" />
      <path d="M10 9c-2 1-2.500 3-2 5l1 2-1.500 5M10 9l3 4h3M9 16l3 2v3M16 13v8" />
    </>
  ),
  poor: (
    <>
      <path d="M4 11l8-7 8 7v8.500a.5.5 0 0 1-.5.500h-15a.5.5 0 0 1-.5-.500z" />
      <path d="M12 17s-3-1.800-3-4a1.600 1.600 0 0 1 3-.800 1.600 1.600 0 0 1 3 .800c0 2.200-3 4-3 4z" />
    </>
  ),
  welfare: <path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z" />,
  education: (
    <>
      <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H11v15H5.5A1.5 1.5 0 0 0 4 20.5z" />
      <path d="M20 5.5A1.5 1.5 0 0 0 18.5 4H13v15h5.5a1.5 1.5 0 0 1 1.5 1.5z" />
    </>
  ),
  culture: (
    <>
      <path d="M12 3a9 9 0 1 0 0 18c1.1 0 1.5-.8 1.5-1.5 0-1-.8-1.4-.8-2.3 0-.8.7-1.2 1.5-1.2H17a4 4 0 0 0 4-4C21 6.6 17 3 12 3z" />
      <circle cx="7.5" cy="11" r="1" />
      <circle cx="10" cy="7.5" r="1" />
      <circle cx="14.5" cy="7.5" r="1" />
    </>
  ),
  health: <path d="M3 12h4l2-5 4 10 2-5h6" />,
  environment: (
    <>
      <path d="M5 19c0-8 5-13 14-14-1 9-6 14-14 14z" />
      <path d="M5 19l7-7" />
    </>
  ),
  animal: (
    <>
      <circle cx="6.5" cy="10" r="1.6" />
      <circle cx="10" cy="6.5" r="1.6" />
      <circle cx="14" cy="6.5" r="1.6" />
      <circle cx="17.5" cy="10" r="1.6" />
      <path d="M8 16.5c0-2.5 1.8-4.5 4-4.5s4 2 4 4.5c0 1.5-1.2 2.5-2.5 2.5-.7 0-1-.4-1.5-.4s-.8.4-1.5.4C9.2 19 8 18 8 16.5z" />
    </>
  ),
  international: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18" />
      <path d="M12 3c2.5 2.7 3.5 5.7 3.5 9s-1 6.3-3.5 9c-2.5-2.7-3.5-5.7-3.5-9s1-6.3 3.5-9z" />
    </>
  ),
  rights: (
    <>
      <path d="M12 4v16M8 20h8M5 7h14" />
      <path d="M5 7l-2.5 6a2.5 2.5 0 0 0 5 0zM19 7l-2.5 6a2.5 2.5 0 0 0 5 0z" />
    </>
  ),
};

export function FieldIcon({ code, size = "md" }: { code: string; size?: "sm" | "md" }) {
  const color = avatarColor(code);
  const box = size === "sm" ? "size-9 rounded-xl" : "size-12 rounded-2xl";
  const icon = size === "sm" ? "size-5" : "size-6";
  return (
    <span
      aria-hidden
      className={`inline-flex shrink-0 items-center justify-center ${box}`}
      style={{ backgroundColor: `${color}14`, color }}
    >
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" className={icon}>
        {PATHS[code] ?? <circle cx="12" cy="12" r="8" />}
      </svg>
    </span>
  );
}
