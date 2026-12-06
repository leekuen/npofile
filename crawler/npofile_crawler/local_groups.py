"""地方政府的人民團體與社區發展協會名冊（LK-240）。

政治人物捐過的受贈方很多是社區發展協會、宗親會、同鄉會、校友會這類地方立案的人民團體，財政部名冊上只有統編和名稱。
這裡接各縣市社會局放在政府資料開放平臺的名冊（政府資料開放授權條款第 1 版），每月檢查一次，整份下載：

- 只讀名稱、團體類別、成立日期、立案字號、運作情形；理事長姓名與電話、會址、電話、傳真、電子郵件、座標一律不讀
  （名冊上的電話常是理事長個人手機）。
- 名冊沒有統編：名稱跟組織名稱完全相同（名冊沒寫「社團法人」也算，但要全站唯一）、組織所在縣市就是名冊的縣市、
  而且同一縣市的名冊上只有一個叫這個名字，才連起來（同 registries 的寺廟規則）。對不上的照樣存，後台可以手動指定。
- 縣市存在名冊列上（county），給政治人物受贈方新增組織時核對縣市用（politicians/recipient_orgs.py）。
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date

from .grants import DATASET_API, DATASET_PAGE, OrgMatcher, normalize
from .http import PoliteClient
from .items import Item
from .registries import meta_date, registry_id, roc_date

SOURCE_NAME = "地方政府人民團體與社區發展協會名冊"
COMMUNITY = "社區發展協會"


@dataclass(frozen=True)
class Spec:
    dataset: int
    county: str
    authority: str
    name_col: tuple[str, ...]
    group_type: str = ""  # 整份名冊同一類（高雄依類別分檔）；空的就讀 type_col
    type_col: tuple[str, ...] = ()
    founded_col: tuple[str, ...] = ()
    permit_col: tuple[str, ...] = ()
    status_col: tuple[str, ...] = ()
    # 名冊只寫短名（新北市：縣市、區、「仁愛」分三欄）：依序接起這幾欄再加 suffix 當名稱
    compose: tuple[str, ...] = ()
    suffix: str = ""


def _taichung(dataset: int) -> Spec:
    return Spec(dataset, "臺中市", "臺中市政府社會局", ("單位名稱",), type_col=("單位類型",))


def _kaohsiung(dataset: int, group_type: str) -> Spec:
    return Spec(dataset, "高雄市", "高雄市政府社會局", ("org_name",), group_type)


# 只接社會團體（社會服務、宗親、同鄉、校友、宗教、體育…）與社區發展協會；工商業、自由職業團體、合作社、教師會不接
SPECS: tuple[Spec, ...] = (
    # 臺中市人民團體（各類分檔，欄位相同）＋社區發展協會
    *(_taichung(d) for d in (159899, 159892, 159893, 159889, 159895, 159896, 159897, 159898, 159900, 159901, 159903,
                             159828)),
    Spec(91949, "臺中市", "臺中市政府社會局", ("辦理單位",), COMMUNITY, founded_col=("成立日期",)),
    # 高雄市人民團體（類別在資料集名稱上）
    _kaohsiung(128181, "社會服務及慈善團體"), _kaohsiung(128172, "體育團體"), _kaohsiung(128173, "醫療衛生團體"),
    _kaohsiung(128174, "環保團體"), _kaohsiung(128175, "學術文化團體"), _kaohsiung(128176, "經濟業務團體"),
    _kaohsiung(128178, "國際團體"), _kaohsiung(128180, "校友會"), _kaohsiung(128182, "宗親會"),
    _kaohsiung(128183, "宗教團體"), _kaohsiung(128059, "同鄉會"),
    # 臺北市
    Spec(121714, "臺北市", "臺北市政府社會局", ("名稱",), founded_col=("成立日期",)),
    Spec(121302, "臺北市", "臺北市政府社會局", ("機構名稱",), COMMUNITY, founded_col=("成立日期",),
         permit_col=("立案字號",)),
    # 新北市社區發展協會：名稱欄只有「仁愛」，全名＝縣市＋區＋名稱＋社區發展協會
    Spec(124618, "新北市", "新北市政府社會局", (), COMMUNITY, compose=("county", "area", "title"), suffix=COMMUNITY),
    # 南投縣
    Spec(94910, "南投縣", "南投縣政府", ("團體名稱",), COMMUNITY, founded_col=("成立日期",), status_col=("運作情形",)),
    Spec(129917, "南投縣", "南投縣政府", ("辦理單位",)),
    # 屏東縣（嘉義市立案社會團體名冊 165216 不接：那台主機看到本站爬蟲的 User-Agent 就轉回首頁，不偽裝身分去抓）
    Spec(142753, "屏東縣", "屏東縣政府", ("name",)),
)


def _header(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").lstrip("﻿"))


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp950"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _pick(row: dict[str, str], cols: tuple[str, ...]) -> str:
    for c in cols:
        if row.get(c, "").strip():
            return " ".join(row[c].split())
    return ""


def founded(text: str) -> date | None:
    """民國「0851004」「370314」、西元「19930312」都認；其他（空白、亂碼）回 None。"""
    text = re.sub(r"\D", "", text or "")
    if len(text) == 8 and text.startswith(("19", "20")):
        try:
            return date(int(text[:4]), int(text[4:6]), int(text[6:]))
        except ValueError:
            return None
    return roc_date(text)


def parse(spec: Spec, text: str) -> Iterator[dict]:
    """一列一個團體。只回傳要的欄（名稱、類別、成立日期、立案字號、運作情形），其他欄不讀。"""
    reader = csv.reader(io.StringIO(text))
    header = None
    for cells in reader:
        if header is None:
            header = [_header(c) for c in cells]
            continue
        row = dict(zip(header, (c.strip() for c in cells)))
        if spec.compose:
            parts = [" ".join(row.get(c, "").split()) for c in spec.compose]
            name = "".join(parts) + spec.suffix if all(parts) else ""
        else:
            name = _pick(row, spec.name_col)
        if not name or len(name) < 3:
            continue
        yield {
            "authority": spec.authority,
            "county": spec.county,
            "name": name,
            "group_type": spec.group_type or _pick(row, spec.type_col),
            "founded_on": founded(_pick(row, spec.founded_col)) if spec.founded_col else None,
            "permit_no": _pick(row, spec.permit_col),
            "status": _pick(row, spec.status_col),
            "dataset": spec.dataset,
        }


def _county(text: str) -> str:
    return (text or "").strip().replace("台", "臺")


def items(rows: Iterable[dict], orgs_city: Iterable[tuple[str, str, str]], data_dates: dict[int, date | None]) -> Iterator[Item]:
    """名稱對組織：完全相同（或名冊沒寫法人字樣、加上後全站唯一）、組織縣市＝名冊縣市、同縣市名冊上只有一個這個名字。
    同一縣市兩份名冊都有同一個團體（例：人民團體名冊與社區發展協會名冊）只收一次。"""
    rows = list(rows)
    orgs, cities = [], {}
    for ubn, name, city in orgs_city:
        orgs.append((ubn, name))
        cities[ubn] = _county(city)
    matcher = OrgMatcher(orgs, loose_prefix=True)
    # 同一份名冊上同名的有兩列以上才算撞名；兩份名冊各列一次（人民團體名冊＋社區發展協會名冊）是同一個團體
    per_dataset = Counter((r["county"], normalize(r["name"]), r["dataset"]) for r in rows)
    per_county: Counter = Counter()
    for (county, name, _), n in per_dataset.items():
        per_county[(county, name)] = max(per_county[(county, name)], n)
    seen: set[str] = set()
    for row in rows:
        key = (row["county"], normalize(row["name"]))
        external_id = registry_id(row["authority"], row["name"])
        if external_id in seen:
            continue
        seen.add(external_id)
        ubn = ""
        if per_county[key] == 1:
            hit = matcher.match(row["name"])
            if hit and not hit[1] and cities.get(hit[0], "") == row["county"]:
                ubn = hit[0]
        dataset = row.pop("dataset")
        yield Item(
            kind="registry",
            ubn=ubn,
            external_id=external_id,
            source_url=DATASET_PAGE.format(id=dataset),
            data={**row, "matched_via": "name" if ubn else "", "data_date": data_dates.get(dataset)},
        )


def _csv_url(meta: dict) -> str:
    for d in meta.get("distribution", []):
        if (d.get("resourceFormat") or "").upper() == "CSV" and d.get("resourceDownloadUrl"):
            return d["resourceDownloadUrl"]
    raise ValueError("資料集裡找不到 CSV 檔")


def fetch(client: PoliteClient, limit: int | None = None,
          orgs_city: Iterable[tuple[str, str, str]] = (), skipped: list[str] | None = None) -> Iterator[Item]:
    """一份名冊抓不到（縣市網站改版、暫時壞掉）就略過那一份、原因記進 skipped，其他照收；全部都抓不到才算失敗。
    已存的名冊列不會因為這次沒抓到而刪掉。"""
    rows: list[dict] = []
    dates: dict[int, date | None] = {}
    errors: list[str] = []
    for spec in SPECS:
        try:
            meta = client.get(DATASET_API.format(id=spec.dataset)).json()["result"]
            text = decode(client.get(_csv_url(meta)).content)
        except Exception as exc:  # noqa: BLE001 — 一份壞掉不影響其他縣市
            errors.append(f"{spec.county} {spec.dataset}（{type(exc).__name__}）")
            continue
        dates[spec.dataset] = meta_date(meta)
        rows.extend(parse(spec, text))
    if skipped is not None:
        skipped.extend(errors)
    if errors and len(errors) == len(SPECS):
        raise RuntimeError("名冊全部抓不到：" + "、".join(errors))
    for i, item in enumerate(items(rows, orgs_city, dates)):
        if limit is not None and i >= limit:
            return
        yield item
