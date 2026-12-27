import type { Metadata } from "next";

import { DataRow, DocPage, DocSection } from "@/components/doc-page";
import { ReportForm } from "@/components/report-form";
import { TextLink } from "@/components/ui";
import { SITE_EMAIL } from "@/lib/site";
import { ADSENSE_CLIENT } from "@/lib/ads";
import { GA_MEASUREMENT_ID } from "@/lib/ga";

// LK-157：網址固定 /privacy——已填在 Google Cloud OAuth 品牌頁（Google 登入要有隱私權政策才能發布），不要改名
export const metadata: Metadata = {
  title: "隱私權政策",
  description: "非營利檔案 NPOFile 收集哪些個人資料、做什麼用、放多久，用 Google 登入時拿到什麼，以及怎麼查詢、更正、刪除。",
  alternates: { canonical: "/privacy" },
};

const TOC = [
  ["who", "誰在收集"],
  ["data", "收集哪些資料"],
  ["google", "用 Google 登入時"],
  ["public-names", "公開資料裡的個人姓名"],
  ["cookies", "Cookie 與瀏覽統計"],
  ["sharing", "會交給誰"],
  ["rights", "你的權利"],
  ["request", "提出申請"],
  ["changes", "政策更新"],
] as const;

export default function PrivacyPage() {
  return (
    <DocPage
      eyebrow="你的資料怎麼被使用"
      title="隱私權政策"
      lead="本站只收經營網站必要的資料，不賣資料、不放廣告追蹤。以下依個人資料保護法說明收什麼、做什麼用、放多久，以及怎麼申請查詢、更正或刪除。"
      updated="2026 年 12 月 28 日"
      toc={TOC}
    >
      <DocSection id="who" title="誰在收集">
        <p>
          收集與使用這些資料的是「非營利檔案 NPOFile」（網址 npofile.com，以下稱本站），一個個人經營的公開資料整理專案。
          對這份政策有疑問，或要行使下面說的權利，請用本頁最下面的表單，或寫信到
          <TextLink href={`mailto:${SITE_EMAIL}`} className="mx-1">
            {SITE_EMAIL}
          </TextLink>
          。
        </p>
      </DocSection>

      <DocSection id="data" title="收集哪些資料">
        <p>只瀏覽網站不用提供任何個人資料。下面幾種情況才會收：</p>
        <ul className="surface divide-y divide-ink-100">
          <DataRow
            name="瀏覽統計"
            what="看了哪一頁、從哪個外部網站點進來（只記網域）、裝置類型（手機／平板／電腦）、粗略的國家與城市（由 Cloudflare 依連線判斷），以及一個「當天訪客代號」。代號由連線 IP 與瀏覽器資訊加上每天更換的隨機值算出，IP 本身不存，隔天就對不回同一個人。"
            why="了解哪些頁面有人看、站內功能有沒有用，作為改善網站的依據。"
            keep="400 天後自動刪除。"
          />
          <DataRow
            name="留言帳號"
            what="Email、顯示名稱；用 Email 註冊的帳號另有密碼，只存無法還原的加密雜湊值。"
            why="登入、在組織頁留言，以及審核留言、處理檢舉時辨認是哪一個帳號。"
            keep="保存到你申請刪除帳號為止。"
          />
          <DataRow
            name="留言"
            what="留言內容、留言時間，以及帳號的顯示名稱。"
            why="管理員審核通過後，公開顯示在該組織的頁面，顯示名稱一起公開；Email 不公開。"
            keep="保存到你刪除留言或刪除帳號為止；違反服務條款的留言會被移除。"
          />
          <DataRow
            name="組織認領"
            what="組織承辦人認領組織頁時填的姓名與單位信箱、申請與核准的時間，以及從本站哪裡點進來申請（來源，例如組織工具包）。寄驗證碼時只存無法還原的雜湊值。只有申請人自己和管理員看得到（來源只有管理員看得到），組織頁不顯示誰認領。"
            why="確認申請人是該組織的承辦人；管理員人工確認時，會打衛福部登記的電話或用官網公開的聯絡方式詢問。來源用來統計哪個入口帶來認領。"
            keep="撤回申請或不再管理就刪除；被退回或撤銷的申請保留到申請人撤回為止，以便說明原因。"
          />
          <DataRow
            name="申請收錄"
            what="站上查不到的組織申請收錄時，申請人填的姓名、單位信箱、跟組織的關係，以及組織的資料（名稱、統一編號、立案字號、地址、官網、佐證網址等）。寄驗證碼時只存無法還原的雜湊值。申請人的資料不公開，只有申請人自己和管理員看得到；組織資料在核准前也一樣。"
            why="核對組織是否真實存在、建立組織頁，以及通知申請人審核結果。核准後，組織資料成為公開的組織頁內容。"
            keep="核准後，申請人的姓名與信箱轉成這個組織頁的認領資料，依上面「組織認領」的規則保存；被退回或申請人撤回的申請保留 180 天，之後連同申請人資料一起刪除。"
          />
          <DataRow
            name="回報與送件表單"
            what="「資料有誤回報」、組織貼連結、捐款資料提供等表單填的內容、送出時所在的頁面，以及你選填（或該表單要求）的聯絡 Email。"
            why="處理回報與送件，需要時回覆你。"
            keep="處理完後留作紀錄，可申請刪除。"
          />
          <DataRow
            name="購買企業捐款名單"
            what="你在 Portaly 結帳時填的 Email、組織名稱與統一編號，Portaly 提供給本站的訂單資料，以及你寫給本站的信。"
            why="確認付款、把名單寄給你、處理退款。"
            keep="寄出後留作紀錄，可申請刪除。"
          />
          <DataRow
            name="安全紀錄"
            what="瀏覽、登入、送出表單時的連線 IP（只拿來計算次數），以及管理後台每一次登入嘗試的帳號、IP 與時間。"
            why="限制短時間內的大量請求、防止有人猜密碼或灌留言。"
            keep="計算次數用的 IP 不寫進資料庫，最長一小時後自動消失；後台登入紀錄留給管理員查核。"
          />
        </ul>
        <p>你可以不提供上面的資料；不提供的話，仍然可以瀏覽全站，只是不能留言，或我們無法回覆你的回報。</p>
      </DocSection>

      <DocSection id="google" title="用 Google 登入時">
        <p>留言帳號可以用 Google 帳號登入。登入時本站只向 Google 要求最基本的三項權限（openid、email、profile），並只保存：</p>
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <strong className="font-semibold">Google 帳號識別碼</strong>：Google 給每個帳號的一串代號，用來認出下次登入的是同一個帳號。不公開，也不會出現在任何頁面。
          </li>
          <li>
            <strong className="font-semibold">Email</strong>：Google 驗證過的 Email，用來辨認帳號與聯絡。只有你自己和本站管理員看得到，不公開。
          </li>
          <li>
            <strong className="font-semibold">名字</strong>：只在第一次登入時拿來預先填入「顯示名稱」，你可以改成任何名稱；公開在留言上的是你確認後的顯示名稱。
          </li>
        </ul>
        <p>
          本站<strong className="font-semibold">不保存 Google 大頭貼</strong>、<strong className="font-semibold">不讀取你的聯絡人、雲端硬碟、信件或其他任何 Google 資料</strong>，也不保存 Google 發給本站的存取權杖（access token）；登入完成後就不再向 Google 取得你的資料。
        </p>
        <p>
          這些資料只用在登入與留言審核，不用在廣告、不交給第三方。要刪除帳號，請用本頁最下面的表單提出，填你登入用的 Email；刪除後 Google 帳號識別碼、Email、顯示名稱與你的留言一併刪除。
          你也可以隨時到 Google 帳戶的「第三方應用程式和服務」移除本站的存取權。
        </p>
        <p>
          按下「用 Google 登入」時，登入畫面由 Google 提供，Google 怎麼處理你的資料請看
          <TextLink href="https://policies.google.com/privacy" className="mx-1">
            Google 隱私權政策
          </TextLink>
          。
        </p>
      </DocSection>

      <DocSection id="public-names" title="公開資料裡的個人姓名">
        <p>
          <strong className="font-semibold">個人捐款人的姓名，本站一律不顯示</strong>，只列人次與合計金額（見
          <TextLink href="/about#donors" className="mx-1">
            資料說明
          </TextLink>
          ）。政府公開資料裡，本站會顯示的個人姓名是這些：
        </p>
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <strong className="font-semibold">組織負責人、企業代表人</strong>：來自主管機關的組織登記資料與經濟部商工登記公示資料。
          </li>
          <li>
            <strong className="font-semibold">政治人物</strong>：公職人員與參選人公開的捐款與相關紀錄。
          </li>
        </ul>
        <p>
          這些都是政府機關依法公開的資料，本站依個人資料保護法第 19 條、第 20 條「已合法公開之個人資料」的規定，在原本公開的目的（讓大眾監督公益勸募與組織運作）範圍內整理呈現，不另外蒐集、不做其他用途。
        </p>
        <p>
          <strong className="font-semibold">本人可以申請不在本站顯示</strong>：用本頁最下面的表單選「希望下架」，寫出姓名與出現的頁面網址。本站會在 30 天內處理並回覆；原始政府網站上的資料不受影響，要更正請洽原公告機關。
        </p>
      </DocSection>

      <DocSection id="cookies" title="Cookie 與瀏覽統計">
        <p>
          {/* LK-289：有開 AdSense 時這段不能再說「沒有廣告 Cookie」 */}
          {ADSENSE_CLIENT
            ? `本站用兩個必要的 Cookie${GA_MEASUREMENT_ID ? "、Google Analytics 的統計 Cookie" : ""}，另有 Google AdSense 的廣告 Cookie：`
            : GA_MEASUREMENT_ID
              ? "本站用兩個必要的 Cookie，另加 Google Analytics 的統計 Cookie；沒有廣告 Cookie："
              : "本站只用兩個必要的 Cookie，沒有廣告或第三方追蹤 Cookie："}
        </p>
        <ul className="list-disc space-y-2 pl-5">
          <li>登入 Cookie：登入後記住你是誰，登出或過期就失效。</li>
          <li>防偽 Cookie（CSRF）：確認送出表單的是本站頁面，防止別的網站冒用你的身分送出。</li>
          {GA_MEASUREMENT_ID && (
            <li>
              Google Analytics Cookie（<code className="rounded bg-ink-100 px-1.5 py-0.5 text-sm">_ga</code>、
              <code className="rounded bg-ink-100 px-1.5 py-0.5 text-sm">_ga_*</code>）：用一組隨機代號分辨同一個瀏覽器，統計整體看了哪些頁、按了哪些按鈕（例如「去官網捐款」）、從哪個搜尋字詞進來。最長保存 2 年；統計資料在 Google 保留 14 個月。
            </li>
          )}
          {ADSENSE_CLIENT && (
            <li>
              Google AdSense 廣告 Cookie：搜尋結果最下方有一格廣告，由 Google 決定播哪則廣告，可能用 Cookie 記錄你在各網站看過的廣告、依興趣挑選。廣告不影響組織的排序、揭露層級或任何資料；組織不能付費改變它們。
            </li>
          )}
        </ul>
        {/* LK-318 */}
        <p>
          你最近看過的組織（最多 4 個）會記在這個瀏覽器裡，下次打開首頁可以接著看。這份清單不會傳給本站，在首頁按「清除」就刪掉。
        </p>
        <p>
          {GA_MEASUREMENT_ID ? "本站自己的瀏覽統計不用 Cookie。" : "瀏覽統計不用 Cookie。"}不想被計入，在本站任一網址後面加上 <code className="rounded bg-ink-100 px-1.5 py-0.5 text-sm">?notrack=1</code> 開一次（例：
          <TextLink href="/?notrack=1" className="mx-1">
            npofile.com/?notrack=1
          </TextLink>
          ），這個瀏覽器之後就不再送出統計{GA_MEASUREMENT_ID ? "，也不再載入 Google Analytics" : ""}{ADSENSE_CLIENT ? "與廣告" : ""}；這個設定只存在你的瀏覽器裡。要恢復，改用 <code className="rounded bg-ink-100 px-1.5 py-0.5 text-sm">?notrack=0</code>。
        </p>
        {GA_MEASUREMENT_ID && (
          <p>
            本站的 Google Analytics 關閉了廣告功能與 Google 信號，不送你的帳號、Email 或留言給 Google。也可以安裝 Google 官方的
            <TextLink href="https://tools.google.com/dlpage/gaoptout" className="mx-1">
              Google Analytics 停用外掛程式
            </TextLink>
            ，在所有網站停用。
          </p>
        )}
        {ADSENSE_CLIENT && (
          <p>
            不想看到依興趣挑選的廣告，可以到
            <TextLink href="https://adssettings.google.com/" className="mx-1">
              Google 廣告設定
            </TextLink>
            關閉個人化廣告；Google 怎麼使用這些資料，見
            <TextLink href="https://policies.google.com/technologies/partner-sites" className="mx-1">
              Google 如何使用合作夥伴網站的資訊
            </TextLink>
            。來自歐洲經濟區、英國與瑞士的訪客，會先看到 Google 的同意視窗。
          </p>
        )}
      </DocSection>

      <DocSection id="sharing" title="會交給誰">
        <p>本站不出售、不出租任何個人資料，也不交給他人做行銷。只有下列情況會經手其他服務或機關：</p>
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <strong className="font-semibold">Cloudflare</strong>：全站流量經過 Cloudflare 傳送與防護，連線資料會經過它在世界各地的節點。
          </li>
          <li>
            <strong className="font-semibold">Google</strong>：只在你選擇用 Google 登入時，由 Google 驗證你的身分。
          </li>
          {GA_MEASUREMENT_ID && (
            <li>
              <strong className="font-semibold">Google Analytics</strong>：瀏覽統計（看了哪些頁、按了哪些按鈕、裝置與粗略地區）交給 Google 彙整成報表，見上面〈Cookie 與瀏覽統計〉。
            </li>
          )}
          {ADSENSE_CLIENT && (
            <li>
              <strong className="font-semibold">Google AdSense</strong>：搜尋結果最下方那一格廣告由 Google 播放，Google 會收到你的瀏覽器資訊與 Cookie，見上面〈Cookie 與瀏覽統計〉。不含你的帳號、Email 或留言。
            </li>
          )}
          <li>
            <strong className="font-semibold">Portaly</strong>：贊助頁與企業捐款名單頁的按鈕會連到 Portaly，付款、發票都在 Portaly 完成；卡號只留在 Portaly，本站拿不到。
          </li>
          <li>
            <strong className="font-semibold">司法或主管機關</strong>：依法律規定、法院或檢察機關的正式要求時。
          </li>
        </ul>
        <p>
          本站用 AI（Anthropic 的 Claude）整理組織的公開文件、初步判讀資料回報與組織提交的內容，並查詢搜不到的關鍵字指的是哪個組織。交給 AI 的回報不含聯絡方式，關鍵字不含是誰搜的。你的帳號與留言不會交給 AI 服務。資料存放在本站管理的伺服器，只有站方能存取。
        </p>
      </DocSection>

      <DocSection id="rights" title="你的權利">
        <p>依個人資料保護法第 3 條，對本站保存的你的個人資料，你可以：</p>
        <ul className="list-disc space-y-1.5 pl-5">
          <li>查詢或請求閱覽</li>
          <li>請求製給複製本</li>
          <li>請求補充或更正</li>
          <li>請求停止蒐集、處理或利用</li>
          <li>請求刪除（包括刪除帳號）</li>
        </ul>
        <p>
          查詢、閱覽與複製本在收到申請後 15 天內處理；補充、更正、停止利用與刪除在 30 天內處理。需要延長時會先告訴你原因，最多再延長同樣天數。為了確認是本人，可能會請你用帳號的 Email 回覆確認。
        </p>
      </DocSection>

      <DocSection id="request" title="提出申請">
        <p>
          填下面的表單，問題類型選「希望下架」或「其他」，寫清楚要做什麼（例：刪除帳號、不顯示我的姓名），並留下能回覆你的 Email。不用登入。
        </p>
        <div className="surface px-4 py-4 sm:px-5">
          <ReportForm initialKind="remove" />
        </div>
      </DocSection>

      <DocSection id="changes" title="政策更新">
        <p>
          本站的功能改變時會更新這份政策，並修改頁首的「最後更新」日期；收集的資料種類或用途有重大改變時，會在網站上公告。使用本站的規則請看
          <TextLink href="/terms" className="ml-1">
            服務條款
          </TextLink>
          。
        </p>
      </DocSection>
    </DocPage>
  );
}
