"""Wikidata 對照（LK-238）：用公開 SPARQL 查「統編 → Wikidata 項目」，給組織頁 JSON-LD 的 sameAs 用。

只讀不寫：不登入、不編輯 Wikidata。查詢次數很少（每週兩個查詢），走 PoliteClient 的間隔與一般 User-Agent。
查詢來源與口徑見 docs/research/wikidata.md（LK-179）§8。

- `fetch_gui_numbers`：所有帶 P7729（台灣統一編號）的項目 → [(QID, 統編)]。這份是自動採用的依據。
- `fetch_npo_names`：台灣 NPO 類項目與它們的中文／英文名稱 → [(QID, [名稱…], 有沒有 P7729)]。
  只拿來產生「名稱相同」的人工候選清單，不會自動採用。
"""

from __future__ import annotations

import re

from .http import PoliteClient

ENDPOINT = "https://query.wikidata.org/sparql"
SOURCE_NAME = "Wikidata（P7729 台灣統一編號）"
# Wikimedia 機器人規則（https://w.wiki/4wJS）要 User-Agent 帶聯絡方式，通用的爬蟲名稱會被 403。
# 只放本站公開的「關於」頁網址，不放個人信箱。
USER_AGENT = "NPOFile/1.0 (https://npofile.leekuen.com/about)"

QID_RE = re.compile(r"^Q[1-9]\d*$")
UBN_RE = re.compile(r"^\d{8}$")

GUI_QUERY = "SELECT ?item ?gui WHERE { ?item wdt:P7729 ?gui }"

# LK-179 §8 Q2：P31 為非營利組織／基金會／協會／NGO／慈善組織／宗教組織，且跟臺灣有關
NPO_QUERY = """
SELECT ?item (GROUP_CONCAT(DISTINCT ?n; separator="||") AS ?names) (SAMPLE(?g) AS ?gui) WHERE {
  VALUES ?c { wd:Q163740 wd:Q157031 wd:Q15911314 wd:Q79913 wd:Q708676 wd:Q1530022 }
  ?item wdt:P31 ?c .
  { ?item wdt:P17 wd:Q865 } UNION { ?item wdt:P495 wd:Q865 } UNION { ?item wdt:P159/wdt:P131* wd:Q865 } UNION { ?item wdt:P7729 [] }
  { ?item rdfs:label ?n } UNION { ?item skos:altLabel ?n }
  FILTER(LANG(?n) IN ("zh-hant","zh-tw","zh","zh-hk","zh-hans","zh-cn","nan"))
  OPTIONAL { ?item wdt:P7729 ?g }
} GROUP BY ?item
"""


def qid_from_uri(uri: str) -> str:
    """`http://www.wikidata.org/entity/Q717899` → `Q717899`；不是項目網址就回空字串"""
    qid = uri.rsplit("/", 1)[-1]
    return qid if QID_RE.match(qid) else ""


def _rows(data: dict) -> list[dict]:
    return data.get("results", {}).get("bindings", [])


def _val(row: dict, key: str) -> str:
    return (row.get(key) or {}).get("value", "").strip()


def parse_gui_numbers(data: dict) -> list[tuple[str, str]]:
    """SPARQL JSON → [(QID, 統編)]；統編不是 8 碼數字的（有人填錯）跳過"""
    out = []
    for row in _rows(data):
        qid, gui = qid_from_uri(_val(row, "item")), _val(row, "gui")
        if qid and UBN_RE.match(gui):
            out.append((qid, gui))
    return out


def parse_npo_names(data: dict) -> list[tuple[str, list[str], bool]]:
    out = []
    for row in _rows(data):
        qid = qid_from_uri(_val(row, "item"))
        if not qid:
            continue
        names = [n.strip() for n in _val(row, "names").split("||") if n.strip()]
        out.append((qid, names, bool(_val(row, "gui"))))
    return out


def _query(client: PoliteClient, sparql: str) -> dict:
    resp = client.get(ENDPOINT, params={"query": sparql, "format": "json"},
                      headers={"Accept": "application/sparql-results+json", "User-Agent": USER_AGENT})
    resp.raise_for_status()
    return resp.json()


def fetch_gui_numbers(client: PoliteClient) -> list[tuple[str, str]]:
    return parse_gui_numbers(_query(client, GUI_QUERY))


def fetch_npo_names(client: PoliteClient) -> list[tuple[str, list[str], bool]]:
    return parse_npo_names(_query(client, NPO_QUERY))


def parse_live_qids(data: dict) -> set[str]:
    return {q for row in _rows(data) if (q := qid_from_uri(_val(row, "item")))}


def fetch_live_qids(client: PoliteClient, qids: list[str]) -> set[str]:
    """這些 QID 裡現在還是正常項目的（被刪、被合併轉址的項目沒有 schema:version）。給人工對照檔做健康檢查。"""
    good = [q for q in qids if QID_RE.match(q)]
    if not good:
        return set()
    values = " ".join(f"wd:{q}" for q in good)
    return parse_live_qids(_query(client, f"SELECT ?item WHERE {{ VALUES ?item {{ {values} }} ?item schema:version ?v }}"))
