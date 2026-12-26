import type { Metadata } from "next";
import { Suspense } from "react";

import { reportDescription, YearReportSkeleton, YearReportView } from "@/components/year-report";
import { reportPath, reportTitle } from "@/lib/report";
import { getYearReport } from "@/lib/server-api";

// LK-303：年度公益勸募數據報告，每年一頁；年度範圍同 /rankings/[year]，其他年度 404
export async function generateMetadata({ params }: PageProps<"/reports/[year]">): Promise<Metadata> {
  const { year } = await params;
  let r;
  try {
    r = await getYearReport(year);
  } catch {
    return { title: "年度公益勸募數據報告", robots: { index: false } };
  }
  if (!r) return { title: "找不到這一年的報告", robots: { index: false } };
  const title = reportTitle(r.year);
  const description = reportDescription(r);
  const canonical = reportPath(r.year);
  const shareImage = { url: `${canonical}/share.png`, width: 1200, height: 630, alt: title };
  return {
    title,
    description,
    alternates: { canonical },
    // LK-306：每年一張分享圖（帶實募大數字）；產圖失敗時路由自己會回全站共用圖
    openGraph: { type: "article", title, description, url: canonical, locale: "zh_TW", images: [shareImage] },
    twitter: { card: "summary_large_image", title, description, images: [shareImage] },
  };
}

export default function ReportPage({ params }: PageProps<"/reports/[year]">) {
  return (
    <Suspense fallback={<YearReportSkeleton />}>
      <YearReportView params={params} />
    </Suspense>
  );
}
