import type { Metadata } from "next";
import { Suspense } from "react";

import { UnsubscribePanel } from "@/components/watch-panel";
import { Card, PageHeader, Skeleton } from "@/components/ui";

export const metadata: Metadata = { title: "取消關注通知", robots: { index: false } };

export default function UnsubscribePage() {
  return (
    <div className="mx-auto max-w-md space-y-5 sm:py-8">
      <PageHeader title="取消關注通知" />
      <Card>
        <Suspense fallback={<Skeleton className="h-10 w-full" />}>
          <UnsubscribePanel />
        </Suspense>
      </Card>
    </div>
  );
}
