import type { Metadata } from "next";
import { Suspense } from "react";

import { WatchPanel } from "@/components/watch-panel";
import { PageHeader, Skeleton } from "@/components/ui";

// LK-187：只有本人看得到自己的關注，不讓搜尋引擎收錄
export const metadata: Metadata = { title: "我的關注", robots: { index: false } };

export default function WatchPage() {
  return (
    <div className="mx-auto max-w-2xl space-y-5 sm:py-4">
      <PageHeader title="我的關注" />
      <Suspense fallback={<Skeleton className="h-40 w-full rounded-2xl" />}>
        <WatchPanel />
      </Suspense>
    </div>
  );
}
