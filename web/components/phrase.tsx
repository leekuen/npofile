import { Fragment } from "react";

import { phrases } from "@/lib/phrases";

/** 中文標題只在詞與詞之間換行（LK-318）：文字內容不變，只多放 <wbr>。外層要加 break-keep（不然照樣到處能斷）與 break-words（單一個詞比欄還寬時的退路）。
 * 只在伺服器元件用：斷詞結果跟著執行環境走，兩邊各算一次可能對不起來。 */
export function Phrase({ text }: { text: string }) {
  return (
    <>
      {phrases(text).map((p, i) => (
        <Fragment key={i}>
          {i > 0 && <wbr />}
          {p}
        </Fragment>
      ))}
    </>
  );
}
