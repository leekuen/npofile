# Wikidata 研究與提案草稿（LK-179）

> 研究日期：2026-12-02。**本次對 Wikidata 零寫入**：只用公開 SPARQL（`https://query.wikidata.org/sparql`，間隔 ≥1 秒，User-Agent `NPOFile-research/1.0`）與網頁讀取。沒有登入、沒有編輯、沒有發提案、沒有在討論頁發言。
> 凡寫「查不到」，就是我讀過的頁面沒有該資訊，不是推測。

## 結論摘要

| 題 | 結論 |
|---|---|
| 1 既有屬性 | 有：**P7729「GUI number」**（台灣統一編號），8 碼，約 1,412 筆，formatter 指向經濟部商工登記。沒有 NPO 專用屬性。 |
| 2 覆蓋率 | Wikidata 上台灣 NPO 類項目約 189 個；與本站有資料的 6,726 個以名稱＋統編比對，**對上 81 個（名稱 74、僅統編 7）**；其中僅 17 個已有 P7729。 |
| 3 三條路 | A 風險高；B 規則最順但單獨做對 SEO 幫助小；C 最簡單、能在項目頁看到連結。 |
| 4 利益衝突 | 有付費／關聯揭露義務（維基媒體使用條款），Wikidata 有自己的揭露頁；站長編輯自己網站連結需在使用者頁揭露。 |
| 5 建議 | **先 C（小批次試點）＋ P7729 補齊，穩定後再走 B（P3303），A 暫緩。** |
| 6 草稿 | 見第 6 節。 |

## 1. 既有屬性

- **P7729「GUI number」**：<https://www.wikidata.org/wiki/Property:P7729>
  - 說明：Numeric identifier for business entity registered in Taiwan assigned by Ministry of Economic Affairs, Taiwan。
  - 格式正規式：`\d{8}`（與 NPOFile 8 碼統編一致）；值唯一；主體應為 organization（Q43229）或子類；需有 P17、P31。
  - formatter URL（P1630）：`https://findbiz.nat.gov.tw/fts/query/QueryBar/queryInit.do?banNo=$1`
  - 用量（SPARQL 實測 `?i wdt:P7729 ?x`）：**1,412 個項目**；屬性頁顯示總計約 1,425（含限定詞、參考）。其中 P31 直接為「非營利組織」（Q163740）者僅 5 個。
  - **已有 5 筆第三方 formatter URL（P3303）**：twincn（3 個網域）、opengovtw.com、以及官方 findbiz；各自帶限定詞 operator（P137）與 language of work or name（P407）。查詢見 §8-Q4。這是 B 路的先例。
  - 提案歷史：<https://www.wikidata.org/wiki/Wikidata:Property_proposal/Government_Uniform_Invoice_number>，2019-12-18 由 Taiwania Justo 提出，6 人明確支持，結果 Done。討論中未提及第三方網站或 NPO。
- 台灣 NPO 專用外部識別碼（例如衛福部勸募許可、社福團體編號）：用標籤／說明含 Taiwan 等關鍵字掃描屬性（§8-Q1），**沒有找到**。找到的台灣屬性都是別的領域（TaiBNET、Party Number (Taiwan) P5296 等）。
- 近年有他國「company ID」屬性（如 Hong Kong company ID P13942、Thailand company ID P13857），顯示社群接受各國公司登記號屬性，但台灣已有 P7729，不需新提。

## 2. 覆蓋率

**口徑**：Wikidata 側＝P31 為 非營利組織 Q163740／基金會 Q157031／協會 Q15911314／NGO Q79913／慈善組織 Q708676／宗教組織 Q1530022，且（P17 或 P495 為臺灣 Q865，或 P159 總部位於臺灣，或有 P7729），共 189 個不重複項目（查詢 §8-Q2）。本站側＝`/api/sitemap/orgs` 的 6,726 個有資料組織（與 `/api/stats` 的 `with_data` 相同）。
**比對**：(a) 統編：P7729 值 ∈ 本站統編集合 → 17 個；(b) 名稱：把項目中文標籤／別名去掉「財團法人／社團法人／公益社團法人／中華民國」後，與 `/api/orgs?q=` 回傳組織名稱做完全相等比對，再限定在有資料集合 → 74 個；兩者聯集 **81 個**（名稱與統編重疊 10 個；僅統編 7 個，其中有證券櫃檯買賣中心、中央通訊社、淡江大學等非典型 NPO）。名稱比對中 P7729 與本站統編**無不一致**（15 個有 P7729 者全部相符）。
**限制**：只涵蓋 P31 直接標為上述類別者；僅以中文別名完全相等比對，會漏掉改名、簡稱；Wikidata 上標為「財團法人」等台灣特有類別而未連到上述類別者不在內。實際可連結數應 ≥ 81。**81 個遠小於 6,726**——單靠既有項目，本站只有約 1.2% 的有資料組織能從 Wikidata 連入；要擴大需另建項目，而新建項目要過 Wikidata 的 notability（見 §3）。

前 20 例（依 5 年公開募款金額排序；P7729 欄＝該項目目前是否已有統編）：

| Wikidata | 統編 | 組織 | P7729 |
|---|---|---|---|
| Q717899 | 94800552 | 財團法人中華民國佛教慈濟慈善事業基金會 | 有 |
| Q10915300 | 04124664 | 財團法人台灣世界展望會 | 無 |
| Q7303967 | 03708802 | 社團法人中華民國紅十字會 | 無 |
| Q109347350 | 04130379 | 財團法人基督教芥菜種會 | 無 |
| Q48914331 | 45430504 | 社團法人台灣動物緊急救援推廣協會 | 無 |
| Q136238449 | 81598577 | 財團法人中華民國唐氏症基金會 | 有 |
| Q10927416 | 01033036 | 社團法人國際特赦組織台灣分會 | 無 |
| Q15915659 | 74990029 | 財團法人紙風車文教基金會 | 無 |
| Q140876622 | 19340872 | 財團法人罕見疾病基金會 | 無 |
| Q10909437 | 14935826 | 財團法人博幼社會福利基金會 | 無 |
| Q30941978 | 01013257 | 財團法人中華民國兒童福利聯盟基金會 | 無 |
| Q7254799 | 00968923 | 財團法人勵馨社會福利事業基金會 | 無 |
| Q28057331 | 42366634 | 社團法人台灣四十分之一移工教育文化協會 | 無 |
| Q10915612 | 13527273 | 社團法人台灣環境資訊協會 | 無 |
| Q141725022 | 91258133 | 社團法人愛女孩國際關懷協會 | 無 |
| Q133459012 | 72157711 | 社團法人台灣重新思考環境教育協會 | 無 |
| Q15902447 | 13527581 | 財團法人精神健康基金會 | 無 |
| Q7676581 | 18037789 | 社團法人台灣同志諮詢熱線協會 | 無 |
| Q124965908 | 01032732 | 社團法人台灣展翅協會 | 有 |
| Q10100934 | 00969916 | 財團法人台北市婦女救援社會福利事業基金會 | 無 |

項目頁網址皆為 `https://www.wikidata.org/wiki/Q…`。

## 3. 三條路

共通規則（原頁）：
- 新屬性要先在提案頁討論，有支持、少反對後由 property creator 或管理員建立：<https://www.wikidata.org/wiki/Wikidata:Property_proposal>。**該頁沒寫**用量門檻、notability、討論天數；這些「查不到」，要看提案頁／Property creation 相關說明或問社群。
- 編輯既有屬性頁不需 property creator／管理員權限：<https://www.wikidata.org/wiki/Wikidata:Property_creators>（該頁沒談頁面保護）。
- 外部識別碼屬性應有 instance of、formatter URL、來源網站、正規式，並建議有對應的值項目；formatter URL 變更需社群共識：<https://www.wikidata.org/wiki/Wikidata:External_identifiers>。
- 項目需符合 notability 三擇一（有 Wikimedia 連結／有嚴謹公開參考／結構需要）：<https://www.wikidata.org/wiki/Wikidata:Notability>。
- 機器人：大量自動編輯要先申請並做 50–250 筆測試：<https://www.wikidata.org/wiki/Wikidata:Bots>。對 QuickStatements 等半自動工具的門檻，我讀到的頁面沒寫（查不到）。

| | A 新屬性「NPOFile organization ID」 | B P7729 ＋ NPOFile 作 P3303 | C 項目加 P973 |
|---|---|---|---|
| 規則依據 | 提案頁（上）、External identifiers（上）；P3303 定義＝非發行機構之網站 | P3303：<https://www.wikidata.org/wiki/Property:P3303>（「for sites other than the primary issuing body」）；先例：P7729 已有 5 筆 | P973：<https://www.wikidata.org/wiki/Property:P973>；使用說明：若有專屬識別碼屬性，優先用該屬性（對 A 有利、對 C 不利）。頁面沒有關於連到自己網站的規定（查不到） |
| 工作量 | 最大：寫提案、回覆討論、通過後建屬性、再補每個項目的值（可靠 P7729 對照批次） | 中：在 P7729 頁加一筆 P3303＋限定詞 operator（需要 NPOFile 的 Wikidata 項目，operator 目前先例皆指向有項目的網站）＋language；之後不需逐項目編輯 | 小：逐項目手動加；試點 3–10 個即可 |
| 被拒風險 | **高**：新網站替自己提屬性，穩定性、規模、獨立使用者都要證明；Self-promotion 頁提醒利益衝突（<https://www.wikidata.org/wiki/Wikidata:Self-promotion>，為 essay 非政策）；本站上線時間短，無第三方使用者 | 中低：有先例；但 operator 項目需 notability，NPOFile 可能建不起來，且「商業／個人站」被視為宣傳的疑慮；也可能被要求討論共識 | 低～中：單筆編輯容易被接受，但批次或密集加自家連結易被視為宣傳；需揭露（§4） |
| 對 SEO／AI 的效益 | 最直接：項目頁出現標準化外部識別碼，RDF 輸出有 formatter | 間接：P3303 是 URI 樣板，供工具使用；是否在項目頁顯示連結，我**沒有查證**（查不到）。單獨做不會在項目頁產生連結 | 項目頁直接出現 URL 陳述句，爬蟲可見 |

## 4. 利益衝突揭露

- 維基媒體使用條款第 4 節「Paid Contributions Without Disclosure」：領取或預期領取報酬而貢獻者，須揭露雇主、客戶、受益對象與關聯；方式至少一種：使用者頁聲明、受影響頁的討論頁聲明、編輯摘要聲明。社群可採替代政策。原頁：<https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use>。
- Wikidata 的揭露頁：<https://www.wikidata.org/wiki/Wikidata:Disclosure_of_paid_editing>——須揭露付款者（含任何組織，不論法律地位）；在使用者頁以純文字或 `{{PaidContributions}}` 模板；付費編輯「可以被歡迎」但要透明；違規可能被封鎖且無須先警告。
- Wikidata 的 COI 頁只是導引頁：<https://www.wikidata.org/wiki/Wikidata:Conflict_of_interest>。Self-promotion 為 essay，不鼓勵為自己的組織／作品建項目、獨立來源才能證明 notability：<https://www.wikidata.org/wiki/Wikidata:Self-promotion>。
- **站長編輯自己網站連結是否算「付費編輯」**：規定沒有寫到這種情形（查不到）。保守做法：視為有關聯，一律揭露。

做法（使用者頁範例，英文）：
> I am the operator of NPOFile (https://npofile.leekuen.com), a Taiwanese nonprofit-transparency website. I have a conflict of interest regarding links to NPOFile. I am [not paid specifically for Wikidata edits / paid by …]. My edits adding NPOFile links are limited to items that I disclose here and in edit summaries ("COI: operator of NPOFile").

並在每次編輯摘要與提案文字開頭自述身分；提案由站長帳號發出，不要用多個帳號。

## 5. 建議與使用者要做的步驟

**建議：C 小批次試點 → B → 視情況 A。**理由：A 風險高且本站無獨立使用者可舉證；B 規則最乾淨但單獨沒有項目頁連結效果、且需 operator 項目；C 單筆即可、效果可見，但須克制數量與誠實揭露。順序：

1. 使用者開 Wikidata 帳號（自己決定是否用個人帳號）；寫使用者頁揭露（§4）。**這步與之後所有編輯都由使用者做，我不做。**
2. 先在 P7729 缺值的項目補上官方統編（來源：經濟部商工登記，非 NPOFile），這對 Wikidata 本身有益、爭議最小，約 64 個項目（§2）。
3. 在 3 個範例項目試做 P973，等 1–2 週看有沒有被回退或留言；有人質疑就停。
4. 在 Project chat 或 P7729 討論頁詢問 B（NPOFile 作 P3303）是否合適，**由使用者發言**；順便問 NPOFile 項目是否符合 notability。
5. 有獨立使用者（他站引用、論文或媒體）後再考慮 A。
6. 約 81 個覆蓋率的上限提醒：本站組織大多不在 Wikidata；別為了連結而大量新建項目。

本站要配合（**另開票，本票不做**）：
- 組織頁 JSON-LD 的 `sameAs` 加 Wikidata 項目網址（需要「統編 → QID」對照表，可由本研究的 §8 查詢產生並人工複核）。
- 本站維護穩定網址 `/orgs/<統編>` 的承諾（301、不改格式），這是 A／B 提案要寫的穩定性依據。
- 決定是否公開下載授權／資料來源說明頁，供 Wikidata 社群檢視。

## 6. 提案草稿（尚未發出；由使用者決定）

### 6.1 使用者頁揭露（英文，見 §4）

### 6.2 路徑 B：P7729 討論頁／Project chat 詢問（英文）

> **Subject: Add NPOFile as a third-party formatter URL for GUI number (P7729)?**
>
> Hello. I operate NPOFile (https://npofile.leekuen.com), a free website that publishes public-record information on Taiwanese nonprofit organizations (foundations and associations): registration, regulator penalties, public fundraising permits and annual reports, all sourced from Taiwanese government open data. Each organization has a stable page at `https://npofile.leekuen.com/orgs/<8-digit GUI number>`; about 102,000 organizations are listed and about 6,700 have detailed data.
>
> **Disclosure:** I am the operator of NPOFile and have a conflict of interest here. I am asking for community opinion rather than editing the property myself.
>
> **Proposal:** add a third-party formatter URL (P3303) `https://npofile.leekuen.com/orgs/$1` to P7729, with qualifiers operator (P137) and language of work or name (P407), following the existing entries (twincn, opengovtw).
>
> **Questions:** (1) Is this acceptable, or would the community prefer I not add it? (2) Does the operator qualifier require an item for the site, and would such an item be notable?
>
> The page content is free to access and needs no login; I commit to keeping URLs stable (permanent redirects if the format changes).

中文說明：向社群詢問可否把 NPOFile 加成 P7729 的第三方 formatter；先揭露身分、不自行編輯、問 operator 項目的 notability。

### 6.3 路徑 C：編輯摘要與陳述（英文）

編輯摘要：`COI: operator of NPOFile. Add described-at-URL (P973) to org page keyed by GUI number P7729.`
陳述句：`P973 = https://npofile.leekuen.com/orgs/<GUI>`（以該項目的 P7729 為準；若無 P7729 先補官方統編，並以經濟部商工登記為來源）。

### 6.4 三個範例項目（均已在 Wikidata；組織頁網址為本站正式站格式，編輯前需再人工確認項目頁）

1. **Q717899**（慈濟基金會，P7729＝94800552）→ P973 `https://npofile.leekuen.com/orgs/94800552`
2. **Q10915300**（台灣世界展望會，P7729 缺）→ 先補 P7729＝04124664（來源：商工登記），再加 P973 `https://npofile.leekuen.com/orgs/04124664`
3. **Q140876622**（罕見疾病基金會，P7729 缺）→ 先補 P7729＝19340872，再加 P973 `https://npofile.leekuen.com/orgs/19340872`

### 6.5 路徑 A 備用提案（不建議現在發；英文欄位）

- Label: NPOFile organization ID；Description: identifier for a Taiwanese nonprofit organization on NPOFile
- Data type: external identifier；Allowed values: `\d{8}`；Formatter URL: `https://npofile.leekuen.com/orgs/$1`
- Example: Q717899 → 94800552；Source: https://npofile.leekuen.com
- Expected number of items: ~81 now (see §2) up to ~6,700 if items are created
- 缺的條件：獨立使用者、站點歷史、第三方引用——目前沒有，風險見 §3。

## 7. 沒做／未驗證

- 未驗證 P3303 是否會在項目頁顯示可點連結。
- 未查 Property creation 的用量門檻、半自動工具門檻（頁面讀不到）。
- 未建立「統編→QID」正式對照表（僅 81 筆研究用結果）。
- 重跑需 Python 3 標準庫；比對腳本邏輯見 §8-Q3。

## 8. 可重跑的查詢

**Q1 屬性掃描**（找標籤／說明含 Taiwan 的屬性，再人工篩）
```sparql
SELECT DISTINCT ?p ?l ?d WHERE {
  ?p a wikibase:Property ; rdfs:label ?l . FILTER(LANG(?l)="en")
  OPTIONAL{?p schema:description ?d FILTER(LANG(?d)="en")}
  FILTER(REGEX(?l,"Taiwan|ROC|Republic of China") || REGEX(?d,"Taiwan|Republic of China"))
  FILTER(REGEX(?l,"business|company|tax|corporate|legal|organi[sz]ation|register|registration|NPO|NGO|charit|unified|entity|foundation|association|ID number|uniform|VAT|trade") || REGEX(?d,"business|company|tax|corporate|legal entity|organi[sz]ation|NPO|NGO|charit|unified|foundation|association|uniform|VAT"))
}
```
**Q4 P7729 屬性資料＋用量＋第三方 formatter**
```sparql
SELECT ?kind ?v WHERE {
  { wd:P7729 wdt:P1630 ?v . BIND("formatterURL" AS ?kind) }
  UNION { wd:P7729 wdt:P1793 ?v . BIND("format regex" AS ?kind) }
  UNION { wd:P7729 wdt:P3303 ?v . BIND("thirdparty" AS ?kind) }
  UNION { SELECT (COUNT(*) AS ?v) ("usage" AS ?kind) WHERE { ?i wdt:P7729 ?x } }
}
```
第三方 formatter 的限定詞：
```sparql
SELECT ?v ?pq ?pqLabel ?q WHERE { wd:P7729 p:P3303 ?s . ?s ps:P3303 ?v . OPTIONAL { ?s ?pqp ?q . ?pq wikibase:qualifier ?pqp } SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }
```
**Q2 台灣 NPO 類候選項目（189 個）**
```sparql
SELECT ?item (GROUP_CONCAT(DISTINCT ?n; separator="||") AS ?names) WHERE {
  VALUES ?c { wd:Q163740 wd:Q157031 wd:Q15911314 wd:Q79913 wd:Q708676 wd:Q1530022 }
  ?item wdt:P31 ?c .
  { ?item wdt:P17 wd:Q865 } UNION { ?item wdt:P495 wd:Q865 } UNION { ?item wdt:P159/wdt:P131* wd:Q865 } UNION { ?item wdt:P7729 [] }
  { ?item rdfs:label ?n } UNION { ?item skos:altLabel ?n }
  FILTER(LANG(?n) IN ("zh-hant","zh-tw","zh","zh-hk","zh-hans","zh-cn","en","nan"))
} GROUP BY ?item
```
**P7729 全部項目**（用於統編比對）
```sparql
SELECT ?item ?gui WHERE { ?item wdt:P7729 ?gui }
```
**Q3 與本站比對（邏輯）**：取 `https://npofile.leekuen.com/api/sitemap/orgs`（6,726 個統編）；(a) P7729 值 ∈ 該集合；(b) 對 Q2 每個中文名稱呼叫 `/api/orgs?q=<名稱>`，把名稱去掉「公益社團法人／財團法人／社團法人／中華民國」與空白括號後與回傳 `name` 完全相等，且統編 ∈ 該集合；取聯集。每次請求間隔 ≥1.1 秒。
