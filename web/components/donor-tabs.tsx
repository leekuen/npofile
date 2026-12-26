import Link from "next/link";

// 圖示只當輔助，旁邊一定有字（LK-235）
function BuildingIcon() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="size-5 shrink-0">
      <path d="M4 21V5a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v16M15 9h4a1 1 0 0 1 1 1v11M3 21h18M8 8h3M8 12h3M8 16h3" />
    </svg>
  );
}

function PersonIcon() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="size-5 shrink-0">
      <circle cx="12" cy="8" r="3.5" />
      <path d="M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5" />
    </svg>
  );
}

const TABS = [
  { key: "companies", href: "/donors", label: "企業與團體", icon: <BuildingIcon /> },
  { key: "politicians", href: "/politicians", label: "政治人物", icon: <PersonIcon /> },
] as const;

/** 捐款人入口（LK-229）：企業與政治人物兩個分頁，各自是獨立的頁面。
 * LK-235：使用者反映看不出可以切換 → 上方加一句提問、按鈕放大加圖示、外框更亮；手機兩顆平分整排。 */
export function DonorTabs({ current, compact }: { current: (typeof TABS)[number]["key"]; compact?: boolean }) {
  return (
    <nav aria-labelledby="donor-tabs-label" className={compact ? "mb-4 md:mb-7" : "mb-7"}>
      <p id="donor-tabs-label" className="mb-2 text-sm font-medium text-white/85">
        想看誰捐的？點這裡切換
      </p>
      <ul className="grid grid-cols-2 gap-1 rounded-2xl bg-white/15 p-1.5 ring-1 ring-white/30 md:inline-grid md:rounded-full">
        {TABS.map((t) => {
          const active = t.key === current;
          return (
            <li key={t.key}>
              <Link
                href={t.href}
                aria-current={active ? "page" : undefined}
                className={`flex min-h-12 items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-base transition-colors md:rounded-full md:px-6 ${
                  active ? "bg-white font-bold text-brand-900 shadow-md" : "font-semibold text-white hover:bg-white/15"
                }`}
              >
                {t.icon}
                {t.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
