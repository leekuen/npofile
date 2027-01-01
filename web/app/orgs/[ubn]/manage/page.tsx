import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ClaimPanel } from "@/components/org-claim";
import { OrgMediaManager } from "@/components/org-media-manager";
import { ErrorBox, PageHeader, PageLoader } from "@/components/ui";
import { ApiUnavailableError, getOrg } from "@/lib/server-api";
import type { OrgDetail } from "@/lib/types";

// 組織管理頁（LK-193）：組織承辦人認領組織頁；認領後的管理功能也放這裡。只給本人看，不進搜尋引擎。
export const metadata: Metadata = { title: "組織管理", robots: { index: false } };

export default function ManagePage({ params }: PageProps<"/orgs/[ubn]/manage">) {
  return (
    <Suspense fallback={<PageLoader />}>
      <ManageView params={params} />
    </Suspense>
  );
}

async function ManageView({ params }: { params: Promise<{ ubn: string }> }) {
  const { ubn } = await params;
  let org: OrgDetail | null;
  try {
    org = await getOrg(ubn);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return <ErrorBox title="目前讀不到這個組織的資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
    }
    throw e;
  }
  if (!org) notFound();

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <PageHeader
        crumbs={[
          { href: "/", label: "組織" },
          { href: `/orgs/${org.ubn}`, label: org.name },
          { href: `/orgs/${org.ubn}/kit`, label: "組織工具包" },
          { label: "組織管理" },
        ]}
        title="組織管理"
        description={`${org.name}的承辦人認領這個組織頁後，可以看更多同議題組織的資助者（企業與基金會前 10 家、政府補助機關全部），也可以自己上傳標誌與活動照片。`}
      />
      <ClaimPanel ubn={org.ubn} website={org.website}>
        <OrgMediaManager ubn={org.ubn} />
      </ClaimPanel>
    </div>
  );
}
