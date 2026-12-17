"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/client-api";

/** LK-295：Portaly Payment 還在審核、只能用測試金鑰時，提醒訪客這裡不會真的扣款，並指向已能收款的 Portaly 傳送門贊助頁。
 * 換成正式金鑰後 mode 變 live，這塊自動消失；查詢失敗就不顯示（不擋贊助）。 */
export const PORTAL_SUPPORT_URL = "https://portaly.cc/npofile/support";

export function SponsorTestNotice() {
  const [mode, setMode] = useState<string | null>(null);

  useEffect(() => {
    api<{ enabled: boolean; mode: string | null }>("/api/sponsor/status")
      .then((d) => setMode(d.enabled ? d.mode : null))
      .catch(() => setMode(null));
  }, []);

  if (mode !== "test") return null;
  return (
    <p role="status" className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm leading-relaxed text-amber-900">
      金流審核中，這頁目前是測試模式，不會實際扣款。現在就想贊助，請到{" "}
      <a href={PORTAL_SUPPORT_URL} target="_blank" rel="noopener noreferrer" className="font-semibold underline">
        Portaly 贊助頁
      </a>
      。
    </p>
  );
}
