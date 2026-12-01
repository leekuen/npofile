"use client";

import { useEffect } from "react";

import { ErrorBox, TextLink } from "@/components/ui";
import { SITE_NAME } from "@/lib/site";

// LK-138：頁面讀資料時出了沒預料到的錯，顯示中文說明與「再試一次」，不出現英文預設錯誤畫面
export default function SiteError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="space-y-4">
      <title>{`頁面暫時無法顯示｜${SITE_NAME}`}</title>
      <ErrorBox title="這個頁面暫時無法顯示">資料服務可能暫時沒有回應，請再試一次；還是不行的話，稍後再回來看看。</ErrorBox>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3 text-sm">
        <button
          type="button"
          onClick={() => retry()}
          className="min-h-[44px] rounded-xl bg-brand-400 px-4 py-2.5 font-semibold text-brand-900 shadow-sm transition-colors hover:bg-brand-300"
        >
          再試一次
        </button>
        <TextLink href="/">回到首頁</TextLink>
      </div>
    </div>
  );
}
