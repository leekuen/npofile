import Link from "next/link";

const TABS = [
  { key: "companies", href: "/donors", label: "企業與團體" },
  { key: "politicians", href: "/politicians", label: "政治人物" },
] as const;

/** 捐款人入口（LK-229）：企業與政治人物兩個分頁，各自是獨立的頁面。
 * 放在色帶最上面，長得跟首頁「幫我挑｜查資料庫」一樣（home-guide 的 ModeTabs 深色版）。 */
export function DonorTabs({ current }: { current: (typeof TABS)[number]["key"] }) {
  return (
    <nav aria-label="捐款人類型" className="mb-7 flex">
      <ul className="inline-flex rounded-full bg-white/10 p-1 text-sm font-medium">
        {TABS.map((t) => {
          const active = t.key === current;
          return (
            <li key={t.key}>
              <Link
                href={t.href}
                aria-current={active ? "page" : undefined}
                className={`flex min-h-11 items-center rounded-full px-5 py-2 transition-colors md:min-h-0 ${
                  active ? "bg-white font-bold text-brand-900 shadow-sm" : "text-white/80 hover:text-white"
                }`}
              >
                {t.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
