// LK-210：App 內建瀏覽器偵測與開外部瀏覽器的網址
import assert from "node:assert/strict";
import { test } from "node:test";

import { androidChromeIntent, detectInApp, isMobileBrowser, lineExternalUrl, withoutExternalParam } from "./in-app-browser.ts";

const UA = {
  igIos:
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Instagram 330.0.0.40.92 (iPhone15,2; iOS 17_5; zh_TW; zh-Hant; scale=3.00; 1179x2556; 601420827)",
  igAndroid:
    "Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/AP2A.240805.005; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/127.0.6533.103 Mobile Safari/537.36 Instagram 343.0.0.33.101 Android",
  lineIos:
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Safari Line/14.10.0",
  lineAndroid:
    "Mozilla/5.0 (Linux; Android 14; Pixel 8; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/127.0.0.0 Mobile Safari/537.36 Line/14.10.0/IAB",
  fbIos:
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 [FBAN/FBIOS;FBAV/470.0.0.40.97;FBBV/123;FBDV/iPhone15,2;FBMD/iPhone;FBSN/iOS;FBSV/17.5;FBSS/3;FBLC/zh_TW]",
  threadsIos:
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Barcelona 340.0.0.22.109 (iPhone15,2; iOS 17_5; zh_TW)",
  chromeAndroid:
    "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
  safariIos:
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
  criOS:
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/131.0.6778.73 Mobile/15E148 Safari/604.1",
  macChrome:
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
  winChrome:
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
};

test("App 內建瀏覽器：分出 LINE／Android／iOS", () => {
  assert.equal(detectInApp(UA.igIos), "ios");
  assert.equal(detectInApp(UA.igAndroid), "android");
  assert.equal(detectInApp(UA.lineIos), "line");
  assert.equal(detectInApp(UA.lineAndroid), "line");
  assert.equal(detectInApp(UA.fbIos), "ios");
  assert.equal(detectInApp(UA.threadsIos), "ios");
});

test("一般瀏覽器不算 App 內", () => {
  for (const ua of [UA.chromeAndroid, UA.safariIos, UA.criOS, UA.macChrome, UA.winChrome, ""]) {
    assert.equal(detectInApp(ua), null, ua);
  }
});

test("手機一般瀏覽器走 redirect、電腦維持 popup", () => {
  assert.equal(isMobileBrowser(UA.chromeAndroid), true);
  assert.equal(isMobileBrowser(UA.safariIos), true);
  assert.equal(isMobileBrowser(UA.criOS), true);
  assert.equal(isMobileBrowser(UA.macChrome, 0), false);
  assert.equal(isMobileBrowser(UA.winChrome), false);
  // iPadOS Safari 自稱 Mac，但有多點觸控
  assert.equal(isMobileBrowser(UA.macChrome, 5), true);
});

test("LINE 用 openExternalBrowser=1 重開，原本的參數保留", () => {
  assert.equal(
    lineExternalUrl("https://npofile.leekuen.com/login?next=%2Forgs%2F123"),
    "https://npofile.leekuen.com/login?next=%2Forgs%2F123&openExternalBrowser=1",
  );
});

test("Android 用 intent 開 Chrome，附 fallback", () => {
  const href = "https://npofile.leekuen.com/orgs/12345678?tab=a#comments";
  assert.equal(
    androidChromeIntent(href),
    "intent://npofile.leekuen.com/orgs/12345678?tab=a#Intent;scheme=https;package=com.android.chrome;" +
      `S.browser_fallback_url=${encodeURIComponent(href)};end`,
  );
});

test("外部瀏覽器開回來後拿掉 openExternalBrowser", () => {
  assert.equal(withoutExternalParam("https://x.test/login?next=%2Fa&openExternalBrowser=1"), "/login?next=%2Fa");
  assert.equal(withoutExternalParam("https://x.test/login?next=%2Fa"), null);
});
