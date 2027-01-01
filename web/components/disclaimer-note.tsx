import { LEVEL_PENALTY_DISCLAIMER, PENALTY_DISCLAIMER, PENALTY_REPORT_TEXT, penaltyReportHref } from "@/lib/disclaimers";

import { TextLink } from "./ui";

/** 清單、推薦卡旁的一行小字（LK-158）：層級不是背書、裁罰以原機關公告為準。全站同一句，字在 lib/disclaimers.ts */
export function LevelPenaltyNote({ className = "" }: { className?: string }) {
  return <p className={`text-xs text-ink-600 ${className}`}>{LEVEL_PENALTY_DISCLAIMER}</p>;
}

/** 裁罰紀錄旁的說明＋回報入口（LK-158）：被收錄的組織不用另外找管道 */
export function PenaltyNote({ ubn, className = "" }: { ubn: string; className?: string }) {
  return (
    <p className={`text-xs text-ink-600 ${className}`}>
      本站{PENALTY_DISCLAIMER}；
      <TextLink href={penaltyReportHref(ubn)} scroll={false}>
        {PENALTY_REPORT_TEXT}
      </TextLink>
    </p>
  );
}
