import { notFound, redirect } from "next/navigation";
import { Suspense } from "react";

import { PageLoader } from "@/components/ui";
import { getTopics } from "@/lib/server-api";

// LK-165：/rankings 直接帶到最近一個申報完整的年度（今年還在申報，排第二選擇）
async function GoToLatest() {
  const { ranking_years: years, since_roc_year: since } = await getTopics();
  const done = years.find((y) => y.year < since + 4) ?? years[0];
  if (!done) notFound();
  redirect(`/rankings/${done.year}`);
  return null;
}

export default function RankingsIndex() {
  return (
    <Suspense fallback={<PageLoader />}>
      <GoToLatest />
    </Suspense>
  );
}
