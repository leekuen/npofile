# NPOFile 前台（Next.js）。支援 linux/amd64 與 linux/arm64（Apple Silicon）。
#   docker build web/
# API_BASE 在建置時寫進 /api/* 的轉址設定，執行時給伺服器端取資料用；compose 裡是 http://backend:8000。
FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG API_BASE=http://backend:8000
# 對外網址（LK-79）：canonical、sitemap、robots、llms.txt 用；compose 依 .env 的 DOMAIN 帶進來
ARG SITE_URL=http://localhost:3000
# LK-292：同一個網址給瀏覽器端（嵌入程式碼）；沒給＝用訪客當下開的網址
ARG NEXT_PUBLIC_SITE_URL=
# LK-163：Google 登入按鈕的用戶端 ID（公開值）；NEXT_PUBLIC_* 在 build 時寫進瀏覽器端程式，沒給＝不顯示登入按鈕
ARG NEXT_PUBLIC_GOOGLE_CLIENT_ID=
# LK-210：1＝手機一般瀏覽器用 Google 登入 redirect 模式（要先在 Google Cloud Console 加 https://<網域>/api/auth/google/redirect）
ARG NEXT_PUBLIC_GOOGLE_LOGIN_REDIRECT=
# LK-152：免登入表單真人驗證（Cloudflare Turnstile）的 site key（公開值）；沒給＝不顯示驗證方塊
ARG NEXT_PUBLIC_TURNSTILE_SITE_KEY=
# LK-208：Google Analytics 4 評估 ID（公開值，例 G-ABC123XYZ）；沒給＝不載入 GA4
ARG NEXT_PUBLIC_GA_MEASUREMENT_ID=
# LK-289：AdSense 發布商 ID、搜尋結果下方版位 ID、頁尾支持連結（公開值）；沒給＝不出廣告／不出按鈕
ARG NEXT_PUBLIC_ADSENSE_CLIENT=
ARG NEXT_PUBLIC_ADSENSE_SLOT_SEARCH=
ARG NEXT_PUBLIC_SUPPORT_URL=
ENV API_BASE=$API_BASE SITE_URL=$SITE_URL NEXT_PUBLIC_SITE_URL=$NEXT_PUBLIC_SITE_URL \
    NEXT_PUBLIC_GOOGLE_CLIENT_ID=$NEXT_PUBLIC_GOOGLE_CLIENT_ID \
    NEXT_PUBLIC_GOOGLE_LOGIN_REDIRECT=$NEXT_PUBLIC_GOOGLE_LOGIN_REDIRECT \
    NEXT_PUBLIC_TURNSTILE_SITE_KEY=$NEXT_PUBLIC_TURNSTILE_SITE_KEY NEXT_PUBLIC_GA_MEASUREMENT_ID=$NEXT_PUBLIC_GA_MEASUREMENT_ID \
    NEXT_PUBLIC_ADSENSE_CLIENT=$NEXT_PUBLIC_ADSENSE_CLIENT NEXT_PUBLIC_ADSENSE_SLOT_SEARCH=$NEXT_PUBLIC_ADSENSE_SLOT_SEARCH \
    NEXT_PUBLIC_SUPPORT_URL=$NEXT_PUBLIC_SUPPORT_URL \
    NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 TZ=Asia/Taipei
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund && npm cache clean --force
COPY --from=build /app/.next ./.next
# LK-85：品牌圖檔（字標、分享圖）放在 public/，執行階段要一起帶
COPY --from=build /app/public ./public
COPY --from=build /app/next.config.ts ./next.config.ts
ARG API_BASE=http://backend:8000
ARG SITE_URL=http://localhost:3000
ENV API_BASE=$API_BASE SITE_URL=$SITE_URL
USER node
EXPOSE 3000
CMD ["npx", "next", "start", "-H", "0.0.0.0", "-p", "3000"]
