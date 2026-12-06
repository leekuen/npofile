import type { Metadata } from "next";

import { OrgApplicationsMine } from "@/components/org-applications-mine";
import { PageHeader } from "@/components/ui";

// 申請收錄的進度（LK-223）：只給本人看，不進搜尋引擎
export const metadata: Metadata = { title: "我的申請", robots: { index: false } };

export default function MyApplicationsPage() {
  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <PageHeader crumbs={[{ href: "/", label: "組織" }, { label: "我的申請" }]} title="我的申請" description="申請收錄的組織審到哪裡。" />
      <OrgApplicationsMine />
    </div>
  );
}
