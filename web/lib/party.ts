// 政黨顏色與簡稱（LK-230）：照國內開票網站、民調圖表的慣例（色碼參考維基百科政黨顏色）。
// 顏色只當輔助，畫面上一定和政黨文字一起出現。

export interface PartyStyle {
  /** 標籤上的字（簡稱）；表上沒有的小黨用全名 */
  short: string;
  /** 政黨全名（滑鼠移上去、報讀器） */
  full: string;
  color: string;
}

const NONPARTISAN = "#9CA3AF";
const OTHER = "#64748B";

// 名冊（中選會、立法院）上的寫法 → 簡稱、顏色
const PARTIES: Record<string, [string, string]> = {
  中國國民黨: ["國民黨", "#000099"],
  民主進步黨: ["民進黨", "#1B9431"],
  台灣民眾黨: ["民眾黨", "#28C8C8"],
  時代力量: ["時代力量", "#FBBE01"],
  親民黨: ["親民黨", "#FF6310"],
  新黨: ["新黨", "#FFDB00"],
  台灣基進: ["台灣基進", "#A73F24"],
  綠黨: ["綠黨", "#73BF00"],
  社會民主黨: ["社民黨", "#FF0088"],
  綠黨社會民主黨聯盟: ["綠社盟", "#4DAF4A"],
  台灣團結聯盟: ["台聯", "#C69E6A"],
  台聯黨: ["台聯", "#C69E6A"],
  勞動黨: ["勞動黨", "#E60012"],
  無黨籍及未經政黨推薦: ["無黨籍", NONPARTISAN],
  無黨籍: ["無黨籍", NONPARTISAN],
  無黨團結聯盟: ["無盟", "#C0C0C0"],
};

/** 名冊上的政黨 → 標籤樣式；空白回 null（不顯示標籤） */
export function partyStyle(party: string | null | undefined): PartyStyle | null {
  const full = (party ?? "").trim();
  if (!full) return null;
  const hit = PARTIES[full.replace("臺灣", "台灣")];
  return hit ? { short: hit[0], full, color: hit[1] } : { short: full, full, color: OTHER };
}

// ── 政治人物列表依政黨切換（LK-233） ──────────────────────────────────

/** 人數不到這個數的政黨（含名冊上沒寫政黨的）併成「其他」，切換列才不會一排一人一顆 */
export const MIN_PARTY_GROUP = 3;
export const OTHER_GROUP = "其他";

export interface PartyGroup {
  /** 網址上的值，也是按鈕上的字：政黨簡稱或「其他」 */
  key: string;
  color: string | null;
  count: number;
}

/** 這群人有哪些政黨可切：人數多的在前；人數不夠的併成「其他」放最後 */
export function partyGroups(parties: (string | null | undefined)[]): PartyGroup[] {
  const tally = new Map<string, { color: string; count: number }>();
  let other = 0;
  for (const p of parties) {
    const s = partyStyle(p);
    if (!s) {
      other += 1;
      continue;
    }
    const t = tally.get(s.short) ?? { color: s.color, count: 0 };
    t.count += 1;
    tally.set(s.short, t);
  }
  const groups: PartyGroup[] = [];
  for (const [key, t] of tally) {
    if (t.count >= MIN_PARTY_GROUP) groups.push({ key, color: t.color, count: t.count });
    else other += t.count;
  }
  groups.sort((a, b) => b.count - a.count);
  if (other > 0) groups.push({ key: OTHER_GROUP, color: null, count: other });
  return groups;
}

/** 這個人屬於哪一組（要跟 partyGroups 用同一群人算出來的分組比） */
export function inPartyGroup(party: string | null | undefined, group: string, groups: PartyGroup[]): boolean {
  const short = partyStyle(party)?.short;
  if (group === OTHER_GROUP) return !short || !groups.some((g) => g.key === short && g.key !== OTHER_GROUP);
  return short === group;
}
