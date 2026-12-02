// 開發者文件頁（/developers，LK-176）的端點清單：內容在 api-docs.json，後端測試（server/orgs/tests/test_api_v1.py）
// 拿它跟 openapi.json 比對端點、參數與回應範例的欄位，文件頁跟 API 對不上就紅。
import docs from "./api-docs.json" with { type: "json" };

export type ApiParam = { name: string; desc: string };
export type ApiEndpoint = {
  id: string;
  path: string;
  title: string;
  purpose: string;
  params: ApiParam[];
  example: { path: string; query: Record<string, string> };
  response?: unknown;
};

// JSON 推出來的型別是各端點的聯集（query 的鍵各不相同），形狀由後端測試對 openapi.json 驗過
export const API_ENDPOINTS = docs.endpoints as unknown as ApiEndpoint[];

/** 照貼就能跑的 curl：查詢字有中文時用 --data-urlencode，交給 curl 編碼，不用自己轉 %E5… */
export function curlCommand(base: string, example: ApiEndpoint["example"]): string {
  const url = `${base}${example.path}`;
  const entries = Object.entries(example.query);
  if (!entries.length) return `curl ${url}`;
  if (entries.every(([k, v]) => /^[\x21-\x7e]*$/.test(k + v))) {
    return `curl "${url}?${new URLSearchParams(entries).toString()}"`;
  }
  return `curl -G ${url} ${entries.map(([k, v]) => `--data-urlencode "${k}=${v}"`).join(" ")}`;
}
