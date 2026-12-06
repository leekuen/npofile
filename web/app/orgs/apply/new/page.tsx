import type { Metadata } from "next";
import { Suspense } from "react";

import { OrgApplyForm } from "@/components/org-apply-form";
import { PageHeader } from "@/components/ui";

// 申請收錄表單（LK-221）：站上查不到的組織由承辦人登入後申請。只給申請人用，不進搜尋引擎。
export const metadata: Metadata = { title: "申請收錄", robots: { index: false } };

export default function OrgApplyNewPage() {
  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <PageHeader
        crumbs={[{ href: "/", label: "組織" }, { href: "/orgs/apply", label: "申請收錄須知" }, { label: "申請收錄" }]}
        title="申請收錄"
        description="站上查不到你的組織？填這張表，管理員核對後就會建立組織頁。"
      />
      {/* ?edit=<id>（LK-223 退回後修改重送）用 useSearchParams，要包 Suspense */}
      <Suspense fallback={<span className="skeleton-shine block h-40 w-full rounded-2xl bg-ink-100" aria-hidden />}>
        <OrgApplyForm />
      </Suspense>
    </div>
  );
}
