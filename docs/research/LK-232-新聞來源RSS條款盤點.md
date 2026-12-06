# LK-232 新聞來源 RSS 條款盤點（2026-12-06）

用途：NPOFile（非營利、非商業）每小時讀 RSS，標題＋前言只在記憶體裡比對組織名稱與政治人物名冊；資料庫只存標題、媒體、日期、原文連結，前台列標題連回原文。不存內文、圖片，不重刊前言。

判斷標準：條款**明文允許**非商業／網站使用（標出處、連回）才收；只限個人閱讀、要事先授權、找不到任何說明、robots 擋 RSS 路徑，一律不收。
紅線：不寫信、不申請 API 要授權；不繞過驗證碼或 robots。只讀公開頁面。

## 已採用

| 媒體 | RSS | 條款依據 | 備註 |
|---|---|---|---|
| 中央社（LK-55） | feeds.feedburner.com/rsscna/{social,lifehealth,local,culture,politics,finance,technology} | RSS 頁明文同意個人、非營利組織之非商業用途，標「中央通訊社」、不得引用全文 | 每份 20 則，涵蓋 7～94 小時 |
| 自由時報（LK-55） | news.ltn.com.tw/rss/{all,society,life,local,art,opinion,politics,business}.xml | RSS 頁明文同意非營利機構網站、個人及 Blog 非商業用途免費使用，須標明出處 | 每份 40 則；**all 只涵蓋約 1.2 小時**、local 3.3、life 4.8 |
| **報導者（LK-232 新增）** | https://www.twreporter.org/a/rss2.xml | 授權頁 https://www.twreporter.org/a/license-footer ：一般內容 CC BY-NC-ND 3.0 台灣（標示來源與作者、非商業、不改作）；feed `<copyright>` 也標同一授權。評論專欄、照片圖表影音不在 CC 內——本站不存這些。另寫「不授權政黨或政治人物使用」，本站不是政黨或政治人物。 | robots `*` Allow /（只擋 AI 爬蟲 UA；本站用自己的 UA）。量少：每份 10 則、約一週 |

## 不採用

| 媒體 | 有沒有 RSS | 條款／robots | 結論 |
|---|---|---|---|
| 卓越新聞獎基金會 | feja.org.tw/feed/ | https://feja.org.tw/copyright ：歡迎轉載、註明出處、不得竄改，商業使用要同意 → 條款可 | 內容是媒體產業週報，跟 NPO 捐贈幾乎無關，不收（以後要可直接加） |
| 公視新聞網 | news.pts.org.tw/xml/newsfeed.xml（Atom） | https://news.pts.org.tw/service/2025-07-29 ：非商業合理使用也要「獲公視基金會同意」 | 要事先同意 |
| 聯合新聞網 | udn.com/rssfeed/news/2/… | https://udn.com/page/topic/495 ：未經事前授權不得轉貼、重製、公開傳輸；robots 註解：條款以外用途一律不允許 | 要事先授權（LK-55 也已排除） |
| ETtoday | feedburner ettoday/{charity,society,local,…} | https://www.ettoday.net/member/clause_copyright.php ：無書面同意禁止提供第三人，例外只有「個人、非商業」 | 網站用途不在例外 |
| 中時新聞網 | 查不到（舊 /rss/ 404） | — | 沒有 RSS |
| TVBS | 查不到 | https://www.tvbs.com.tw/policies/copyright ：只限個人非商業，其他要書面同意 | 不收 |
| 民視、三立、中廣 | 查不到 | 查不到 | 不收 |
| Yahoo 奇摩新聞 | tw.news.yahoo.com/rss | 新聞 RSS 沒有使用說明（「非營利可用」那句在 Yahoo 股市 RSS 說明，不適用新聞）；內容多為轉載 | 不清楚（LK-55 也已排除） |
| 風傳媒 | /api/getRss/… | robots 對 `*` Disallow `/api/*`；頁尾「未經授權不得轉載」 | robots 擋 |
| 上報 | /createRSS.php | robots Disallow `/createRSS.php` | robots 擋 |
| 鏡週刊／鏡新聞 | 只有 Google News sitemap | https://www.mirrormedia.mg/story/webauthorize/ ：未經授權禁止重製轉載 | 不收 |
| NOWnews | 查不到 | https://www.nownews.com/copyright ：限個人非商業、不得提供公眾 | 不收 |
| 華視 | /rss/ 回 410 | — | 已停止提供 |
| 台視 | RSSHandler.ashx?d=news&t=… | RSS 說明頁只有「版權所有」，沒授權字句 | 不清楚 |
| Rti 央廣 | rti.org.tw/rss（前言是全文） | 授權辦法要填申請單審查（非營利也一樣） | 要申請 |
| 新頭殼（LK-55） | 有 | 限讀者個人閱讀、不得串接到其他公開平台 | 不收 |
| Google 新聞（LK-55） | 有 | robots Disallow /、限個人 | 不收 |
| 環境資訊中心 | 改版後查不到 | https://e-info.org.tw/copyright ：全站 CC BY-NC-ND 4.0 | 條款可，**沒有 RSS**；日後恢復可優先加 |
| NPOst 公益交流站 | npost.tw/feed（最新 2026-10-19） | 關於頁：引用或發佈請洽 NPOst | 要洽談 |
| 台灣醒報、台灣好新聞、勁報、立報 | 查不到 | — | 不收 |

## 為什麼 prod 幾乎沒排進待整理（2026-12-06 在 prod 容器實測）

- prod 近期新聞 94 則（中央社 14、自由時報 80），標題有捐贈字的 1 則；待整理 1 則、新聞捐贈 0 筆。
- 那一刻 16 份 RSS 共 432 則，有捐贈關鍵字 10 則；其中只有 2 則比到「有資料的組織」才排隊。
  其他 8 則：受贈方是學校、政府、寺廟、個人或國外，對不到站上組織（本來就不能存）；**1 則是落選參選人捐選舉補助款助弱勢**（洪資森，名冊目前只收當選人，LK-231 擴大後才對得到）。
- 結論：瓶頸不是 `has_keyword` 太窄，也不是 `skip_reason` 太嚴（有資料 vs 全部組織比到的一樣），而是
  1. **讀得太稀**：自由時報 all 40 則只涵蓋約 1.2 小時，每 2 小時讀一次會漏掉近一半；local、life 也只有 3～5 小時。→ 改每小時讀，並補 00:15、01:15 兩輪。
  2. **政治人物新聞沒有排隊路徑**：排隊只看「近期新聞比到有資料的組織」。→ 新增：名冊上的人＋名字旁身分字（`politicians.pick`）＋捐贈字也排隊；受贈方之後仍要對到站上組織才存。
  3. 也放寬成「提到站上任一組織」（不限有資料），規則同 extract 對受贈方的比對。
- 組織簡稱（「家扶基金會」對「台灣兒童暨家庭扶助基金會」）對不到，是存檔端的問題，不在這張票。
