import Link from "next/link";

/**
 * 捐款企業頁的資料範圍說明（LK-149）：只收得到依法必須公開、或當事方自己公開的捐贈，
 * 「名單上沒有」不等於「沒捐」。附連結請捐款方、受贈方提供公開資料。
 * LK-320：整張卡在排行後面，排行上方只留一句（DonorCoverageLink）連過來。
 */
const SOURCES = [
  "衛福部勸募捐贈人清冊：只涵蓋有辦公益勸募的組織",
  "財團法人每年公開的捐贈名單清冊",
  "上市櫃公司在公開資訊觀測站的重大訊息：金額達門檻才須公告",
  "保險業公開的捐贈情形表",
];

/** 排行上方那一句（LK-320）：點了跳到下面整張說明卡。用一般錨點，搜尋條件與頁碼留在網址上 */
export function DonorCoverageLink() {
  return (
    <a href="#coverage" className="inline-flex min-h-11 items-center gap-1 text-sm text-brand-800 underline underline-offset-2 hover:text-brand-950 md:min-h-0">
      只列公開紀錄，名單上沒有不代表沒捐
      <span aria-hidden className="inline-block">↓</span>
    </a>
  );
}

export function DonorCoverageNote() {
  return (
    <section aria-labelledby="coverage" className="surface grid gap-5 p-4 sm:p-5 md:grid-cols-[1fr_1fr_auto] md:items-start">
      <div>
        <h2 id="coverage" className="font-display max-md:scroll-mt-14 text-lg font-bold text-ink-900">
          這份名單不是全部
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-ink-700">
          臺灣沒有規定企業公開每一筆捐款，本站只收得到依法必須公開、或當事方自己公開的紀錄：
        </p>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-ink-700">
          {SOURCES.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ul>
      </div>
      <div>
        <h3 className="font-bold text-ink-900">所以看排行時</h3>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-ink-700">
          <li>名單上沒有，不代表沒有捐款。</li>
          <li>中小企業、未上市櫃公司、捐給沒辦勸募的組織，多半查不到。</li>
          <li>金額可能只是一部分；排名只比「公開紀錄」裡的多寡。</li>
        </ul>
      </div>
      <div className="md:w-56">
        <p className="text-sm text-ink-700">你是捐款的企業，或收到捐款的組織？</p>
        <Link
          href="/donors/submit"
          className="mt-2 inline-flex min-h-11 items-center rounded-xl bg-brand-400 px-4 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300"
        >
          提供捐贈資料
        </Link>
      </div>
    </section>
  );
}
