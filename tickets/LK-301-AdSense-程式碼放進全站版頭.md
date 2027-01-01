---
id: LK-301
title: AdSense 程式碼放進全站版頭
status: 完成        # 待開發 | 開發中 | 完成 | 作廢
roles: [訪客]
owner: claude-cc-LK-301
depends: [LK-289]
spec: docs/SPEC.md#3-功能細節
created: 2026-12-15
updated: 2026-12-26
---

## 目的（要解決什麼問題）

案主在 AdSense 後台送網站審核，Google 要求把 adsbygoogle.js 程式碼貼在網站 `<head>`。LK-289 只在搜尋結果版位出現時才插入程式，首頁版頭沒有，審核抓不到。

## 需求細節

- `app/layout.tsx`：有設發布商 ID（`NEXT_PUBLIC_ADSENSE_CLIENT`）時，全站 `<head>` 輸出 `<script id="adsbygoogle-js" async src=…adsbygoogle.js?client=ca-pub-…>`，並加 `<meta name="google-adsense-account">`。
- id 與 `components/ad-slot.tsx` 相同，版位元件不會重複載入。
- 沒設發布商 ID 時什麼都不輸出，跟原本一樣。
- 只載入程式、不會自己出廣告；AdSense 後台不要開「自動廣告」，否則全站都會跳廣告（LK-289 決定只放單一版位）。

## 條件確認

不適用：不讓任何資料出現或消失，只多載入一支 Google 的程式。

## 這次可能會弄壞什麼

- W1 `?notrack=1` 的瀏覽器現在也會載入 adsbygoogle.js（版頭是伺服器輸出，讀不到這個瀏覽器設定）；但版位元件仍不畫 `<ins>`、不 push，所以不會算曝光。
- W2 CSP 目前是只回報不擋，且開廣告時已放寬 https:，不影響。

## 驗收標準

- 帶發布商 ID 建置：首頁、/about 的 `<head>` 都有 adsbygoogle-js script（本機 next build 已確認）。
- W1 帶 `?notrack=1` 開搜尋頁：版位不畫 `<ins>`（LK-305 合流時一起走查）。
- W2 正式站主控台沒有 CSP 阻擋 adsbygoogle.js 的錯誤（LK-305 上線後確認）。

## 走查

走查（HTML 檢查）W1（2026-12-20，LK-305 本機建置）：首頁伺服器輸出的 `<head>` 有 adsbygoogle.js；版位元件 web/components/ad-slot.tsx 在這條分支沒有改動（對 origin/prod 的 diff 為空），`?notrack=1` 的處理沿用 LK-289，沒有另外實測。

⚠️ 走查未完成
· 沒走的是：W2 正式站主控台 CSP 回報
· 為什麼：要上線後才看得到正式站的 CSP 回報
· 誰該補走：LK-305 上線後由 agent 用瀏覽器看正式站主控台

### 正式站驗收（2026-12-26，claude-orca-作票）

- 走查（HTML 檢查）正式站首頁、`/about` 的 `<head>` 都有 adsbygoogle.js 與發布商編號。
- 走查（HTML 檢查）W1 正式站搜尋頁帶 `?notrack=1`：沒有 `<ins>` 版位（不帶也沒有，目前搜尋頁本來就沒有出現版位）。
- 走查（HTTP 腳本）W2 正式站的 CSP 違規回報（198 筆）裡沒有 adsbygoogle.js。
