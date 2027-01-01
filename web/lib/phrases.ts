const segmenter = typeof Intl !== "undefined" && "Segmenter" in Intl ? new Intl.Segmenter("zh-Hant", { granularity: "word" }) : null;
const OPENER = /[（「『《〈【(]$/;

/**
 * 把中文標題切成可以換行的片段（LK-318）。瀏覽器預設任兩個中文字之間都能換行，
 * 手機上組織名稱會斷成「創世社／會福利基金會」。單一個字與標點併到前一段，開頭的括號併到後一段。
 */
export function phrases(text: string): string[] {
  if (!segmenter) return [text];
  const out: string[] = [];
  for (const { segment } of segmenter.segment(text)) {
    const prev = out.at(-1);
    const joins = [...segment].length === 1 && !OPENER.test(segment);
    if (prev !== undefined && (joins || OPENER.test(prev))) out[out.length - 1] = prev + segment;
    else out.push(segment);
  }
  return out;
}
