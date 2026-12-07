"""統編 → Wikidata 項目對照（LK-238）：組織頁 JSON-LD 的 sameAs 用。

兩個來源（條件已由使用者 2026-12-06 確認，見 tickets/LK-238）：
1. 自動：Wikidata 項目的 P7729（台灣統一編號）＝本站統編。
2. 人工：`orgs/data/wikidata_manual.csv`，站長看過「名稱相同」候選清單後逐筆加進去。
同一個統編對到兩個以上項目、或同一個項目對到兩個以上統編，該統編一律不加，印出來給人看。

只寫本站資料庫，不寫 Wikidata。
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .models import Organization
from .name_key import name_key

MANUAL_CSV = Path(__file__).resolve().parent / "data" / "wikidata_manual.csv"
MANUAL_FIELDS = ("ubn", "qid", "org_name", "wikidata_name", "checked_on")
QID_RE = re.compile(r"^Q[1-9]\d*$")
UBN_RE = re.compile(r"^\d{8}$")


@dataclass
class Mapping:
    by_ubn: dict[str, str] = field(default_factory=dict)  # 統編 → QID（不衝突的）
    conflicts: dict[str, list[str]] = field(default_factory=dict)  # 統編 → 牽涉到的 QID（不加）


def read_manual(path: Path | None = None) -> list[tuple[str, str]]:
    """人工對照檔 → [(統編, QID)]；空白行、格式錯的行跳過。"""
    path = path or MANUAL_CSV
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [
            (row["ubn"].strip(), row["qid"].strip())
            for row in csv.DictReader(f)
            if UBN_RE.match((row.get("ubn") or "").strip()) and QID_RE.match((row.get("qid") or "").strip())
        ]


def build_mapping(auto: list[tuple[str, str]], manual: list[tuple[str, str]]) -> Mapping:
    """auto：Wikidata P7729 的 (QID, 統編)；manual：人工檔的 (統編, QID)。

    同一組 (統編, QID) 兩邊都有算一筆。一個統編有兩個以上 QID、或那個 QID 也掛在別的統編上，這個統編就不加。
    """
    pairs = {(ubn, qid) for qid, ubn in auto} | set(manual)
    qids_of: dict[str, set[str]] = defaultdict(set)
    ubns_of: dict[str, set[str]] = defaultdict(set)
    for ubn, qid in pairs:
        qids_of[ubn].add(qid)
        ubns_of[qid].add(ubn)
    out = Mapping()
    for ubn, qids in qids_of.items():
        if len(qids) == 1 and len(ubns_of[next(iter(qids))]) == 1:
            out.by_ubn[ubn] = next(iter(qids))
        else:
            out.conflicts[ubn] = sorted(qids)
    return out


def apply(mapping: Mapping) -> tuple[int, int]:
    """把對照寫進 Organization.wikidata_qid，只改有變的。回傳 (設定或改掉, 清掉)。

    本站沒有這個統編的對照直接略過；原本有、這次對照裡沒有（或變成衝突）的清掉。
    """
    current = dict(Organization.objects.exclude(wikidata_qid="").values_list("ubn", "wikidata_qid"))
    wanted = {
        ubn: qid
        for ubn, qid in Organization.objects.filter(ubn__in=mapping.by_ubn).values_list("ubn", "wikidata_qid")
    }
    changed = 0
    for ubn, old in wanted.items():
        new = mapping.by_ubn[ubn]
        if old != new:
            changed += Organization.objects.filter(ubn=ubn).update(wikidata_qid=new)
    stale = [ubn for ubn in current if ubn not in mapping.by_ubn]
    cleared = Organization.objects.filter(ubn__in=stale).update(wikidata_qid="") if stale else 0
    return changed, cleared


# 名稱比對只去掉法人類別與國名（「財團法人中華民國…」）；不去縣市，免得各縣市同名協會全部撞在一起
_LEGAL = ("公益社團法人", "財團法人", "社團法人")
_NATION = ("中華民國", "臺灣省", "臺灣")


def core_key(name: str) -> str:
    key = name_key(name)
    for group in (_LEGAL, _NATION):
        for p in group:
            if key.startswith(p) and len(key) > len(p):
                key = key[len(p):]
                break
    return key


def name_candidates(items: list[tuple[str, list[str], bool]], mapping: Mapping) -> list[dict]:
    """名稱相同、但還沒有對照的候選，給站長人工確認（不自動採用）。

    items：Wikidata 台灣 NPO 類項目 (QID, 名稱們, 有沒有 P7729)。已經在自動對照裡的 QID、
    已經對到的組織都跳過。一個名稱對到好幾個本站組織時全部列出，由人判斷。
    """
    mapped_qids = set(mapping.by_ubn.values())
    keys: dict[str, tuple[str, list[str]]] = {}
    for qid, names, _has_gui in items:
        if qid in mapped_qids:
            continue
        for n in names:
            k = core_key(n)
            if len(k) >= 4:  # 太短的（「紅十字會」以下）容易誤對
                keys.setdefault(k, (qid, names))
    if not keys:
        return []
    rows = []
    seen = set()
    for ubn, name, has_data in Organization.objects.filter(wikidata_qid="").values_list("ubn", "name", "has_data").iterator():
        hit = keys.get(core_key(name))
        if hit and (ubn, hit[0]) not in seen:
            seen.add((ubn, hit[0]))
            rows.append({
                "ubn": ubn, "org_name": name, "has_data": "有" if has_data else "",
                "qid": hit[0], "wikidata_url": f"https://www.wikidata.org/wiki/{hit[0]}",
                "wikidata_names": "／".join(dict.fromkeys(hit[1])),
            })
    rows.sort(key=lambda r: (r["has_data"] != "有", r["ubn"]))
    return rows


CANDIDATE_FIELDS = ("ubn", "org_name", "has_data", "qid", "wikidata_url", "wikidata_names")
